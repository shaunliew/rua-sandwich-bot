# Physical SO-101 Arm Setup & Calibration Guide (Sunday)

This guide gets you from unboxing/clamping a real SO-101 arm to running **live Gemini 4 + AI Passport** orders in ~15–20 minutes — including when your real ingredients sit on **plates/dishes** instead of identical sim holders.

---

## Before Sunday (Do Tonight, No Arm Needed)

1. **Install Hebbian's `so101` setup CLI** (only needed if the venue arm isn't already calibrated for RUA):
   - Download the macOS arm64 binary from https://github.com/Hebbian-Robotics/so101/releases
   - Put `so101` in `~/.local/bin/` (make executable with `chmod +x ~/.local/bin/so101`).
   - Check: `which so101`
2. **Prepare your physical plates & risers (CRITICAL for flat plates!):**
   - On a **flat plate**, the SO-101 fingertips sit ~2 mm below the closed-jaw tool point. If a thin 8–10 mm slice lies flat on a hard plate, the fingertips can bump the plate before getting a deep grip.
   - **Easy 2-minute fix on any plate:** stick two thin ~1–1.5 cm foam-board/cardboard/chopstick strips (2.5 cm apart) onto each ingredient plate (tape **blue** for Slot A, **orange** for Slot B) so the food sits on the strips and the jaws dip cleanly between them!
   - If you use **bare plates without strips**, keep food pieces thick (**12–15 mm**) and stiff, and teach each slot's exact `pick_z` just above the plate surface using the `teach` wizard below.
   - Tape the **build plate** (white), **discard plate** (red tape / red X), and all **ingredient plates** down with masking tape so they never slide!
   - Keep plates **at least 6 cm apart** center-to-center and **10–24 cm in front of the arm base**.

---

## Sunday Step 1 — Clamp Arm, Power & Servo Calibration (Torque OFF)

1. Clamp the SO-101 base firmly to the table. Plug in **12 V power** and **USB** to your Mac.
2. Find the arm's USB port (don't confuse it with the AI Passport!):
   ```sh
   ls /dev/cu.usb*
   ```
