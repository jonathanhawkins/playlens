"""Unit tests for the Phase-2 training package + live corrector.

Pure + fast: synthetic data only, no camera, no server, no Claude.
Run: .venv/bin/python -m pytest tests/test_training.py -q   (from services/)
"""
from __future__ import annotations

import math

import numpy as np

import config
import corrector
from training import dataset, predict, synth
from training.model import AffectModel
from training.evaluate import split_train_eval
from training.train import train_from_rows


def test_blend_live_excluded_from_features():
    """Train/serve alignment: blend_live (browser-only) must not become a model feature."""
    rows = synth.generate(60, seed=1)
    names = dataset.feature_names(dataset.build_vocab(rows))
    assert names, "expected some features"
    assert not any(n.startswith("blend_") for n in names)


def test_vectorize_shapes():
    rows = synth.generate(50, seed=1)
    vocab = dataset.build_vocab(rows)
    d = dataset.vectorize(rows, vocab)
    n = len(rows)
    assert d["X"].shape == (n, len(d["feature_names"]))
    assert d["y_gold"].shape == (n, 3)
    assert d["y_teacher"].shape == (n, 3)
    assert d["Y_states"].shape == (n, 4)
    assert len(d["source"]) == n


def test_split_is_leak_free():
    rows = synth.generate(300, seed=2)
    d = dataset.vectorize(rows, dataset.build_vocab(rows))
    train_idx, eval_idx = split_train_eval(d, seed=2)
    assert set(train_idx.tolist()).isdisjoint(set(eval_idx.tolist()))
    assert eval_idx.size > 0


def test_model_beats_teacher_on_synthetic():
    """The whole thesis: gold-weighted fit learns to correct the injected teacher bias."""
    model, metrics = train_from_rows(synth.generate(800, seed=3), seed=3)
    assert metrics["n_features"] > 0
    assert not math.isnan(metrics["lift"])
    assert metrics["lift"] > 0
    assert metrics["axis_mae_overall"] <= metrics["teacher_mae_overall"]


def test_eval_stamped_into_artifact():
    model, _ = train_from_rows(synth.generate(400, seed=4), seed=4)
    assert "eval" in model.meta
    assert "lift" in model.meta["eval"] and "n_features" in model.meta["eval"]


def test_save_load_roundtrip_predicts_identically(tmp_path):
    rows = synth.generate(400, seed=5)
    model, _ = train_from_rows(rows, seed=5)
    p = str(tmp_path / "m.json")
    model.save(p)
    m2 = AffectModel.load(p)
    X = dataset.vectorize(rows, dataset.build_vocab(rows))["X"][:16]
    a1, s1 = model.predict(X)
    a2, s2 = m2.predict(X)
    assert np.allclose(a1, a2) and np.allclose(s1, s2)
    assert (a1 >= 0).all() and (a1 <= 1).all()


def test_predict_score_row_aligns_columns(tmp_path):
    rows = synth.generate(400, seed=6)
    model, _ = train_from_rows(rows, seed=6)
    p = str(tmp_path / "m.json")
    model.save(p)
    m = predict.load(p)
    out = predict.score_row(m, rows[0]["feat"])
    assert set(out) == {"eng", "frust", "joy", "states"}
    assert 0.0 <= out["eng"] <= 1.0 and isinstance(out["states"], list)


def test_passes_gate():
    assert corrector.passes_gate({"n_features": 22, "n_gold": 100, "lift": 0.03})[0]
    assert not corrector.passes_gate({"n_features": 0, "n_gold": 100, "lift": 0.5})[0]      # degenerate
    assert not corrector.passes_gate({"n_features": 22, "n_gold": 5, "lift": 0.5})[0]       # too few
    assert not corrector.passes_gate({"n_features": 22, "n_gold": 100, "lift": -0.01})[0]   # worse than Claude
    assert not corrector.passes_gate({"n_features": 22, "n_gold": 100, "lift": float("nan")})[0]
    assert not corrector.passes_gate({})[0]


def test_corrector_gated_and_runs(tmp_path, monkeypatch):
    model, _ = train_from_rows(synth.generate(600, seed=7), seed=7)
    p = str(tmp_path / "m.json")
    model.save(p)
    monkeypatch.setattr(config, "MODEL_PATH", p)
    corrector.reload()

    scores = {"eng": 0.4, "frust": 0.7, "joy": 0.1, "conf": 0.7, "face_visible": True}
    sig = {"face": {"smile": {"mean": 0.1, "peak": 0.2}}, "head": {"yaw": 1, "pitch": 0, "roll": 0},
           "blinks": 1, "gesture": "none", "body": "upright", "hands": 0}
    pro = {"loudness": 0.3, "dynamics": 0.2, "silence_ratio": 0.4, "voiced_ratio": 0.3,
           "laughter": False, "sigh": False}

    corrector.set_enabled(False)
    assert corrector.maybe_correct(scores, sig, pro) is None

    corrector.set_enabled(True)
    out = corrector.maybe_correct(scores, sig, pro)
    corrector.set_enabled(False)  # restore
    assert out and out.get("used") is True
    for k in ("eng", "frust", "joy"):
        assert 0.0 <= out[k] <= 1.0
    assert isinstance(out["states"], list)
