"""Dataset loading + feature vocab + vectorization for PlayLens affect training.

Reads the JSONL produced by ``services/training_export.py`` (one row per
label x covered sample) and turns it into numpy matrices the model trains on.

A row's *numeric features* are every numeric value in ``row["feat"]`` PLUS the
numeric values inside ``row["feat"]["blend_live"]`` flattened with a ``blend_``
prefix. ``gesture`` and ``body`` are strings (not numeric); ``gesture`` is
one-hot encoded and appended after the numeric columns.

This module is the single source of truth for feature engineering — both
training and on-device inference (``predict.py``) reuse ``flatten_feat`` and the
column ordering encoded in ``feature_names``.
"""
from __future__ import annotations

import json
from numbers import Real
from typing import Any

import numpy as np

# Canonical constants — every other training module imports these from here.
AXES: list[str] = ["eng", "frust", "joy"]
STATE_TAGS: list[str] = ["confusion", "boredom", "surprise", "delight"]

# Teacher confidence default when null/missing.
_CONF_DEFAULT = 0.7
# gesture values that mean "no gesture" and are excluded from the vocab.
_GESTURE_NONE = {"", "none"}

# `blend_live` (the 52 raw browser blendshapes) is recorded but EXCLUDED from the model's
# features by default: it's captured client-side only and is NOT available to the live server
# at inference time. Training on it would create train/serve skew (the live model would impute
# zeros for columns it can't see). It stays in the JSONL for a future offline-only model.
INCLUDE_BLEND_LIVE = False


def load_rows(path: str) -> list[dict]:
    """Parse a JSONL file, skipping blank/corrupt lines."""
    rows: list[dict] = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except (ValueError, TypeError):
                continue
            if isinstance(obj, dict):
                rows.append(obj)
    return rows


def _is_number(value: Any) -> bool:
    """True for real numbers, excluding bools and non-finite floats."""
    if isinstance(value, bool):
        return False
    if not isinstance(value, Real):
        return False
    return np.isfinite(float(value))


def flatten_feat(feat: dict | None, include_blend: bool = INCLUDE_BLEND_LIVE) -> dict[str, float]:
    """Flatten a ``feat`` block into a flat {name: float} of numeric features.

    Numeric top-level values are kept as-is. ``blend_live`` values are only included
    (prefixed ``blend_``) when ``include_blend`` is True — by default they're dropped so
    the feature set matches what's available at live inference (see INCLUDE_BLEND_LIVE).
    Strings (``gesture``, ``body``), bools, and non-finite numbers are dropped. This is
    the ONE source of truth for numeric flattening — ``predict.py`` imports it.
    """
    flat: dict[str, float] = {}
    if not isinstance(feat, dict):
        return flat
    for key, value in feat.items():
        if key == "blend_live":
            if include_blend and isinstance(value, dict):
                for bname, bval in value.items():
                    if _is_number(bval):
                        flat[f"blend_{bname}"] = float(bval)
            continue
        if _is_number(value):
            flat[key] = float(value)
    return flat


def _gesture_of(feat: dict | None) -> str:
    """Return the (non-empty) gesture string for a row, else ""."""
    if not isinstance(feat, dict):
        return ""
    gesture = feat.get("gesture")
    if isinstance(gesture, str) and gesture not in _GESTURE_NONE:
        return gesture
    return ""


def build_vocab(rows: list[dict]) -> dict:
    """Build the feature vocabulary across all rows.

    Returns ``{"numeric": [sorted unique numeric feat keys],
              "gesture": [sorted unique gesture strings excluding ""/"none"]}``.
    """
    numeric: set[str] = set()
    gestures: set[str] = set()
    for row in rows:
        feat = row.get("feat")
        numeric.update(flatten_feat(feat).keys())
        gesture = _gesture_of(feat)
        if gesture:
            gestures.add(gesture)
    return {"numeric": sorted(numeric), "gesture": sorted(gestures)}


