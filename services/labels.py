"""Sidecar store for player/designer emotion labels on a saved session.

The recorded session (sessions.py / meta.json) is immutable. Labels live BESIDE it:
  services/sessions/<sid>/labels.jsonl  — one label per line (append-friendly)
  services/sessions/<sid>/consent.json  — opt-in flag for using this session's features for training

This is the human-correction half of the training flywheel: a player (or designer)
reviews the recording and says what the emotion really was. Each label is bound to the
nearest affect sample so it can later be joined with that sample's feature vector + the
model's ("teacher's") score into a training row (see training_export.py).

Mirrors sessions.py/surveys.py: stdlib only, synchronous (server offloads via asyncio.to_thread),
traversal-safe (labels are keyed by the session id, validated by sessions._safe).
"""
from __future__ import annotations

import json
import re
import secrets
from typing import Any, Optional

import sessions

LABELS_FILE = "labels.jsonl"
CONSENT_FILE = "consent.json"

LABEL_TYPES = {"highlight_correction", "span", "point", "checkin"}
STATE_TAGS = {"confusion", "boredom", "surprise", "delight"}
AXES = ("eng", "frust", "joy")
SOURCES = {"player", "designer"}
NOTE_MAX = 500
NEAREST_TOL_MS = 1500  # a label binds to a sample only within this window

_LID_RE = re.compile(r"^lbl_[0-9a-f]{8}$")


def is_valid_lid(lid: str) -> bool:
    return isinstance(lid, str) and bool(_LID_RE.match(lid))


def _path(sid: str):
    d = sessions._dir(sid)
    return (d / LABELS_FILE) if d is not None else None


def _consent_path(sid: str):
    d = sessions._dir(sid)
    return (d / CONSENT_FILE) if d is not None else None


def _mint_label_id() -> str:
    return "lbl_" + secrets.token_hex(4)


def _clamp01(x: Any) -> Optional[float]:
    if x is None:
        return None
    try:
        return max(0.0, min(1.0, float(x)))
    except (TypeError, ValueError):
        return None


def _int_ms(x: Any) -> Optional[int]:
    try:
        v = int(round(float(x)))
        return v if v >= 0 else None
    except (TypeError, ValueError):
        return None


def _norm_label(raw: Any, sid: str) -> Optional[dict]:
    """Validate + coerce a label payload. Returns None when it can't be a real label
    (unknown type, or no usable timestamp) so the route can answer 400."""
    if not isinstance(raw, dict):
        return None
    ltype = raw.get("type")
    if ltype not in LABEL_TYPES:
        return None

    label: dict = {"type": ltype}
    if ltype == "span":
        a, b = _int_ms(raw.get("t_start_ms")), _int_ms(raw.get("t_end_ms"))
        if a is None or b is None:
            return None
        label["t_start_ms"], label["t_end_ms"] = (a, b) if a <= b else (b, a)
    else:
        t = _int_ms(raw.get("t_ms"))
        if t is None:
            return None
        label["t_ms"] = t

    raw_axes = raw.get("axes") if isinstance(raw.get("axes"), dict) else {}
    axes = {}
    for k in AXES:
        if k in raw_axes:  # only carry axes the user actually touched; value may be null (= not rated)
            axes[k] = _clamp01(raw_axes.get(k))
    label["axes"] = axes

    raw_states = raw.get("states") if isinstance(raw.get("states"), list) else []
    label["states"] = [s for s in dict.fromkeys(raw_states) if s in STATE_TAGS]

    label["source"] = raw.get("source") if raw.get("source") in SOURCES else "player"
    label["note"] = str(raw.get("note", "")).strip()[:NOTE_MAX]

    ref = raw.get("ref") if isinstance(raw.get("ref"), dict) else {}
    hid = ref.get("highlight_id")
    label["ref"] = {"highlight_id": str(hid)} if hid else {}
    return label


