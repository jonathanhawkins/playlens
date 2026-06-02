"""Unit tests for the label store + training-data export (consent gate, ref binding).

Uses a temp SESSIONS_DIR so it never touches real saved sessions.
Run: .venv/bin/python -m pytest tests/test_labels.py -q   (from services/)
"""
from __future__ import annotations

import json

import labels
import sessions
import training_export

_SESSION = {
    "meta": {"name": "t", "started_at": "2026-01-01T00:00:00Z", "duration_ms": 10000},
    "samples": [
        {"t_ms": 1000, "eng": 0.5, "frust": 0.8, "joy": 0.1,
         "feat": {"conf": 0.7, "face_visible": True,
                  "signals": {"face": {"smile": {"mean": 0.1, "peak": 0.2}}}, "prosody": {"loudness": 0.3}}},
        {"t_ms": 2000, "eng": 0.6, "frust": 0.2, "joy": 0.7, "feat": {"conf": 0.6, "face_visible": True}},
    ],
    "highlights": [{"t_ms": 1000, "id": "m_01", "kind": "frust_spike"}],
    "transcript": [],
}


def _mk(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)
    return sessions.create(_SESSION)


def test_add_binds_ref_and_snapshots_teacher(tmp_path, monkeypatch):
    sid = _mk(tmp_path, monkeypatch)
    lbl = labels.add(sid, {"type": "highlight_correction", "t_ms": 1000,
                           "axes": {"eng": 0.8, "frust": 0.1, "joy": 0.0}, "states": ["confusion"],
                           "source": "designer", "ref": {"highlight_id": "m_01"}})
    assert lbl is not None
    assert lbl["ref"]["sample_t_ms"] == 1000
    assert lbl["ref"]["model_scores"]["frust"] == 0.8   # snapshot of the nearest sample's teacher score
    assert lbl["source"] == "designer" and lbl["states"] == ["confusion"]
    assert labels.count_labels(sid) == 1


def test_invalid_labels_rejected(tmp_path, monkeypatch):
    sid = _mk(tmp_path, monkeypatch)
    assert labels.add(sid, {"type": "bogus", "t_ms": 1}) is None     # unknown type
    assert labels.add(sid, {"type": "point"}) is None                # no timestamp
    assert labels.add(sid, {"type": "span", "t_start_ms": 5}) is None  # incomplete span
    assert labels.count_labels(sid) == 0


def test_update_and_delete(tmp_path, monkeypatch):
    sid = _mk(tmp_path, monkeypatch)
    lbl = labels.add(sid, {"type": "point", "t_ms": 2000, "axes": {"joy": 0.5}, "source": "player"})
    lid, created = lbl["id"], lbl["created_at"]
    upd = labels.update(sid, lid, {"type": "point", "t_ms": 2000, "axes": {"joy": 0.9}, "source": "player"})
    assert upd["axes"]["joy"] == 0.9 and upd["created_at"] == created  # id + created_at preserved
    assert labels.delete(sid, lid) is True
    assert labels.count_labels(sid) == 0


def test_consent_gates_export(tmp_path, monkeypatch):
    sid = _mk(tmp_path, monkeypatch)
    labels.add(sid, {"type": "highlight_correction", "t_ms": 1000,
                     "axes": {"eng": 0.8, "frust": 0.1, "joy": 0.0}, "source": "player",
                     "ref": {"highlight_id": "m_01"}})
    # No consent yet -> export is empty.
    assert training_export.build_jsonl(sid) == ""
    labels.set_consent(sid, {"features_for_training": True})
    rows = [json.loads(x) for x in training_export.build_jsonl(sid).splitlines() if x.strip()]
    assert rows
    r = rows[0]
    assert r["gold"]["eng"] == 0.8           # human label
    assert r["teacher"]["frust"] == 0.8      # Claude's nearest-sample read
    assert "disagreement" in r and r["source"] == "player"


def test_span_expands_over_covered_samples(tmp_path, monkeypatch):
    sid = _mk(tmp_path, monkeypatch)
    labels.set_consent(sid, {"features_for_training": True})
    labels.add(sid, {"type": "span", "t_start_ms": 1000, "t_end_ms": 2000,
                     "axes": {"joy": 0.7}, "source": "player"})
    rows = [json.loads(x) for x in training_export.build_jsonl(sid).splitlines() if x.strip()]
    # one row per sample inside [1000, 2000] -> both samples
    assert len(rows) == 2
    assert {r["t_ms"] for r in rows} == {1000, 2000}
