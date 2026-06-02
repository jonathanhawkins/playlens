"""Builders for the laptop<->Tuya JSON WebSocket protocol (see PRD 6.1)."""
from __future__ import annotations

import control
from state import Affect, Moment, SessionState


def _r3(d: dict | None) -> dict | None:
    """Round any float in a (possibly nested) dict to 3dp so the persisted feature
    vector stays compact. Lists/strings/bools pass through untouched."""
    if not isinstance(d, dict):
        return d
    out: dict = {}
    for k, v in d.items():
        if isinstance(v, float):
            out[k] = round(v, 3)
        elif isinstance(v, dict):
            out[k] = _r3(v)
        else:
            out[k] = v
    return out


def feat_block(a: Affect, signals: dict | None, prosody: dict | None) -> dict:
    """The exact feature context the Claude 'teacher' saw for this read — persisted per
    sample so each becomes a training row (features -> teacher score -> player gold).
    `signals`/`prosody` may be None when the browser feed / mic is stale."""
    return {
        "conf": round(a.conf, 3),
        "face_visible": a.face_visible,
        "signals": _r3(signals),
        "prosody": _r3(prosody),
    }


def affect_msg(a: Affect, feat: dict | None = None) -> dict:
    msg = {
        "type": "affect",
        "eng": round(a.eng, 3),
        "frust": round(a.frust, 3),
        "joy": round(a.joy, 3),
        "ts": a.ts,
    }
    if feat:
        msg["feat"] = feat  # only on the live publish; snapshot_msgs omits it
    return msg


def moment_msg(m: Moment) -> dict:
    return {
        "type": "moment",
        "id": m.id,
        "kind": m.kind,
        "angle_deg": round(m.angle_deg, 1),
        "headline": m.headline,
        "transcript": m.transcript,
        "category": m.category,
        "ts": m.ts,
    }


def transcript_msg(text: str) -> dict:
    return {"type": "transcript", "text": text}


def export_result_msg(ok: bool, count: int, url: str = "", ids: list | None = None) -> dict:
    return {"type": "export_result", "ok": ok, "count": count, "url": url, "ids": ids or []}


def status_msg(mode: str, exporting: bool = False) -> dict:
    return {"type": "status", "mode": mode, "exporting": exporting}


def control_msg(running: bool) -> dict:
    return {"type": "control", "running": running}


def snapshot_msgs(state: SessionState) -> list[dict]:
    """Everything a freshly-connected client needs to render the current view."""
    msgs: list[dict] = [affect_msg(state.affect)]
    msgs.extend(moment_msg(m) for m in state.moments)
    if state.transcript_lines:
        msgs.append(transcript_msg(state.transcript_lines[-1]))
    msgs.append(control_msg(control.is_running()))
    return msgs
