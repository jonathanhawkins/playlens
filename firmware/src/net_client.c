/**
 * @file net_client.c
 * @brief TCP newline-JSON client to the PlayLens laptop service.
 *
 * Key design: the socket-draining thread NEVER touches LVGL. It parses incoming
 * JSON into shared state under a fast mutex. A separate LVGL timer
 * (net_client_apply_pending, run from the LVGL task) renders the latest state.
 * This decouples network draining from the slow SPI display flush, so the lwip
 * receive queue never backs up (which previously stalled the TCP connection).
 * Affect frames coalesce: only the most recent is rendered per tick.
 */
#include <string.h>
#include <stdio.h>

#include "tuya_cloud_types.h"
#include "tal_api.h"
#include "tal_wifi.h"

#include "tuya_transporter.h"
#include "cJSON.h"

#include "playlens_config.h"
#include "ui_radial.h"
#include "net_client.h"

#define RX_BUF_SZ 2048
#define LINE_SZ   1024
#define PM_MAX    24

static THREAD_HANDLE s_thread = NULL;
static tuya_transporter_t s_tp = NULL;
static MUTEX_HANDLE s_send_lock = NULL;
static volatile BOOL_T s_connected = FALSE;

/* ---- shared UI state: produced by the net thread, consumed by the LVGL timer ---- */
static MUTEX_HANDLE s_state_lock = NULL;

static volatile BOOL_T s_aff_dirty = FALSE;
static float s_aff_e, s_aff_f, s_aff_j;

static char s_tr[128];
static volatile BOOL_T s_tr_dirty = FALSE;

static char s_status_buf[16];
static volatile BOOL_T s_status_dirty = FALSE;

static volatile BOOL_T s_export_dirty = FALSE;
static BOOL_T s_export_ok;
static int s_export_count;

typedef struct {
    char id[16];
    char kind[20];
    char headline[48];
    char transcript[96];
    float angle;
} pmoment_t;
static pmoment_t s_pm[PM_MAX];
static int s_pm_head = 0, s_pm_tail = 0;  /* ring buffer; head==tail => empty */

static float jnum(cJSON *o, const char *k, float dflt)
{
    cJSON *i = cJSON_GetObjectItem(o, k);
    return cJSON_IsNumber(i) ? (float)i->valuedouble : dflt;
}

static const char *jstr(cJSON *o, const char *k, const char *dflt)
{
    cJSON *i = cJSON_GetObjectItem(o, k);
    return (cJSON_IsString(i) && i->valuestring) ? i->valuestring : dflt;
}

static void set_status(const char *mode)
{
    if (s_state_lock == NULL) {
        return;
    }
    tal_mutex_lock(s_state_lock);
    strncpy(s_status_buf, mode, sizeof(s_status_buf) - 1);
    s_status_buf[sizeof(s_status_buf) - 1] = '\0';
    s_status_dirty = TRUE;
    tal_mutex_unlock(s_state_lock);
}

