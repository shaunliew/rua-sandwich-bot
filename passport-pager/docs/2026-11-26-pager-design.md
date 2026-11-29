# Passport pager: design

Status: approved scope from Shaun (2026-11-26): keep it minimal.
API and menu ids come from `docs/PLAN.md` ("Order API"); that file wins on conflict.

## Why

The FoloToy AI Passport becomes a food-court buzzer for the sandwich robot: press OK to
order, wait, and it buzzes when the arm has finished. A demo extra; the phone order page
stays the main path, and the robot does not depend on the passport.

## What it does

```
HOME      "Joining Wi-Fi..." until connected, then "Order a <sandwich>"  OK: order -> SENDING
SENDING   "Sending..."                       ok -> WAITING, fail -> HOME with "Couldn't send"
WAITING   order id + "Queued" / "Making..."  polls GET every 2 s
READY     "Your sandwich is ready!"          beep every ~1 s + screen flashing, until OK -> HOME
```

- One sandwich only, set in config (default `classic-burger`, shown as "Classic Burger"). No names, no menu list.
- **Back:** long-press OK returns to HOME from every screen (in WAITING it forgets the order).
  This matches how the stock firmware exits a page.
- **Offline:** 3 failed polls in a row (~6 s) shows an "offline" line on WAITING; it keeps
  polling and clears on the next good reply. Wi-Fi drop: same line, auto-reconnect.
- **Buzz once per order:** the buzz starts only on the change into `ready` for the current
  order id. `incomplete` or HTTP 404 shows "Order failed. OK: home".
- No vibration motor on the board: "buzz" is a speaker beep plus flashing backlight/screen.

## Finding the laptop

The laptop's IP can change on a phone hotspot, so the passport looks up the Mac's
`<name>.local` hostname with ESP-IDF's `espressif/mdns` component. A fixed fallback IP in
config is used if the lookup fails. Test mDNS on Shaun's hotspot early.

## Config and secrets

`main/pager_config.h` (git-ignored): Wi-Fi SSID/password, server hostname, fallback IP,
port, item id. `main/pager_config.example.h` is committed. The build fails clearly if the
real file is missing. The firmware `.bin` contains the Wi-Fi password: do not share it.

## Layout

Standalone ESP-IDF project: copy top `CMakeLists.txt`, `sdkconfig.defaults`,
`partitions.csv`, `dependencies.lock`, and `components/bsp` from `../ai-passport`
(MIT, keep FoloToy's notice). New `main/` with our own UI (the passport repo forbids reusing
its demo menu). Linking to `../ai-passport` instead was rejected: the team repo must build
on its own.

## Testing

- Host test (plain C): the pager state logic (buzz once, offline after 3, recover, 404,
  long-press back).
- `tools/mock_orders.py` (Python stdlib): `POST /orders` -> id; `GET` walks
  queued -> making -> ready on a timer; flag to return `incomplete` or stop answering.
- Firmware build, then a device test against the mock (flashing needs Shaun's OK).

## Non-goals

Names, several sandwiches, step-by-step progress, voice, BLE, provisioning UI, low power,
cancelling an order on the backend.

## Left to the builder

File split, task layout, HTTP timeouts, beep notes and volume, screen colors and layout.
