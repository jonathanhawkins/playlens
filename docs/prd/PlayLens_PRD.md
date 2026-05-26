# PRD — PlayLens

**The heads-up display for game design.**
Laptop watches the player. Tuya sits next to the designer and shows live affect, a moment timeline, and one-touch ticket export.

*HackStorm 2.0 · AIoT Track · Submission: Sun May 24, 3:00 PM*

---

> **As-built deltas (read this first).** This PRD is the original plan; a few
> things changed during the build. The root [`README.md`](../../README.md) and
> [`firmware/README.md`](../../firmware/README.md) are the source of truth for
> setup. Key differences from the text below:
> - **Display:** the physical board is a **3.5" ILI9488 LCD, 320×480**
>   (`TUYA_T5AI_BOARD` + `EX_MODULE_35565LCD`), **not** the 1.75" round AMOLED
>   this doc describes. The round-AMOLED config gave a blank screen + touch-I2C
>   errors on the actual hardware.
> - **Ports:** browser-mirror WebSocket is **9765**, board raw-TCP is **9766**
>   (this doc says 8765/8766).
> - **Board transport:** the board uses **raw TCP newline-JSON** (the SDK's
>   WebSocket client is cloud-locked); WebSocket is for the browser mirror only.

---

## 1. TL;DR

The MacBook's webcam and mic watch a player. A laptop-side Python service classifies affect (engagement / frustration / joy), transcribes voice reactions, and stitches the session into a stream of timestamped "moments."

A **Tuya T5 E1** sits next to the designer on a 3D-printed cradle. Its 1.75" round AMOLED is the designer's HUD: radial affect bars, moment dots arrayed around the perimeter, and a live transcript snippet. Touch the AMOLED to bookmark a moment, swipe to scrub history, long-press to export the session to Linear or Jira as structured tickets.

**The 30-second hook for judges:** *"I shipped God of War 1, 2, and 3 as lead level designer at Sony Santa Monica. Every studio runs playtests, and every designer still does the same thing: stares at a notepad instead of the player. PlayLens is the heads-up display for game design. Eyes on the player. Affect on the device. Tickets on a touch."*

---

## 2. Why this wins HackStorm 2.0

Mapped against the published rubric:

| Criterion | Weight | How PlayLens scores |
|---|---|---|
| Technical Execution | 30% | Full end-to-end on stage: webcam → Python → Tuya HUD over Wi-Fi → touch input back → tickets in a real Linear board. No mocked state. |
| Innovation & Wow | 25% | Nobody else will demo a radial AMOLED cockpit that ingests human affect and emits real tickets. Stretch: long-press export plays a satisfying haptic + LED flourish. |
| Potential Impact | 20% | Every game studio runs playtests. The "watch footage, scribble notes, file tickets" loop is a real $1B+ tax on the industry. Founder has lived it. |
| Pitch & Demo | 15% | Founder is a 20-year game industry vet with credits the judges have played. Story writes itself. |
| 3D Printing | 10% | Cradle is load-bearing — it sets read angle and protects the AMOLED. Mechanism, not decoration. |

**Strategic angles outside the rubric:**

- The **Tuya representative** sees their board doing dev-tool work for an industry they're not yet in. Strong relationship lever.
- **Lujie Yang (Amazon FAR)** and **Peide Huang (DeepMind)** will recognize this as behavioral observability — adjacent to the human-feedback research they live in.
- **Dhruv Diddi** (Physical AI solo founder) will respect the "real product, real customer" framing.

---

## 3. Demo Script

### Live pitch (3 minutes on stage)

1. **0:00–0:20 — The hook.** "Show of hands — who has played a game so frustrating you wanted to throw the controller? Now imagine being the designer who shipped that game, sitting behind one-way glass, trying to figure out *which moment* broke them. That's playtest. Every studio does it. By hand."
2. **0:20–0:45 — The device.** Hold up PlayLens — the Tuya in its cradle. "1.75-inch AMOLED. Wi-Fi. Touch. Sits next to the designer. Eyes stay on the player."
3. **0:45–2:15 — Live demo.** Judge or volunteer plays 60 seconds of a difficult game on the venue laptop. The MacBook is the sensor. You hold or sit beside the Tuya HUD. Projected behind: a mirrored copy of what the Tuya is showing.
   - Live affect bars pulse on the AMOLED.
   - Moment dots accumulate around the ring — red when frustration spikes, green on a laugh, blue on a flow dip.
   - You tap one of the dots → it expands with the transcript snippet.
   - You long-press the AMOLED → "Export to Linear" → a real Linear board appears on the projection with timestamped issues.
