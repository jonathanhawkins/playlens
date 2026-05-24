/**
 * @file touch.c
 * @brief Touch gestures for the PlayLens HUD.
 *
 *   center hub  short-tap   -> bookmark the current moment
 *   center hub  long-press  -> show "Export to Linear?" overlay
 *   overlay     tap         -> confirm export
 *   moment dot  tap         -> expand its headline/transcript in the center (4s)
 *
 * Event callbacks run inside lv_timer_handler, i.e. with the LVGL lock held.
 */
#include <stdint.h>

#include "lvgl.h"
#include "ui_radial.h"
#include "net_client.h"

static playlens_ui_t *s_ui_ref = NULL;

static void revert_cb(lv_timer_t *t)
{
    (void)t;
    if (s_ui_ref == NULL) {
        return;
    }
    lv_label_set_text_fmt(s_ui_ref->lbl_count, "%d moments", s_ui_ref->moment_count);
    lv_label_set_text(s_ui_ref->lbl_headline, s_ui_ref->default_headline);
}

static void hub_short_cb(lv_event_t *e)
{
    (void)e;
    net_client_send_bookmark();
}

static void hub_long_cb(lv_event_t *e)
{
    (void)e;
    if (s_ui_ref == NULL) {
        return;
    }
    lv_label_set_text_fmt(s_ui_ref->lbl_export,
                          "Export %d moments\nto Linear?\n\n(tap to confirm)",
                          s_ui_ref->moment_count);
    lv_obj_clear_flag(s_ui_ref->export_overlay, LV_OBJ_FLAG_HIDDEN);
}

static void overlay_clicked_cb(lv_event_t *e)
{
    (void)e;
    if (s_ui_ref == NULL) {
        return;
    }
    net_client_send_export_request();
    lv_obj_add_flag(s_ui_ref->export_overlay, LV_OBJ_FLAG_HIDDEN);
    lv_label_set_text(s_ui_ref->lbl_headline, "Exporting...");
}

static void dot_clicked_cb(lv_event_t *e)
{
    int idx = (int)(intptr_t)lv_event_get_user_data(e);
    if (s_ui_ref == NULL || idx < 0 || idx >= s_ui_ref->dot_count) {
        return;
    }
    lv_label_set_text(s_ui_ref->lbl_count, s_ui_ref->dot_headline[idx]);
    lv_label_set_text(s_ui_ref->lbl_headline, s_ui_ref->dot_transcript[idx]);
    net_client_send_moment_tap(s_ui_ref->dot_id[idx]);

    lv_timer_t *t = lv_timer_create(revert_cb, 4000, NULL);
    lv_timer_set_repeat_count(t, 1);
}

void touch_register(playlens_ui_t *ui)
{
    s_ui_ref = ui;
    /* SHORT_CLICKED (not CLICKED) so a long-press doesn't also fire bookmark */
    lv_obj_add_event_cb(ui->hub, hub_short_cb, LV_EVENT_SHORT_CLICKED, NULL);
    lv_obj_add_event_cb(ui->hub, hub_long_cb, LV_EVENT_LONG_PRESSED, NULL);
    lv_obj_add_event_cb(ui->export_overlay, overlay_clicked_cb, LV_EVENT_CLICKED, NULL);
}

void touch_attach_dot(lv_obj_t *dot, int idx)
{
    lv_obj_add_event_cb(dot, dot_clicked_cb, LV_EVENT_CLICKED, (void *)(intptr_t)idx);
}
