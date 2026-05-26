# PRD — PlayLens

**The heads-up display for game design.**
The laptop watches the player. A Tuya T5 board sits next to the designer and shows live affect, a moment timeline, and one-touch ticket export.

*HackStorm 2.0 · AIoT Track · Built & submitted Sun May 24, 3:00 PM*

> **Status: as-built.** This document describes what actually shipped. It was
> originally written as a forward plan that assumed a 1.75" round AMOLED and
> WebSocket-to-board; the real build uses a **3.5" 320×480 LCD** and a **raw-TCP**
> board link. Everything below reflects reality. The root
> [`README.md`](../../README.md) and [`firmware/README.md`](../../firmware/README.md)
> are the operational source of truth for setup; this is the why and the shape.

---

## 1. TL;DR

The MacBook's webcam and mic watch a player. A laptop-side Python service classifies affect (engagement / frustration / joy) with Claude vision, transcribes voice reactions with Whisper, and stitches the session into a stream of timestamped "moments."

A **Tuya T5 board** sits next to the designer on a 3D-printed cradle. Its 3.5" LCD is the designer's HUD: three radial affect spokes, moment dots arrayed around a perimeter ring, and a live transcript line. Touch the hub to bookmark a moment, tap a dot to expand its transcript, long-press to export the whole session to Linear as structured tickets — which come back and show their issue IDs (`WHI-123 …`) right on the device.

**The 30-second hook:** *"I shipped God of War 1, 2, and 3 as lead level designer at Sony Santa Monica. Every studio runs playtests, and every designer still does the same thing: stares at a notepad instead of the player. PlayLens is the heads-up display for game design. Eyes on the player. Affect on the device. Tickets on a touch."*

---

## 2. Why it lands

| Angle | The case |
|---|---|
| Technical execution | Full end-to-end on real hardware: webcam → Python → Tuya HUD over Wi-Fi → touch input back → tickets in a real Linear board. A mock feed (`PLAYLENS_MOCK=1`) runs the entire pipe with no camera, mic, or keys — used for bring-up and as a live-demo backup, but the real path runs live. |
| Innovation & wow | A radial affect cockpit on a dedicated device that ingests human emotion and emits real tickets. The export round-trips: long-press on the device creates issues and the new IDs render back on screen. |
| Potential impact | Every game studio runs playtests. The "watch footage, scribble notes, file tickets" loop is a real, expensive tax on the industry. The founder has lived it. |
| Pitch & demo | Founder is a 20-year game-industry vet with credits the audience has played. The story writes itself. |
| 3D printing | The cradle is load-bearing — it sets the read angle (~75°) and protects the screen. Mechanism, not decoration. |

**Adjacent audiences.** This reads as behavioral observability to the human-feedback / RL crowd, as a real-product-real-customer story to physical-AI founders, and to Tuya as their board doing serious dev-tool work in an industry they're not yet in.

---

## 3. Demo Script

### Live pitch (3 minutes)

1. **0:00–0:20 — The hook.** "Who has played a game so frustrating you wanted to throw the controller? Now imagine being the designer who shipped that game, sitting behind one-way glass, trying to figure out *which moment* broke them. That's playtest. Every studio does it. By hand."
2. **0:20–0:45 — The device.** Hold up PlayLens in its cradle. "3.5-inch touch display. Wi-Fi. Sits next to the designer. Eyes stay on the player."
3. **0:45–2:15 — Live demo.** A volunteer plays 60 seconds of a hard game on the venue laptop. The MacBook is the sensor; you sit beside the Tuya HUD. Projected behind you: the browser mirror showing the same data, scaled up.
   - Affect spokes pulse on the LCD.
   - Moment dots accumulate around the ring — red on a frustration spike, green on a positive beat, dim on a disengagement dip.
   - Tap a dot → the center expands with its headline + transcript snippet.
   - Long-press the hub → "Export N moments to Linear?" → tap to confirm → the device shows "Exported N: WHI-123 WHI-124 …" as the real issues land, mirrored on the projection.
4. **2:15–2:45 — The payoff.** "Six moments. Sixty seconds. Every one of these would have been a 90-minute footage review in a normal playtest. We just saved this studio a workday."
5. **2:45–3:00 — The market.** "Turn meetings into tickets, turn playtests into tickets — same wedge: human-agent interaction as the new front-end of every workflow."

### Demo video (2-minute recorded backup)

Same flow, controlled audio, controlled Wi-Fi — so a known-good run exists regardless of venue conditions. The mock feed (`PLAYLENS_MOCK=1`) is the safety net if live capture or Wi-Fi misbehaves.

