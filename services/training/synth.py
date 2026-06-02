"""Synthetic dataset generator for the PlayLens affect training pipeline.

Real exported `feat` data is still sparse, so this produces rows in the EXACT
JSONL schema that ``services/training_export.py`` emits, letting the whole
training/eval pipeline run NOW.

A latent generative model makes the task both learnable and worth correcting:
we draw true (eng, frust, joy); the on-device features are a noisy linear
function of those truths (smile~joy, browDown~frust, loudness~frust/joy);
the teacher (Claude weak label) is the truth plus a *systematic* bias + noise,
so it is consistently wrong in a way the features can correct; gold (on ~70% of
rows) is the truth plus small noise. States are set with probabilities tied to
the truth. All randomness is via ``np.random.default_rng(seed)``.

Run as: ``python -m training.synth --out data.jsonl --rows 400 --seed 0``
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from training.dataset import AXES, STATE_TAGS

# Systematic teacher bias per axis (the model should learn to correct this).
_TEACHER_BIAS = {"eng": -0.12, "frust": 0.10, "joy": -0.08}

_GESTURES = ["none", "point", "thumbs_up", "wave", "facepalm"]
_BODIES = ["upright", "leaning_in", "slumped", "leaning_back"]
_BLEND_KEYS = ["browDownLeft", "browDownRight", "mouthSmileLeft", "jawOpen", "eyeBlinkLeft"]


def _clip01(value: float) -> float:
    return float(np.clip(value, 0.0, 1.0))


def _round(value: float, ndigits: int = 4) -> float:
    return round(float(value), ndigits)


def generate(n_rows: int, seed: int = 0) -> list[dict]:
    """Generate ``n_rows`` synthetic JSONL rows (deterministic for a given seed)."""
    rng = np.random.default_rng(seed)
    rows: list[dict] = []

    n_sessions = max(1, n_rows // 40)
    label_types = ["checkin", "point", "span", "highlight_correction"]

    for i in range(n_rows):
        # --- latent truth ---
        eng = float(rng.beta(2.5, 2.0))
        frust = float(rng.beta(1.8, 3.0))
        joy = float(rng.beta(2.0, 2.5))
        truth = {"eng": eng, "frust": frust, "joy": joy}

        # --- features as a noisy linear function of the truth ---
        smile = _clip01(0.85 * joy + 0.05 * eng + rng.normal(0, 0.08))
        brow_down = _clip01(0.80 * frust + 0.10 * eng + rng.normal(0, 0.08))
        loudness = _clip01(0.45 * frust + 0.40 * joy + 0.10 + rng.normal(0, 0.10))
        dynamics = _clip01(0.50 * frust + 0.30 * joy + rng.normal(0, 0.10))
        silence_ratio = _clip01(0.6 * (1.0 - eng) + rng.normal(0, 0.08))
        voiced_ratio = _clip01(0.3 + 0.5 * joy + 0.2 * frust + rng.normal(0, 0.08))

        head_yaw = float(rng.normal(0, 8.0) - 14.0 * (1.0 - eng))
        head_pitch = float(rng.normal(0, 6.0) + 10.0 * (1.0 - eng))
        head_roll = float(rng.normal(0, 4.0))
        blinks = int(max(0, rng.poisson(2 + 3 * frust)))
        hands = int(rng.integers(0, 3))

        gesture = _GESTURES[int(rng.integers(0, len(_GESTURES)))]
        body = _BODIES[int(rng.integers(0, len(_BODIES)))]

        feat = {
            "face_smile_mean": _round(smile),
            "face_smile_peak": _round(_clip01(smile + abs(rng.normal(0, 0.06)))),
            "face_browDown_mean": _round(brow_down),
            "face_browDown_peak": _round(_clip01(brow_down + abs(rng.normal(0, 0.06)))),
            "head_yaw": _round(head_yaw, 2),
            "head_pitch": _round(head_pitch, 2),
            "head_roll": _round(head_roll, 2),
            "blinks": blinks,
            "hands": hands,
            "gesture": gesture,
            "body": body,
            "pro_loudness": _round(loudness),
            "pro_dynamics": _round(dynamics),
            "pro_silence_ratio": _round(silence_ratio),
            "pro_voiced_ratio": _round(voiced_ratio),
            "blend_live": {
                "browDownLeft": _round(brow_down + rng.normal(0, 0.04)),
                "browDownRight": _round(brow_down + rng.normal(0, 0.04)),
                "mouthSmileLeft": _round(smile + rng.normal(0, 0.04)),
                "jawOpen": _round(_clip01(0.4 * joy + 0.3 * frust + rng.normal(0, 0.05))),
                "eyeBlinkLeft": _round(_clip01(0.2 + 0.1 * frust + rng.normal(0, 0.05))),
            },
        }

        # --- teacher: systematic bias + noise ---
        teacher = {
            axis: _round(_clip01(truth[axis] + _TEACHER_BIAS[axis] + rng.normal(0, 0.07)))
            for axis in AXES
        }
        teacher["conf"] = _round(_clip01(0.6 + 0.3 * rng.random()))
        teacher["face_visible"] = bool(rng.random() > 0.05)

        # --- gold: present on ~70% of rows = truth + small noise ---
        has_gold = bool(rng.random() < 0.70)
        gold: dict = {}
        states: list[str] = []
        if has_gold:
            for axis in AXES:
                gold[axis] = _round(_clip01(truth[axis] + rng.normal(0, 0.04)))
            # states tied to the truth
            if joy > 0.65 and rng.random() < 0.8:
                states.append("delight")
            if eng < 0.35 and frust > 0.3 and frust < 0.7 and rng.random() < 0.7:
                states.append("confusion")
            if eng < 0.3 and joy < 0.4 and rng.random() < 0.6:
                states.append("boredom")
            if dynamics > 0.7 and rng.random() < 0.4:
                states.append("surprise")
            gold["states"] = states

        # --- disagreement: L1 over rated axes (only when gold present) ---
        disagreement = None
        if has_gold:
            diffs = [abs(gold[a] - teacher[a]) for a in AXES]
            disagreement = _round(float(np.mean(diffs)))

        # ~25% checkin (the eval set), rest point/span/highlight_correction.
        roll = rng.random()
        if roll < 0.25:
            label_type = "checkin"
        else:
            label_type = label_types[1 + int(rng.integers(0, 3))]

        source = "player" if rng.random() < 0.70 else "designer"

        rows.append(
            {
                "session_id": f"synth-{i % n_sessions:03d}",
                "schema_version": 1,
                "t_ms": int(rng.integers(0, 1_800_000)),
                "label_id": f"lbl-{i:05d}",
                "label_type": label_type,
                "source": source,
                "gold": gold,
                "teacher": teacher,
                "feat": feat,
                "presence": {"signals": True, "prosody": True, "blend_live": True},
                "disagreement": disagreement,
            }
        )

    return rows


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a synthetic PlayLens affect JSONL dataset.")
    parser.add_argument("--out", required=True, help="output JSONL path")
    parser.add_argument("--rows", type=int, default=400, help="number of rows (default 400)")
    parser.add_argument("--seed", type=int, default=0, help="random seed (default 0)")
    args = parser.parse_args(argv)

    rows = generate(args.rows, seed=args.seed)
    with open(args.out, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row))
            fh.write("\n")
    print(f"wrote {len(rows)} rows -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
