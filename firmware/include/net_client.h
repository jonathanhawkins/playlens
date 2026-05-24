/* TCP JSON-lines client to the PlayLens laptop service. */
#ifndef PLAYLENS_NET_CLIENT_H
#define PLAYLENS_NET_CLIENT_H

#include "tuya_cloud_types.h"

/* Spawn the background thread: waits for Wi-Fi, connects to the laptop,
 * reads newline-delimited JSON into shared state, and auto-reconnects. */
void net_client_start(void);

/* Render the latest received state into the UI. MUST be called from the LVGL
 * task (an lv_timer) — the net thread never touches LVGL, so the socket always
 * drains fast and the lwip receive queue never backs up. */
void net_client_apply_pending(void);

/* Outbound (thread-safe). Appends a trailing newline. */
OPERATE_RET net_client_send_json(const char *json);

/* Convenience wrappers for the touch handlers. */
void net_client_send_bookmark(void);
void net_client_send_moment_tap(const char *id);
void net_client_send_export_request(void);

#endif /* PLAYLENS_NET_CLIENT_H */
