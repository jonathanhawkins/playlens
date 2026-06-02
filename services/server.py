"""PlayLens laptop service: WebSocket hub + REST, feeding the Tuya HUD.

  uvicorn server:app --host 0.0.0.0 --port 9765      (or: python server.py)

Set PLAYLENS_MOCK=1 to run the canned demo feed (no webcam / mic / keys).
"""
from __future__ import annotations

import asyncio
import contextlib

from pathlib import Path

from fastapi import FastAPI, File, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse

import calibration
import config
import control
import corrector
import protocol
from aggregator import Aggregator
from bus import Bus
from state import SessionState
from tcp_bridge import start_tcp_bridge
from debugview import debug
import labels
import sessions
import surveys
import training_export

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
    sessions.SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    surveys.SURVEYS_DIR.mkdir(parents=True, exist_ok=True)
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


def _page(filename: str):
    """Serve a web/ page. no-cache so UI edits show on a plain refresh (no restart)."""
    f = WEB_DIR / filename
    if f.exists():
        return FileResponse(f, headers={"Cache-Control": "no-cache"})
    return HTMLResponse(f"<h1>{filename} not found</h1>")


@app.get("/nav.js")
async def nav_js():
    """The shared top-nav component, included by every page (DRY)."""
    f = WEB_DIR / "nav.js"
    if f.exists():
        return FileResponse(f, media_type="application/javascript", headers={"Cache-Control": "no-cache"})
    return Response(status_code=404)


@app.get("/")
async def index():
    return _page("landing.html")


@app.get("/hud")
async def hud():
    return _page("mirror.html")


@app.get("/deck")
async def deck():
    return _page("deck.html")


@app.get("/debug")
async def debug_page():
    return _page("debug.html")


@app.get("/live")
async def live_page():
    """The recording studio: screen capture + face overlay + record/export."""
    return _page("live.html")


@app.get("/review")
async def review_page():
    """Saved-session review: replay a recording, scrub highlights, export."""
    return _page("review.html")


@app.get("/train")
async def train_page():
    """Phase-2 training studio: train the local affect model on labeled data and toggle live correction."""
    return _page("train.html")


@app.get("/survey")
async def survey_page():
    """Survey builder: create/edit surveys, share links, view responses."""
    return _page("survey.html")


@app.get("/survey/take")
async def survey_take_page():
    """Respondent view: fill out a survey, then export / email the answers."""
    return _page("survey-take.html")


@app.get("/privacy")
async def privacy_page():
    return _page("privacy.html")


@app.get("/terms")
async def terms_page():
    return _page("terms.html")