---

## 4. System Architecture (as built)

```
┌──────────────────────────────┐
│ MacBook (sensor + compute)   │
│  - Webcam (face of player)   │
│  - Mic (player audio)        │
│  - faster-whisper (→ text)   │
│  - Claude vision (Sonnet 4.6)│
│      → {eng, frust, joy}     │
│  - Moment aggregator         │
│  - Linear GraphQL client     │
│  - FastAPI: WS :9765 (mirror)│
│           + raw TCP :9766    │
└──────┬────────────────┬──────┘
       │ WebSocket JSON │ raw TCP, newline-JSON
       │ (browser       │ (the board) over Wi-Fi
       │  mirror)       │  ▲ events out / ▼ touch in
       ▼                ▼
 ┌───────────┐   ┌──────────────────────────────┐
 │ web mirror│   │ Tuya T5 board (designer HUD)  │
 │ (deck +   │   │  - 3.5" ILI9488 LCD, 320×480  │
 │  mirror   │   │  - LVGL v9 radial UI          │
 │  .html)   │   │  - Wi-Fi + raw-TCP client     │
 └───────────┘   │  - Touch input                │
                 │  - Radial UI:                 │
                 │      · 3 affect spokes        │
                 │      · moment dots on ring    │
                 │      · transcript line        │
                 │      · export-confirm overlay │
                 └──────────────────────────────┘
```

### Why this stack

- **Tuya does on-device UI + touch.** No on-device ML, no pixel streaming, no codec pain.
- **The laptop does the heavy lifting:** Whisper, Claude vision, aggregation, Linear calls. Stable for a demo, debuggable in real time.
- **Claude vision is the affect classifier.** A few recent webcam frames + the last seconds of transcript go up periodically; the model returns `{engagement, frustration, joy, headline}`. Model is configurable (`ANTHROPIC_MODEL`, default `claude-sonnet-4-6`; switch to `claude-haiku-4-5` for lower latency).
- **Linear** has a clean GraphQL API for live ticket creation. One issue per moment, labeled for easy cleanup, with the created identifiers fed back to the device.
- **Two transports, one event bus.** The laptop publishes every event onto a single bus; the browser mirror consumes it over **WebSocket (9765)** and the board consumes the identical payloads over **raw TCP newline-JSON (9766)**. The board uses raw TCP because TuyaOpen's WebSocket transporter is wired to Tuya cloud and can't target an arbitrary `ws://` endpoint.

### Cost control

The live capture pipeline **starts stopped** (`control.py`) so the server never burns Claude credits until you explicitly hit Start from the HUD/mirror. Stop halts capture again.

---

## 5. Hardware Bill of Materials

| Item | Source | Notes |
|---|---|---|
| Tuya T5 board (`TUYA_T5AI_BOARD` + `EX_MODULE_35565LCD`) | HackStorm | 3.5" ILI9488 LCD, **320×480 RGB565**, resistive/capacitive touch. Labeled "t5-board-35565LCD". |
| USB-C cable | HackStorm | Power + serial flashing. Charge-only cables won't enumerate. |
| MacBook (Apple Silicon) | Have | Needs the CH34x USB-serial driver for flashing. |
| Cradle for the board | **3D print** | One-piece wedge, ~75° read angle (`hardware/cradle_v0.scad`). |
| Small desk/clip light | Bring | Improves webcam affect detection in a dim hall. |

> The original plan assumed a 1.75" round AMOLED (`WAVESHARE_T5AI_TOUCH_AMOLED_1_75`). The physical board on hand is the 3.5" 35565 LCD; the AMOLED config produced a blank screen and flooding CST92xx touch-I2C errors. The UI is built resolution-independent (reads the panel size at runtime), so it adapts to either panel.

CH34x macOS driver: https://github.com/WCHSoftGroup/ch34xser_macos

---

## 6. Software Components

### 6.1 Tuya firmware (TuyaOpen + LVGL v9)

The board is a thin client: connect Wi-Fi, open a TCP socket to the laptop, render the radial HUD, send touch events back. No camera, no ML.

**Boot flow** (`src/playlens_main.c`): `tuya_app_main()` → thread → `user_main()`. Before `netmgr_init`, the firmware initializes KV, the software timer, and the work queue (`tal_kv_init` + `tal_sw_timer_init` + `tal_workq_init`) — skipping this crashes netmgr while registering the AP. Then Wi-Fi connects and the net client starts.

