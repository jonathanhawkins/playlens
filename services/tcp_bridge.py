"""Raw TCP newline-delimited JSON bridge for the Tuya board.

The board can't use the SDK's WebSocket client (it's hardwired to Tuya cloud),
so it speaks plain TCP: one JSON object per line, same payloads as the WS
protocol. The browser mirror keeps using the WebSocket endpoint. Both share the
same Bus, so every client sees the same events.
"""
from __future__ import annotations

import asyncio
import json
from typing import Awaitable, Callable

from bus import Bus


async def start_tcp_bridge(
    bus: Bus,
    handle_inbound: Callable[[dict], Awaitable[None]],
    host: str,
    port: int,
    snapshot: Callable[[], list[dict]],
) -> asyncio.AbstractServer:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        q = bus.subscribe()

        async def send(msg: dict) -> None:
            writer.write((json.dumps(msg) + "\n").encode())
            await writer.drain()

        try:
            for msg in snapshot():
                await send(msg)
        except Exception:
            pass

        async def pump() -> None:
            try:
                while True:
                    await send(await q.get())
            except Exception:
                pass

        pump_task = asyncio.create_task(pump())
        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                s = line.strip()
                if not s:
                    continue
                try:
                    msg = json.loads(s)
                except json.JSONDecodeError:
                    continue
                await handle_inbound(msg)
        finally:
            pump_task.cancel()
            bus.unsubscribe(q)
            writer.close()

    return await asyncio.start_server(handle, host, port)