# ---- Saved sessions: the /live studio persists here; /review reads it back ----
@app.post("/sessions")
async def session_create(request: Request):
    """Create a session record from the studio's JSON bundle (meta + samples + highlights + transcript)."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    sid = await asyncio.to_thread(sessions.create, body)
    return {"id": sid}


@app.post("/sessions/{sid}/video")
async def session_upload_video(sid: str, file: UploadFile = File(...)):
    """Step 2 of the save: stream the recorded video onto the session (large; chunked to disk)."""
    if await asyncio.to_thread(sessions.get, sid) is None:
        return Response(status_code=404)
    try:
        video = await asyncio.to_thread(
            sessions.save_video, sid, file.file, file.content_type, file.filename)
    except ValueError as e:
        return Response(str(e), status_code=413)
    return {"ok": True, "video": video}


@app.get("/sessions")
async def session_list():
    return {"sessions": await asyncio.to_thread(sessions.list_sessions)}


@app.get("/sessions/{sid}")
async def session_detail(sid: str):
    doc = await asyncio.to_thread(sessions.get, sid)
    return doc if doc is not None else Response(status_code=404)


@app.get("/sessions/{sid}/video")
async def session_video(sid: str):
    """The saved recording. FileResponse honors Range requests, so <video> can seek."""
    path = await asyncio.to_thread(sessions.video_path, sid)
    if not path:
        return Response(status_code=404)
    doc = await asyncio.to_thread(sessions.get, sid)
    mime = ((doc or {}).get("video") or {}).get("mime", "video/webm")
    return FileResponse(path, media_type=mime)


@app.get("/sessions/{sid}/export.json")
async def session_export_json(sid: str):
    data = await asyncio.to_thread(sessions.to_json, sid)
    if data is None:
        return Response(status_code=404)
    return Response(data, media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{sid}.json"'})


@app.get("/sessions/{sid}/export.csv")
async def session_export_csv(sid: str):
    data = await asyncio.to_thread(sessions.to_csv, sid)
    if data is None:
        return Response(status_code=404)
    return Response(data, media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{sid}.csv"'})


@app.delete("/sessions/{sid}")
async def session_delete(sid: str):
    ok = await asyncio.to_thread(sessions.delete, sid)
    return {"ok": True} if ok else Response(status_code=404)


# ---- Emotion labels: the /review page lets a player/designer correct the affect read ----
@app.get("/sessions/{sid}/labels")
async def session_labels(sid: str):
    if await asyncio.to_thread(sessions.get, sid) is None:
        return Response(status_code=404)
    return {"labels": await asyncio.to_thread(labels.list_labels, sid)}


@app.post("/sessions/{sid}/labels")
async def session_label_add(sid: str, request: Request):
    if await asyncio.to_thread(sessions.get, sid) is None:
        return Response(status_code=404)
    try:
        body = await request.json()
    except Exception:
        body = {}
    lbl = await asyncio.to_thread(labels.add, sid, body)
    return lbl if lbl is not None else Response("invalid label", status_code=400)


@app.put("/sessions/{sid}/labels/{lid}")
async def session_label_update(sid: str, lid: str, request: Request):
    if not labels.is_valid_lid(lid):
        return Response(status_code=404)
    try:
        body = await request.json()
    except Exception:
        body = {}
    lbl = await asyncio.to_thread(labels.update, sid, lid, body)
    return lbl if lbl is not None else Response(status_code=404)


@app.delete("/sessions/{sid}/labels/{lid}")
async def session_label_delete(sid: str, lid: str):
    if not labels.is_valid_lid(lid):
        return Response(status_code=404)
    ok = await asyncio.to_thread(labels.delete, sid, lid)
    return {"ok": True} if ok else Response(status_code=404)


@app.get("/sessions/{sid}/consent")
async def session_consent_get(sid: str):
    if await asyncio.to_thread(sessions.get, sid) is None:
        return Response(status_code=404)
    return await asyncio.to_thread(labels.get_consent, sid) or {"features_for_training": False}


@app.post("/sessions/{sid}/consent")
async def session_consent_set(sid: str, request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    rec = await asyncio.to_thread(labels.set_consent, sid, body)
    return rec if rec is not None else Response(status_code=404)


# ---- Training-data export: join enriched samples (features + teacher score) with gold labels ----
@app.get("/sessions/{sid}/training.jsonl")
async def session_training_jsonl(sid: str):
    data = await asyncio.to_thread(training_export.build_jsonl, sid)
    if data is None:
        return Response(status_code=404)
    return Response(data, media_type="application/x-ndjson",
                    headers={"Content-Disposition": f'attachment; filename="{sid}.jsonl"'})


@app.get("/training/export.jsonl")
async def training_export_all():
    data = await asyncio.to_thread(training_export.build_jsonl_all)
    return Response(data, media_type="application/x-ndjson",
                    headers={"Content-Disposition": 'attachment; filename="playlens-training.jsonl"'})


# ---- Phase-2 training studio: train the local model + live-correction toggle ----
def _dataset_stats() -> dict:
    """Summary for the /train page: how much labeled, consented data exists."""
    sessions_list = sessions.list_sessions()
    consented = labeled = rows = 0
    for s in sessions_list:
        sid = s.get("id", "")
        if labels.count_labels(sid) > 0:
            labeled += 1
        if labels.consented(sid):
            consented += 1
    jsonl = training_export.build_jsonl_all()
    rows = sum(1 for ln in jsonl.splitlines() if ln.strip())
    return {"sessions": len(sessions_list), "labeled_sessions": labeled,
            "consented_sessions": consented, "training_rows": rows}


def _read_metrics() -> dict | None:
    import json as _json

    p = config.MODEL_PATH.rsplit("model.json", 1)[0] + "metrics.json"
    try:
        with open(p, encoding="utf-8") as fh:
            return _json.load(fh)
    except (OSError, ValueError):
        return None


@app.get("/train/status")
async def train_status():
    stats = await asyncio.to_thread(_dataset_stats)
    return {"dataset": stats, "model": corrector.status(), "metrics": await asyncio.to_thread(_read_metrics)}


@app.post("/train/run")
async def train_run(request: Request):
    """Train the model. body: {source:'real'|'synth', n?:int, distill_weight?, gold_weight?, l2?, seed?}."""
    try:
        body = await request.json()
    except Exception:
        body = {}

    def work() -> dict:
        import datetime
        import json as _json
        import os

        from training import synth
        from training.train import train_from_rows

        source = body.get("source", "real")
        params = {k: float(body[k]) for k in ("distill_weight", "gold_weight", "l2") if k in body}
        seed = int(body.get("seed", 0))
        force = bool(body.get("force"))
        if source == "synth":
            rows = synth.generate(int(body.get("n", 500)), seed=seed)
        else:
            jsonl = training_export.build_jsonl_all()
            rows = [_json.loads(ln) for ln in jsonl.splitlines() if ln.strip()]
        if not rows:
            return {"ok": False, "reason": "no training data — record + label a session (and grant consent) first, or train on synthetic"}
        model, metrics = train_from_rows(rows, seed=seed, **params)
        metrics["origin"] = source

        base = config.MODEL_PATH.rsplit("model.json", 1)[0]  # the training/ dir prefix
        # Always record the latest run's metrics + a candidate artifact (never auto-clobber the live one).
        with open(base + "metrics.json", "w", encoding="utf-8") as fh:
            _json.dump(metrics, fh, indent=2)
        model.save(base + "model.candidate.json")

        gate_ok, reason = corrector.passes_gate(metrics)
        promoted = gate_ok or force
        if promoted:
            model.save(config.MODEL_PATH)  # promote to the live model
            try:  # keep a timestamped history for provenance
                histdir = base + "history"
                os.makedirs(histdir, exist_ok=True)
                stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S")
                model.save(os.path.join(histdir, f"{stamp}-{source}.json"))
            except OSError:
                pass
            corrector.reload()
        return {"ok": True, "metrics": metrics, "promoted": promoted, "gate_ok": gate_ok, "reason": reason}

    return await asyncio.to_thread(work)


@app.post("/model/toggle")
async def model_toggle(request: Request):
    """Enable/disable live post-correction. body: {enabled: bool, force?: bool}.
    Turning ON is gated: the live model must have beaten Claude on its holdout
    (pass force:true to override)."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    enabled = bool(body.get("enabled", not corrector.is_enabled()))
    if enabled and not body.get("force"):
        ok, reason = corrector.can_enable()
        if not ok:
            st = corrector.status()
            st["blocked"] = True
            st["reason"] = reason
            return st
    corrector.set_enabled(enabled)
    return corrector.status()


