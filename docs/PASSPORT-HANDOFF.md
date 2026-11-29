# AI Passport pager: handoff (2026-11-26)

You are picking up the FoloToy AI Passport part of Shaun's hackathon project.
Read `/Users/shaunliew/Projects/rua-sandwich-bot/docs/PLAN.md` first, especially the sections
"Order API" and "AI Passport (FoloToy)". Plan file is the source of truth.

## Goal
Make the passport a food-court style buzzer pager for the sandwich robot:
1. Join Wi-Fi (hard-coded SSID/password; Shaun's phone hotspot).
2. UP/DOWN pick a sandwich, OK sends `POST /orders {"item": ...}` → `{"id"}`.
3. Poll `GET /orders/{id}` every 2 s → `{"status": queued|making|ready|incomplete, "step"}`;
   show the status on screen.
4. Chime (speaker, `bsp_audio`) when status turns `ready`; "offline" screen if no reply.
5. New simple UI (repo forbids reusing its demo test menu). No voice, no photo.
The order backend does not exist yet: build a tiny mock server on the laptop to test against.
The phone QR order page stays the main path; the passport is an extra.

## State now
- ESP-IDF 5.5.3 installed at `~/esp/esp-idf` (target esp32c3). Activate with
  `. ~/esp/esp-idf/export.sh`. cmake/ninja/dfu-util installed via brew.
- Passport plugged in at `/dev/cu.usbmodem1101` (ESP32-C3, MAC 4c:11:ae:2f:8d:c4).
- Full 8 MB backup of the original firmware:
  `~/Projects/rua-sandwich-bot/passport-backup/original-full-20261126.bin`
  (restore: `esptool.py --chip esp32c3 -p /dev/cu.usbmodem1101 write_flash 0 <file>`).
- Reference repo cloned (read-only reference): `~/Projects/ai-passport` (main `c1edee1`).
  Read its `AGENTS.md` and `docs/development/engineering/` (environment-setup, build-and-test,
  firmware-layout). Useful branches: `demo/blufi-provisioning` (Wi-Fi connect),
  `demo/claude-buddy-port` (BLE). Build gate: `./tools/validate.sh --firmware`.
- Herdr tab `esp-idf` (terminal t6v) has the ESP-IDF shell; reuse it for long builds/monitor.

## Decided
- Code lives in the private team repo https://github.com/shaunliew/rua-sandwich-bot
  (local ~/Projects/rua-sandwich-bot). Pager firmware goes in `passport-pager/`; the robot
  backend is in `sandwich/` (built by the other Claude tab). Read `AGENTS.md` there.
- Shaun says pre-event code is fine for the passport (he only gets the arm on the day).
- Menu item ids (must match the backend): `classic-burger` (Classic Burger), `plain-burger` (Plain Burger), `veggie` (Veggie). Backend port 8000.

## Next steps
1. Build stock firmware and flash it, to prove the toolchain works.
2. Plan the pager (L task per CLAUDE.md: plan + Codex plan review), then build it.
3. Stage only your own folder; never commit `.env`; ask Shaun before pushing.