/* Parse one JSON line into shared state. Runs on the net thread; never touches LVGL. */
static void dispatch_line(const char *line)
{
    cJSON *root = cJSON_Parse(line);
    if (root == NULL) {
        return;
    }
    const char *type = jstr(root, "type", "");

    tal_mutex_lock(s_state_lock);
    if (strcmp(type, "affect") == 0) {
        s_aff_e = jnum(root, "eng", 0);
        s_aff_f = jnum(root, "frust", 0);
        s_aff_j = jnum(root, "joy", 0);
        s_aff_dirty = TRUE;  /* coalesce: latest wins */
    } else if (strcmp(type, "moment") == 0) {
        int nxt = (s_pm_tail + 1) % PM_MAX;
        if (nxt != s_pm_head) {  /* drop if queue full */
            pmoment_t *m = &s_pm[s_pm_tail];
            strncpy(m->id, jstr(root, "id", ""), sizeof(m->id) - 1);
            m->id[sizeof(m->id) - 1] = '\0';
            strncpy(m->kind, jstr(root, "kind", ""), sizeof(m->kind) - 1);
            m->kind[sizeof(m->kind) - 1] = '\0';
            strncpy(m->headline, jstr(root, "headline", ""), sizeof(m->headline) - 1);
            m->headline[sizeof(m->headline) - 1] = '\0';
            strncpy(m->transcript, jstr(root, "transcript", ""), sizeof(m->transcript) - 1);
            m->transcript[sizeof(m->transcript) - 1] = '\0';
            m->angle = jnum(root, "angle_deg", 0);
            s_pm_tail = nxt;
        }
    } else if (strcmp(type, "transcript") == 0) {
        strncpy(s_tr, jstr(root, "text", ""), sizeof(s_tr) - 1);
        s_tr[sizeof(s_tr) - 1] = '\0';
        s_tr_dirty = TRUE;
    } else if (strcmp(type, "status") == 0) {
        strncpy(s_status_buf, jstr(root, "mode", ""), sizeof(s_status_buf) - 1);
        s_status_buf[sizeof(s_status_buf) - 1] = '\0';
        s_status_dirty = TRUE;
    } else if (strcmp(type, "export_result") == 0) {
        s_export_ok = cJSON_IsTrue(cJSON_GetObjectItem(root, "ok"));
        s_export_count = (int)jnum(root, "count", 0);
        s_export_dirty = TRUE;
    }
    tal_mutex_unlock(s_state_lock);

    cJSON_Delete(root);
}

/* Render pending state. MUST be called from the LVGL task (e.g. an lv_timer). */
void net_client_apply_pending(void)
{
    if (s_state_lock == NULL) {
        return;
    }

    BOOL_T aff_d, tr_d, st_d, ex_d;
    BOOL_T ex_ok = FALSE;
    float e = 0, f = 0, j = 0;
    int ex_c = 0;
    char tr[128], st[16];
    pmoment_t local_m[PM_MAX];
    int nm = 0;

    tal_mutex_lock(s_state_lock);
    aff_d = s_aff_dirty; e = s_aff_e; f = s_aff_f; j = s_aff_j; s_aff_dirty = FALSE;
    tr_d = s_tr_dirty;
    if (tr_d) { strncpy(tr, s_tr, sizeof(tr)); tr[sizeof(tr) - 1] = '\0'; }
    s_tr_dirty = FALSE;
    st_d = s_status_dirty;
    if (st_d) { strncpy(st, s_status_buf, sizeof(st)); st[sizeof(st) - 1] = '\0'; }
    s_status_dirty = FALSE;
    ex_d = s_export_dirty; ex_ok = s_export_ok; ex_c = s_export_count; s_export_dirty = FALSE;
    while (s_pm_head != s_pm_tail && nm < PM_MAX) {
        local_m[nm++] = s_pm[s_pm_head];
        s_pm_head = (s_pm_head + 1) % PM_MAX;
    }
    tal_mutex_unlock(s_state_lock);

    if (aff_d) {
        ui_set_affect(e, f, j);
    }
    for (int i = 0; i < nm; i++) {
        ui_add_moment(local_m[i].id, local_m[i].kind, local_m[i].angle,
                      local_m[i].headline, local_m[i].transcript);
    }
    if (tr_d) {
        ui_set_transcript(tr);
    }
    if (st_d) {
        ui_set_status(st);
    }
    if (ex_d) {
        ui_show_export_result(ex_ok, ex_c);
    }
}

/* ---- outbound (touch events) ---- */
OPERATE_RET net_client_send_json(const char *json)
{
    if (!s_connected || s_tp == NULL || json == NULL) {
        return OPRT_COM_ERROR;
    }
    char buf[160];
    int n = snprintf(buf, sizeof(buf), "%s\n", json);
    if (n <= 0 || n >= (int)sizeof(buf)) {
        return OPRT_INVALID_PARM;
    }
    tal_mutex_lock(s_send_lock);
    OPERATE_RET rt = tuya_transporter_write(s_tp, (uint8_t *)buf, n, 2000);
    tal_mutex_unlock(s_send_lock);
    return rt < 0 ? rt : OPRT_OK;
}

