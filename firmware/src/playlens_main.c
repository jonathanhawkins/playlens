/**
 * @file playlens_main.c
 * @brief PlayLens firmware entry point: boot, LVGL HUD, Wi-Fi, net client.
 */
#include <string.h>

#include "tuya_cloud_types.h"
#include "tal_api.h"
#include "tkl_output.h"
#include "tkl_system.h"

#include "lvgl.h"
#include "lv_vendor.h"
#include "board_com_api.h"

#include "netmgr.h"
#include "netconn_wifi.h"

#include "playlens_config.h"
#include "ui_radial.h"
#include "net_client.h"

static void wifi_connect(void)
{
#if defined(ENABLE_LIBLWIP) && (ENABLE_LIBLWIP == 1)
    TUYA_LwIP_Init();
#endif
    netmgr_init(NETCONN_WIFI);

    netconn_wifi_info_t wifi;
    memset(&wifi, 0, sizeof(wifi));
    strncpy(wifi.ssid, PLAYLENS_WIFI_SSID, WIFI_SSID_LEN);
    strncpy(wifi.pswd, PLAYLENS_WIFI_PASS, WIFI_PASSWD_LEN);
    netmgr_conn_set(NETCONN_WIFI, NETCONN_CMD_SSID_PSWD, &wifi);
    PR_NOTICE("PlayLens: Wi-Fi connecting to \"%s\"", PLAYLENS_WIFI_SSID);
}

void user_main(void)
{
    tal_log_init(TAL_LOG_LEVEL_DEBUG, 4096, (TAL_LOG_OUTPUT_CB)tkl_log_output);
    PR_NOTICE("PlayLens firmware booting");

    /* Core services the network manager depends on: KV store (it persists the AP
     * record), software timer (reconnect), work queue. Skipping these is what
     * caused netmgr's "registAP crash" on the first flash. */
    tal_kv_init(&(tal_kv_cfg_t){.seed = "vmlkasdh93dlvlcy", .key = "dflfuap134ddlduq"});
    tal_sw_timer_init();
    tal_workq_init();

    board_register_hardware();
    lv_vendor_init(DISPLAY_NAME);

    lv_vendor_disp_lock();
    playlens_ui_t *ui = ui_radial_create();
    touch_register(ui);
    lv_vendor_disp_unlock();

    lv_vendor_start(5, 1024 * 8);

    wifi_connect();
    net_client_start();
}

#if OPERATING_SYSTEM == SYSTEM_LINUX
void main(int argc, char *argv[])
{
    (void)argc;
    (void)argv;
    user_main();
    while (1) {
        tal_system_sleep(500);
    }
}
#else
static THREAD_HANDLE ty_app_thread = NULL;

static void tuya_app_thread(void *arg)
{
    (void)arg;
    user_main();
    tal_thread_delete(ty_app_thread);
    ty_app_thread = NULL;
}

void tuya_app_main(void)
{
    THREAD_CFG_T thrd_param;
    memset(&thrd_param, 0, sizeof(THREAD_CFG_T));
    thrd_param.stackDepth = 1024 * 8;
    thrd_param.priority = THREAD_PRIO_1;
    thrd_param.thrdname = "playlens_main";
    tal_thread_create_and_start(&ty_app_thread, NULL, NULL, tuya_app_thread, NULL, &thrd_param);
}
#endif
