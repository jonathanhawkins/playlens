"""Builders for the laptop<->Tuya JSON WebSocket protocol (see PRD 6.1)."""
from __future__ import annotations

import control
from state import Affect, Moment, SessionState


def affect_msg(a: Affect) -> dict:
    return {
        "type": "affect",
        "eng": round(a.eng, 3),
        "frust": round(a.frust, 3),
        "joy": round(a.joy, 3),
        "ts": a.ts,
    }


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