def _attach_ref(label: dict, doc: dict) -> None:
    """Bind the label to its nearest affect sample and snapshot that sample's model scores,
    so the label stays self-contained (the session is immutable, but this makes export trivial)."""
    anchor = label.get("t_ms", label.get("t_start_ms"))
    samples = doc.get("samples") or []
    best, best_d = None, None
    for s in samples:
        if not isinstance(s, dict) or s.get("t_ms") is None:
            continue
        d = abs(int(s["t_ms"]) - int(anchor))
        if best_d is None or d < best_d:
            best, best_d = s, d
    if best is None or best_d is None or best_d > NEAREST_TOL_MS:
        return
    feat = best.get("feat") or {}
    label["ref"]["sample_t_ms"] = best.get("t_ms")
    label["ref"]["model_scores"] = {
        "eng": best.get("eng"), "frust": best.get("frust"), "joy": best.get("joy"),
        "conf": feat.get("conf"),
    }


def add(sid: str, raw: Any) -> Optional[dict]:
    """Validate, bind to nearest sample, append. Returns the stored label, or None if the
    session is unknown OR (caller should distinguish) the payload is invalid."""
    doc = sessions.get(sid)
    if doc is None:
        return None
    label = _norm_label(raw, sid)
    if label is None:
        return None
    now = sessions._now_iso()
    label["id"] = _mint_label_id()
    label["created_at"] = now
    label["updated_at"] = now
    _attach_ref(label, doc)
    fp = _path(sid)
    with open(fp, "a") as f:
        f.write(json.dumps(label) + "\n")
    return label


def list_labels(sid: str) -> list[dict]:
    fp = _path(sid)
    if fp is None or not fp.exists():
        return []
    out: list[dict] = []
    try:
        for line in fp.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    except OSError:
        return []
    return out


def get_label(sid: str, lid: str) -> Optional[dict]:
    for lbl in list_labels(sid):
        if lbl.get("id") == lid:
            return lbl
    return None


def update(sid: str, lid: str, raw: Any) -> Optional[dict]:
    """Rewrite one label in place (id + created_at preserved). Returns the updated label,
    or None if the session/label is unknown or the payload is invalid."""
    doc = sessions.get(sid)
    if doc is None:
        return None
    labels = list_labels(sid)
    idx = next((i for i, l in enumerate(labels) if l.get("id") == lid), None)
    if idx is None:
        return None
    label = _norm_label(raw, sid)
    if label is None:
        return None
    label["id"] = lid
    label["created_at"] = labels[idx].get("created_at") or sessions._now_iso()
    label["updated_at"] = sessions._now_iso()
    _attach_ref(label, doc)
    labels[idx] = label
    _rewrite(sid, labels)
    return label


def delete(sid: str, lid: str) -> bool:
    labels = list_labels(sid)
    kept = [l for l in labels if l.get("id") != lid]
    if len(kept) == len(labels):
        return False
    _rewrite(sid, kept)
    return True


def _rewrite(sid: str, labels: list[dict]) -> None:
    fp = _path(sid)
    if fp is None:
        return
    fp.write_text("".join(json.dumps(l) + "\n" for l in labels))


def count_labels(sid: str) -> int:
    return len(list_labels(sid))


# ---- consent (opt-in to use this session's features for training) ----
def set_consent(sid: str, raw: Any) -> Optional[dict]:
    if sessions.get(sid) is None:
        return None
    raw = raw if isinstance(raw, dict) else {}
    rec = {
        "features_for_training": bool(raw.get("features_for_training", True)),
        "source": raw.get("source") if raw.get("source") in SOURCES else "player",
        "consent_at": sessions._now_iso(),
    }
    _consent_path(sid).write_text(json.dumps(rec, indent=2))
    return rec


def get_consent(sid: str) -> Optional[dict]:
    fp = _consent_path(sid)
    if fp is None or not fp.exists():
        return None
    try:
        return json.loads(fp.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def consented(sid: str) -> bool:
    c = get_consent(sid)
    return bool(c and c.get("features_for_training"))
