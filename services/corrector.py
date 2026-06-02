"""Live post-correction with the trained Phase-2 model.

When enabled (and a model artifact exists), the affect loop calls maybe_correct()
each tick: it builds the same flattened feature vector the model trained on (from
the MediaPipe signals + prosody the classifier just saw) and runs the local
numpy model. The result is surfaced alongside Claude's read.

Design choice — training integrity: the RAW Claude scores remain the recorded
"teacher" (so future training data isn't polluted by the model's own output). The
model's corrected read rides along in `feat.model` and is shown in /debug + /train;
flipping the HUD to display the corrected read instead is a one-liner if wanted.

Hot-reloads the artifact when its file changes (so retraining from the /train page
takes effect with no server restart). Toggle at runtime from /train.
"""
from __future__ import annotations

import math
import os
import threading

import config
import training_export

_lock = threading.Lock()
_model = None
_mtime = 0.0
_enabled = config.MODEL_CORRECT

# Minimum gold-labelled rows before a model is trustworthy enough to go live.
MIN_GOLD = 30


def passes_gate(m: dict | None) -> tuple[bool, str]:
    """Is a model good enough to promote / run live? Guards against shipping a model
    that's degenerate (no usable features), under-trained, or worse than Claude."""
    if not m:
        return False, "no eval metrics — train a model first"
    if (m.get("n_features") or 0) <= 0:
        return False, "no usable features — record feature-bearing (v2) sessions, then retrain"
    ng = m.get("n_gold") or 0
    if ng < MIN_GOLD:
        return False, f"too few labeled rows to trust ({ng} < {MIN_GOLD})"
    lift = m.get("lift")
    if lift is None or (isinstance(lift, float) and math.isnan(lift)):
        return False, "no eval lift available"
    if lift <= 0:
        return False, f"model did not beat Claude on the holdout (lift {lift:+.3f})"
    return True, "passes"


def can_enable() -> tuple[bool, str]:
    """Whether the currently loaded live model is allowed to turn correction on."""
    st = status()
    if not st["loaded"]:
        return False, "no trained model"
    return passes_gate((st.get("meta") or {}).get("eval") or {})


def _load_locked():
    """Load or hot-reload the model if the artifact changed. Caller holds _lock."""
    global _model, _mtime
    path = config.MODEL_PATH
    if not os.path.exists(path):
        _model, _mtime = None, 0.0
        return None
    mt = os.path.getmtime(path)
    if _model is None or mt != _mtime:
        from training.model import AffectModel  # lazy: keeps numpy/model off the hot path until used

        _model = AffectModel.load(path)
        _mtime = mt
    return _model


def set_enabled(value: bool) -> None:
    global _enabled
    _enabled = bool(value)


def is_enabled() -> bool:
    return _enabled


def reload() -> None:
    """Force a reload on next use (after the /train page writes a fresh artifact)."""
    global _mtime
    with _lock:
        _mtime = 0.0


def status() -> dict:
    with _lock:
        model = _load_locked()
        meta = dict(model.meta) if model is not None else {}
    return {
        "enabled": _enabled,
        "loaded": model is not None,
        "path": config.MODEL_PATH,
        "blend": config.MODEL_BLEND,
        "meta": meta,
    }


def maybe_correct(scores: dict, signals: dict | None, prosody: dict | None) -> dict | None:
    """Return the model's read {eng,frust,joy,states} blended with Claude's, or None
    when correction is off / no model / on error. Never raises into the affect loop."""
    if not _enabled:
        return None
    with _lock:
        model = _load_locked()
    if model is None:
        return None
    try:
        from training import predict

        feat = {
            "conf": scores.get("conf"),
            "face_visible": scores.get("face_visible"),
            "signals": signals,
            "prosody": prosody,
        }
        flat, _ = training_export._flatten_feat(feat)
        pred = predict.score_row(model, flat)
        b = config.MODEL_BLEND
        out = {
            k: max(0.0, min(1.0, (1.0 - b) * float(scores.get(k, 0.0)) + b * float(pred[k])))
            for k in ("eng", "frust", "joy")
        }
        out["states"] = pred.get("states", [])
        out["used"] = True
        return out
    except Exception as e:  # never let inference break the live read
        print(f"corrector: predict error: {e}")
        return None
