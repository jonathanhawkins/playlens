"""Training-data export: join enriched samples with gold labels into JSONL.

Each output row is one (label x covered-sample) pair:
  features the model saw  ->  the model's ("teacher") score  ->  the human ("gold") label
plus a `disagreement` score (where teacher and human differ most = the most useful rows to
train on / to prioritise for more labelling). This is the dataset the future small model
trains on (see services/training/README.md).

Gated on consent: a session only contributes rows when labels.consented(sid) is true.
Stdlib only; synchronous (server offloads via asyncio.to_thread).
"""
from __future__ import annotations

import json
from typing import Optional

import labels
import sessions


def _flatten_feat(feat: Optional[dict]) -> tuple[dict, dict]:
    """Flatten one sample's `feat` block into flat numeric columns + a presence map.
    Returns (feat_flat, presence)."""
    feat = feat or {}
    signals = feat.get("signals")
    prosody = feat.get("prosody")
    blend_live = feat.get("blend_live")

    flat: dict = {}
    if isinstance(signals, dict):
        face = signals.get("face")
        if isinstance(face, dict):
            for name, v in face.items():
                if isinstance(v, dict):
                    flat[f"face_{name}_mean"] = v.get("mean")
                    flat[f"face_{name}_peak"] = v.get("peak")
                else:
                    flat[f"face_{name}"] = v
        head = signals.get("head")
        if isinstance(head, dict):
            for k in ("yaw", "pitch", "roll"):
                flat[f"head_{k}"] = head.get(k)
        for k in ("blinks", "hands", "gesture", "body"):
            if k in signals:
                flat[k] = signals.get(k)
    if isinstance(prosody, dict):
        for k, v in prosody.items():
            flat[f"pro_{k}"] = v
    if isinstance(blend_live, dict) and blend_live:
        flat["blend_live"] = blend_live

    presence = {
        "signals": isinstance(signals, dict) and bool(signals),
        "prosody": isinstance(prosody, dict) and bool(prosody),
        "blend_live": isinstance(blend_live, dict) and bool(blend_live),
    }
    return flat, presence


def _gold(label: dict) -> dict:
    g = {k: v for k, v in (label.get("axes") or {}).items() if v is not None}
    states = label.get("states") or []
    if states:
        g["states"] = states
    return g


def _disagreement(gold: dict, teacher: dict) -> Optional[float]:
    """L1 distance over the axes the human actually rated (skip null/unrated)."""
    diffs = []
    for k in ("eng", "frust", "joy"):
        gv, tv = gold.get(k), teacher.get(k)
        if gv is not None and tv is not None:
            diffs.append(abs(float(gv) - float(tv)))
    return round(sum(diffs), 4) if diffs else None


def _samples_for(label: dict, samples: list[dict]) -> list[Optional[dict]]:
    """The sample(s) a label covers: every sample inside a span, else the nearest one
    (within tolerance). Returns [None] when nothing matches so the row is still emitted."""
    if label.get("type") == "span":
        a, b = label.get("t_start_ms", 0), label.get("t_end_ms", 0)
        hit = [s for s in samples if isinstance(s, dict) and s.get("t_ms") is not None
               and a <= int(s["t_ms"]) <= b]
        return hit or [None]
    anchor = label.get("t_ms", label.get("t_start_ms", 0))
    best, best_d = None, None
    for s in samples:
        if not isinstance(s, dict) or s.get("t_ms") is None:
            continue
        d = abs(int(s["t_ms"]) - int(anchor))
        if best_d is None or d < best_d:
            best, best_d = s, d
    if best is not None and best_d is not None and best_d <= labels.NEAREST_TOL_MS:
        return [best]
    return [None]


def _row(sid: str, schema_version: int, label: dict, sample: Optional[dict]) -> dict:
    gold = _gold(label)
    if sample is not None:
        teacher = {
            "eng": sample.get("eng"), "frust": sample.get("frust"), "joy": sample.get("joy"),
            "conf": (sample.get("feat") or {}).get("conf"),
            "face_visible": (sample.get("feat") or {}).get("face_visible"),
        }
        feat_flat, presence = _flatten_feat(sample.get("feat"))
        t_ms = sample.get("t_ms")
    else:
        teacher = {"eng": None, "frust": None, "joy": None, "conf": None, "face_visible": None}
        feat_flat, presence = {}, {"signals": False, "prosody": False, "blend_live": False}
        t_ms = label.get("t_ms", label.get("t_start_ms"))
    return {
        "session_id": sid,
        "schema_version": schema_version,
        "t_ms": t_ms,
        "label_id": label.get("id"),
        "label_type": label.get("type"),
        "source": label.get("source"),
        "gold": gold,
        "teacher": teacher,
        "feat": feat_flat,
        "presence": presence,
        "disagreement": _disagreement(gold, teacher),
    }


def build_jsonl(sid: str) -> Optional[str]:
    """JSONL for one session. None if the session is unknown; empty string if it exists but
    has no consent (so it contributes nothing to exports) or no labels."""
    doc = sessions.get(sid)
    if doc is None:
        return None
    if not labels.consented(sid):
        return ""
    samples = doc.get("samples") or []
    sv = doc.get("schema_version", 1)
    lines = []
    for label in labels.list_labels(sid):
        for sample in _samples_for(label, samples):
            lines.append(json.dumps(_row(sid, sv, label, sample)))
    return "\n".join(lines) + ("\n" if lines else "")


def build_jsonl_all() -> str:
    """The whole dataset: every consented session that has at least one label."""
    if not sessions.SESSIONS_DIR.exists():
        return ""
    parts = []
    for d in sorted(sessions.SESSIONS_DIR.iterdir()):
        if not d.is_dir() or not (d / "meta.json").exists():
            continue
        sid = d.name
        if not labels.consented(sid) or labels.count_labels(sid) == 0:
            continue
        chunk = build_jsonl(sid)
        if chunk:
            parts.append(chunk)
    return "".join(parts)
