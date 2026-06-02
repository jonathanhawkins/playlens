"""Evaluation utilities for the PlayLens Phase-2 affect model.

Provides a leak-free train/eval split (preferring independently-sampled
check-in rows as the eval set) and a metrics function that reports the
model's MAE against gold labels alongside the raw teacher (Claude) baseline,
so the lift of the trained model over the weak teacher is visible.

Run as part of the ``training`` package, e.g. ``python -m training.train``.
"""

from __future__ import annotations

import numpy as np

from training.dataset import AXES

__all__ = ["split_train_eval", "evaluate"]

# Minimum number of clean check-in eval rows before we fall back to a random
# holdout of gold rows. Below this the check-in eval set is too small to trust.
_MIN_CHECKIN_EVAL = 8
_HOLDOUT_FRAC = 0.20


def split_train_eval(
    data: dict, seed: int = 0
) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(train_idx, eval_idx)`` as int arrays over rows in ``data``.

    Preferred eval set: rows that are both check-ins and gold-labelled. These
    are independently sampled at capture time, so they form an unbiased
    holdout. If fewer than ``_MIN_CHECKIN_EVAL`` such rows exist, fall back to a
    deterministic random 20% holdout of the gold rows.

    The eval indices are always disjoint from the train indices (leak-free):
    train is explicitly the complement of eval over all rows.
    """
    is_gold = np.asarray(data["is_gold"], dtype=bool)
    is_checkin = np.asarray(data["is_checkin"], dtype=bool)
    n = is_gold.shape[0]
    all_idx = np.arange(n)

    checkin_eval = all_idx[is_checkin & is_gold]

    if checkin_eval.shape[0] >= _MIN_CHECKIN_EVAL:
        eval_idx = np.sort(checkin_eval)
    else:
        gold_idx = all_idx[is_gold]
        rng = np.random.default_rng(seed)
        shuffled = gold_idx.copy()
        rng.shuffle(shuffled)
        n_hold = int(round(gold_idx.shape[0] * _HOLDOUT_FRAC))
        # Keep at least one eval row when any gold rows exist.
        if gold_idx.shape[0] > 0:
            n_hold = max(1, min(n_hold, gold_idx.shape[0]))
        eval_idx = np.sort(shuffled[:n_hold])

    eval_mask = np.zeros(n, dtype=bool)
    eval_mask[eval_idx] = True
    train_idx = all_idx[~eval_mask]

    return train_idx.astype(int), eval_idx.astype(int)


def _mae_columns(pred: np.ndarray, gold: np.ndarray) -> np.ndarray:
    """Per-column MAE ignoring NaN gold entries; NaN where a column has no gold."""
    mask = ~np.isnan(gold)
    out = np.full(gold.shape[1], np.nan, dtype=float)
    for j in range(gold.shape[1]):
        m = mask[:, j]
        if np.any(m):
            out[j] = float(np.mean(np.abs(pred[m, j] - gold[m, j])))
    return out


def _overall_mae(pred: np.ndarray, gold: np.ndarray) -> float:
    """Pooled MAE across all non-NaN gold cells; NaN if none."""
    mask = ~np.isnan(gold)
    if not np.any(mask):
        return float("nan")
    return float(np.mean(np.abs(pred[mask] - gold[mask])))


def evaluate(model, data: dict, eval_idx: np.ndarray) -> dict:
    """Score ``model`` on ``eval_idx`` against gold; report teacher baseline too.

    Returns a JSON-able dict:
    {
      "n_eval": int,
      "axis_mae":      {"eng":.., "frust":.., "joy":..},   # model vs gold
      "teacher_mae":   {"eng":.., "frust":.., "joy":..},   # raw Claude vs gold
      "axis_mae_overall":    float,
      "teacher_mae_overall": float,
      "lift":  float,   # teacher_overall - model_overall (positive == model better)
      "state_f1": float,                                   # micro-F1 @ 0.5
      "split": "checkin" | "holdout",
    }
    """
    eval_idx = np.asarray(eval_idx, dtype=int)

    X = np.asarray(data["X"], dtype=float)
    y_gold = np.asarray(data["y_gold"], dtype=float)
    y_teacher = np.asarray(data["y_teacher"], dtype=float)
    Y_states = np.asarray(data["Y_states"], dtype=float)
    has_states = np.asarray(data["has_states"], dtype=bool)
    is_gold = np.asarray(data["is_gold"], dtype=bool)
    is_checkin = np.asarray(data["is_checkin"], dtype=bool)

    # Eval rows that actually carry gold (the only rows we can score).
    gold_eval = eval_idx[is_gold[eval_idx]] if eval_idx.size else eval_idx

    # Determine which split this eval set represents (for reporting).
    if gold_eval.size and bool(np.all(is_checkin[gold_eval])):
        split = "checkin"
    else:
        split = "holdout"

    if gold_eval.size == 0:
        nan_axes = {a: float("nan") for a in AXES}
        return {
            "n_eval": 0,
            "axis_mae": nan_axes,
            "teacher_mae": dict(nan_axes),
            "axis_mae_overall": float("nan"),
            "teacher_mae_overall": float("nan"),
            "lift": float("nan"),
            "state_f1": float("nan"),
            "split": split,
        }

    Xe = X[gold_eval]
    gold = y_gold[gold_eval]
    teacher = y_teacher[gold_eval]

    pred_axes, state_probs = model.predict(Xe)
    pred_axes = np.asarray(pred_axes, dtype=float)
    state_probs = np.asarray(state_probs, dtype=float)

    # --- axis MAE: model vs gold, and teacher vs gold (baseline / lift) ---
    model_cols = _mae_columns(pred_axes, gold)
    teacher_cols = _mae_columns(teacher, gold)

    axis_mae = {AXES[j]: float(model_cols[j]) for j in range(len(AXES))}
    teacher_mae = {AXES[j]: float(teacher_cols[j]) for j in range(len(AXES))}

    model_overall = _overall_mae(pred_axes, gold)
    # Teacher overall pooled only over cells where BOTH teacher and gold exist,
    # so the baseline is a fair comparison against the same gold cells.
    teacher_pool_mask = (~np.isnan(teacher)) & (~np.isnan(gold))
    if np.any(teacher_pool_mask):
        teacher_overall = float(
            np.mean(np.abs(teacher[teacher_pool_mask] - gold[teacher_pool_mask]))
        )
    else:
        teacher_overall = float("nan")

    if np.isnan(model_overall) or np.isnan(teacher_overall):
        lift = float("nan")
    else:
        lift = float(teacher_overall - model_overall)

    # --- state micro-F1 @ 0.5 over gold/state-labelled eval rows ---
    state_eval = gold_eval[has_states[gold_eval]]
    if state_eval.size:
        sp = np.asarray(model.predict(X[state_eval])[1], dtype=float)
        y_true = Y_states[state_eval] >= 0.5
        y_pred = sp >= 0.5
        tp = float(np.sum(y_pred & y_true))
        fp = float(np.sum(y_pred & ~y_true))
        fn = float(np.sum(~y_pred & y_true))
        denom = 2.0 * tp + fp + fn
        state_f1 = float(2.0 * tp / denom) if denom > 0 else 0.0
    else:
        state_f1 = float("nan")

    return {
        "n_eval": int(gold_eval.size),
        "axis_mae": axis_mae,
        "teacher_mae": teacher_mae,
        "axis_mae_overall": model_overall,
        "teacher_mae_overall": teacher_overall,
        "lift": lift,
        "state_f1": state_f1,
        "split": split,
    }