**Radial UI** (`src/ui_radial.c`), geometry derived from the active screen size at runtime:
- **Three affect spokes** from the center — engagement (green `#39d98a`), frustration (red `#e0492f`), joy (yellow `#f2c14e`). Length tracks the current 0–1 value. A ~10 Hz `lv_timer` animates from the latest values.
- **Perimeter ring:** the session timeline. Each moment appears as a colored dot at its angular position (0° = session start, 360° = projected end at `SESSION_MINUTES`). Tap a dot → the center expands to show that moment's headline + transcript for ~4s.
- **Center hub:** moment count + current headline.
- **Bottom transcript line:** the latest transcript, updated as Whisper streams.
- **Export overlay:** hidden until a long-press; shows "Export N moments to Linear?" and confirms on tap.

**Touch gestures** (`src/touch.c`):
- Hub short-tap → bookmark the current moment (`bookmark` to laptop).
- Hub long-press → show the export-confirm overlay.
- Overlay tap → confirm (`export_request` to laptop).
- Moment dot tap → expand its headline/transcript in the center for 4s.

**Net client** (`src/net_client.c`): TCP connect + newline-JSON parse (cJSON) → HUD; outbound touch events; auto-reconnect. The net thread parses into shared state under a fast mutex; the render `lv_timer` reads the latest snapshot. Rendering never happens under the display lock on the socket thread — a slow SPI flush there would stall socket draining.

### 6.2 Laptop service (Python, FastAPI)

```
services/
├── server.py         # FastAPI: WS endpoint (mirror) + REST + TCP bridge wiring
├── tcp_bridge.py     # raw TCP newline-JSON server for the board
├── bus.py            # in-process event bus (one publish → both transports)
├── pipeline.py       # live capture pipeline wiring
├── webcam.py         # OpenCV capture + frame mosaic
├── audio.py          # mic capture, rolling buffer
├── transcribe.py     # faster-whisper streaming
├── affect.py         # Claude vision client (frames + transcript → JSON)
├── aggregator.py     # time-windowed moment detection
├── linear_export.py  # Linear GraphQL client
├── control.py        # start/stop (starts STOPPED to save Claude credits)
├── protocol.py       # JSON message builders
├── state.py          # in-memory session store
├── config.py         # env-driven runtime config
├── mock.py           # canned demo feed (PLAYLENS_MOCK=1)
└── tests/            # cam_check.py, smoke_ws.py, smoke_tcp.py
```

**Moment detection** (`aggregator.py`):
- Frustration ≥ 0.7 spike → `frust_spike` (category *Difficulty*) + recent transcript
- Joy ≥ 0.7 → `positive`
- Engagement < 0.3 sustained → `disengagement` (category *Pacing*)
- Manual bookmark from the Tuya → `bookmark` (category *UX*, "Designer-flagged"), always emitted
- Moments of the same kind are deduped within a 5s window.

### 6.3 Linear integration (`linear_export.py`)

- One issue per moment. Title = moment headline; description carries the session label, timestamp, transcript snippet, and suggested category.
- Issues are tagged with a `playlens-auto` label for easy post-demo cleanup.
- Export is throttled (~1 issue/sec) to stay well under rate limits — a demo session has only a handful of moments.
- `export_moments()` returns the created issue **identifiers** (e.g. `WHI-123`), which flow back through the event bus to both the device and the mirror.

### 6.4 Browser mirror & deck (`web/`)

`web/mirror.html` connects to the same WebSocket the device's payloads flow over and renders the live data scaled up for a projector behind the stage. `web/deck.html` is the pitch deck. The device is the deliverable; the projection is support.

---

## 7. Protocol (JSON)

Identical payloads over both transports — WebSocket for the mirror, raw newline-delimited JSON for the board.

```jsonc
// laptop → device / mirror
{ "type": "affect", "eng": 0.72, "frust": 0.18, "joy": 0.34, "ts": 12345 }
{ "type": "moment", "id": "m_07", "kind": "frust_spike", "angle_deg": 184,
  "headline": "Frustration spike at 3:04", "transcript": "what the hell",
  "category": "Difficulty", "ts": 184000 }
{ "type": "transcript", "text": "okay one more try" }
{ "type": "export_result", "ok": true, "count": 6,
  "url": "https://linear.app/...", "ids": ["WHI-123", "WHI-124"] }
{ "type": "status",  "mode": "mock" | "live", "exporting": false }
{ "type": "control", "running": true }

// device → laptop
{ "type": "bookmark", "ts": 12345 }
{ "type": "moment_tap", "id": "m_07" }
{ "type": "export_request" }
```

---

## 8. What shipped & hard-won lessons

