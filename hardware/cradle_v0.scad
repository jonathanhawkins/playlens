// =======================================================================
// PlayLens Cradle v0 — Tuya T5 E1 mounting wedge
// HackStorm 2.0 — submission Sunday May 24, 3:00 PM
// =======================================================================
//
// HOW THIS WORKS:
//   A simple triangular wedge with a chamfered front edge. The Tuya board
//   attaches to the angled face with 3M VHB or double-sided foam tape.
//   No supports needed. Prints flat on the build plate in ~35 minutes.
//
// PRINT SETTINGS (Bambu P2S):
//   - Material:     PLA
//   - Layer height: 0.2 mm
//   - Infill:       15%
//   - Supports:     None
//   - Brim:         Optional, recommended if your first layer is finicky
//   - Orientation:  As exported — the long flat bottom IS the build plate
//
// WORKFLOW:
//   1. Measure your T5 E1 with calipers (see "MEASURE THIS" block below)
//   2. Edit the parameters and save
//   3. F6 to render, F7 to export STL
//   4. Slice in Bambu Studio, send to the printer
//
// =======================================================================

// ---- MEASURE THIS on your actual board ----
board_w     = 60;   // mm — wider edge of the PCB (becomes cradle width)
board_h     = 55;   // mm — shorter edge of the PCB (along the angled face)
// (board_thick is unused for v0 — taping to a flat face)

// ---- Cradle geometry ----
tilt_deg    = 75;   // degrees from horizontal (75 = upright but readable)
margin      = 8;    // mm of cradle face that extends beyond the board on each side
foot_pad    = 12;   // mm of base extending in front for stability
fillet      = 3;    // mm chamfer on visible edges
$fn         = 64;   // curve smoothness for rendered fillets

// ---- Derived ----
face_len    = board_h + 2 * margin;           // length of the angled face
depth       = face_len * cos(tilt_deg) + foot_pad;
height      = face_len * sin(tilt_deg);
width       = board_w + 2 * margin;

// =======================================================================
// MAIN GEOMETRY
// =======================================================================

module wedge_profile() {
    // Side-view profile (XZ plane), then extruded along Y for board width.
    // Polygon points walk the outline of the wedge counter-clockwise.
    offset(r = fillet) offset(r = -fillet)
        polygon([
            [0,       0],                  // front-bottom (foot tip)
            [depth,   0],                  // back-bottom
            [depth,   2],                  // tiny lip up the back for printability
            [foot_pad, height]             // top of the angled face
        ]);
}

module cradle() {
    rotate([90, 0, 0])
        linear_extrude(height = width, center = true)
            wedge_profile();
}

// =======================================================================
// OPTIONAL: badge / brand mark
// Uncomment to emboss "PLAYLENS" into the back of the wedge.
// Remove if you'd rather have a clean print.
// =======================================================================

module brand_mark() {
    translate([depth - 1, 0, height / 3])
        rotate([90, 0, 90])
            linear_extrude(height = 1.2)
                text("PLAYLENS",
                     size = 6,
                     halign = "center",
                     valign = "center",
                     font = "Helvetica:style=Bold");
}

// =======================================================================
// RENDER
// =======================================================================

difference() {
    cradle();
    // brand_mark();    // <-- uncomment for embossed branding on the back
}

// =======================================================================
// NOTES FOR ITERATING TO v1 (recessed slot)
// =======================================================================
//
// If you have time to iterate after v0 prints cleanly:
//
//   1. Add a `board_thick` parameter and a `clearance = 0.5` parameter.
//   2. Cut a rectangular pocket into the angled face that the board
//      slides into. The cube to subtract is rotated by (90 - tilt_deg)
//      around the Y axis and positioned at the center of the angled face.
//   3. Add a `lip` parameter (~4 mm) at the bottom of the slot so gravity
//      holds the board in place even without tape.
//   4. Add a USB-C cable channel — a small cylinder cut through the back
//      lip, sized to your cable diameter (~8 mm typical for USB-C).
//
// Don't ship v1 unless v0 already worked. The hackathon clock is the
// constraint, not the print quality.
//
// =======================================================================
