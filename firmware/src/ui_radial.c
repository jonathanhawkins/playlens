/**
 * @file ui_radial.c
 * @brief Radial affect HUD built with LVGL, sized at runtime to the panel.
 *
 * Three affect spokes from the center (eng/joy/frust), moment dots on a
 * perimeter ring, a center moment count + headline, a bottom transcript line,
 * and a hidden export-confirm overlay. Geometry derives from the active screen
 * resolution, so it fits the 3.5" 320x480 LCD (or any panel). Integer trig
 * (lv_trigo_sin) avoids libm.
 *
 * NOTE: fonts use LV_FONT_DEFAULT to guarantee linking. If the board config
 * enables larger Montserrat fonts, bump the key labels for readability.
 */
#include <string.h>

#include "lvgl.h"
#include "ui_radial.h"
#include "net_client.h"

#define COL_BG    lv_color_hex(0x07070c)
#define COL_RING  lv_color_hex(0x23232e)
#define COL_ENG   lv_color_hex(0x39d98a)
#define COL_FRUST lv_color_hex(0xe0492f)
#define COL_JOY   lv_color_hex(0xf2c14e)
#define COL_TEXT  lv_color_hex(0xe8e8f0)
#define COL_DIM   lv_color_hex(0x9a9ab0)

static playlens_ui_t s_ui;
static lv_point_precise_t s_eng_pts[2], s_frust_pts[2], s_joy_pts[2];

/* geometry, computed from the panel size in ui_radial_create() */
static int CX, CY, RING_R, SPOKE_MAX, DOT_R;

static int16_t isin(int deg) { return lv_trigo_sin((int16_t)deg); }
static int16_t icos(int deg) { return lv_trigo_sin((int16_t)(deg + 90)); }

static lv_color_t kind_color(const char *kind)
{
    if (strcmp(kind, "frust_spike") == 0) return COL_FRUST;
    if (strcmp(kind, "positive") == 0) return COL_ENG;
    if (strcmp(kind, "disengagement") == 0) return lv_color_hex(0x4a90e2);
    if (strcmp(kind, "verbal") == 0) return lv_color_hex(0xf2a541);
    return lv_color_hex(0xffffff); /* bookmark / unknown */
}

static lv_obj_t *mk_spoke(lv_obj_t *parent, lv_color_t c, lv_point_precise_t *pts)
{
    lv_obj_t *ln = lv_line_create(parent);
    lv_obj_set_style_line_width(ln, RING_R / 12 + 3, 0);
    lv_obj_set_style_line_color(ln, c, 0);
    lv_obj_set_style_line_rounded(ln, true, 0);
    lv_obj_set_pos(ln, 0, 0);
    pts[0].x = CX; pts[0].y = CY;
    pts[1].x = CX; pts[1].y = CY;
    lv_line_set_points(ln, pts, 2);
    return ln;
}

static lv_obj_t *mk_label(lv_obj_t *parent, lv_color_t c, lv_align_t align, int x, int y)
{
    lv_obj_t *l = lv_label_create(parent);
    lv_obj_set_style_text_color(l, c, 0);
    lv_label_set_text(l, "");
    lv_obj_align(l, align, x, y);
    return l;
}

static void set_spoke(lv_obj_t *ln, lv_point_precise_t *pts, int deg, float val)
{
    if (val < 0) val = 0;
    if (val > 1) val = 1;
    int len = RING_R / 8 + (int)(val * SPOKE_MAX);
    pts[0].x = CX;
    pts[0].y = CY;
    pts[1].x = CX + ((int32_t)icos(deg) * len) / LV_TRIGO_SIN_MAX;
    pts[1].y = CY + ((int32_t)isin(deg) * len) / LV_TRIGO_SIN_MAX;
    lv_line_set_points(ln, pts, 2);
}

/* Fires on the LVGL task ~10 Hz: render whatever the net thread has buffered. */
static void net_tick_cb(lv_timer_t *t)
{
    (void)t;
    net_client_apply_pending();
}