def feature_names(vocab: dict) -> list[str]:
    """Ordered feature column names: numeric columns then gesture one-hot."""
    return list(vocab["numeric"]) + [f"gesture={g}" for g in vocab["gesture"]]


def _row_vector(feat: dict | None, vocab: dict) -> np.ndarray:
    """Build a single raw feature vector matching ``feature_names(vocab)``."""
    flat = flatten_feat(feat)
    numeric_keys = vocab["numeric"]
    gesture_keys = vocab["gesture"]
    vec = np.zeros(len(numeric_keys) + len(gesture_keys), dtype=float)
    for i, key in enumerate(numeric_keys):
        if key in flat:
            vec[i] = flat[key]
    gesture = _gesture_of(feat)
    if gesture and gesture in gesture_keys:
        vec[len(numeric_keys) + gesture_keys.index(gesture)] = 1.0
    return vec


def _axis_targets(block: dict | None) -> np.ndarray:
    """Return the 3-vector (AXES order) for a gold/teacher block, nan if absent."""
    out = np.full(len(AXES), np.nan, dtype=float)
    if not isinstance(block, dict):
        return out
    for i, axis in enumerate(AXES):
        value = block.get(axis)
        if _is_number(value):
            out[i] = float(value)
    return out


def vectorize(rows: list[dict], vocab: dict) -> dict:
    """Vectorize rows into the model-ready dict (see module/contract docs)."""
    names = feature_names(vocab)
    n = len(rows)
    d = len(names)

    X = np.zeros((n, d), dtype=float)
    y_teacher = np.full((n, len(AXES)), np.nan, dtype=float)
    y_gold = np.full((n, len(AXES)), np.nan, dtype=float)
    Y_states = np.zeros((n, len(STATE_TAGS)), dtype=float)
    has_states = np.zeros(n, dtype=bool)
    is_gold = np.zeros(n, dtype=bool)
    is_checkin = np.zeros(n, dtype=bool)
    conf = np.zeros(n, dtype=float)
    disagreement = np.zeros(n, dtype=float)
    source: list[str] = []
    session_id: list[str] = []

    state_index = {tag: i for i, tag in enumerate(STATE_TAGS)}

    for r, row in enumerate(rows):
        feat = row.get("feat")
        X[r] = _row_vector(feat, vocab)

        teacher = row.get("teacher") if isinstance(row.get("teacher"), dict) else {}
        gold = row.get("gold") if isinstance(row.get("gold"), dict) else {}

        y_teacher[r] = _axis_targets(teacher)
        gold_axes = _axis_targets(gold)
        y_gold[r] = gold_axes
        is_gold[r] = bool(np.any(~np.isnan(gold_axes)))

        states = gold.get("states") if isinstance(gold, dict) else None
        states = states if isinstance(states, list) else []
        for tag in states:
            if tag in state_index:
                Y_states[r, state_index[tag]] = 1.0
        # A row is usable for state training if it is gold-labelled (any gold
        # axis present) OR the label carried explicit states.
        has_states[r] = bool(is_gold[r] or len(states) > 0)

        teacher_conf = teacher.get("conf")
        conf[r] = float(teacher_conf) if _is_number(teacher_conf) else _CONF_DEFAULT

        dis = row.get("disagreement")
        disagreement[r] = float(dis) if _is_number(dis) else 0.0

        is_checkin[r] = row.get("label_type") == "checkin"

        src = row.get("source")
        source.append(src if isinstance(src, str) else "player")
        sid = row.get("session_id")
        session_id.append(sid if isinstance(sid, str) else "")

    return {
        "X": X,
        "feature_names": names,
        "y_teacher": y_teacher,
        "y_gold": y_gold,
        "Y_states": Y_states,
        "has_states": has_states,
        "is_gold": is_gold,
        "source": source,
        "conf": conf,
        "disagreement": disagreement,
        "is_checkin": is_checkin,
        "session_id": session_id,
    }
