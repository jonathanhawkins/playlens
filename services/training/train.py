"""End-to-end training CLI for the PlayLens Phase-2 affect model.

Ties the package together: load rows (from a JSONL file or freshly generated
synthetic data) -> build the feature vocab -> vectorize -> carve a leak-free
train/eval split (preferring independently-sampled check-ins) -> fit the
weighted-ridge + per-tag-logistic :class:`training.model.AffectModel` on the
train rows only -> evaluate against gold with the teacher (Claude) baseline for
lift -> save the JSON artifact + metrics, and print a concise human summary.

Pure numpy + stdlib; the artifact is plain JSON so on-device inference needs no
ML dependencies.

Usage (run from the ``services`` directory)::

    # train on freshly generated synthetic data
    python -m training.train --synth 400 --seed 0

    # train on real exported data (see GET /training/export.jsonl)
    python -m training.train --data export.jsonl

    # tune the distillation / gold weighting and regularization
    python -m training.train --synth 600 --distill-weight 0.3 --gold-weight 1.0 --l2 1.0

Outputs (defaults): the model artifact at ``training/model.json`` and the eval
metrics at ``training/metrics.json``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np

from training import synth
from training.dataset import build_vocab, load_rows, vectorize
from training.evaluate import evaluate, split_train_eval
from training.model import AffectModel

_HERE = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_MODEL = os.path.join(_HERE, "model.json")
_DEFAULT_METRICS = os.path.join(_HERE, "metrics.json")


def _subset(data: dict, idx: np.ndarray) -> dict:
    """Return a new vectorize()-shaped dict restricted to row indices ``idx``.

    ndarray fields are row-sliced; list fields are index-selected; scalars
    (``feature_names``) are passed through unchanged.
    """
    idx = np.asarray(idx, dtype=int)
    passthrough = {"feature_names"}
    out: dict = {}
    for key, value in data.items():
        if key in passthrough:
            out[key] = value
        elif isinstance(value, np.ndarray):
            out[key] = value[idx]
        elif isinstance(value, list):
            out[key] = [value[i] for i in idx]
        else:
            out[key] = value
    return out


def train_from_rows(
    rows: list[dict],
    *,
    distill_weight: float = 0.3,
    gold_weight: float = 1.0,
    l2: float = 1.0,
    seed: int = 0,
) -> tuple[AffectModel, dict]:
    """Vocab -> vectorize -> leak-free split -> fit on train only -> evaluate.

    Returns (model, metrics). Shared by the CLI and the /train server endpoint so
    both train identically. Raises ValueError on empty input.
    """
    if not rows:
        raise ValueError("no rows to train on")
    vocab = build_vocab(rows)
    data = vectorize(rows, vocab)
    n = len(rows)
    n_gold = int(np.asarray(data["is_gold"], dtype=bool).sum())

    train_idx, eval_idx = split_train_eval(data, seed=seed)
    if train_idx.size == 0:
        train_idx = np.arange(n, dtype=int)

    model = AffectModel().fit(
        _subset(data, train_idx),
        distill_weight=distill_weight, gold_weight=gold_weight, l2=l2,
    )
    metrics = evaluate(model, data, eval_idx)
    metrics["n_rows"] = n
    metrics["n_gold"] = n_gold
    metrics["n_train"] = int(train_idx.size)
    metrics["n_features"] = len(data["feature_names"])
    metrics["params"] = {
        "distill_weight": distill_weight, "gold_weight": gold_weight, "l2": l2, "seed": seed,
    }
    # Stamp the eval summary into the artifact so the live-correction gate can read it
    # straight off a loaded model (no separate metrics file needed).
    model.meta["eval"] = {
        "lift": metrics["lift"],
        "axis_mae_overall": metrics["axis_mae_overall"],
        "teacher_mae_overall": metrics["teacher_mae_overall"],
        "n_eval": metrics["n_eval"],
        "n_gold": metrics["n_gold"],
        "n_features": metrics["n_features"],
        "split": metrics["split"],
    }
    return model, metrics


def _fmt(value: float) -> str:
    """Format a float for the human summary; NaN -> 'n/a'."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    return f"{value:.4f}"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m training.train",
        description="Train the PlayLens affect model from JSONL or synthetic data.",
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--data", help="Path to an exported JSONL dataset.")
    source.add_argument(
        "--synth",
        type=int,
        metavar="N",
        help="Generate N synthetic rows instead of reading a file.",
    )
    parser.add_argument("--out", default=_DEFAULT_MODEL, help="Model artifact path.")
    parser.add_argument("--metrics", default=_DEFAULT_METRICS, help="Metrics JSON path.")
    parser.add_argument("--distill-weight", type=float, default=0.3)
    parser.add_argument("--gold-weight", type=float, default=1.0)
    parser.add_argument("--l2", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    # --- load rows ---
    if args.synth is not None:
        if args.synth <= 0:
            print("warning: --synth must be > 0; generating 0 rows", file=sys.stderr)
        rows = synth.generate(max(0, args.synth), seed=args.seed)
        origin = f"synthetic (n={len(rows)}, seed={args.seed})"
    else:
        if not os.path.exists(args.data):
            print(f"error: data file not found: {args.data}", file=sys.stderr)
            return 1
        rows = load_rows(args.data)
        origin = args.data

    if not rows:
        print(f"error: no usable rows from {origin}; nothing to train.", file=sys.stderr)
        return 1

    # --- vocab + vectorize + leak-free split + fit + evaluate (shared with the /train endpoint) ---
    n = len(rows)
    model, metrics = train_from_rows(
        rows,
        distill_weight=args.distill_weight,
        gold_weight=args.gold_weight,
        l2=args.l2,
        seed=args.seed,
    )
    if metrics.get("n_gold", 0) == 0:
        print(
            f"warning: {n} rows but 0 gold-labelled; trained on teacher (distill) "
            "targets only — evaluation is degenerate.",
            file=sys.stderr,
        )
    metrics["origin"] = origin

    # --- persist artifacts ---
    model.save(args.out)
    with open(args.metrics, "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, indent=2)

    # --- human summary ---
    axis_mae = metrics.get("axis_mae", {})
    teacher_mae = metrics.get("teacher_mae", {})
    print("PlayLens affect model trained.")
    print(f"  source        : {origin}")
    print(f"  rows          : {n}  (gold={metrics.get('n_gold')}, train={metrics.get('n_train')})")
    print(f"  eval split    : {metrics.get('split')}  (n_eval={metrics.get('n_eval')})")
    print(
        "  axis MAE      : "
        + "  ".join(f"{a}={_fmt(axis_mae.get(a, float('nan')))}" for a in ("eng", "frust", "joy"))
        + f"   overall={_fmt(metrics.get('axis_mae_overall'))}"
    )
    print(
        "  teacher MAE   : "
        + "  ".join(f"{a}={_fmt(teacher_mae.get(a, float('nan')))}" for a in ("eng", "frust", "joy"))
        + f"   overall={_fmt(metrics.get('teacher_mae_overall'))}"
    )
    print(f"  lift vs teach : {_fmt(metrics.get('lift'))}  (positive == model beats Claude)")
    print(f"  state F1      : {_fmt(metrics.get('state_f1'))}")
    print(f"  model    -> {args.out}")
    print(f"  metrics  -> {args.metrics}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
