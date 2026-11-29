# Sandwich Bot

Order a sandwich from your phone or a wearable buzzer; one SO-101 arm builds it,
checking each layer with its camera; the buzzer chimes when it's ready.

Built for the Hebbian Robotics x Google DeepMind RUA hackathon (Singapore, 2026-11-29)
with the [Hebbian RUA SDK](https://github.com/Hebbian-Robotics/rua) and Gemini 4.

| Folder | What |
|---|---|
| `sandwich/` | Order API, phone order page, Gemini agent and arm motions |
| `passport-pager/` | FoloToy AI Passport firmware: order with buttons, chime when ready |
| `docs/real-arm-cli/` | Real-arm recipe: hand-taught spots, replay script, grasp notes |
| `docs/PLAN.md` | Hackathon plan, shopping list, schedule |

## What we built

**1. Ordering.** A small order server (`sandwich/sandwich_bot`) with a phone page and a JSON
API. Five presets (Classic, Tomato, The Works, Veggie, Plain) or a custom burger of up to
three fillings. An order can be changed while it is being made.

**2. A pager you can order from.** Custom firmware for the FoloToy AI Passport (ESP32-C3),
in `passport-pager/`. Pick a burger with the buttons, watch pixel-art build progress, change
the order mid-build, and hear a chime when the burger is ready. It talks to the order server
over Wi-Fi.

**3. Two ways to make the burger.**
- *Scripted:* fixed pick-and-place steps through the RUA SDK. No AI needed.
- *Gemini:* Gemini 4 gets high-level tools (pick, place, discard, look) and a fresh camera
  photo after every placement. It refuses to report "ready" when a layer is missing. A
  mid-build change stops the arm with RUA's stop command, drops or removes the unwanted
  piece, and Gemini replans from a new photo.

**4. A simulated kitchen.** A MuJoCo scene (`sandwich/sim`) with ingredient blocks in random
slots, so the whole flow can be tested without the arm.

**5. The real arm.** On the SO-101 we could not grab flat food from above: the fingers hit
the table. The fix was a physical one. Each piece sits on two taped paper cups with a gap
between them, and the gripper slides in from the side with one finger under the food. We
taught the grab and release spots by hand and replay them with the `hebbian-rua` CLI
(`docs/real-arm-cli/burger.py`, `taught.json`, `grasp_notes.md`).

On the real arm the operator is currently **Claude Fable 5.2** running in Claude Code. It
drives the `hebbian-rua` CLI, looks at camera photos after each move, and adjusts the grab
and release spots while a teammate steers it by voice.

## What works today, and what does not

| Thing | State |
|---|---|
| Order server, phone page, scripted and Gemini makers | Working in simulation, 86 tests pass |
| Mid-build stop and replan with live Gemini 4 | Working in simulation |
| Pager firmware: order, progress, mid-build change, chime | Working on the device |
| Real arm: pick all four pieces from saved spots | Working |
| Real arm: place bottom bun, patty with tomato, lettuce | Working |
| Real arm: place the top bun | **Not reliable.** The dome bun slides off the finger on release; five tries failed |
| Real arm driven by the Gemini agent end to end | **Not done.** The real arm replays taught spots, run by Claude Fable 5.2 through the CLI; the Gemini flow is proven in simulation only |

The real-arm spots only hold while the cups stay taped in their marked circles.

## Timeline

- **Before the event (26-28 Nov 2026):** plan, order server, simulated kitchen, scripted and
  Gemini makers, and the pager firmware, all tested in simulation.
- **Hackathon day (29 Nov 2026):** real SO-101 bring-up, the cup-rail fixture, side-grasp
  recipe, hand-taught spots and replay script, tomato and custom orders, calibration and
  motion changes for the real table.

## Setup

Clone [Hebbian-Robotics/rua](https://github.com/Hebbian-Robotics/rua) next to this repo
(`../rua`); the MuJoCo simulator and station run from there. Copy `.env.example` to `.env`
and fill in the keys.

### Teammates: first-time setup (no passport or arm needed)

**Using a coding agent (Antigravity, Gemini CLI, Codex, Claude Code)?** Open this repo in it
and say: *"Set up and run the sandwich bot sim by following docs/SETUP.md."* The guide has
each command plus a check for every step. Agents also pick up `AGENTS.md` (Codex,
Antigravity), `GEMINI.md` (Gemini CLI, Antigravity) or `CLAUDE.md` (Claude Code).

Doing it by hand, in short (full steps in `docs/SETUP.md`):

1. Follow rua's `docs/install-from-source.md` (Rust, uv, pnpm) and check its MuJoCo sim
   works once (`docs/simulation.md`).
2. Here: `cd sandwich && uv sync`, then `uv run pytest -q` (all tests should pass).
3. `.env` in this repo root: only `GEMINI_API_KEY` is needed for Gemini mode; scripted
   mode needs no keys.
4. No LiveKit keys or FFmpeg? Add `--local-only-no-remote-cameras --no-recording` right
   after `serve` in step 1 below. The cameras still give snapshots, which is all this app
   and Gemini use; you only lose live video in the viewer.
5. Order with the phone page (http://127.0.0.1:8000/) or `curl` instead of the passport.
   Each sim start has food for ONE burger: restart steps 1-3 for the next one.

## Run the sandwich bot (MuJoCo sim)

Three terminals: step 1 runs from `../rua`, steps 2 and 3 from `sandwich/`.

```sh
# 1. station (in ../rua); wait for "Simulator plant sockets are ready"
uv run cargo run --locked -p hebbian-rua-server -- serve \
  --profile "$PWD/examples/mujoco_sim/profiles/single.toml" \
  --work-directory /tmp/hebbian-station --simulator-connect-seconds 120

# 2. simulator with our scene (in sandwich/): blocks on holders, slots A/B
uv run --project ../../rua/examples/mujoco_sim python sim/run_sim.py \
  --socket-directory /tmp/hebbian-station --settings config/sim.json \
  --placement random --log-blocks /tmp/sandwich-blocks.json

# 2b. or the same with a live 3D window (the viewer page only draws the arm). Linux: plain
#     python works. macOS needs
#     mjpython; with uv-installed Python, link libpython into the fixture venv once:
#     ln -sf ~/.local/share/uv/python/cpython-3.13.1-macos-aarch64-none/lib/libpython3.13.dylib \
#       ../../rua/examples/mujoco_sim/.venv/lib/
uv run --project ../../rua/examples/mujoco_sim mjpython sim/run_sim.py --window \
  --socket-directory /tmp/hebbian-station --settings config/sim.json --placement random

# 3. order server (in sandwich/): scripted (no AI) or gemini (needs GEMINI_API_KEY in ../.env)
uv run python -m sandwich_bot --mode scripted --settings config/sim.json
```

Order from a phone on the same Wi-Fi at `http://<laptop-ip>:8000/` (allow incoming
connections for Python if macOS asks), or:

```sh
curl -X POST localhost:8000/orders -H 'Content-Type: application/json' -d '{"item":"classic-burger"}'
curl localhost:8000/orders/A1        # {"status": "making", "step": "patty 2/4"}
curl localhost:8000/station          # idle | busy | waiting_reset | paused
curl -X POST localhost:8000/reset    # after clearing the plate and refilling the slots
```

After each order the kitchen waits for `POST /reset`. After a fault it stays paused;
`POST /reset` works only if the gripper already reads open and empty and the cameras answer.
If something is still in the jaws: this app holds the arm's lease, so stop it (Ctrl+C), open
the gripper or rehome with the viewer/CLI, restart it, and re-order (orders live in memory). Restarting the simulator needs a station
restart too (and then the order server).

Tests: `cd sandwich && uv run pytest -q`.
