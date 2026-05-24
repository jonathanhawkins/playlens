# PlayLens firmware (Tuya T5 E1 / TuyaOpen + LVGL)

Thin client for the round AMOLED: connects Wi-Fi, opens a TCP socket to the
laptop, renders the radial HUD, and sends touch events back.

## Board

`WAVESHARE_T5AI_TOUCH_AMOLED_1_75` — 466×466 round AMOLED (co5300, QSPI) +
CST92XX capacitive touch. This is the "T5 E1" dev kit.

## Transport — why TCP, not WebSocket

TuyaOpen ships a WebSocket transporter, but it's wired to Tuya cloud and can't
target an arbitrary `ws://` endpoint. So the board speaks **raw TCP with
newline-delimited JSON** (`tuya_transporter` TCP) to the laptop on `TCP_PORT`
(default **8766**). Payloads are identical to the WebSocket protocol the browser
mirror uses — the laptop serves both off one event bus.

## Build & flash

```bash
# one-time: SDK + toolchain (see repo README / PRD §13.3)
cd ~/TuyaOpen && source export.sh

# create your local config (gitignored) + edit Wi-Fi + laptop IP/port FIRST
cp <repo>/firmware/include/playlens_config.h.example <repo>/firmware/include/playlens_config.h
$EDITOR <repo>/firmware/include/playlens_config.h
#   PLAYLENS_WIFI_SSID / PLAYLENS_WIFI_PASS
#   PLAYLENS_LAPTOP_IP   <- `ipconfig getifaddr en0` on the Mac
#   PLAYLENS_LAPTOP_PORT 8766

cd <repo>/firmware
tos.py build                       # uses app_default.config (WAVESHARE board)
# or, to pick explicitly: tos.py config choice  -> WAVESHARE_T5AI_TOUCH_AMOLED_1_75
tos.py flash -p /dev/cu.wchusbserial5AAE1669901
tos.py monitor                     # serial log
```

Reflash whenever Wi-Fi/IP change — `#define` and recompile, don't fight pairing.

> **Verified:** this firmware builds clean against the T5AI SDK (LVGL **v9**) →
> `firmware/dist/firmware_1.0.0/firmware_QIO_1.0.0.bin`. `tos.py flash` picks it up.
> On-device UI/touch behavior still needs the board (see bring-up notes below).

## Files

| File | Role |
|---|---|
| `src/playlens_main.c` | entry (`tuya_app_main`→`user_main`), boot, LVGL init, Wi-Fi, starts net client |
| `src/net_client.c` | TCP connect + newline-JSON parse (cJSON) → HUD; outbound touch events; auto-reconnect |
| `src/ui_radial.c` | LVGL HUD: 3 affect spokes, moment dots on ring, center count/headline, transcript, export overlay |
| `src/touch.c` | tap = bookmark · long-press = export · dot tap = expand |
| `include/playlens_config.h` | Wi-Fi + laptop IP/port (**edit me**) |
| `app_default.config`, `config/` | board + LVGL build config |

## On-device bring-up notes (written without a board to flash against)

The C is structured against the real SDK headers, but verify these during bring-up:
- **LVGL version**: written to v8 idioms. If liblvgl is v9, a few calls
  (`lv_scr_act`, event enums) may need renaming.
- **Fonts**: uses `LV_FONT_DEFAULT` to guarantee linking. If the config enables
  larger Montserrat fonts, bump `lbl_count`/`lbl_headline` for the projector.
- **`tuya_transporter_read` timeout semantics**: we `poll_read` first so a read
  timeout isn't mistaken for a disconnect. If reads behave differently, adjust
  the loop in `net_client.c`.
- **Networking config**: T5AI builds lwip/wifi by default (the http_client
  example needs no enable flag). If link errors mention netmgr/transport, copy
  the lwip tuning lines from `examples/protocols/http_client/app_default.config`.