4. **2:15–2:45 — The payoff.** "Six moments. Twelve seconds. Every one of these would have been a 90-minute footage review in a normal playtest. We just saved this studio a workday."
5. **2:45–3:00 — The market.** "Aligned Tools turns meetings into tickets. PlayLens turns playtests into tickets. Both are the same wedge: human-agent interaction as the new front-end of every workflow."

### Demo video (2 minutes, recorded backup)

Same flow, controlled audio, controlled Wi-Fi. Shoot Saturday night so it exists before Sunday morning, no matter what.

---

## 4. System Architecture

```
┌──────────────────────────────┐
│ MacBook (sensor + compute)   │
│  - Webcam (face of player)   │
│  - Mic (player audio)        │
│  - Whisper (speech → text)   │
│  - Claude Sonnet 4.5 vision  │
│      → {eng, frust, joy}     │
│  - Moment aggregator         │
│  - Linear / Jira API client  │
│  - WebSocket server          │
└──────────────┬───────────────┘
               │  WebSocket (JSON over Wi-Fi)
               │  ▲ events out
               │  ▼ touch events in
               │
┌──────────────▼───────────────┐
│ Tuya T5 E1 (designer HUD)    │
│  - 1.75" round AMOLED + LVGL │
│  - Wi-Fi WebSocket client    │
│  - Touch input               │
│  - Radial UI:                │
│      · 3 affect bars         │
│      · Moment dots on ring   │
│      · Transcript arc        │
│      · Export confirmation   │
└──────────────────────────────┘
```

### Why this stack

- **Tuya does what Tuya does best:** beautiful on-device UI + touch. No on-device ML, no streaming of pixels, no encode/decode pain.
- **Laptop does the heavy lifting:** Whisper, Claude vision, aggregation, API calls. Stable for demo, debuggable in real time.
- **Claude Sonnet 4.5 (vision)** is the affect classifier. Send a 4-frame mosaic + last 3s of transcript every 3 seconds, ask for `{engagement, frustration, joy, headline}`. Cheap, fast, judges respect not seeing a half-baked CNN.
- **Linear API** has the cleanest free tier for live ticket creation. Pre-create a `PlayLens` team and `Playtest Session` project.

---

## 5. Hardware Bill of Materials

| Item | Source | Notes |
|---|---|---|
| Tuya T5 E1 Dev Board | ✅ HackStorm | 1.75" round touch AMOLED; GPS module unused |
| USB-C cable | ✅ HackStorm | Power + serial flashing |
| MacBook (your machine) | Have | CH34x driver required for flashing |
| Cradle / stand for Tuya | **3D print** | Functional — sets read angle ~75° from horizontal |
| Optional: small desk light | Bring | Improves webcam affect detection in the hall |

CH34x macOS driver: https://github.com/WCHSoftGroup/ch34xser_macos — install first thing.

---

## 6. Software Components

### 6.1 Tuya firmware (TuyaOpen, LVGL)

The Tuya is now a thin client. No camera. No ML. Just a beautiful UI and a WebSocket.

