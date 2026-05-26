"""PlayLens laptop service: WebSocket hub + REST, feeding the Tuya HUD.

  uvicorn server:app --host 0.0.0.0 --port 9765      (or: python server.py)

Set PLAYLENS_MOCK=1 to run the canned demo feed (no webcam / mic / keys).
"""
from __future__ import annotations

import asyncio
import contextlib

from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse

import config
import control
import protocol
from aggregator import Aggregator
from bus import Bus
from state import SessionState
from tcp_bridge import start_tcp_bridge

state = SessionState(config.SESSION_MINUTES)
bus = Bus()
agg = Aggregator(state, bus)
_bg: list[asyncio.Task] = []


async def _start_pipeline() -> None:
    if config.MOCK:
        from mock import run_mock

        _bg.append(asyncio.create_task(run_mock(state, agg, bus)))
        return
    # Live mode pulls in heavy deps (opencv, faster-whisper, anthropic) lazily.
    from pipeline import start_pipeline

    await start_pipeline(state, agg, bus, _bg)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    await _start_pipeline()
    tcp_server = await start_tcp_bridge(
        bus, _handle_inbound, config.HOST, config.TCP_PORT,
        lambda: protocol.snapshot_msgs(state),
    )
    mode = "MOCK" if config.MOCK else "LIVE"
    print(f"PlayLens [{mode}]: ws://{config.HOST}:{config.WS_PORT}/ws (browser)  "
          f"+ tcp://{config.HOST}:{config.TCP_PORT} (board)")
    try:
        yield
    finally:
        tcp_server.close()
        await tcp_server.wait_closed()
        for t in _bg:
            t.cancel()
        await asyncio.gather(*_bg, return_exceptions=True)


app = FastAPI(title="PlayLens", lifespan=lifespan)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


@app.get("/")
async def index():
    f = WEB_DIR / "mirror.html"
    if f.exists():
        return FileResponse(f)
    return HTMLResponse("<h1>PlayLens</h1><p>web/mirror.html not found</p>")


@app.get("/deck")
async def deck():
    f = WEB_DIR / "deck.html"
    if f.exists():
        return FileResponse(f)
    return HTMLResponse("<h1>deck.html not found</h1>")


@app.get("/healthz")
async def healthz():
    return {
        "ok": True,
        "mode": "mock" if config.MOCK else "live",
        "moments": len(state.moments),
        "session_ms": state.now_ms(),
    }


@app.post("/test-linear")
async def test_linear():
    from linear_export import create_test_issue

    return await create_test_issue()


@app.post("/control/{action}")
async def control_action(action: str):
    """action: start | stop | toggle — gates the capture feed (the Claude calls)."""
    if action in ("start", "on"):
        control.set_running(True)
    elif action in ("stop", "off"):
        control.set_running(False)
    elif action == "toggle":
        control.set_running(not control.is_running())
    bus.publish(protocol.control_msg(control.is_running()))
    return {"running": control.is_running()}


async def _run_export() -> None:
    from linear_export import export_moments

    res = await export_moments(state.moments)
    bus.publish(protocol.export_result_msg(res["ok"], res["count"], res.get("url", ""), res.get("ids", [])))


async def _handle_inbound(msg: dict) -> None:
    t = msg.get("type")
    if t == "bookmark":
        agg.on_bookmark(msg.get("ts"))
    elif t == "moment_tap":
        pass  # expansion is handled on-device; nothing needed server-side
    elif t == "export_request":
        _bg.append(asyncio.create_task(_run_export()))


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    q = bus.subscribe()
    for m in protocol.snapshot_msgs(state):
        await ws.send_json(m)

    async def pump():
        with contextlib.suppress(Exception):
            while True:
                await ws.send_json(await q.get())

    pump_task = asyncio.create_task(pump())
    try:
        while True:
            try:
                data = await ws.receive_json()
            except WebSocketDisconnect:
                break
            except Exception:
                continue
            await _handle_inbound(data)
    finally:
        pump_task.cancel()
        bus.unsubscribe(q)


def main() -> None:
    import uvicorn

    uvicorn.run(app, host=config.HOST, port=config.WS_PORT)


if __name__ == "__main__":
    main()
