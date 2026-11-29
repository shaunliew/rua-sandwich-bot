# Sandwich robot: hackathon plan

Last updated: 2026-11-28 (Sat). Event: Sunday 2026-11-29, 9:00 AM–7:00 PM SGT,
Lorong AI @ One-North (69 Ayer Rajah Cres, Level 3 Vidacity).

## The idea

Tokyo-donut style: a customer orders a sandwich, one SO-101 arm builds it from
ingredients in fixed holders, and the customer is buzzed when it is ready.
Orders come from a phone (QR web page) or a wearable **FoloToy AI Passport** that
works like a food-court buzzer pager.

## Rules that can void the entry

- Must use **Hebbian's RUA SDK** and **Gemini 4** (event page names Gemini 4 Carbon;
  `gemini-4-hydrogen` is the fast, cheap robotics model).
- Team of exactly 4. In person. 18+, bring ID. Luma sign-up: done.
- Hacking 10:30 AM–5:00 PM (hard stop). Submit by 5:00 PM:
  1. One-liner on the team's background.
  2. One paragraph on the project's story.
  3. 1-minute demo video, **public on YouTube**.
  4. GitHub repo link.
- Official rules are only given at the 10:00 AM briefing.
- Judging: innovation ("how did you work around the constraints?"), reliability
  ("does it actually work?"), X factor ("did you go above and beyond?"),
  style ("did the room gasp?"). Top 5 pitch live (3 min + 2 min Q&A).

## Why we need a twist

Google's own Gemini Hydrogen launch blog has a "Soap store" demo: a web storefront
connected to two YAM Pro arms that pack ordered soap bars.
Video: https://storage.googleapis.com/gweb-developer-goog-blog-assets/original_videos/soap_store.mp4
A Google DeepMind judge has seen "web order → arm packs it". Our core is the same
pattern, so we add things only an agent with eyes can do, plus the passport pager.

## Final package (agreed after Codex review)

Must-have:
1. **Core:** order → fixed recipe in code → Gemini with a few big tools → camera
   check after each step → status on screen.
2. **Simple holders + plate guide:** angled holders, separated pieces, taped slots.
3. **QR phone order:** a judge scans and orders. Always works as the backup path.
4. **Short status screen** with the camera view: "Checking pickup… / Placing
   cheese… / Placement confirmed". No long reasoning narration.

Gasp moment:
5. **Judge picks the slot:** two known slots per ingredient. The judge puts the
   cheese in slot A or B; Gemini looks and picks the occupied slot; a tested RUA
   motion does the pickup.

Extra (only if pre-built and tested, see Passport):
6. **AI Passport pager:** order with buttons, live status, chime when ready.

Cut: gravity feeders, day-of 3D printing, free-form "robot finds a moved item
anywhere" recovery, voice ordering, photo on the passport.

Scores (Codex judgment calls, not measured):

| Package | Innovation | Reliability | X factor | Style |
|---|---|---|---|---|
| Core only | 4 | 6 | 4 | 5 |
| Must-have 1–5 | 7 | 8 | 6 | 8 |
| + passport pager, tested beforehand | 7 | 8 | 7 | 9 |
| + passport built on the day | 7 | 5 | 7 | 8 |

## The whole flow

```
1. ORDER    Judge: AI Passport (UP/DOWN pick, OK order)  or  phone via QR code
                │  POST /orders
                ▼
2. RECIPE   Backend (plain code): validate → [bread, cheese, chicken luncheon, cucumber, bread] (max 3 fillings, 5 picks)
            One active order at a time.
                ▼
3. EACH INGREDIENT (Gemini + RUA)
            a. look()                 Gemini sees the overview camera
            b. Gemini picks the slot  "cheese is in slot B"
            c. pick_from_slot(cheese, B)   tested RUA motion
            d. place_layer(2)              tested RUA motion
            e. arm moves clear → fresh camera image
            f. Gemini checks the stack: ok → next / unsure → one careful retry
               → still failing → ask for help
                ▼
4. STATUS   Screen + phone + passport: "Placing cheese 2/5"
                ▼
5. DONE     All layers confirmed → "ready" → passport chimes, page shows photo
            Any layer missing → "incomplete" (never fake "ready")
```