void net_client_send_bookmark(void)
{
    net_client_send_json("{\"type\":\"bookmark\"}");
}

void net_client_send_export_request(void)
{
    net_client_send_json("{\"type\":\"export_request\"}");
}

void net_client_send_moment_tap(const char *id)
{
    char buf[96];
    snprintf(buf, sizeof(buf), "{\"type\":\"moment_tap\",\"id\":\"%s\"}", id ? id : "");
    net_client_send_json(buf);
}

static void feed_rx(const uint8_t *data, int n, char *line, int *line_len)
{
    for (int i = 0; i < n; i++) {
        char c = (char)data[i];
        if (c == '\n') {
            line[*line_len] = '\0';
            if (*line_len > 0) {
                dispatch_line(line);
            }
            *line_len = 0;
        } else if (*line_len < LINE_SZ - 1) {
            line[(*line_len)++] = c;
        } else {
            *line_len = 0;  /* overflow: drop the runaway line */
        }
    }
}

static void net_thread(void *arg)
{
    (void)arg;
    uint8_t rx[RX_BUF_SZ];
    char line[LINE_SZ];
    int line_len = 0;

    while (1) {
        s_tp = tuya_transporter_create(TRANSPORT_TYPE_TCP, NULL);
        if (s_tp == NULL) {
            tal_system_sleep(1000);
            continue;
        }

        NW_IP_S sta_ip;
        memset(&sta_ip, 0, sizeof(NW_IP_S));
        if (tal_wifi_get_ip(WF_STATION, &sta_ip) == OPRT_OK) {
            PR_NOTICE("PlayLens: board ip=%s gw=%s", sta_ip.ip, sta_ip.gw);
        }

        PR_NOTICE("PlayLens: connecting tcp %s:%d", PLAYLENS_LAPTOP_IP, PLAYLENS_LAPTOP_PORT);
        OPERATE_RET rt = tuya_transporter_connect(s_tp, PLAYLENS_LAPTOP_IP, PLAYLENS_LAPTOP_PORT, 5000);
        if (rt != OPRT_OK) {
            PR_WARN("PlayLens: connect failed (%d), retry", rt);
            tuya_transporter_close(s_tp);
            tuya_transporter_destroy(s_tp);
            s_tp = NULL;
            tal_system_sleep(2000);
            continue;
        }

        s_connected = TRUE;
        line_len = 0;
        set_status("live");
        PR_NOTICE("PlayLens: connected");

        while (1) {
            /* read() internally selects (blocks up to the timeout) then recv()s:
             *   >0                     = bytes read
             *   OPRT_RESOURCE_NOT_READY = idle timeout (no data) -> just loop
             *   0 / other negative      = peer closed or error    -> reconnect
             * (Don't call poll_read directly: it returns >0 when ready / 0 on
             * timeout, NOT OPRT_OK — misreading that meant we never read.) */
            int n = tuya_transporter_read(s_tp, rx, sizeof(rx), 500);
            if (n > 0) {
                feed_rx(rx, n, line, &line_len);
            } else if (n == OPRT_RESOURCE_NOT_READY) {
                continue;
            } else {
                PR_WARN("PlayLens: read returned %d, reconnecting", n);
                break;
            }
        }

        s_connected = FALSE;
        set_status("offline");
        tuya_transporter_close(s_tp);
        tuya_transporter_destroy(s_tp);
        s_tp = NULL;
        tal_system_sleep(1500);
    }
}

void net_client_start(void)
{
    tal_mutex_create_init(&s_send_lock);
    tal_mutex_create_init(&s_state_lock);

    THREAD_CFG_T thrd_param;
    memset(&thrd_param, 0, sizeof(THREAD_CFG_T));
    thrd_param.stackDepth = 1024 * 8;
    thrd_param.priority = THREAD_PRIO_1;
    thrd_param.thrdname = "playlens_net";
    tal_thread_create_and_start(&s_thread, NULL, NULL, net_thread, NULL, &thrd_param);
}
