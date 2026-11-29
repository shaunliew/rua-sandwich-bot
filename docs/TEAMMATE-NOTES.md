# Teammate Parallel Notes (Sunday — No Physical Arm Needed)

Shaun is focusing on **physical arm calibration & real-table bring-up** (`config/real.json`).
Everyone else can work in parallel on the tracks below without touching or blocking the arm.

---

## Track 1 (Do First): Table, Food & Camera Rig

Unblocks calibration (`sandwich_bot.calibrate teach`).

1. **Tape down all 10 spots** (nothing may slide when the gripper touches it):
   - **1× Build plate** (white, center)
   - **1× Discard plate** (red tape / red X)
   - **8× Ingredient spots** (`bread`, `patty`, `lettuce`, `tomato` × **Slot A = blue tape**, **Slot B = orange tape**)
   - **Placement rules:** keep all 10 centers **≥ 6 cm apart** and **10–24 cm in front of the arm base**.
2. **Add risers to flat ingredient plates (important):**
   - Stick two thin **1–1.5 cm** foam-board/cardboard/chopstick strips **~2.5 cm apart** on each ingredient plate so the food rests on the rails and the SO-101 TPU fingers dip cleanly between them without bumping the plate.
3. **Prep uniform, firm food pieces (~10–12 mm thick, ~4–5 cm wide):**
   - **Bread:** toasted thick-cut bread.
   - **Patty:** halal patty cooked firm (~1 cm).
   - **Lettuce:** thick folded iceberg chunk (~1 cm; single leaves are too floppy).
   - **Tomato:** firm, thick (~1 cm) slice patted dry with paper towels (keep a toy wooden tomato as stage backup if fresh tomato slips).
4. **Mount & power the overhead camera:**
   - Frame `Astro HD Camera` overhead so **all 10 spots** (build plate, discard plate, all 8 blue/orange slots) are clearly visible with even lighting and no glare.
   - **USB note:** plug `Astro HD Camera` into a **separate USB-C port on Shaun's Mac** (not the same USB 2.0 hub as the wrist camera + arm), or use an iPhone as `phone_overhead` via LiveKit.

---

## Track 2: AI Passport Pager (`passport-pager/`)

The 5-preset + live mid-build interrupt firmware is already written and flashed. Verify it end-to-end against a mock server on another laptop before plugging it into the live robot backend:

1. **Run host tests & mock order server** (from `passport-pager/`):
   ```sh
   tests/run_host_tests.sh
   python3 -m unittest tools/test_mock_orders.py
   python3 tools/mock_orders.py --port 8000
   ```
   *(If rebuilding/flashing: `. ~/esp/esp-idf/export.sh`, edit git-ignored `main/pager_config.h` with the **shared iPhone hotspot** SSID/password + laptop hostname `Shauns-MacBook-Pro.local`, then `idf.py build && idf.py merge-bin -o passport-pager-full.bin && python3 tools/verify_firmware.py build`.)*
2. **Verify all flows on the shared iPhone hotspot:**
   - `UP` / `DOWN` cycles all 5 presets (`classic-burger`, `tomato-burger`, `the-works`, `veggie`, `plain-burger`) with pixel art.
   - `OK` sends `POST /orders` and transitions to `WAITING` with live `step` text.
   - Mid-build `UP` / `DOWN` + `OK` triggers `POST /orders/{id}/modify` with acknowledgement chirp.
   - Completion (`ready`) plays the buzzer chime; server unreachable shows the offline screen cleanly.
3. **Optional bonus:** tap a phone on the Passport's passive NFC tag to check if it is readable/writable for opening the phone QR order page.

---

## Track 3: Phone Order Page, Status Screen & Submission

1. **UI / QR polish:**
   - Polish `sandwich/sandwich_bot/static/` (phone order page `/` and judge status screen `/station`) locally on another laptop (`uv run pytest -q` in `sandwich/`).
   - Generate a printable **QR code** pointing to `http://<shaun-mac-ip>:8000/` (over the shared iPhone hotspot).
2. **5:00 PM submission prep (hard stop):**
   - Team one-liner + project story paragraph.
   - 3-minute live pitch script (focus on **Passport order → Judge picks Slot A/B → mid-build Passport `OK` freeze & swap lettuce → tomato → chime**).
   - 1-minute YouTube demo video shot list (we can record telemetry + video directly via RUA).

---

## Connecting from Another MacBook (Read-Only)

If a teammate wants to view logs, `/station`, or camera feeds from another MacBook on the same hotspot:

```sh
ssh -L 8792:127.0.0.1:8792 -L 8000:127.0.0.1:8000 <shaun-username>@<shaun-mac-ip>
```

- Sandwich Bot order/status UI: `http://localhost:8000/` and `http://localhost:8000/station`
- LiveKit camera token: `http://localhost:8792/media/access-token` (paste into `https://hebbian-robotics.github.io/livekit-cameras/`)
- **Safety rule:** Only Shaun (physically next to the 12 V cutoff) may enable torque or acquire a motion lease during calibration. Remote laptops must stay **read-only**.

---

*Git reminder: stage only your own folder (`git add docs/TEAMMATE-NOTES.md`, `git add passport-pager/`, etc.). Never run `git add -A` and never commit `.env`, `pager_config.h`, or `passport-backup/`.*