# ---- Surveys: the /survey builder persists here; /survey/take reads + appends responses ----
@app.post("/surveys")
async def survey_create(request: Request):
    """Create a survey definition from the builder's JSON (title + questions + result_email)."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not surveys.has_questions(body):
        return Response("a survey needs at least one question", status_code=400)
    sid = await asyncio.to_thread(surveys.create, body)
    return {"id": sid}


@app.get("/surveys")
async def survey_list():
    return {"surveys": await asyncio.to_thread(surveys.list_surveys)}


@app.get("/surveys/{sid}")
async def survey_detail(sid: str):
    doc = await asyncio.to_thread(surveys.get, sid)
    return doc if doc is not None else Response(status_code=404)


@app.put("/surveys/{sid}")
async def survey_update(sid: str, request: Request):
    """Edit an existing survey in place (id stays stable so links + responses survive)."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not surveys.has_questions(body):
        return Response("a survey needs at least one question", status_code=400)
    ok = await asyncio.to_thread(surveys.update, sid, body)
    return {"ok": True} if ok else Response(status_code=404)


@app.delete("/surveys/{sid}")
async def survey_delete(sid: str):
    ok = await asyncio.to_thread(surveys.delete, sid)
    return {"ok": True} if ok else Response(status_code=404)


@app.post("/surveys/{sid}/responses")
async def survey_add_response(sid: str, request: Request):
    """A completed survey (the same-machine 'save locally' path; remote takers export + email instead)."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    ok = await asyncio.to_thread(surveys.add_response, sid, body)
    return {"ok": True} if ok else Response(status_code=404)


@app.get("/surveys/{sid}/responses")
async def survey_list_responses(sid: str):
    if await asyncio.to_thread(surveys.get, sid) is None:
        return Response(status_code=404)
    return {"responses": await asyncio.to_thread(surveys.list_responses, sid)}


@app.get("/surveys/{sid}/export.json")
async def survey_export_json(sid: str):
    data = await asyncio.to_thread(surveys.to_json, sid)
    if data is None:
        return Response(status_code=404)
    return Response(data, media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{sid}.json"'})


@app.get("/surveys/{sid}/responses.json")
async def survey_responses_json(sid: str):
    data = await asyncio.to_thread(surveys.responses_to_json, sid)
    if data is None:
        return Response(status_code=404)
    return Response(data, media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{sid}-responses.json"'})


@app.get("/surveys/{sid}/responses.csv")
async def survey_responses_csv(sid: str):
    data = await asyncio.to_thread(surveys.responses_to_csv, sid)
    if data is None:
        return Response(status_code=404)
    return Response(data, media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{sid}-responses.csv"'})


@app.get("/debug/state.json")
async def debug_state():
    """Latest Claude read: scores + headline + rationale + raw, and how stale it is."""
    return {
        "mode": "mock" if config.MOCK else "live",
        "running": control.is_running(),
        "has_cam": debug.cam is not None,
        "age_s": debug.age_s(),
        "last": debug.last,
        "signals": debug.signals,
        "signals_age": debug.signals_age_s(),
        "prosody": debug.prosody,
        "prosody_age": debug.prosody_age_s(),
        "neutral": calibration.has_neutral(),
        "neutral_age": calibration.age_s(),
    }


@app.post("/debug/face_signals")
async def debug_face_signals(request: Request):
    """Browser posts a rolling MediaPipe summary (face/head/body) here; it's fed
    into the next Claude classification as corroborating measurement."""
    try:
        data = await request.json()
    except Exception:
        data = {}
    debug.set_signals(data)
    return {"ok": True}


@app.get("/debug/mosaic.jpg")
async def debug_mosaic():
    """The exact 2x2 frame mosaic last sent to Claude."""
    if not debug.mosaic:
        return Response(status_code=404)
    return Response(content=debug.mosaic, media_type="image/jpeg")


@app.post("/control/calibrate")
async def control_calibrate():
    """Capture the player's current face as the neutral reference (have them sit relaxed first).
    Claude then scores expression relative to THIS player's resting face."""
    if debug.cam is None:
        return {"ok": False, "reason": "no camera (mock mode)"}
    loop = asyncio.get_event_loop()
    jpg = await loop.run_in_executor(None, debug.cam.face_crop_jpeg)
    if not jpg:
        return {"ok": False, "reason": "no face detected — face the camera and retry"}
    calibration.set_neutral(jpg)
    return {"ok": True, "bytes": len(jpg)}


@app.delete("/control/calibrate")
async def control_calibrate_clear():
    """Forget the neutral reference (revert to the absolute scale)."""
    calibration.clear()
    return {"ok": True}


@app.get("/debug/neutral.jpg")
async def debug_neutral():
    """The captured neutral reference crop, if any."""
    jpg = calibration.get_neutral()
    if not jpg:
        return Response(status_code=404)
    return Response(content=jpg, media_type="image/jpeg")


@app.get("/debug/stream.mjpg")
async def debug_stream():
    """Smooth live camera preview (MJPEG) with a face box drawn on it."""
    if debug.cam is None:
        return Response("camera not active (mock mode)", status_code=503)
    loop = asyncio.get_event_loop()

    async def gen():
        while True:
            jpg = await loop.run_in_executor(None, debug.cam.latest_jpeg, True, debug.last)
            if jpg:
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n"
                       b"Content-Length: " + str(len(jpg)).encode() + b"\r\n\r\n"
                       + jpg + b"\r\n")
            await asyncio.sleep(1 / 12)

    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")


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