Who decides what:

| Code | Gemini | RUA |
|---|---|---|
| Order check, recipe, slot and plate positions, retry limits, final status | Where each ingredient really is, did the step work, retry or ask for help | Safe motion execution, move outcomes, camera images |

Gemini calls a few big tools (`look`, `pick_from_slot`, `place_layer`, `ask_help`);
each tool runs a tested RUA motion. The model still visibly drives the robot.

Q&A answer to "why not just a script?":
> "The motion routines handle the repeatable mechanics. Gemini checks the actual
> scene, picks where the ingredient really is, and decides whether a step needs a
> retry or help."

## Order API (shared by phone and passport)

```
POST /orders           {"item": "classic-burger"} (or {"fillings": [...]} / {"request": "..."}) → {"id": "A1"}
POST /orders/A1/modify {"instruction": "Stop! Remove lettuce and add tomato instead"} → freezes arm & replans
GET  /orders/A1        → {"status": "making", "step": "Picking tomato (B)", "item": "classic-burger", "modified": true}
                          status: queued | making | ready | incomplete
GET  /orders/Z9        → 404        POST {"item": "pizza"} → 422
GET  /menu, GET /fillings, GET / (phone page), GET /station, POST /reset (operator: plate cleared)
```

Menu (item ids are shared by the phone page, passport and backend):

| id | Shown as | Layers |
|---|---|---|
| `classic-burger` | Classic Burger | bread, patty, lettuce, bread |
| `tomato-burger` | Tomato Burger | bread, patty, tomato, bread |
| `the-works` | The Works | bread, patty, lettuce, tomato, bread |
| `veggie` | Veggie | bread, lettuce, tomato, bread |
| `plain-burger` | Plain Burger | bread, patty, bread (short live-pitch order) |

Updated 2026-11-27: added `tomato` as the 3rd filling (5 presets + custom orders + live mid-build interrupt & rework).
Real food for Sunday: halal patty cooked firm (~1 cm), thick folded iceberg lettuce chunk (~1 cm), and a firm, thick (~1 cm) tomato slice patted dry with paper towels (keep a toy wooden tomato as stage backup if fresh tomato slips).

- Plain HTTP. Passport polls `GET` every 2 s. No WebSocket needed.
- Order IDs prevent stale or duplicate alerts.
- "ready" only after the backend confirms every layer on camera.

## AI Passport (FoloToy)

Repo: https://github.com/FoloToy/ai-passport. ESP32-C3, 240×320 screen,
3 buttons (UP/DOWN/OK), speaker + mic, Wi-Fi, BLE, passive NFC tag. No camera.
Firmware is ESP-IDF C, flashed over USB.

What exists vs what we build:
- `main` only **scans** Wi-Fi and **advertises** BLE. It does not connect or call
  an API yet.
- Wi-Fi connect reference: `demo/blufi-provisioning` branch.
- BLE app link reference: `demo/claude-buddy-port` (never tested on device per its
  notes; older 4 MB layout). Copy logic only if needed, not the whole branch.
- No chime code yet; speaker driver is `bsp_audio`.

Build (ESP-IDF, nothing fancy):
1. Join Wi-Fi: hard-coded SSID/password (our own phone hotspot).
2. `esp_http_client`: POST order on OK, poll status every 2 s.
3. Buttons: UP/DOWN pick a sandwich, OK orders.
4. Chime via `bsp_audio` when status turns `ready`; "offline" screen if no reply.
5. New UI (the repo forbids reusing its demo test menu).

Effort (Codex estimate, not measured): status + chime 3–6 h; buttons + status +
chime 6–12 h. Voice +12–24 h and photo +4–8 h are cut.

Rules: bring our own hotspot for laptop + passport (venue Wi-Fi may block
device-to-device traffic). Never pair or debug on stage. If the passport fails,
order from the phone; the robot does not change.

Bonus to check: tap a phone on the passport's NFC tag → open the order page.
Needs no firmware, if the tag is readable/writable.

## Where we are (done on 2026-11-25)

- [x] Tools: uv 0.13.10, pnpm 12.16.1, Rust 1.100.0, viewer built, camera
      program (media companion) built.
