# PlayLens

**The heads-up display for game design.** The laptop watches the player (webcam +
mic); a Tuya T5 E1 (3.5" 320×480 LCD) sits next to the designer showing live affect,
a timeline of "moments," and one-touch ticket export.

Built for HackStorm 2.0 (AIoT track). Full design in [docs/prd/PlayLens_PRD.md](docs/prd/PlayLens_PRD.md).

```
MacBook (sensor + brain)                         Tuya T5 E1 (designer HUD)
  webcam ─▶ Claude vision ─┐                       3.5" LCD + LVGL
  mic    ─▶ Whisper ───────┤   TCP JSON-lines       · 3 affect bars
            aggregator ─────┼───── over Wi-Fi ──────▶ · moment dots on ring
            Linear export ──┘   ◀── touch events ──   · transcript arc
                                                       · long-press → export
```

## Repo layout

| Path | What |
|---|---|
| `services/` | Python laptop service (FastAPI WebSocket, affect, transcription, moments, Linear) |
| `firmware/` | TuyaOpen LVGL app for the T5 E1 (WS client + radial UI + touch) |
| `hardware/` | 3D-printable cradle (`cradle_v0.scad`) |
| `demo/` | Pitch deck, demo video, screenshots |
| `docs/prd/` | Product requirements + cradle source |

## Quickstart — laptop service

```bash
cd services
uv venv --python 3.12 .venv && source .venv/bin/activate
uv pip install -r requirements.txt          # or: uv sync
cp .env.example .env                         # then fill in keys
```

**Run the canned demo feed** (no webcam / mic / API keys needed — great for first
boot, firmware bring-up, and as a live-demo backup):

```bash
PLAYLENS_MOCK=1 uvicorn server:app --host 0.0.0.0 --port 9765
```

**Run live** (real webcam + mic + Claude). Grant camera/mic permission first:

```bash
.venv/bin/python tests/cam_check.py          # approve the macOS camera prompt ONCE
uvicorn server:app --host 0.0.0.0 --port 9765
```

Smoke-test the pipe at any time (server must be running):

```bash
.venv/bin/python tests/smoke_ws.py           # expects affect + ≥1 moment over the socket
```

### Required `.env`

| Var | Needed for |
|---|---|
| `ANTHROPIC_API_KEY` | affect classification (live mode) |
| `ANTHROPIC_MODEL` | defaults to `claude-sonnet-4-6` (use `claude-haiku-4-5` for lower latency) |
| `LINEAR_API_KEY`, `LINEAR_TEAM_ID`, `LINEAR_PROJECT_ID` | ticket export |
| `WS_PORT` | browser-mirror WebSocket port (default `9765`) |
| `TCP_PORT` | board raw-TCP JSON-lines port (default `9766`) |
| `WEBCAM_INDEX` | camera index (default `0`) |
| `SESSION_MINUTES` | ring timeline span (default `60`; mock mode auto-compresses) |

## Quickstart — firmware

The TuyaOpen SDK is expected at `~/TuyaOpen` (see PRD §13.3). With the board on USB-C:

```bash
cd ~/TuyaOpen && source export.sh
$EDITOR <repo>/firmware/include/playlens_config.h   # Wi-Fi + laptop IP + TCP port (9766)
cd <repo>/firmware
tos.py build                  # uses app_default.config (TUYA_T5AI_BOARD_EX_MODULE_35565LCD)
tos.py flash -p /dev/cu.wchusbserial5AAE1669901
```

`ipconfig getifaddr en0` on the Mac gives the IP. Reflash when it changes.
The board talks to the laptop over **raw TCP newline-JSON** (port `9766`); the
SDK's WebSocket client is cloud-locked, so the WebSocket endpoint (`9765`) is
just for the browser mirror. Full details in [firmware/README.md](firmware/README.md).

## WebSocket protocol (JSON)

```jsonc
// laptop → tuya
{ "type": "affect", "eng": 0.72, "frust": 0.18, "joy": 0.34, "ts": 12345 }
{ "type": "moment", "id": "m_07", "kind": "frust_spike", "angle_deg": 184,
  "headline": "Frustration spike at 3:04", "transcript": "what the hell", "category": "Difficulty", "ts": 184000 }
{ "type": "transcript", "text": "okay one more try" }
{ "type": "export_result", "ok": true, "count": 6, "url": "https://linear.app/...", "ids": ["WHI-123", "WHI-124"] }
{ "type": "status", "mode": "mock" | "live" }

// tuya → laptop
{ "type": "bookmark", "ts": 12345 }
{ "type": "moment_tap", "id": "m_07" }
{ "type": "export_request" }
```

## Troubleshooting

- **Camera won't open / "not authorized" / "can not spin main run loop from other thread"** —
  run `tests/cam_check.py` once on the main thread to trigger the macOS prompt; the grant persists.
- **No serial port** — the board exposes `/dev/cu.wchusbserial5AAE1669901` (and `…903`). If
  missing, try another USB-C cable (charge-only cables won't enumerate).
- **First live run is slow** — Whisper downloads `base.en` (~140 MB) on first use; pre-cache before the venue.
