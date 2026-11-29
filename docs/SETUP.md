# Setup: run the sandwich bot in the simulator

For teammates and their coding agents (Antigravity, Gemini CLI, Codex, Claude Code).
No robot arm and no AI Passport needed: orders come from a web page or `curl`.

**Agent instructions:** run the steps in order. After each step, run its **Check** and
stop to report if it fails; do not skip ahead. Ask the person before installing system
packages (Homebrew, apt), before entering any key, and before committing or pushing.
Never commit `.env`. Never commit to `../rua` (Hebbian's repo, read-only for us).

Tested on macOS 14+ (Apple Silicon) with rua commit `1cf8d44`. Linux (Ubuntu 24.04)
should work; Windows needs WSL2 (see rua `docs/windows-wsl.md`).

## 0. Folder layout

Both repos must sit side by side, because `sandwich/pyproject.toml` uses `../../rua`:

```
<parent>/rua            # https://github.com/Hebbian-Robotics/rua
<parent>/rua-sandwich-bot   # this repo
```

```sh
cd <parent>
git clone https://github.com/Hebbian-Robotics/rua.git
git clone https://github.com/shaunliew/rua-sandwich-bot.git   # private: ask Shaun for access
```

**Check:** `ls <parent>/rua/examples/mujoco_sim/run.py <parent>/rua-sandwich-bot/sandwich/pyproject.toml`

## 1. Tools

Install [uv](https://docs.astral.sh/uv/) and [rustup](https://rustup.rs/). macOS: Xcode
Command Line Tools (`xcode-select --install`). Ubuntu: `build-essential pkg-config
libudev-dev mold clang-21`. Optional: Node.js (version in `rua/.nvmrc`) + pnpm for the viewer.

**Check:** `uv --version && cargo --version`

## 2. Prepare rua (station + simulator)

From `<parent>/rua` (details: rua `docs/install-from-source.md`, `docs/simulation.md`):

```sh
uv run rua-dev setup                                  # robot models
uv sync --project examples/mujoco_sim --locked        # simulator Python env
# media companion (camera snapshots); first build takes several minutes
CC=clang CXX=clang++ cargo build -p livekit-cameras        # macOS
# CC=clang-21 CXX=clang++-21 cargo build -p livekit-cameras  # Linux
```

**Check:** `ls robots/so101 && ls target/debug | grep -i media`

## 3. Prepare the sandwich bot

From `<parent>/rua-sandwich-bot`:

```sh
cp .env.example .env          # then fill in only what you need (step 4)
cd sandwich && uv sync
uv run pytest -q
```

**Check:** pytest ends with `passed` and no failures.

## 4. Keys (`.env` in the sandwich-bot root)

- Scripted mode (no AI): no keys needed.
- Gemini mode: `GEMINI_API_KEY=...` (ask the person; never print or commit it).
- LiveKit keys are optional. Without them, start the station with
  `--local-only-no-remote-cameras --no-recording` (step 5). Snapshots still work, and
  snapshots are all this app and Gemini use; only live video in the viewer is lost.
  This also removes the need for FFmpeg.

## 5. Run (three long-running terminals)

Start each one in its own terminal and wait for its ready line before the next.

```sh
# Terminal 1, in <parent>/rua: station. Ready line: "Simulator plant sockets are ready"
uv run cargo run --locked -p hebbian-rua-server -- serve \
  --local-only-no-remote-cameras --no-recording \
  --profile "$PWD/examples/mujoco_sim/profiles/single.toml" \
  --work-directory /tmp/hebbian-station --simulator-connect-seconds 120

# Terminal 2, in <parent>/rua-sandwich-bot/sandwich: simulator with our burger scene.
# Start within 120 s of the ready line. Prints "block positions: ..."
uv run --project ../../rua/examples/mujoco_sim python sim/run_sim.py \
  --socket-directory /tmp/hebbian-station --settings config/sim.json \
  --placement random --log-blocks /tmp/sandwich-blocks.json

# Terminal 3, in <parent>/rua-sandwich-bot/sandwich: order server.
# Ready line: "serving on http://0.0.0.0:8000 (scripted mode)"
uv run python -m sandwich_bot --mode scripted --settings config/sim.json
# Gemini mode instead: --mode gemini (needs GEMINI_API_KEY)
```

If you have LiveKit keys and FFmpeg, drop the two flags from terminal 1.

**Want to watch it?** The viewer page only draws the arm. For a 3D window with the plate
and food, use this as terminal 2 instead (Linux: `python` in place of `mjpython`):

```sh
uv run --project ../../rua/examples/mujoco_sim mjpython sim/run_sim.py --window \
  --socket-directory /tmp/hebbian-station --settings config/sim.json --placement random
```

macOS: if `mjpython` fails with `Library not loaded: ... libpython3.13.dylib`, link it once
(adjust the version folder to what `ls ~/.local/share/uv/python/` shows):

```sh
ln -sf ~/.local/share/uv/python/cpython-3.13.*-macos-aarch64-none/lib/libpython3.13.dylib \
  ../../rua/examples/mujoco_sim/.venv/lib/
```

**Check:** `curl -s localhost:8000/station` prints `{"state":"idle",...}`.

## 6. Order a burger

Open http://127.0.0.1:8000/ and tap a burger, or:

```sh
curl -X POST localhost:8000/orders -H 'Content-Type: application/json' -d '{"item":"classic-burger"}'
curl localhost:8000/orders/A1     # queued -> making ("patty 2/4") -> ready
```

Menu ids: `classic-burger` (bread, patty, lettuce, bread), `plain-burger`, `veggie`.

**Check:** within ~2 minutes `curl localhost:8000/orders/A1` shows `"status":"ready"`, and
`/tmp/sandwich-blocks.json` shows every used block near the plate (x≈0.22, y≈0.02) with the
last number ≈ 1.0 (lying flat).

Each simulator start only has food for **one** burger. For the next one, stop all three
terminals (Ctrl+C) and start again from terminal 1.

## Optional: robotics skills for your agent

Not needed to run the sim. These are Google DeepMind's
[Robotics plugin](https://github.com/google-deepmind/robotics-antigravity-plugin) skills
(MuJoCo, pick-and-place, motion planning, SO-101 bring-up...); they help an agent write or
debug robot code. Install them yourself; they are not in this repo.

- **Antigravity:**
  `agy plugin install https://github.com/google-deepmind/robotics-antigravity-plugin`
  (or clone it and `cp -r robotics-antigravity-plugin/plugins/* ~/.gemini/config/plugins/`,
  then restart Antigravity).
- **Other agents (Gemini CLI, Codex, Claude Code):** the plugin's README offers
  `npx skills add google-deepmind/robotics-antigravity-plugin`. Or, once the plugin is in
  `~/.gemini/config/plugins/robotics`, link its skills into this repo (both folders are
  git-ignored), from the sandwich-bot root:

  ```sh
  mkdir -p .agents/skills .claude/skills
  for s in ~/.gemini/config/plugins/robotics/skills/*/; do
    ln -sfn "$s" .agents/skills/; ln -sfn "$s" .claude/skills/
  done
  ```

Some skills call Gemini and need `GEMINI_API_KEY` in your environment.

**Check:** `ls .agents/skills | wc -l` shows about 26 (if you used the link step).

## Troubleshooting

| Symptom | Fix |
|---|---|
| Station: `Recording requires FFmpeg on PATH` | Add `--no-recording` (or install FFmpeg) |
| Station: `No simulator connected within 120 s` | Start terminal 2 sooner; restart terminal 1 |
| Order server exits: `preflight failed ... cameras` | Media companion not built (step 2), or retry |
| Order server: `gemini mode needs GEMINI_API_KEY` | Put the key in the sandwich-bot `.env` |
| Viewer stuck on "Connecting to the viewer backend" | In `../rua`: `pnpm build`, then `pnpm start:viewer` |
| Order `incomplete`, station `paused` | Expected after a fault; restart all three terminals |