**Boot flow:**
1. Connect Wi-Fi (use the [HackStorm HTTP Client POST guide](https://www.hackstorm.ai/post/http-client-post-project-running-guide) as the starting point — same Wi-Fi connect path).
2. Splash screen: "PLAYLENS" wordmark on AMOLED for 1.5s.
3. Open WebSocket to laptop service (configurable IP, hardcode for demo).
4. Render idle dashboard.

**Round-AMOLED UI (design for a 466×466 circle, *not* a rectangle squeezed onto a circle):**

- **Three radial bars** meeting at center — engagement (green), frustration (red), joy (yellow). Length = current value (0–1). Animate at 10 fps from incoming WebSocket updates.
- **Outer ring (perimeter):** session timeline. Each moment from the laptop appears as a colored dot at its angular position (0° = session start, 360° = projected end at 60 min). Tap dot → expand center to show the moment headline + transcript snippet for 4s, then return.
- **Bottom arc:** scrolling last transcript line, small font. Updates as Whisper streams.
- **Touch gestures:**
  - Tap a dot → expand moment.
  - Tap center → bookmark current moment (sends `bookmark` event to laptop).
  - Long-press (1.5s) center → "Export to Linear" confirmation overlay. Tap to confirm. Sends `export` event to laptop. Show success/fail toast.

**WebSocket protocol (JSON, both directions):**

```jsonc
// laptop → tuya
{ "type": "affect", "eng": 0.72, "frust": 0.18, "joy": 0.34, "ts": 12345 }
{ "type": "moment", "id": "m_07", "kind": "frust_spike", "angle_deg": 184,
  "headline": "Frustration spike at 3:04", "transcript": "what the hell" }
{ "type": "transcript", "text": "okay one more try" }
{ "type": "export_result", "ok": true, "count": 6, "url": "https://linear.app/..." }

// tuya → laptop
{ "type": "bookmark", "ts": 12345 }
{ "type": "moment_tap", "id": "m_07" }
{ "type": "export_request" }
```

### 6.2 Laptop service (Python, FastAPI + websockets)

```
/services/
├── server.py         # WebSocket endpoint + REST API
├── webcam.py         # OpenCV capture, 1 frame / 750ms, mosaic builder
├── audio.py          # PortAudio capture, 3-second rolling buffer
├── affect.py         # Claude vision client (mosaic + transcript → JSON)
├── transcribe.py     # faster-whisper, streaming
├── aggregator.py     # Time-windowed moment detection
├── linear_export.py  # Linear GraphQL client
└── state.py          # In-memory session store
```

**Moment detection heuristic** (don't overthink this — 24 hours):

- Engagement < 0.3 sustained 10s → "Disengagement at MM:SS"
- Frustration > 0.7 spike → "Frustration spike at MM:SS" + last 3s of transcript
- Joy > 0.7 → "Positive moment at MM:SS"
- Transcript matches a profanity / "this is broken" / "wtf" regex → "Strong verbal reaction at MM:SS"
- Manual bookmark from Tuya → "Designer-flagged at MM:SS"
- Dedupe moments within a 5s window.

### 6.3 Linear integration

- Pre-create API key. Pre-create `PlayLens` team and `Playtest Session — HackStorm Demo` project.
- One issue per moment. Title = moment headline. Description = `Session at HackStorm 2.0`, timestamp, transcript snippet, suggested category (Difficulty / Pacing / UX / Tutorial).
- Label every issue `playlens-auto` for easy cleanup after demo.

### 6.4 Optional mirror dashboard (only if time permits)

A tiny Next.js page that shows the same data as the Tuya, scaled up for the projector behind you during the live demo. If short on time: project the Mac's webcam preview + a CLI feed of moments. The AMOLED is the deliverable; the projection is decoration.

---

## 7. 24-Hour Build Plan

Assumed start: **Saturday ~12 PM** (now). Submission: **Sunday 3 PM**.

### Saturday afternoon (12 PM – 6 PM) — *Get the pipe working both ways*

- **12:00–13:00** Install CH34x driver. Flash T5 E1 with a stock TuyaOpen Wi-Fi + LVGL sample. Confirm board boots, joins Wi-Fi.
- **13:00–14:30** Stand up the Python WebSocket server. Send canned `affect` JSON. Tuya receives, prints to log. Then: simple LVGL three-bar render reacting to incoming values.
- **14:30–16:00** Webcam capture + Claude vision call on the laptop. Verify it returns reasonable affect JSON from real frames. End-to-end: real face → real affect → Tuya bars animate.
- **16:00–17:30** Whisper transcription, streamed. Append to transcript arc on Tuya.
- **17:30–18:00** Touch input: bookmark + export round-tripping. **🛑 Hard cutoff: if the round-trip touch doesn't work by 6 PM, drop touch interaction and rely on automatic exports at session end.**

### Saturday evening (6 PM – 11 PM) — *Make the AMOLED look like a product*

- **18:00–19:30** Design the radial UI. Outer ring of moment dots, bottom transcript arc, expand-on-tap behavior. This is the visible deliverable — give it real care.
- **19:30–21:00** Aggregator + Linear export. Test with real Linear board. Long-press export from Tuya → tickets appear.
- **21:00–22:00** AMOLED splash screen + idle state + end-of-session screen. These three states are 80% of what the camera will capture during the demo video.
- **22:00–23:00** Cradle. Print one on a Bambu P2S. Sign up for printer time at 6 PM, not later. Backup design: a printable wedge that holds the board at a 75° angle, with a clean lens-style chamfer in front of the AMOLED.

### Saturday night → Sunday morning (11 PM – 9 AM) — *Sleep > stretch*

- Stretch goal, pick **one**:
  - Subtle pulse animation behind the affect bars (sells the "live" feeling)
  - Slack export alongside Linear
  - "Designer notes" voice memo — long-press while playtest is happening, captures a 5s voice note and stitches it into the next moment
- If tired, skip stretches. Sleep is the highest-leverage trade you can make at midnight.

### Sunday morning (9 AM – 12 PM) — *Make it bulletproof*

- **9:00–10:30** Record the 2-minute backup demo video. Multiple takes. Pick the best.
- **10:30–12:00** Slide deck. Five slides max:
  1. The problem (a real designer-watching-footage photo if you have one)
  2. PlayLens device + cradle hero shot
  3. Architecture diagram (designed version of the ASCII above)
  4. Live demo screencap (in case live fails)
  5. Vision: Aligned Playtest, post-YC roadmap

### Sunday early afternoon (12 PM – 3 PM) — *Polish + submit*

- **12:00–13:00** Dry-run the pitch 3 times. Time it. 3 minutes, not 5.
- **13:00–14:00** Final demo run-through on venue Wi-Fi. Sit next to where you'll actually pitch from.
- **14:00–14:30** Final commits, README, demo video upload, deck upload.
- **14:30–15:00** Buffer for the inevitable last-minute disaster.
- **15:00** Submit.

---

## 8. Risk Register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Venue Wi-Fi flaky → WebSocket drops mid-demo | High | High | Hotspot from your iPhone. Pre-record backup video. Implement auto-reconnect + last-state buffering in firmware. |
| MacBook webcam too dim in the hall | Med | Med | Bring a small ring light or USB clip-light. Test at the venue at 6 PM. |
| LVGL on round display rendering surprises | Med | High | Start the UI bring-up Saturday afternoon, not Saturday night. Get *something* on screen by 4 PM even if ugly. |
| 3D printer queue backed up at 10 PM | High | Med | Print at 6–7 PM. Have a fallback (binder clip + folded card stock) that still photographs okay. |
| Linear rate-limit during demo | Low | Med | Pre-create the project and labels. Throttle export to 1 ticket/sec. Demo session has ≤8 moments anyway. |
| Building eats pitch prep | **High** | **High** | **Hard stop on code at 10 AM Sunday.** Pitch quality is 15% of the score — same as everything but tech execution. This is the recurring pattern your coaching arcs have flagged. The pitch is the customer. |
| Solo (no teammate) | If applicable | High | HackStorm rules require pre-clearing solo with Zhen. If approved, the 24-hour plan still ships if you skip all stretch goals and the optional mirror dashboard. |

---

## 9. Repository Layout

```
playlens/
├── README.md
├── firmware/                 # TuyaOpen project
│   ├── app/
│   │   ├── main.c
│   │   ├── ui_radial.c       # LVGL round-AMOLED UI
│   │   ├── ws_client.c       # WebSocket client
│   │   └── touch.c           # Tap / long-press handlers
│   └── tuya_open_config.h
├── services/                 # Python laptop service
│   ├── pyproject.toml
│   ├── server.py
│   ├── webcam.py
│   ├── audio.py
│   ├── affect.py
│   ├── transcribe.py
│   ├── aggregator.py
│   ├── linear_export.py
│   └── tests/
├── hardware/                 # 3D printable parts
│   ├── cradle.stl
│   ├── cradle.scad           # OpenSCAD source — easy to re-export
│   └── README.md
├── demo/                     # Pitch assets
│   ├── deck.pdf
│   ├── demo.mp4
│   └── screenshots/
└── .github/workflows/        # If time permits
```

---

## 10. Post-Hackathon Path

If PlayLens places top-3 — or even if it doesn't — the playbook:

- **Within 24 hours:** LinkedIn post with the demo video. Tag Tuya, AgileX, HackStorm. Frame it as *"Aligned Tools' new playtest mode, built in 48 hours."*
- **Within 7 days:** Email the demo to thatgamecompany as a tangible deliverable. Same email to the post-GDC studio leads. Free, real, customer-facing asset for the enterprise pipeline.
- **Within 30 days:** Decide — sub-product of Aligned Tools (safer, focused) or open-source bait for the SkillVault catalog (the SkillVault flywheel: *"Playtest skill — works with any agent stack"*).

The YC S26 application gets one more concrete proof point: *"Founder shipped a working physical AI product in 48 hours that extends the core wedge."*

---

## 11. Pitch One-Liner Library

- *"Eyes on the player. Affect on the device. Tickets on a touch."*
- *"The heads-up display for game design."*
- *"Aligned Tools turned meetings into tickets. PlayLens turns playtests into tickets."*
- *"Built by the guy who used to run playtests for God of War."*

---

## 12. Open Questions to Resolve in the Next Hour

1. Solo or with a teammate? (Halve the scope if solo and Zhen-approved.)
2. Linear account — fresh demo workspace, or risk demoing on your prod board?
3. Bambu P2S slot — sign up at 6 PM tonight, not later.
4. Wi-Fi credentials at venue — hardcode now, don't fight `nvs_partition` Sunday morning.

---

## 13. Installation & First-Run Runbook

Run these in order. Targets a fresh MacBook (Apple Silicon). Everything is single-line copy-paste where possible.

### 13.1 macOS prerequisites

```bash
# Xcode CLI tools (if not already)
xcode-select --install

# Homebrew (if not already)
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Core deps
brew install python@3.11 git cmake ffmpeg portaudio
```

### 13.2 USB-serial driver for the Tuya board

The T5 E1 uses a CH340-family USB-serial chip that macOS does not natively recognize.

1. Download the driver: https://github.com/WCHSoftGroup/ch34xser_macos
2. Run `CH34xVCPDriver.app` from the release folder.
3. Click **Install** in the app.
4. **System Settings → Privacy & Security** → scroll to the bottom → **Allow** the WCH kernel extension. Reboot when prompted.
5. After reboot, plug in the T5 E1 and run `ls /dev/tty.wch*` — you should see something like `/dev/tty.wchusbserial14210`. **Note this device path** — you'll set it as `TUYA_SERIAL` below.

If the device doesn't appear: try a different USB-C cable (many cables are charge-only and won't enumerate as serial).

### 13.3 TuyaOpen toolchain

```bash
# Clone TuyaOpen and the tos.py CLI
git clone https://github.com/tuya/TuyaOpen.git ~/TuyaOpen
cd ~/TuyaOpen
./install.sh   # installs tos.py + the T5 toolchain
echo 'export TUYAOPEN_PATH=$HOME/TuyaOpen' >> ~/.zshrc
echo 'export PATH=$TUYAOPEN_PATH/tools:$PATH' >> ~/.zshrc
source ~/.zshrc

# Verify
tos.py --version
```

If you'd rather not install the full toolchain, you can flash a pre-built binary using TuyaOpen's [web flashing tool](https://tuyaopen.ai/tools) — entirely browser-based, uses WebSerial.

### 13.4 PlayLens firmware

```bash
git clone https://github.com/<YOUR_GH>/playlens.git ~/playlens
cd ~/playlens/firmware

# Edit Wi-Fi + laptop IP — DO THIS BEFORE BUILDING
$EDITOR app/config.h
# Set:
#   #define WIFI_SSID       "HackStorm-2026"
#   #define WIFI_PASS       "<from-discord>"
#   #define LAPTOP_HOST     "192.168.1.42"   <-- run `ipconfig getifaddr en0` on the Mac
#   #define LAPTOP_PORT     8080

tos.py config choice    # pick: T5AI_BOARD or T5_E1 depending on your board
tos.py build
tos.py flash --port /dev/tty.wchusbserial14210   # use the path from step 13.2
```

Watch the AMOLED after flash — splash screen appears, then board connects to Wi-Fi (small icon top of display), then idle dashboard.

### 13.5 Laptop service (Python)

```bash
cd ~/playlens/services
python3.11 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt   # fastapi, uvicorn, websockets, opencv-python,
                                  # faster-whisper, anthropic, sounddevice, requests

# Required env vars
cp .env.example .env
$EDITOR .env
# Set:
#   ANTHROPIC_API_KEY=sk-ant-...
#   LINEAR_API_KEY=lin_api_...
#   LINEAR_TEAM_ID=<copy from Linear settings → API>
#   LINEAR_PROJECT_ID=<copy from project URL>
#   WEBCAM_INDEX=0          # usually 0 for the built-in MacBook camera

# First-run permission grants (macOS will prompt):
#   - Camera access (Terminal/iTerm/your IDE)
#   - Microphone access (same)
python server.py
# You should see: "PlayLens server listening on ws://0.0.0.0:8080"
```

The first Whisper run downloads a model (~140 MB for `base.en`). Do this on home Wi-Fi before you go to the venue.

### 13.6 Linear setup (5 min)

1. linear.app → log in / sign up.
2. Create workspace `PlayLens Demo` (or reuse an existing one — but use a fresh team to keep demo tickets isolated).
3. Settings → API → Personal API keys → **Create key** → label "PlayLens HackStorm" → copy the key into `.env` as `LINEAR_API_KEY`.
4. Create team `PlayLens`. Copy the team UUID from Settings → API → Teams (or from the team URL).
5. Inside the team, create project `Playtest Session — HackStorm Demo`. Copy the project ID.
6. Smoke-test: with the laptop service running, in a second terminal:
   ```bash
   curl -X POST http://localhost:8080/test-linear
   # Should respond: { "ok": true, "issue_url": "https://linear.app/..." }
   ```

### 13.7 End-to-end smoke test

In order:

1. Laptop service running (`python server.py`).
2. Tuya board powered, booted, AMOLED showing the idle dashboard.
3. AMOLED should show a small green Wi-Fi + WS-connected icon. If red → check that `LAPTOP_HOST` in `app/config.h` matches `ipconfig getifaddr en0`.
4. Sit in front of the webcam. Make a frustrated face for 10 seconds. Watch the red frustration bar climb on the AMOLED.
5. Laugh into the mic. Watch the joy bar climb. A green moment dot should appear on the perimeter ring.
6. Tap the dot. Center expands to show the transcript snippet.
7. Long-press the center. Confirm export. Check Linear — new issue should be live.

If any of these fail, fix that one before moving on. Don't stack failures.

---

## 14. 3D Printing the Cradle

The cradle is a one-piece phone-stand-style holder for the Tuya T5 E1. It prints flat-on-the-build-plate with no supports, in 45–60 minutes on a Bambu P2S.

### 14.1 Files in this repo

```
hardware/
├── cradle.scad           # Parametric OpenSCAD source — edit dimensions here
├── cradle.stl            # Default-dimensioned STL (use after measuring)
└── cradle_preview.png    # What it looks like
```

### 14.2 Calibrate before printing

**Do not print `cradle.stl` blindly.** The default values are estimates. The board fits the cradle if these four measurements match your actual T5 E1 with calipers:

| Variable in `cradle.scad` | What to measure |
|---|---|
| `board_w` | PCB width — measure the long flat edge of the board, side-to-side as you'd read it |
| `board_t` | Maximum thickness, front-to-back, including the tallest soldered component on either side |
| `usb_w` | Width of the USB-C cutout — measure the USB-C connector at its widest point, then add 2 mm for cable boot clearance |
| `usb_offset_x` | Horizontal offset of the USB-C port from the board's centerline. Positive = right of center, negative = left of center, 0 = centered |

Edit the values at the top of `cradle.scad`, then re-export STL:

```bash
# In OpenSCAD GUI:
# File → Open cradle.scad → F6 (render) → File → Export → Export as STL...

# Or headless from a terminal:
openscad -o cradle.stl cradle.scad
```

### 14.3 Print settings (Bambu P2S, PLA)

| Setting | Value |
|---|---|
| Filament | PLA (Bambu Basic or equivalent). Color is up to you — matte black photographs well. |
| Layer height | 0.20 mm |
| Wall loops | 3 |
| Top/bottom layers | 4 |
| Infill | 15% gyroid |
| Supports | **None.** Geometry is designed support-free. |
| Brim | 5 mm (small footprint — brim helps adhesion) |
| Plate adhesion | Smooth PEI, standard |
| Estimated time | 45–60 min |
| Estimated filament | ~25 g |

### 14.4 Reserve a printer slot now

Bambu P2S queue at HackStorm fills up Saturday evening. Sign up for a **6 PM** slot tonight, not 10 PM. If you miss it, the fallback is a binder clip + folded cardstock — it photographs poorly but still works for the demo.

### 14.5 Optional: branding engraving

The SCAD file has a commented-out block at the bottom that engraves "PLAYLENS" on the top face of the base. To enable: uncomment the `/* ... */` block, re-render the STL. Adds ~30 seconds to print time.

### 14.6 Slicer non-manifold warning

OpenSCAD reports the cradle as not strictly 2-manifold because of how the gussets meet the back support. Bambu Studio, PrusaSlicer, and Cura all auto-repair this on import and slice cleanly. You'll see a "mesh repaired" notice — that's normal and expected. No action needed.

---

## 13. Setup & Install (macOS)

Everything below is copy-paste-ready for an Apple Silicon MacBook. Total cold-install time: 30–45 minutes. Do this **first**, before writing any product code.

### 13.1 System prerequisites

```bash
# Xcode command-line tools (skip if you have them)
xcode-select --install

# Homebrew (skip if installed)
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Python, Node, uv, OpenSCAD
brew install python@3.12 node@20 uv openscad
brew install --cask bambu-studio
```

### 13.2 CH34x USB-to-serial driver (Tuya board talks to your Mac through this)

1. Download the latest signed `.pkg` from https://github.com/WCHSoftGroup/ch34xser_macos/releases
2. Double-click to install. Reboot if prompted.
3. On Apple Silicon you may need to allow the kext: **System Settings → Privacy & Security → scroll to "System software from developer WCH was blocked" → Allow**. Reboot.
4. Plug in the Tuya T5 E1 via USB-C. Verify the device appears:

   ```bash
   ls /dev/cu.wchusbserial*
   # Expected: /dev/cu.wchusbserial-XXXXX
   ```

   If nothing shows up, try a different USB-C cable — many cables are charge-only.

### 13.3 TuyaOpen SDK + tos.py toolchain

```bash
# Clone TuyaOpen alongside your project
cd ~/dev   # or wherever you keep repos
git clone https://github.com/tuya/TuyaOpen
cd TuyaOpen

# Set up the Python venv and tos.py CLI
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e tools/cli-tools

# Download the toolchain for the T5/Beken chip
tos.py check_tools

# Sanity check
tos.py --help
```

If `tos.py` complains about missing toolchains, follow the official setup walkthrough at https://tuyaopen.ai/docs/quick-start/enviroment-setup — it has a per-OS troubleshooting matrix.

### 13.4 Smoke test — flash a known-good firmware to your board

Before writing any custom code, prove the toolchain works by flashing the stock HTTP+Wi-Fi sample. This is also the firmware that the [HackStorm beginners guide](https://www.hackstorm.ai/post/http-client-post-project-running-guide) is built around.

```bash
# Still inside the TuyaOpen repo
cp -r apps/tuyaopen/http_client_post ~/dev/playlens/firmware
cd ~/dev/playlens/firmware

# Pick the board: t5_e1 (or t5ai_board if you got the other variant)
tos.py config choice

# Build
tos.py build

# Flash (replace the serial port with what showed up in 13.2)
tos.py flash -p /dev/cu.wchusbserial-XXXXX
```

If you see "Burner Connected" → "Flash Success" in the log, the board is alive. If you see the AMOLED light up on reboot, you're done with bring-up.

### 13.5 Python laptop service

```bash
cd ~/dev/playlens
mkdir services && cd services

uv venv
source .venv/bin/activate

uv pip install \
    fastapi uvicorn[standard] \
    websockets \
    opencv-python \
    sounddevice numpy \
    faster-whisper \
    anthropic \
    httpx \
    python-dotenv \
    pillow
```

### 13.6 API keys + `.env`

Create `~/dev/playlens/services/.env`:

```bash
# Anthropic — for affect classification (Claude Sonnet 4.5 vision)
ANTHROPIC_API_KEY=sk-ant-...

# Linear — for ticket export
LINEAR_API_KEY=lin_api_...
LINEAR_TEAM_ID=...           # get from Linear settings → API → playground
LINEAR_PROJECT_ID=...        # ditto

# Network — for the Tuya to find your laptop
LAPTOP_IP=192.168.x.x        # your Mac's local IP on the venue network
WS_PORT=8765
```

How to get each:

- **Anthropic key:** https://console.anthropic.com → API Keys → Create. Make a dedicated `playlens-hackstorm` key so you can revoke it after.
- **Linear key + IDs:** https://linear.app/settings/api → Personal API keys. To get team and project IDs, paste this into the GraphQL playground at https://studio.apollographql.com/sandbox/explorer with endpoint `https://api.linear.app/graphql` and your key as header:

  ```graphql
  query { teams { nodes { id name } } projects { nodes { id name } } }
  ```

- **Laptop IP:** `ipconfig getifaddr en0` (Wi-Fi) or `ipconfig getifaddr en1` (Ethernet/Thunderbolt). Re-check this when you arrive at the venue — it changes per network.

### 13.7 Hardcode Wi-Fi credentials into firmware

In your firmware app folder, edit `app/main.c` (or `tuya_open_config.h` depending on which sample you started from):

```c
#define PLAYLENS_WIFI_SSID      "HackStorm-Wifi"
#define PLAYLENS_WIFI_PASSWORD  "<actual-password>"
#define PLAYLENS_LAPTOP_IP      "192.168.1.42"   // your Mac's IP
#define PLAYLENS_LAPTOP_PORT    8765
```

Rebuild and reflash whenever any of those change. Don't try to be clever with device pairing during a hackathon — `#define` and recompile.

### 13.8 Demo-day run order

```bash
# Terminal 1 — laptop service
cd ~/dev/playlens/services
source .venv/bin/activate
uvicorn server:app --host 0.0.0.0 --port 8765 --reload

# Terminal 2 — optional mirror dashboard
cd ~/dev/playlens/web
pnpm dev

# Tuya board: just plug in. Firmware auto-connects to Wi-Fi,
# opens WebSocket to LAPTOP_IP, and starts rendering.
```

Sanity check before going on stage: kill Wi-Fi → verify Tuya shows an "OFFLINE" state on the AMOLED (handle gracefully, no crash) → restore Wi-Fi → verify auto-reconnect within 5s. If reconnect is slow, judges will see a sad-frozen-Tuya during the most important 60 seconds of your year.

---

## 14. 3D Print Spec — PlayLens Cradle

### 14.1 The plan: print two versions

Don't try to nail the perfect cradle on the first print. Print the **v0 wedge** first (35 min, guaranteed to work), and if time permits, iterate to **v1 recessed**.

| | v0 — Foam-tape wedge | v1 — Recessed slot |
|---|---|---|
| **Print time** | ~35 min | ~50 min |
| **Risk** | Zero — geometry is trivial | Medium — depends on board dimensions being right |
| **Mount method** | 3M VHB or double-sided foam tape on angled face | Board slides into a slot |
| **Look** | Clean modernist wedge | Looks more like a product |
| **When to print** | Tonight, 7 PM slot | Only if v0 prints cleanly and you have time |

### 14.2 OpenSCAD source — v0 wedge

Saved as a separate file alongside this PRD: **`cradle_v0.scad`**.

Workflow:

1. Open in OpenSCAD: `openscad cradle_v0.scad`
2. Press **F6** to render (~5–10 seconds)
3. **File → Export → Export as STL**
4. Open the STL in Bambu Studio, position it flat on the build plate
5. Slice settings: **PLA, 0.2mm layer height, 15% infill, no supports, brim if needed**
6. Send to the Bambu P2S at the venue

### 14.3 Before you print — measure your actual T5 E1

Don't trust internet specs. Get calipers from the hardware table at the venue and measure:

| Dimension | What to measure | Where it's used |
|---|---|---|
| `board_w` | Wider edge of the PCB | Cradle width |
| `board_h` | Shorter edge of the PCB | Cradle face height |
| `board_thick` | PCB + tallest component on the back | Recess depth (v1 only) |
| USB-C port side | Which short edge has the USB-C? | So the cable can exit cleanly |

Plug these into the `.scad` file's top parameters and re-render before exporting STL.

### 14.4 Mount method

**For v0 (wedge):**

1. Print the wedge.
2. Cut a piece of 3M VHB or double-sided foam tape to roughly match the angled face.
3. Stick the tape to the wedge.
4. Press the back of the Tuya T5 E1 firmly onto the tape, AMOLED facing out, USB-C exiting downward.
5. Route the USB-C cable down the back of the wedge to your laptop.

This holds rock-solid for a 48-hour demo and is reversible after the event.

### 14.5 Optional: cradle aesthetics for the hero shot

If you have a Bambu P2S with multi-color (AMS), do the wedge in matte black PLA and use a 3mm horizontal stripe in your brand color near the top edge. Costs zero extra time and the demo photo looks 3× more like a product.

---

*Built for HackStorm 2.0. Submission Sunday 3 PM. Ship it.*
