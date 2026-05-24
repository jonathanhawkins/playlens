/* TCP JSON-lines client to the PlayLens laptop service. */
#ifndef PLAYLENS_NET_CLIENT_H
#define PLAYLENS_NET_CLIENT_H

#include "tuya_cloud_types.h"

/* Spawn the background thread: waits for Wi-Fi, connects to the laptop,
 * reads newline-delimited JSON, dispatches to the UI, and auto-reconnects. */
void net_client_start(void);

/* Outbound (thread-safe). Appends a trailing newline. */
OPERATE_RET net_client_send_json(const char *json);

/* Convenience wrappers for the touch handlers. */
void net_client_send_bookmark(void);
void net_client_send_moment_tap(const char *id);
void net_client_send_export_request(void);

#endif /* PLAYLENS_NET_CLIENT_H */
