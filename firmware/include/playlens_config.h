/* PlayLens firmware build-time config — EDIT THESE, then rebuild + reflash.
 * Don't fight device pairing during a hackathon: #define and recompile. */
#ifndef PLAYLENS_CONFIG_H
#define PLAYLENS_CONFIG_H

#define PLAYLENS_WIFI_SSID    "HackStorm-Wifi"
#define PLAYLENS_WIFI_PASS    "changeme"

/* Mac's IP on the venue network: `ipconfig getifaddr en0`.
 * Port is the laptop service TCP_PORT (raw JSON-lines transport for the board). */
#define PLAYLENS_LAPTOP_IP    "192.168.1.42"
#define PLAYLENS_LAPTOP_PORT  8766

#endif /* PLAYLENS_CONFIG_H */
