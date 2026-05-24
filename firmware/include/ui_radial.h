/* Round-AMOLED radial HUD (466x466). All ui_* updaters must be called with the
 * LVGL lock held (lv_vendor_disp_lock/unlock) — the net thread wraps them; touch
 * callbacks already run under the lock. */
#ifndef PLAYLENS_UI_RADIAL_H
#define PLAYLENS_UI_RADIAL_H

#include "lvgl.h"

#define PLAYLENS_MAX_DOTS 32

typedef struct {
    lv_obj_t *screen;
    lv_obj_t *ring;
    lv_obj_t *line_eng, *line_frust, *line_joy;
    lv_obj_t *lbl_eng, *lbl_frust, *lbl_joy;
    lv_obj_t *hub;          /* center circle: tap = bookmark, long-press = export */
    lv_obj_t *lbl_count;
    lv_obj_t *lbl_headline;
    lv_obj_t *lbl_transcript;
    lv_obj_t *lbl_status;
    lv_obj_t *export_overlay;
    lv_obj_t *lbl_export;

    lv_obj_t *dots[PLAYLENS_MAX_DOTS];
    char dot_id[PLAYLENS_MAX_DOTS][16];
    char dot_headline[PLAYLENS_MAX_DOTS][48];
    char dot_transcript[PLAYLENS_MAX_DOTS][96];
    int dot_count;

    int moment_count;
    char default_headline[48];
} playlens_ui_t;

/* Build the HUD on the active screen. Caller must hold the LVGL lock. */
playlens_ui_t *ui_radial_create(void);
playlens_ui_t *ui_get(void);

void ui_set_affect(float eng, float frust, float joy);
void ui_add_moment(const char *id, const char *kind, float angle_deg,
                   const char *headline, const char *transcript);
void ui_set_transcript(const char *text);
void ui_set_status(const char *mode);
void ui_show_export_result(bool ok, int count);

/* Touch wiring (touch.c). Caller holds the LVGL lock. */
void touch_register(playlens_ui_t *ui);
/* Attach the tap-to-expand handler to a freshly created moment dot. */
void touch_attach_dot(lv_obj_t *dot, int idx);

#endif /* PLAYLENS_UI_RADIAL_H */
