/**
 * @file net_client.c
 * @brief TCP newline-JSON client to the PlayLens laptop service.
 *
 * Background thread: connect -> read lines -> dispatch to the HUD -> reconnect.
 * UI updates take the LVGL lock; outbound writes take a small send mutex.
 */
#include <string.h>
#include <stdio.h>

#include "tuya_cloud_types.h"
#include "tal_api.h"

#include "tuya_transporter.h"
#include "cJSON.h"

#include "lv_vendor.h"

#include "playlens_config.h"
#include "ui_radial.h"
#include "net_client.h"

#define RX_BUF_SZ 2048
#define LINE_SZ   1024

static THREAD_HANDLE s_thread = NULL;
static tuya_transporter_t s_tp = NULL;
static MUTEX_HANDLE s_send_lock = NULL;
static volatile BOOL_T s_connected = FALSE;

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

static void dispatch_line(const char *line)
{
    cJSON *root = cJSON_Parse(line);
    if (root == NULL) {
        return;
    }
    const char *type = jstr(root, "type", "");

    if (strcmp(type, "affect") == 0) {
        float e = jnum(root, "eng", 0), f = jnum(root, "frust", 0), j = jnum(root, "joy", 0);
        lv_vendor_disp_lock();
        ui_set_affect(e, f, j);
        lv_vendor_disp_unlock();
    } else if (strcmp(type, "moment") == 0) {
        lv_vendor_disp_lock();
        ui_add_moment(jstr(root, "id", ""), jstr(root, "kind", ""),
                      jnum(root, "angle_deg", 0),
                      jstr(root, "headline", ""), jstr(root, "transcript", ""));
        lv_vendor_disp_unlock();
    } else if (strcmp(type, "transcript") == 0) {
        lv_vendor_disp_lock();
        ui_set_transcript(jstr(root, "text", ""));
        lv_vendor_disp_unlock();
    } else if (strcmp(type, "export_result") == 0) {
        lv_vendor_disp_lock();
        ui_show_export_result(cJSON_IsTrue(cJSON_GetObjectItem(root, "ok")),
                              (int)jnum(root, "count", 0));
        lv_vendor_disp_unlock();
    } else if (strcmp(type, "status") == 0) {
        lv_vendor_disp_lock();
        ui_set_status(jstr(root, "mode", ""));
        lv_vendor_disp_unlock();
    }

    cJSON_Delete(root);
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
            *line_len = 0; /* overflow: drop the runaway line */
        }
    }
}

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
        lv_vendor_disp_lock();
        ui_set_status("live");
        lv_vendor_disp_unlock();
        PR_NOTICE("PlayLens: connected");

        while (1) {
            /* poll first so a read timeout isn't mistaken for a disconnect */
            if (tuya_transporter_poll_read(s_tp, 1000) != OPRT_OK) {
                continue;
            }
            int n = tuya_transporter_read(s_tp, rx, sizeof(rx), 1000);
            if (n > 0) {
                feed_rx(rx, n, line, &line_len);
            } else {
                PR_WARN("PlayLens: read returned %d, reconnecting", n);
                break;
            }
        }

        s_connected = FALSE;
        lv_vendor_disp_lock();
        ui_set_status("offline");
        lv_vendor_disp_unlock();
        tuya_transporter_close(s_tp);
        tuya_transporter_destroy(s_tp);
        s_tp = NULL;
        tal_system_sleep(1500);
    }
}

void net_client_start(void)
{
    tal_mutex_create_init(&s_send_lock);

    THREAD_CFG_T thrd_param;
    memset(&thrd_param, 0, sizeof(THREAD_CFG_T));
    thrd_param.stackDepth = 1024 * 8;
    thrd_param.priority = THREAD_PRIO_1;
    thrd_param.thrdname = "playlens_net";
    tal_thread_create_and_start(&s_thread, NULL, NULL, net_thread, NULL, &thrd_param);
}
