// Copy to pager_config.h (git-ignored) and fill in. The built .bin contains these values.
#pragma once

#define PAGER_WIFI_SSID          "your-hotspot"
#define PAGER_WIFI_PASSWORD      "your-password"
// Laptop's mDNS name without ".local" (macOS: System Settings > General > Sharing > Local hostname).
#define PAGER_SERVER_HOST        "your-macbook"
// Used when the mDNS lookup fails.
#define PAGER_SERVER_FALLBACK_IP "172.20.10.2"
#define PAGER_SERVER_PORT        8000
// Default fallback menu id: classic-burger, tomato-burger, the-works, veggie, plain-burger.
#define PAGER_ITEM               "classic-burger"