- [x] Simulated station + MuJoCo arm running; `hello_robot.py` passed.
- [x] Drove the sim arm from the CLI: wave twice, pretend pick tray → plate.
- [x] LiveKit credentials in `.env`; station issues viewer tokens.
- [x] Sim cameras work: `sim_overview`, `sim_wrist`.
- [x] First OpenAI agent run (`gpt-6.2-astra`) looked at both cameras, exit 0.
- [x] Viewer runs with Agent mode at http://127.0.0.1:8793/viewer/
- [x] Idea reviewed by Codex twice (package + passport).

## Done on 2026-11-26 (Thu): sandwich-bot core in the sim

Code: `sandwich/` (merged to `main`), run guide in `README.md`.
- [x] Sim scene with ingredient blocks on two-rail holders, plate, random A/B placement.
- [x] Order API + phone page + one-at-a-time worker with pause/reset (67 tests).
- [x] Tested pick/place motions; startup preflight checks reach and cameras.
- [x] Scripted mode end to end: `the-works` ready in **121 s**, `cheese-toastie` in
      **85 s** (verified with the sim's true block positions: flat, aligned stacks).
- [x] Gemini agent maker (5 tools, order enforced in code), unit-tested.
- [ ] Live Gemini run: blocked on `GEMINI_API_KEY`. Then time it per layer.

What the sim taught us (matters on Sunday):
- **Holders are required.** The tool point is the closed-jaw midpoint; the fixed finger
  is on one side and the fingertips reach ~2 mm below the tool point, so a flat 1 cm
  piece lying on the table cannot be gripped deeply. Rest each ingredient on a ~2 cm
  holder made of two thin rails under its left/right edges; the ~14 mm fingers go
  between the rails. Grip offset from the piece centre ~16 mm toward the fixed finger.
- **Reach is low with the gripper pointing down:** 70–80 mm max height; keep the stack
  ≤ 5 layers of 1 cm and hover at ~70 mm. Slots 10–24 cm in front of the base.
- **First move from the folded rest pose must be slow** (0.15 rad/s) or the elbow
  tracking guard trips; normal moves at 0.4 rad/s.
- Release each layer ~8 mm above the stack (fingertips reach below the piece).

## Done on 2026-11-26 (Thu evening): passport → sim works end to end

- [x] Menu switched to **bread, patty, lettuce**: `classic-burger` (bread, patty, lettuce,
      bread), `plain-burger`, `veggie`. Sim blocks now look like bread / patty / lettuce
      (same invisible 3x3x1 cm grip box, look-only shapes on top). Codex review 7.8.
- [x] Order server listens on **port 8000** (the pager firmware calls :8000).
- [x] Live 3D sim window: `mjpython sim/run_sim.py --window ...` (README step 2b). The
      viewer page on :8793 only draws the arm, never the plate or food.
- [x] Passport pager (new burger firmware, flashed) → order → sim arm builds a Classic
      Burger in ~100 s → passport beeps and shows "Ready". Verified with true block
      positions. Each sim start only has blocks for ONE burger: restart the sim to refill.
- [x] `passport-pager` branch merged into `main` and pushed (no AI co-author trailers).

## Done on 2026-11-27/28 (Fri night): live Gemini 4 + mid-motion interrupt + 5-preset Passport + real-arm prep

- [x] **Live Gemini 4 (`gemini-4-hydrogen`) verified in MuJoCo Studio:** added `--studio` sidecar bridge (`sandwich/sim/studio_viewer.py`) so the RUA MuJoCo sim streams directly into Antigravity's MuJoCo Studio 3D pane. First full `classic-burger` run finished in **142 s** (4/4 first-try slot picks, all layers flat `1.0`).
- [x] **Dynamic custom orders + `tomato` + red `discard` tray:** upgraded to 5 presets (`classic-burger`, `tomato-burger`, `the-works`, `veggie`, `plain-burger`) plus custom `fillings` / free-text `request`, unified order-level Gemini agent with auto-attached post-action overview photos (~23 s/layer steady-state).
- [x] **True mid-motion interrupt & rework (`POST /orders/{id}/modify`):** calls RUA's `arm.stop()` (holds torque in mid-air), handles `ResultOutcome.STOPPED` on both moves and gripper, lifts straight up (`recover_after_stop()`), cancels in-flight Gemini calls, and lets Gemini replan with `discard_held()` or shallow `remove_top_layer()`.
- [x] **All 3 live interrupt paths verified end-to-end (physical Passport + MuJoCo Studio + Gemini 4):**
  1. **Stopped before picking lettuce** (live from Passport): froze mid-air, left lettuce untouched on Slot A, swapped to tomato, finished `ready` in **2 min 02 s** (all 4 layers flat `1.0`).
  2. **Stopped mid-air holding lettuce** (live from Passport): froze mid-carry during `place_on_stack`, lifted safely without dropping, called `discard_held()` onto the red discard tray, picked tomato, finished `ready` in **2 min 38 s** (all 4 layers flat `1.0`).
  3. **Stopped after lettuce landed on stack:** cancelled in-flight Gemini turn, called `remove_top_layer()` to peel lettuce cleanly off the patty onto the red discard tray without disturbing patty/bread, swapped in tomato, finished `ready` (all 4 layers flat `1.0`).
- [x] **AI Passport upgraded & flashed (ESP32-C3):** `UP`/`DOWN` cycles all 5 burger presets on `HOME` with live pixel-art updates (`SPR_TOMATO`), shows live backend `step` text on `WAITING`, and `UP`/`DOWN` + `OK` triggers mid-build `POST /orders/{id}/modify` with acknowledgement chirp. Host C tests + `verify_firmware.py` pass.
- [x] **Physical SO-101 prep:** installed Hebbian `so101` CLI `v0.1.8` (`~/.local/bin/so101`); added per-slot grasp Z (`slot_pick_z_m`), per-ingredient thicknesses (`ingredient_thickness_m`), `discard_release_z_m`, and `scene_notes` for real plates; built interactive `python -m sandwich_bot.calibrate` (`teach`, `verify`, `test-pick`), `sandwich/config/real.example.json`, and `docs/REAL-ARM-SETUP.md`.
- [x] **Test status:** 69 backend unit tests (`uv run pytest -q`) + Passport host C tests passing; all sim services cleanly stopped.

### Pick up here Sunday morning (real arm)
1. Follow `docs/REAL-ARM-SETUP.md` step by step:
   - Clamp & power the SO-101 arm; run `SO101_SETUP_DIRECTORY="$HOME/.config/rua/so101-arm-configs" so101 setup` if the venue arm isn't already calibrated for RUA.
   - Start `hebbian-rua-server`, then run `uv run python -m sandwich_bot.calibrate teach --out config/real.json` (torque OFF, teach plates & slots by hand) → `verify` → slow `test-pick --place --unstack`.
   - Run 1–2 `--mode scripted` orders, then switch to `--mode gemini --settings config/real.json`.
2. Focus live pitch on the **physical AI Passport** (order a Classic Burger → press `OK` mid-build to freeze the arm and swap lettuce → tomato → Passport chimes Ready!). Phone page stays as backup.
3. Mac + Passport on iPhone hotspot (`Shauns-MacBook-Pro.local:8000`).

## This week (no arm needed: everything runs against the MuJoCo sim)

| Day | Build | Test against |
|---|---|---|
| Thu ✅ | Fake ingredients (colored blocks) in the sim scene; order API + queue; Gemini loop with big tools driving the sim arm (live Gemini run waits for the key) | Phone page |
| Fri | Passport: Wi-Fi + POST order + status polling + new UI | Backend on laptop over hotspot |
| Sat | Chime, offline screen, status screen; 10 end-to-end runs | Passport → sim arm → chime |
| Sun | Swap the sim for the real arm; calibrate slots and plate | Real arm |

Thu details:
- Fake ingredients (now bread / patty / lettuce looks; originally coloured blocks),
  each with two slots, plus a plate spot. Scene: `sandwich/sim/` (Hebbian's fixture + our XML).
- Layout: `sandwich/config/sim.json` (chosen by a reach scan; all spots ≥ 8 cm apart).

Before building: ask organizers whether code built before 10:30 AM is allowed.
If not, Sunday scope is phone order only and the passport waits.

## Event-day schedule (Codex draft)

Roles: A hardware, B motion, C backend/Gemini, D website/passport/submission.

| Time | A | B | C | D |
|---|---|---|---|---|
| 10:30–11:00 | Clamp, calibrate, cameras | Check reachable layout | Verify Gemini model works | Order page + status |
| 11:00–12:00 | Build holders | Prove one real pick/place | Recipe, single order, result checks | Connect page + passport to backend |
| 12:00–13:00 | Tune ingredients | Full stack sequence | Visual checks, bounded retry | Status; record first footage |
| 13:00–14:00 | Repeat full orders (stagger lunch) | Fix grasp/path failures | Incomplete orders, judge-picks-slot | Test QR from another phone |
| 14:00–15:00 | **Freeze scope.** Full orders, fix failures only | Same | Same | Narrative + video prep |
| 15:00–15:30 | Reset and operate | Supervise motion | Capture status | **Record final usable video** |
| 15:30–16:00 | Rehearse demo | Rehearse stop | Check repo | Upload public video, verify |
| 16:00–16:30 | Rehearse 3-min pitch | | | **Submit, verify links** |
| 16:30–17:00 | Buffer, stable reset | | | |

If no full real order works by 13:00: drop every extra and simplify ingredients.

## Failure modes

| Failure | Mitigation |
|---|---|
| Food bends, sticks or slips | Stiff, separated, same-size pieces; toy food backup |
| Arm can't reach an orientation | Preview and test every pick/place before fixing holders |
| Later layers hit the gripper | Test the full stack; set layer heights and clear exit paths |
| Model too slow for the pitch | Measure a full order early; fewer model turns; start the order at the start of the pitch |
| Vision claims false success | Compare fresh before/after views with the arm clear; unsure = pause |
| Retry duplicates a layer | Check scene + command outcome first; never replay blindly |
| Viewer and backend fight for the arm | One motion owner; release manual control before orders |
| QR fails on venue Wi-Fi | Test on mobile data; keep a presenter-operated order page |
| Passport offline | Shows "offline"; order from phone; robot unchanged |
| Hardware setup eats the morning | One hardware owner; ask organizers about calibration/power beforehand |

Keep hands out of the workspace until the arm is stopped and parked.
"Move completed" does not prove a grasp: check `completed`, `was_limited` and
a fresh camera image.

## Sandwich size

Full sandwich = bread + up to 3 fillings + bread = 5 picks. Time one pick in the sim
on Thursday. If a full sandwich takes longer than ~2 min, the live pitch orders a short
one (bread + 1 filling + bread) and the video shows the full 5-layer build.

Soft fillings: grip 1 cm pieces directly by default (fewest moves). Plan B per filling
if the Sunday grip test squashes or drops it: the filling sits on a small rigid paddle
with a tall handle; the arm grabs the handle, tilts it over the bread, puts it back.
Same grip every time, but ~2 extra moves per layer and a less exact landing.
Either way, a 3-sided fence on the plate keeps the layers lined up.

## Shopping list (bring Sunday)

Must have:
- 1–2 USB webcams (1080p, wide angle) for overhead/side view.
- Wrist camera in case the arm comes without one (RUA profile models HBVCAM-W20217 V22).
- 2 G-clamps, powered USB hub, long cables, power strip (SG 3-pin).
- LED lamp / ring light. Plain matte mat or foam board (A2), masking tape.
- Phone hotspot for laptop + passport. AI Passport charged + USB cable.

Holders: two-rail holders ~2 cm tall per slot (6 slots: bread, patty, lettuce x A/B; rails ~5 mm wide, ~25 mm apart
inside, under the piece's edges so the fingers fit between). Foam board or wood strips +
hot glue gun. Plate with a raised corner guide.

Ingredients: halal only (look for the MUIS halal logo). Thick (~1 cm), stiff, dry,
~4–5 cm pieces: toasted thick-cut bread, a halal beef or chicken patty cooked firm (~1 cm),
lettuce as a thick folded iceberg chunk ~1 cm (single leaves are too floppy to grip).
Avoid tomato, fried/boiled egg, crackers, rice cakes, pork. A toy wooden sandwich set for
practice and backup. Gloves, wipes, paper towels, zip bags.

## Open questions for organizers (Discord)

- **May we build code (backend, passport firmware) before the 10:30 AM start?**
- What comes with the arm: wrist camera, clamp, power supply? Table size?
- Which Gemini model is expected? Are API credits provided?
- Is real food allowed in the venue?
- Is the provided arm already calibrated for RUA? May Antigravity drive the arm directly?

## Open to-dos

- [x] Add `GEMINI_API_KEY` to `.env` (sandwich-bot repo root) and verify live Gemini 4 + mid-motion interrupt runs in MuJoCo Studio.
- [x] Install Hebbian `so101` CLI `v0.1.8` (`~/.local/bin/so101`) and build `python -m sandwich_bot.calibrate` + `docs/REAL-ARM-SETUP.md`.
- [ ] Prepare physical plates with thin foam/chopstick risers (8 ingredient spots: bread/patty/lettuce/tomato × blue A / orange B + white build plate + red discard plate); firm ~1 cm patted-dry tomato + folded iceberg lettuce + toy backup.
- [ ] Delete unused public fork `shaunliew/rua` (needs `gh auth refresh -h github.com -s delete_repo`).
- [x] Allow incoming connections for Python in the macOS firewall (done; passport reaches :8000).
- [ ] Tap a phone on the passport: is the NFC tag readable/writable? (optional)
- [x] Passport builds and flashes with ESP-IDF on Shaun's Mac (5-preset + live interrupt firmware flashed).

## Sunday calibration checklist (real arm)

Full runbook: `docs/REAL-ARM-SETUP.md`. In short:
1. If needed, run `so101 setup` (torque OFF) to calibrate joints for RUA; start `hebbian-rua-server`.
2. Tape down the build plate, discard plate, and 8 ingredient plates (blue = A, orange = B).
3. Run `uv run python -m sandwich_bot.calibrate teach --out config/real.json` (torque OFF, guide limp arm by hand) → `verify` → slow `test-pick --place --unstack` (`0.25 rad/s`).
4. 1–2 scripted runs (`--mode scripted --settings config/real.json`), then live `--mode gemini --settings config/real.json` with the AI Passport.

## Restart the sim setup

Run from the rua folder (the Herdr tab `rua-sim` was closed). For the sandwich scene, use
`sandwich/sim/run_sim.py` instead of step 2 (see `README.md`):

```sh
# 1. station (wait for a NEW "Simulator plant sockets are ready" line)
uv run cargo run --locked -p hebbian-rua-server -- serve \
  --profile "$PWD/examples/mujoco_sim/profiles/single.toml" \
  --work-directory /tmp/hebbian-station --simulator-connect-seconds 120

# 2. simulator (only after step 1 is ready)
uv run --project examples/mujoco_sim --locked python examples/mujoco_sim/run.py \
  --socket-directory /tmp/hebbian-station

# 3. viewer → http://127.0.0.1:8793/viewer/
#    after a git pull, rebuild the page first or it hangs on "Connecting to the viewer backend"
pnpm build
pnpm start:viewer

# 4. CLI / agent
cargo run --locked -q -p hebbian-rua-cli -- state   # since the 2026-11-26 pull, `hebbian-rua` is not installed in the examples venv
uv run --project examples/python --locked python examples/python/agent_quickstart.py \
  --provider openai --model gpt-6.2-astra --camera sim_overview --camera sim_wrist \
  "Describe what you can observe. Keep the arm and gripper still."
```

Notes:
- Port 8792 is the station API (no web page); 8793 is the viewer.
- `.env` holds LiveKit + model keys; it is git-ignored. Never commit it.
- CLI move speed flag is `--speed-degrees-per-second`.
- If the viewer holds the Manual lease, CLI moves fail with exit code 4.
- `libwebrtc ... utun4` warnings come from the VPN; harmless unless video is choppy.
- Camera snapshots need the media companion (built: `cargo build -p livekit-cameras`
  with `CC=clang CXX=clang++` on macOS).