playlens_ui_t *ui_radial_create(void)
{
    memset(&s_ui, 0, sizeof(s_ui));
    lv_obj_t *scr = lv_scr_act();
    s_ui.screen = scr;

    int W = lv_obj_get_width(scr);
    int H = lv_obj_get_height(scr);
    if (W <= 0) W = 320;
    if (H <= 0) H = 480;
    CX = W / 2;
    CY = H / 2;
    int rad = (W < H ? W : H) / 2;
    RING_R = rad - 14;
    SPOKE_MAX = (RING_R * 62) / 100;
    DOT_R = rad / 22;
    if (DOT_R < 5) DOT_R = 5;
    int lblr = (RING_R * 82) / 100;

    lv_obj_set_style_bg_color(scr, COL_BG, 0);
    lv_obj_set_style_bg_opa(scr, LV_OPA_COVER, 0);
    lv_obj_clear_flag(scr, LV_OBJ_FLAG_SCROLLABLE);

    /* outer ring */
    lv_obj_t *ring = lv_obj_create(scr);
    lv_obj_set_size(ring, RING_R * 2, RING_R * 2);
    lv_obj_center(ring);
    lv_obj_set_style_radius(ring, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_opa(ring, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_color(ring, COL_RING, 0);
    lv_obj_set_style_border_width(ring, 3, 0);
    lv_obj_clear_flag(ring, LV_OBJ_FLAG_SCROLLABLE);
    s_ui.ring = ring;

    /* affect spokes (eng up, joy lower-right, frust lower-left) */
    s_ui.line_eng = mk_spoke(scr, COL_ENG, s_eng_pts);
    s_ui.line_joy = mk_spoke(scr, COL_JOY, s_joy_pts);
    s_ui.line_frust = mk_spoke(scr, COL_FRUST, s_frust_pts);

    s_ui.lbl_eng = mk_label(scr, COL_ENG, LV_ALIGN_CENTER, 0, -lblr);
    s_ui.lbl_joy = mk_label(scr, COL_JOY, LV_ALIGN_CENTER,
                            ((int32_t)icos(30) * lblr) / LV_TRIGO_SIN_MAX,
                            ((int32_t)isin(30) * lblr) / LV_TRIGO_SIN_MAX);
    s_ui.lbl_frust = mk_label(scr, COL_FRUST, LV_ALIGN_CENTER,
                              ((int32_t)icos(150) * lblr) / LV_TRIGO_SIN_MAX,
                              ((int32_t)isin(150) * lblr) / LV_TRIGO_SIN_MAX);

    /* center hub (tap target) */
    lv_obj_t *hub = lv_obj_create(scr);
    lv_obj_set_size(hub, RING_R, RING_R);
    lv_obj_center(hub);
    lv_obj_set_style_radius(hub, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_color(hub, lv_color_hex(0x0d0d16), 0);
    lv_obj_set_style_border_width(hub, 0, 0);
    lv_obj_clear_flag(hub, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_flag(hub, LV_OBJ_FLAG_CLICKABLE);
    s_ui.hub = hub;

    s_ui.lbl_count = mk_label(scr, COL_TEXT, LV_ALIGN_CENTER, 0, -(RING_R * 10) / 100);
    lv_label_set_text(s_ui.lbl_count, "0 moments");

    s_ui.lbl_headline = lv_label_create(scr);
    lv_obj_set_style_text_color(s_ui.lbl_headline, COL_DIM, 0);
    lv_obj_set_width(s_ui.lbl_headline, (RING_R * 130) / 100);
    lv_label_set_long_mode(s_ui.lbl_headline, LV_LABEL_LONG_WRAP);
    lv_obj_set_style_text_align(s_ui.lbl_headline, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_align(s_ui.lbl_headline, LV_ALIGN_CENTER, 0, (RING_R * 14) / 100);
    lv_label_set_text(s_ui.lbl_headline, "watching the player");

    /* bottom transcript */
    s_ui.lbl_transcript = lv_label_create(scr);
    lv_obj_set_style_text_color(s_ui.lbl_transcript, COL_TEXT, 0);
    lv_obj_set_width(s_ui.lbl_transcript, (W * 85) / 100);
    lv_label_set_long_mode(s_ui.lbl_transcript, LV_LABEL_LONG_WRAP);
    lv_obj_set_style_text_align(s_ui.lbl_transcript, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_align(s_ui.lbl_transcript, LV_ALIGN_BOTTOM_MID, 0, -(H * 5) / 100);
    lv_label_set_text(s_ui.lbl_transcript, "");

    /* status (top) */
    s_ui.lbl_status = mk_label(scr, COL_DIM, LV_ALIGN_TOP_MID, 0, (H * 3) / 100);
    lv_label_set_text(s_ui.lbl_status, "connecting");

    /* export overlay (hidden) */
    lv_obj_t *ov = lv_obj_create(scr);
    lv_obj_set_size(ov, W, H);
    lv_obj_center(ov);
    lv_obj_set_style_bg_color(ov, lv_color_hex(0x000000), 0);
    lv_obj_set_style_bg_opa(ov, LV_OPA_70, 0);
    lv_obj_set_style_border_width(ov, 0, 0);
    lv_obj_clear_flag(ov, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_flag(ov, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_flag(ov, LV_OBJ_FLAG_HIDDEN);
    s_ui.export_overlay = ov;

    s_ui.lbl_export = lv_label_create(ov);
    lv_obj_set_style_text_color(s_ui.lbl_export, COL_TEXT, 0);
    lv_obj_set_style_text_align(s_ui.lbl_export, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_center(s_ui.lbl_export);
    lv_label_set_text(s_ui.lbl_export, "Export to Linear?");

    strncpy(s_ui.default_headline, "watching the player", sizeof(s_ui.default_headline) - 1);

    /* Pull network state into the UI on the LVGL task, decoupled from the net thread. */
    lv_timer_create(net_tick_cb, 100, NULL);
    return &s_ui;
}

playlens_ui_t *ui_get(void)
{
    return &s_ui;
}

void ui_set_affect(float eng, float frust, float joy)
{
    set_spoke(s_ui.line_eng, s_eng_pts, -90, eng);
    set_spoke(s_ui.line_joy, s_joy_pts, 30, joy);
    set_spoke(s_ui.line_frust, s_frust_pts, 150, frust);
    lv_label_set_text_fmt(s_ui.lbl_eng, "ENG %d", (int)(eng * 100));
    lv_label_set_text_fmt(s_ui.lbl_joy, "JOY %d", (int)(joy * 100));
    lv_label_set_text_fmt(s_ui.lbl_frust, "FRUST %d", (int)(frust * 100));
}

void ui_add_moment(const char *id, const char *kind, float angle_deg,
                   const char *headline, const char *transcript)
{
    s_ui.moment_count++;
    lv_label_set_text_fmt(s_ui.lbl_count, "%d moments", s_ui.moment_count);
    if (headline && headline[0]) {
        lv_label_set_text(s_ui.lbl_headline, headline);
        strncpy(s_ui.default_headline, headline, sizeof(s_ui.default_headline) - 1);
        s_ui.default_headline[sizeof(s_ui.default_headline) - 1] = '\0';
    }

    if (s_ui.dot_count >= PLAYLENS_MAX_DOTS) {
        return;
    }
    int idx = s_ui.dot_count++;
    int deg = (int)angle_deg - 90; /* 0deg = top, clockwise */
    int ox = ((int32_t)icos(deg) * RING_R) / LV_TRIGO_SIN_MAX;
    int oy = ((int32_t)isin(deg) * RING_R) / LV_TRIGO_SIN_MAX;

    lv_obj_t *dot = lv_obj_create(s_ui.screen);
    lv_obj_set_size(dot, DOT_R * 2, DOT_R * 2);
    lv_obj_set_style_radius(dot, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_color(dot, kind_color(kind), 0);
    lv_obj_set_style_border_width(dot, 0, 0);
    lv_obj_clear_flag(dot, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_align(dot, LV_ALIGN_CENTER, ox, oy);

    s_ui.dots[idx] = dot;
    strncpy(s_ui.dot_id[idx], id ? id : "", sizeof(s_ui.dot_id[idx]) - 1);
    strncpy(s_ui.dot_headline[idx], headline ? headline : "", sizeof(s_ui.dot_headline[idx]) - 1);
    strncpy(s_ui.dot_transcript[idx], transcript ? transcript : "", sizeof(s_ui.dot_transcript[idx]) - 1);
    touch_attach_dot(dot, idx);
}

void ui_set_transcript(const char *text)
{
    lv_label_set_text(s_ui.lbl_transcript, text ? text : "");
}

void ui_set_status(const char *mode)
{
    bool offline = (strcmp(mode, "offline") == 0);
    lv_obj_set_style_text_color(s_ui.lbl_status, offline ? COL_FRUST : COL_ENG, 0);
    lv_label_set_text(s_ui.lbl_status, mode);
}

void ui_show_export_result(bool ok, int count)
{
    lv_obj_add_flag(s_ui.export_overlay, LV_OBJ_FLAG_HIDDEN);
    if (ok) {
        lv_label_set_text_fmt(s_ui.lbl_headline, "Exported %d to Linear", count);
    } else {
        lv_label_set_text(s_ui.lbl_headline, "Export failed");
    }
}
