"""Single-row inference for the PlayLens affect model.

Loads a trained :class:`training.model.AffectModel` (plain-JSON artifact, no ML
deps) and scores one ``feat`` dict at a time, reproducing EXACTLY the feature
layout the model was trained on: the numeric columns (imputed 0 when absent,
``blend_live`` flattened with a ``blend_`` prefix) followed by the gesture
one-hot block. The single source of truth for numeric flattening is
:func:`training.dataset.flatten_feat`.

Run as ``python -m training.predict --model PATH [--feat-json PATH]`` from the
``services`` directory.
"""

from __future__ import annotations

import argparse
import json
from typing import Any, Sequence

import numpy as np

from training.dataset import STATE_TAGS, flatten_feat
from training.model import AffectModel


# Gesture one-hot columns are emitted by dataset.vectorize() with this prefix;
# everything else in feature_names is a numeric column.
_GESTURE_PREFIX = "gesture="


def load(path: str) -> AffectModel:
    """Load a trained model artifact from a JSON file at ``path``."""
    return AffectModel.load(path)


def _feature_names(model_or_names: Any) -> list[str]:
    """Resolve an ordered feature-name list from a model, vocab dict, or list."""
    if isinstance(model_or_names, AffectModel):
        return list(model_or_names.feature_names)
    if isinstance(model_or_names, dict):
        # A vocab dict: rebuild the canonical column order (numeric, then
        # gesture one-hots) to mirror dataset.vectorize().
        numeric = list(model_or_names.get("numeric", []))
        gesture = list(model_or_names.get("gesture", []))
        return numeric + [f"{_GESTURE_PREFIX}{g}" for g in gesture]
    # Assume an already-ordered sequence of feature names.
    return list(model_or_names)


def build_vector(feat_row: dict, feature_names: Sequence[str]) -> np.ndarray:
    """Build a single raw (unstandardized) feature row in ``feature_names`` order.

    Numeric columns are imputed 0 when absent; gesture one-hot columns
    (``gesture=<value>``) are set to 1.0 for the row's gesture, else 0.
    """
    numeric = flatten_feat(feat_row)
    gesture = feat_row.get("gesture")
    gesture_str = "" if gesture is None else str(gesture)

    vec = np.zeros(len(feature_names), dtype=float)
    for i, name in enumerate(feature_names):
        if name.startswith(_GESTURE_PREFIX):
            vec[i] = 1.0 if name[len(_GESTURE_PREFIX):] == gesture_str else 0.0
        else:
            val = numeric.get(name)
            if val is not None:
                try:
                    vec[i] = float(val)
                except (TypeError, ValueError):
                    vec[i] = 0.0
    return vec


def score_row(model: AffectModel, feat_row: dict, vocab_or_names: Any = None) -> dict:
    """Score one ``feat`` dict.

    Returns ``{"eng":float, "frust":float, "joy":float, "states":[...]}`` with
    axes clipped to 0..1 and states thresholded at 0.5. Column order always
    follows ``model.feature_names``; ``vocab_or_names`` is accepted for API
    symmetry but the model's own names take precedence.
    """
    names = _feature_names(model if vocab_or_names is None else vocab_or_names)
    if len(names) != len(model.feature_names):
        # Trust the model's training layout over a mismatched external one.
        names = list(model.feature_names)

    x = build_vector(feat_row or {}, names).reshape(1, -1)
    axes, state_probs = model.predict(x)
    eng, frust, joy = (float(v) for v in axes[0])
    states = [tag for tag, p in zip(STATE_TAGS, state_probs[0]) if p >= 0.5]
    return {"eng": eng, "frust": frust, "joy": joy, "states": states}


def _main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Score a feat dict with a trained AffectModel.")
    parser.add_argument("--model", required=True, help="Path to the model JSON artifact.")
    parser.add_argument("--feat-json", help="Path to a JSON file holding a feat dict.")
    args = parser.parse_args(argv)

    model = load(args.model)
    if args.feat_json:
        with open(args.feat_json, "r", encoding="utf-8") as fh:
            feat_row = json.load(fh)
    else:
        feat_row = {}  # zero vector

    print(json.dumps(score_row(model, feat_row), indent=2))


if __name__ == "__main__":
    _main()