3. **If the organizers' arm is NOT yet calibrated for RUA**, keep torque OFF, support the arm, and run:
   ```sh
   SO101_SETUP_DIRECTORY="$HOME/.config/rua/so101-arm-configs" so101 setup
   ```
   *(Add `--model-variant stock` if it has the rigid stock gripper instead of Hebbian's soft TPU gripper + wrist camera.)*
   Open the local URL printed by `so101 setup`, sweep all 6 joints gently, verify the live 3D model matches every joint by hand, and **Save**.

---

## Sunday Step 2 — Start the RUA Station & Verify Cameras

From `../rua` (with your overhead USB webcam + wrist camera plugged in):

```sh
# Option A: Arm calibrated with `so101 setup` (auto-detected)
./target/debug/hebbian-rua-server serve \
  --local-only-no-remote-cameras --no-recording \
  --work-directory /tmp/hebbian-station

# Option B: Using a custom profile (e.g. existing LeRobot calibration, see ../rua/docs/hardware.md)
./target/debug/hebbian-rua-server serve \
  --local-only-no-remote-cameras --no-recording \
  --profile "$HOME/.config/rua/so101.toml" \
  --work-directory /tmp/hebbian-station
```

*(If you have LiveKit keys + FFmpeg and want the live web viewer too, drop `--local-only-no-remote-cameras --no-recording`.)*

Quick sanity check (torque still OFF — move each joint gently by hand and confirm numbers change):
```sh
cargo run --locked -q -p hebbian-rua-cli -- state
cargo run --locked -q -p hebbian-rua-cli -- camera list
```

---

## Sunday Step 3 — Teach Your Real Table & Plates (Torque OFF, ~3 min)

From `sandwich/`, run the interactive **teach-by-hand wizard**:

```sh
cd sandwich
uv run python -m sandwich_bot.calibrate teach --out config/real.json
```

What this wizard does for you automatically:
1. Confirms **torque is OFF** so you can guide the arm safely by hand.
2. Captures live snapshots from every camera to `/tmp/calib_<camera>.jpg` — open them in Preview to verify the overhead camera clearly sees all plates, blue/orange markers, the white build plate, and the red discard plate!
3. Walks you through touching/framing each real spot by hand and pressing `Enter`:
   - **Build plate** (`plate_xy`, `plate_top_z_m`)
   - **Discard plate** (`discard_xy`, `discard_release_z_m` — clears the plate rim!)
   - **All 8 ingredient slots (`bread/patty/lettuce/tomato` × `A/B`)** — saves **per-slot `slot_pick_z_m`** so plates/dishes of different heights all work!
   - **Safe hover height** (`hover_height_m`)
   - **Gripper readings** (fully open, fully closed empty, gently holding your thinnest ingredient) → auto-computes `grip_open_min` and `grip_empty_threshold`.
   - **Per-ingredient thicknesses** (`ingredient_thickness_m`) so stacking and unstacking match real food heights.
   - **`scene_notes`** describing your real plates/markers — automatically injected into Gemini's prompt!

---

## Sunday Step 4 — Read-Only Reach Check (Zero Motion)

```sh
uv run python -m sandwich_bot.calibrate verify --settings config/real.json
```

This previews **every** pick, place, unstack, and discard pose without moving the arm. If any plate is out of reach, scoot that plate 2–3 cm closer to the arm base, update its spot, and re-run `verify` until it prints `ALL TARGETS REACHABLE!`.

---

## Sunday Step 5 — Slow Single-Pick, Place & Unstack Tests (`0.25 rad/s`)

Keep hands clear of the workspace and keep a hand near the power switch:

```sh
# Test 1: Pick bread from slot A, place on build plate
uv run python -m sandwich_bot.calibrate test-pick \
  --settings config/real.json --ingredient bread --slot A --place

# Test 2: Pick lettuce from slot A, place on plate, then test peeling it off to discard!
uv run python -m sandwich_bot.calibrate test-pick \
  --settings config/real.json --ingredient lettuce --slot A --place --unstack

# Test 3: Pick tomato from slot A (verify firm grip — no slip)
uv run python -m sandwich_bot.calibrate test-pick \
  --settings config/real.json --ingredient tomato --slot A --place
```

**Tuning tips if a test misses:**
- **Jaws bump the plate:** raise that slot's `slot_pick_z_m` by `+0.002` (2 mm) in `config/real.json`.
- **Grip reports empty even while holding:** lower `grip_empty_threshold` slightly using the `live gripper_opening` printed by `test-pick`.
- **`--unstack` touches the layer underneath:** raise `unstack_z_offset_m` by `+0.002` (2 mm).
- **Drop lands slightly off-center:** tweak `pick_xy_offset_m` by `±0.005 m`.

---

## Sunday Step 6 — Run Full Orders (Scripted First, Then Live Gemini + Passport!)

1. **1–2 scripted dry runs** (proves mechanical reliability with zero LLM latency):
   ```sh
   uv run python -m sandwich_bot --mode scripted --settings config/real.json
   ```
2. **Switch to live Gemini 4 (`gemini-4-hydrogen`) + AI Passport:**
   ```sh
   uv run python -m sandwich_bot --mode gemini --settings config/real.json
   ```
   - Connect Mac + AI Passport to your **iPhone hotspot**.
   - Order from the **AI Passport** (`UP/DOWN` 5 presets, `OK` order, `OK` mid-build to stop & swap!) or scan/open `http://<mac-ip>:8000/` on a judge's phone.
   - After each order, clear the plate, refill ingredients, and run `curl -X POST localhost:8000/reset`.

---

## Physical Safety Rules (Always Follow)
- **Never disable torque while the arm is elevated** — park/support it by hand first.
- Keep `move_speed_rad_s` conservative (`0.30`–`0.40 rad/s` on hardware; `home_speed_rad_s: 0.15`).
- Keep hands out of the workspace whenever torque is enabled; use the physical power switch if anything looks wrong.
- Never leave the gripper clamped hard against a rigid stop for tens of seconds (prevents STS3215 thermal fault).
