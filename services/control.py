"""Runtime start/stop for the capture feed, shared between the HTTP endpoints
and the pipeline. Starts STOPPED so the live server never burns Claude credits
until you explicitly hit Start.
"""
from __future__ import annotations

_running = False


def is_running() -> bool:
    return _running


def set_running(value: bool) -> None:
    global _running
    _running = bool(value)
