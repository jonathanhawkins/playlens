# PlayLens cradle (3D print)

A one-piece wedge that holds the Tuya T5 E1 at ~75° for the designer to read.
Tape-mount (v0), prints flat, no supports, ~35 min on a Bambu P2S.

## Files

| File | What |
|---|---|
| `cradle_v0.scad` | Parametric OpenSCAD source (edit dimensions at the top) |

(STL is exported from the SCAD — see below. OpenSCAD isn't installed on this
machine; install with `brew install --cask openscad`, or open the `.scad` in the
OpenSCAD web app.)

## Before printing — measure your board

Edit the top of `cradle_v0.scad` with caliper measurements:

| Param | Measure |
|---|---|
| `board_w` | wider edge of the PCB (becomes cradle width) |
| `board_h` | shorter edge of the PCB (along the angled face) |
| `tilt_deg` | read angle; 75° default |

Then render + export:

```bash
openscad -o cradle_v0.stl cradle_v0.scad        # headless
# or in the GUI: F6 (render) -> F7 (export STL)
```

## Print settings (Bambu P2S, PLA)

| Setting | Value |
|---|---|
| Layer height | 0.20 mm |
| Walls | 3 |
| Infill | 15% |
| Supports | None (geometry is support-free) |
| Brim | 5 mm (small footprint) |
| Time / filament | ~35 min · ~25 g |

## Mount (v0 wedge)

Stick 3M VHB / double-sided foam tape to the angled face, press the board on
(screen out, USB-C exiting downward), route the cable down the back. Holds solid
for a demo, reversible after. Reserve a printer slot early — the queue fills up.
