# PlayLens firmware (Tuya T5 E1 / TuyaOpen + LVGL)

Thin client for the T5 HUD: connects Wi-Fi, opens a TCP socket to the
laptop, renders the radial HUD, and sends touch events back.

## Board

`TUYA_T5AI_BOARD` + `EX_MODULE_35565LCD` — a 3.5" ILI9488 LCD, **320×480**
RGB565 (labeled "t5-board-35565LCD"). Build resolution-independent (read the
screen size at runtime).

> Earlier drafts targeted `WAVESHARE_T5AI_TOUCH_AMOLED_1_75` (466×466 round
> AMOLED, co5300 QSPI). That was wrong for the physical board on hand — it gave
> a blank screen and flooding CST92xx touch-I2C errors. Use the 35565 LCD config.

## Transport — why TCP, not WebSocket

TuyaOpen ships a WebSocket transporter, but it's wired to Tuya cloud and can't
target an arbitrary `ws://` endpoint. So the board speaks **raw TCP with
newline-delimited JSON** (`tuya_transporter` TCP) to the laptop on `TCP_PORT`
(default **9766**). Payloads are identical to the WebSocket protocol the browser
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
#   PLAYLENS_LAPTOP_PORT 9766

cd <repo>/firmware
tos.py build                       # uses app_default.config (35565 LCD board)
# or, to pick explicitly: tos.py config choice  -> TUYA_T5AI_BOARD_EX_MODULE_35565LCD
tos.py flash -p /dev/cu.wchusbserial5AAE1669901
tos.py monitor                     # serial log — but logs stream on the OTHER
                                   # CH34x port (…903) at 460800 baud, not 115200
```

Reflash whenever Wi-Fi/IP change — `#define` and recompile, don't fight pairing.

> **Verified on hardware:** builds clean against the T5AI SDK (LVGL **v9**) →
> `firmware/dist/firmware_1.0.0/firmware_QIO_1.0.0.bin`, flashes, boots, and
> renders the live HUD over Wi-Fi end-to-end. Config changes need `tos.py clean
> -f` (build caches `using.config`); a header-only edit needs `touch src/*.c`.

## Files

| File | Role |
|---|---|
| `src/playlens_main.c` | entry (`tuya_app_main`→`user_main`), boot, LVGL init, Wi-Fi, starts net client |
| `src/net_client.c` | TCP connect + newline-JSON parse (cJSON) → HUD; outbound touch events; auto-reconnect |
| `src/ui_radial.c` | LVGL HUD: 3 affect spokes, moment dots on ring, center count/headline, transcript, export overlay |
| `src/touch.c` | tap = bookmark · long-press = export · dot tap = expand |
| `include/playlens_config.h` | Wi-Fi + laptop IP/port (**edit me**) |
| `app_default.config`, `config/` | board + LVGL build config |

## Bring-up notes (resolved on hardware — kept so they aren't rediscovered)

- **LVGL is v9**, not v8 (`lv_line_set_points` takes `lv_point_precise_t`).
- **Boot order**: before `netmgr_init` you must call `tal_kv_init` +
  `tal_sw_timer_init` + `tal_workq_init`, or netmgr crashes registering the AP.
- **`tuya_transporter` read semantics**: `poll_read()` returns **>0 = data, 0 =
  timeout, <0 = error** (NOT `OPRT_OK`). For `tuya_transporter_read`: **>0** =
  bytes, **`OPRT_RESOURCE_NOT_READY`** = idle timeout (loop), **0/neg** =
  closed (reconnect). Gating reads on `!= OPRT_OK` meant the socket was never
  drained → recv-mbox overflow flood and a blank HUD.
- **lwip tuning is required**: a display-only base config ships none, so
  mailboxes overflow under any TCP stream. Copy the lwip block (`MEM_SIZE`,
  `TCP_SND_BUF`, `MEMP_NUM_*`, …) from `examples/protocols/tcp_client/app_default.config`.
- **Decouple net from LVGL**: the net thread parses into shared state under a
  fast mutex; a ~10 Hz `lv_timer` renders the latest. Never render under the
  display lock on the socket thread — the slow SPI flush stalls draining.
- **Same LAN, no client isolation**: guest networks isolate clients (board got a
  same-/24 IP but TCP still timed out). Put laptop + board on one open LAN.
