"""Smoke test for the raw-TCP board transport (server must run in MOCK mode).

Mirrors smoke_ws.py but over the plain newline-JSON socket the Tuya uses.

    .venv/bin/python tests/smoke_tcp.py
"""
from __future__ import annotations

import asyncio
import json
import sys

HOST, PORT = "127.0.0.1", 8766


async def main() -> int:
    reader, writer = await asyncio.open_connection(HOST, PORT)
    writer.write(b'{"type":"bookmark"}\n')
    await writer.drain()

    affect = 0
    moments: list[dict] = []
    loop = asyncio.get_event_loop()
    deadline = loop.time() + 5.0
    while loop.time() < deadline:
        try:
            line = await asyncio.wait_for(reader.readline(), timeout=1.0)
        except asyncio.TimeoutError:
            continue
        if not line:
            break
        msg = json.loads(line)
        if msg.get("type") == "affect":
            affect += 1
        elif msg.get("type") == "moment":
            moments.append(msg)
    writer.close()

    print(f"tcp  affect={affect}  moments={len(moments)}")
    for m in moments:
        print(f"  moment: {m['kind']:<13} {m['headline']}")
    ok = affect > 0 and len(moments) > 0
    print("TCP SMOKE:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