Everything in §1–7 runs end-to-end on real hardware: the firmware builds (LVGL v9), flashes, boots, and renders the live HUD over Wi-Fi; the laptop service drives both the board and the browser mirror; long-press export creates real Linear issues and round-trips their IDs back to the screen. The mock feed runs the whole pipe with no hardware or keys.

The expensive lessons, kept so they aren't rediscovered:

- **Board target.** Use `CONFIG_BOARD_CHOICE_T5AI=y` + `CONFIG_TUYA_T5AI_BOARD_EX_MODULE_35565LCD=y`. The round-AMOLED config gave a blank screen + CST92xx touch-I2C error floods on this board.
- **LVGL is v9**, not v8 (`lv_line_set_points` takes `lv_point_precise_t`).
- **Boot order:** `tal_kv_init` + `tal_sw_timer_init` + `tal_workq_init` *before* `netmgr_init`, or netmgr crashes registering the AP.
- **Transporter read semantics:** `tuya_transporter_poll_read()` returns **>0 = data, 0 = timeout, <0 = error** (NOT `OPRT_OK`). For `tuya_transporter_read`: **>0** = bytes, **`OPRT_RESOURCE_NOT_READY`** = idle timeout (loop), **0/neg** = closed (reconnect). Gating reads on `!= OPRT_OK` left the socket undrained → recv-mbox overflow flood and a blank HUD.
- **lwip tuning is required.** A display-only base config ships none, so mailboxes overflow under any TCP stream. Copy the lwip block (`MEM_SIZE`, `TCP_SND_BUF`, `MEMP_NUM_*`, …) from `examples/protocols/tcp_client/app_default.config`.
- **Decouple net from LVGL** (see §6.1) — never render under the display lock on the socket thread.
- **Build caching:** `tos.py build` caches `.build/cache/using.config`, so config changes need `tos.py clean -f`; a header-only edit (e.g. `playlens_config.h`) needs `touch src/*.c` (or a clean) to recompile.
- **Serial ports:** two CH34x ports — **flash** on `…wchusbserial5AAE1669901`; **logs** stream on the *other* port (`…903`) at **460800** baud (not 115200).
- **One non-isolated LAN.** Guest/isolated networks block client-to-client traffic — the board got a same-/24 IP as the laptop but TCP still timed out. Put both on one open LAN; an iPhone hotspot works in a pinch.

---

## 9. Repository Layout (actual)

```
hackstorm-2/tuya-open/          # repo root (TuyaOpen SDK lives separately at ~/TuyaOpen)
├── README.md
├── services/                   # Python laptop service (see §6.2)
├── firmware/                   # TuyaOpen + LVGL app
│   ├── src/                    # playlens_main.c, net_client.c, ui_radial.c, touch.c
│   ├── include/                # net_client.h, ui_radial.h, playlens_config.h(.example)
│   ├── app_default.config      # board choice + LVGL + lwip tuning
│   ├── config/
│   └── README.md
├── hardware/                   # cradle_v0.scad + README
├── web/                        # mirror.html (projector mirror) + deck.html
├── demo/                       # deck.pdf, screenshots/
└── docs/prd/                   # this PRD + cradle_v0.scad
```

`firmware/include/playlens_config.h` holds the Wi-Fi password and is **gitignored** — only `playlens_config.h.example` is tracked. `services/.env` is gitignored too.

---

## 10. Runbook

Targets a fresh Apple-Silicon MacBook. The operational details live in the
[root README](../../README.md) and [firmware README](../../firmware/README.md);
this is the condensed order of operations.

### 10.1 Prerequisites

```bash
xcode-select --install
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
brew install python@3.12 uv ffmpeg portaudio openscad
brew install --cask bambu-studio          # only if you'll print the cradle
```

CH34x USB-serial driver: install from https://github.com/WCHSoftGroup/ch34xser_macos/releases,
then **System Settings → Privacy & Security → Allow** the WCH kext and reboot. Verify:

```bash
ls /dev/cu.wchusbserial*      # two ports: flash on …901, logs on …903 @ 460800
```

### 10.2 Laptop service

```bash
cd services
uv venv --python 3.12 .venv && source .venv/bin/activate
uv pip install -r requirements.txt        # or: uv sync
cp .env.example .env                       # then fill in keys (see §10.4)

# Canned demo feed — no webcam / mic / keys needed:
PLAYLENS_MOCK=1 uvicorn server:app --host 0.0.0.0 --port 9765

# Live (real webcam + mic + Claude). Approve the macOS camera prompt once:
.venv/bin/python tests/cam_check.py
uvicorn server:app --host 0.0.0.0 --port 9765
```

