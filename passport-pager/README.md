# Passport pager

Food-court style pager firmware for the FoloToy AI Passport (ESP32-C3): press OK to order one
sandwich from the sandwich-bot backend, watch it get made, and the passport beeps and flashes
when it is ready. Design: `docs/2026-11-26-pager-design.md`. Plan: `docs/2026-11-26-pager-plan.md`.

## Configure

```bash
cp main/pager_config.example.h main/pager_config.h   # git-ignored; fill in Wi-Fi + laptop name
```

The built `.bin` contains the Wi-Fi password. Do not share firmware files.

## Build (ESP-IDF 5.5.3)

```bash
. ~/esp/esp-idf/export.sh
idf.py set-target esp32c3        # first time only
idf.py build
idf.py merge-bin -o passport-pager-full.bin
python3 tools/verify_firmware.py build
```

## Flash

Writes the merged image from `0x0`; this overwrites NVS (the pager stores nothing there).

```bash
python -m esptool --chip esp32c3 -p /dev/cu.usbmodemXXXX write_flash 0x0 build/passport-pager-full.bin
```

## Test

```bash
tests/run_host_tests.sh                       # pager state machine (plain C)
python3 -m unittest tools/test_mock_orders.py # mock backend
python3 tools/mock_orders.py --port 8000      # fake backend for on-device tests
```

## Controls

- OK: order / dismiss
- Hold OK: back to home from any screen

## License

`components/bsp/`, `tools/verify_firmware.py` and the build setup are copied from
[FoloToy/ai-passport](https://github.com/FoloToy/ai-passport) (MIT, see `LICENSE-FoloToy`).
