"""Standalone smoke test for the WebSocket pipe (run with the server in MOCK mode).

Connects to the server, sends a bookmark, collects messages for a few seconds,
and verifies affect updates + at least one moment flow back. Exits non-zero on
failure so it can gate CI / a run script.

    PLAYLENS_MOCK=1 .venv/bin/python -m uvicorn server:app --port 9765 &
    .venv/bin/python tests/smoke_ws.py
"""
from __future__ import annotations

import asyncio
import json
import sys

import websockets

URL = "ws://127.0.0.1:9765/ws"


async def connect_with_retry(timeout: float = 8.0):
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout
    last = None
    while loop.time() < deadline:
        try:
            return await websockets.connect(URL)
        except Exception as e:  # server not up yet
            last = e
            await asyncio.sleep(0.3)
    raise SystemExit(f"could not connect to {URL}: {last}")


async def main() -> int:
    affect = 0
    transcripts = 0
    moments: list[dict] = []

    ws = await connect_with_retry()
    async with ws:
        await ws.send(json.dumps({"type": "bookmark"}))
        loop = asyncio.get_event_loop()
        deadline = loop.time() + 5.0
        while loop.time() < deadline:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            msg = json.loads(raw)
            kind = msg.get("type")
            if kind == "affect":
                affect += 1
            elif kind == "transcript":
                transcripts += 1
            elif kind == "moment":
                moments.append(msg)

    print(f"affect={affect}  transcripts={transcripts}  moments={len(moments)}")
    for m in moments:
        print(f"  moment: {m['kind']:<13} {m['headline']:<30} "
              f"@{m['angle_deg']:>5.1f}deg  cat={m['category']:<10} {m['transcript']!r}")

    ok = affect > 0 and len(moments) > 0
    print("SMOKE:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