WebSocket (browser mirror) is on **9765**; the board's raw-TCP bridge is on **9766**.
Smoke-test either pipe with the server running: `tests/smoke_ws.py` / `tests/smoke_tcp.py`.
The first live run downloads the Whisper `base.en` model (~140 MB) — pre-cache before the venue.

### 10.3 Firmware

```bash
cd ~/TuyaOpen && source export.sh
cp <repo>/firmware/include/playlens_config.h.example <repo>/firmware/include/playlens_config.h
$EDITOR <repo>/firmware/include/playlens_config.h
#   PLAYLENS_WIFI_SSID / PLAYLENS_WIFI_PASS
#   PLAYLENS_LAPTOP_IP    <- `ipconfig getifaddr en0` on the Mac
#   PLAYLENS_LAPTOP_PORT  9766

cd <repo>/firmware
tos.py build                               # uses app_default.config (35565 LCD board)
tos.py flash -p /dev/cu.wchusbserial5AAE1669901
tos.py monitor                             # logs are on the …903 port @ 460800
```

Reflash whenever Wi-Fi/IP change — `#define` and recompile, don't fight pairing.
Config changes need `tos.py clean -f`; a header-only edit needs `touch src/*.c`.

### 10.4 API keys + `.env`

| Var | For |
|---|---|
| `ANTHROPIC_API_KEY` | affect classification (live mode) |
| `ANTHROPIC_MODEL` | default `claude-sonnet-4-6`; `claude-haiku-4-5` for lower latency |
| `LINEAR_API_KEY`, `LINEAR_TEAM_ID`, `LINEAR_PROJECT_ID` | ticket export |
| `HOST`, `WS_PORT` (9765), `TCP_PORT` (9766) | networking |
| `WEBCAM_INDEX`, `SESSION_MINUTES` | capture / ring timeline span |

- **Anthropic:** console.anthropic.com → API Keys. Use a dedicated revocable key.
- **Linear:** linear.app/settings/api → Personal API keys. Get team/project IDs from the GraphQL playground (endpoint `https://api.linear.app/graphql`): `query { teams { nodes { id name } } projects { nodes { id name } } }`. Use a fresh team so demo tickets stay isolated; the `playlens-auto` label makes cleanup one click.

### 10.5 End-to-end check

1. Service running; board powered, booted, showing the idle radial HUD.
2. Both devices on **one non-isolated LAN**; `PLAYLENS_LAPTOP_IP` matches `ipconfig getifaddr en0`.
3. Hit **Start** (the pipeline begins stopped to save credits).
4. Make a frustrated face → the red spoke climbs; a red dot lands on the ring.
5. Tap the dot → the center expands with the transcript.
6. Long-press the hub → confirm export → Linear issues appear and their IDs show on the device.
7. Kill Wi-Fi → the board should show a disconnected state and auto-reconnect within a few seconds. Fix one failure before chasing the next.

---

## 11. 3D-Printed Cradle

A one-piece wedge (`hardware/cradle_v0.scad`, also mirrored in `docs/prd/`) that holds the board at ~75°. Prints flat, no supports, ~35–60 min on a Bambu P2S in PLA.

```bash
openscad cradle_v0.scad          # F6 to render → File → Export → STL
# or headless: openscad -o cradle_v0.stl cradle_v0.scad
```

**Measure first.** Don't trust internet specs — get calipers and set the board
width, height, thickness, and USB-C side at the top of the `.scad` before
exporting. Print settings: PLA, 0.2 mm layers, 3 walls, ~15% gyroid infill, **no
supports**, 5 mm brim for adhesion. Mount with 3M VHB / foam tape on the angled
face, board screen-out, USB-C exiting downward, cable routed down the back.
Holds solid for a demo and is reversible after. OpenSCAD may flag the mesh as
non-2-manifold where the gussets meet the back support; all common slicers
auto-repair it on import — no action needed.

---

## 12. Post-Hackathon Path

- **Short term:** post the demo video; frame it as a playtest mode for the broader tooling story. Tag the hardware and event partners.
- **Mid term:** send the demo to game studios as a tangible, customer-facing asset — a real deliverable, not a slide.
- **Long term:** decide between a focused sub-product and an open-source "playtest skill" that works with any agent stack. Either way it's one more concrete proof point: a working physical-AI product that extends the core wedge.

---

## 13. Pitch One-Liner Library

- *"Eyes on the player. Affect on the device. Tickets on a touch."*
- *"The heads-up display for game design."*
- *"Turn meetings into tickets. PlayLens turns playtests into tickets."*
- *"Built by the guy who used to run playtests for God of War."*

---

*Built for HackStorm 2.0 (AIoT track). Shipped on real hardware.*
