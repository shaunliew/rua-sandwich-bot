# Thursday Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In the MuJoCo sim, a phone order makes one SO-101 arm stack coloured "ingredient" blocks on a plate, layer by layer, driven by Gemini (or a scripted backup), with live order status.

**Architecture:** One Python process (`sandwich/`): FastAPI serves the order API and phone page; an asyncio worker takes one order at a time, expands it to layers in code, and for each layer runs either the Gemini agent (5 big tools, sequence enforced in code) or the scripted maker over the same tested RUA motions. Any uncertain arm outcome pauses the worker until an operator resets. A separate launcher runs Hebbian's MuJoCo fixture with our own environment XML that adds the blocks.

**Tech Stack:** Python 3.12, uv, hebbian-rua (path dep `../../rua`), google-genai, FastAPI + uvicorn, pytest, MuJoCo (via `../rua/examples/mujoco_sim`).

**Spec:** `docs/superpowers/specs/2026-11-26-thursday-core-design.md` (and `docs/PLAN.md`).

Revision 2 (after Codex round 1, 5.5/10): patch `run.build_scene`; code-enforced layer sequence; fault vs empty outcomes with pause/reset; one bread per slot; plate-cleared gate; settings file + camera preflight; stronger tests.
Revision 3 (after Codex round 2, 6.5/10): deadline/budget only between motions and `empty` only from a live gripper read; state precedence and guarded reset; gripper command results and before/after-lift grip checks; plate height, pickup offset and jaw yaw in settings; `required_cameras` on the lease; shutdown handling.
Revision 4 (after Codex round 3, 6.8/10): every model call bounded by remaining layer time; gripper checks split into after-close grip test and after-open release test (`is_holding()` removed; use `confirm_empty()`).

## Global Constraints

- All code under `~/Projects/sandwich-bot/sandwich/`; never modify `~/Projects/rua`.
- Python >= 3.12, black + ruff, line length 100.
- Menu ids exactly: `the-works`, `cheese-toastie`, `luncheon-cucumber`. Ingredients exactly: `bread`, `cheese`, `luncheon`, `cucumber`. Slots exactly `A`, `B`.
- Order statuses exactly: `queued`, `making`, `ready`, `incomplete`. Step text `"<ingredient> <n>/<total>"`, n 1-based (`"cheese 2/5"` = second layer); `""` when queued. Internally layer indexes are 0-based (`n_layers_below`).
- Gemini model default `gemini-4-hydrogen`; key from `GEMINI_API_KEY` (loaded from repo-root `.env`).
- Every move: preview first; a move counts as ok only if preview within tolerance, `completed`, and not `was_limited`.
- All table geometry, arm name, camera names, grip threshold and speeds come from a settings file (`sandwich/config/sim.json`; Sunday adds `real.json`), not code constants.
- Stage only `sandwich/` and `docs/`; never `git add -A`. Never commit `.env`.

## Outcomes (used by Tasks 3–6)

`LayerOutcome = Literal["done", "empty", "fault"]`
- `done`: layer placed and confirmed.
- `empty`: nothing picked from either slot and the arm is **live-verified** safe: the last motion ok, gripper command completed open, and a fresh `confirm_empty()` returns `True` (never from cached flags). Order → `incomplete`; worker continues to the reset gate.
- `fault`: any uncertain state (move refused/not completed/limited mid-sequence, exception, holding something unexpectedly, model gave up while holding, deadline hit). Order → `incomplete`; worker **pauses**: no further motion until `POST /reset`.
- Deadlines and budgets are checked only **between** tool calls/motions; an in-flight motion is always awaited to its terminal result, never abandoned.
- Station state precedence: `paused` > `busy` > `waiting_reset` > `idle`. A fault never gets downgraded to `waiting_reset`.
- Shutdown (Ctrl+C / SIGTERM): stop taking orders, let the in-flight motion finish, mark the current order `incomplete`, open nothing, release the lease via its context manager, exit. Operator then checks the arm.

## Review Focus

1. Unknown item or bad JSON on `POST /orders` → 422, no order created (Task 3 `test_post_unknown_item_rejected`).
2. Unknown id on `GET /orders/{id}` → 404 (Task 3 `test_get_unknown_order_404`).
3. A fault mid-order → `incomplete`, worker paused, queued orders stay `queued` until `POST /reset` (Task 3 `test_fault_pauses_until_reset`).
4. Two orders posted at once → second stays `queued` until the first finishes and the plate is cleared (Task 3 `test_orders_run_one_at_a_time`, `test_next_order_waits_for_plate_cleared`).
5. Gemini misbehaves (place before pick, double place, done without post-place look, no tool call, too many calls, deadline) → never `done` (Task 6 tests).

---

### Task 1: Project skeleton, menu, order book, settings

**Files:**
- Create: `sandwich/pyproject.toml`, `sandwich/sandwich_bot/{__init__,menu,orders,settings}.py`
- Test: `sandwich/tests/test_menu.py`, `test_orders.py`, `test_settings.py`

**Interfaces (produced):**
- `menu.INGREDIENTS = ("bread", "cheese", "luncheon", "cucumber")`; `menu.MENU: dict[str, tuple[str, ...]]` (bottom first); `menu.DISPLAY_NAMES`; `menu.layers_for(item) -> tuple[str, ...]` (`KeyError` if unknown).
- `orders.Order` dataclass `id, item, status, step, created`; `orders.OrderBook`: `create(item) -> Order`, `get(id)`, `next_queued()`, `start(id)`, `set_step(id, ingredient, n_1based, total)`, `finish(id, ok: bool)`. Short ids `"A1"`, `"A2"`, … (`shortcut: in-memory, lost on restart; fine for a demo`).
- `settings.Settings` (pydantic, `extra="forbid"`): `arm: str`, `overview_camera: str`, `wrist_camera: str`, `slots: dict[str, dict[str, tuple[float, float]]]` (ingredient → slot → xy m), `plate_xy`, `plate_top_z_m`, `table_z_m`, `block_thickness_m`, `pick_z_offset_m` (tool point above block centre when gripping), `jaw_yaw_radians`, `hover_height_m`, `grip_empty_threshold: float`, `grip_open_min: float = 0.8`, `move_speed_rad_s: float`, `layer_deadline_s: float = 120`, `max_layers: int = 5`. Validates: all 4 ingredients × A/B present; all positions (slots + plate) ≥ 0.06 m apart; speeds, thickness, hover and deadline finite and > 0; hover above the highest stack top. `Settings.pick_z() = table_z_m + block_thickness_m/2 + pick_z_offset_m`. `settings.load(path) -> Settings`; `Settings.layer_top_z(n_layers_below) -> float` = `plate_top_z_m + (n+0.5)*block_thickness_m + pick_z_offset_m` (tool target for the new layer).

- [ ] **Step 1:** `pyproject.toml`: project `sandwich-bot`, `requires-python = ">=3.12"`, deps `hebbian-rua`, `google-genai>=3.1.0`, `fastapi`, `uvicorn`, `python-dotenv`, `pydantic`; dev `pytest`, `pytest-asyncio`, `httpx`; `[tool.uv.sources] hebbian-rua = { path = "../../rua", editable = true }`; ruff/black line length 100. `uv sync` in `sandwich/` succeeds; commit `uv.lock`.
- [ ] **Step 2: Failing tests:** `test_menu_layers` (exact layers for all 3 ids; all layers in `INGREDIENTS`; unknown → `KeyError`); `test_order_lifecycle` (queued/"" → start → making → `set_step(id,"cheese",2,5)` gives `"cheese 2/5"` → finish True → ready; finish False → incomplete); `test_next_queued_is_fifo_and_skips_started`; `test_settings_rejects_missing_slot`, `test_settings_rejects_close_positions`, `test_settings_rejects_nonpositive_speed_and_deadline`, `test_settings_rejects_hover_below_stack`, `test_layer_top_z_steps_by_thickness`.
- [ ] **Step 3:** Run `uv run pytest -q`; FAIL. **Step 4:** implement; PASS. **Step 5:** commit `feat(sandwich): menu, order book and settings`.

### Task 2: Sim scene with ingredient blocks + reachability spike

**Files:**
- Create: `sandwich/sim/sandwich_environment.xml`, `sandwich/sim/run_sim.py`, `sandwich/config/sim.json`

**Interfaces (produced):** `run_sim.py --socket-directory PATH --settings config/sim.json [--placement A|B|random] [--seed N]`. Bodies: `bread_1` (always slot A), `bread_2` (always slot B), `cheese_1`, `luncheon_1`, `cucumber_1` (slot per `--placement`). All blocks start resting on the floor (z = thickness/2), so pick height is always the same.

- [ ] **Step 1: Spike (throwaway):** station + stock sim up (`docs/PLAN.md` restart commands; pull `../rua` first). In `../rua`, `cargo run -q -p hebbian-rua-cli -- preview-pose arm --position-mm X,Y,Z --approach down` over x 120–260 mm, y −150…150 mm at the real pick height, at hover, and at the highest stack pose (`layer_top_z(max_layers-1)`), all with the configured jaw yaw; keep points within tolerance at all three heights. Measure open-jaw width from a `sim_wrist` snapshot. Choose 8 slots + plate ≥ 6 cm apart, block 3 cm square × 1 cm thick (≥ 1 cm jaw margin). Write `config/sim.json` (incl. plate top, table z, pick offset, jaw yaw); it must pass `settings.load`. Then preview every slot at `pick_z()` and the plate at every `layer_top_z(0..max_layers-1)`; all within tolerance.
- [ ] **Step 2:** `sandwich_environment.xml`: copy of `../rua/examples/mujoco_sim/environment.xml` (keep attribution comment) + static plate + the 5 free-joint boxes, distinct colours (bread brown, cheese yellow, luncheon pink, cucumber green), ~10 g, high friction.
- [ ] **Step 3:** `run_sim.py`: add `../rua/examples/mujoco_sim` to `sys.path`; `import run`; set `run.MujocoSettings = functools.partial(MujocoSettings, environment=<xml>)`; wrap and assign **`run.build_scene`** (run.py binds it by name; patching `scene.build_scene` does nothing): call the original, then for each block set its free joint's 7 qpos values (xyz from settings slots, unit quaternion `1,0,0,0`), then `mujoco.mj_forward`. Then call `run.command_line()` with the remaining args.
- [ ] **Step 4: Verify:** run from `sandwich/` with `uv run --project ../../rua/examples/mujoco_sim python sim/run_sim.py --socket-directory /tmp/hebbian-station --settings config/sim.json --placement random --seed 3`; snapshot `sim_overview` and `sim_wrist`: blocks at their slots, nothing overlapping, plate visible, arm joints still populated in `/state`. Whenever the sim is restarted, restart the station (and the app) too. Commit `feat(sandwich): sim scene with ingredient blocks`.

### Task 3: Order API, phone page, worker with pause and reset

**Files:** Create `sandwich/sandwich_bot/server.py`, `sandwich/sandwich_bot/static/index.html`. Test `sandwich/tests/test_server.py`.

**Interfaces:**
- Consumes `OrderBook`, `layers_for`, `DISPLAY_NAMES`.
- Produces `LayerMaker = Callable[[str, int, int], Awaitable[LayerOutcome]]` (`ingredient, n_layers_below, total`); `server.create_app(maker, *, check_safe: Callable[[], Awaitable[str | None]]) -> FastAPI` (`check_safe` returns `None` if safe, else the reason; used by reset-from-pause). Served with uvicorn on `--host` (default `0.0.0.0`, so a phone on the same hotspot can open it). Routes: `POST /orders` (`{"item"}` → `{"id"}`), `GET /orders/{id}` (`{"status","step"}`), `GET /menu`, `GET /` (phone page), `GET /station` (`{"state": "idle"|"busy"|"waiting_reset"|"paused", "detail"}`), `POST /reset` (operator: plate cleared and table refilled). Rejected `409` while `busy`. From `paused`, reset first runs a live check (`confirm_empty()` must return `True`, arm enabled, cameras snapshot) and stays `paused` with the reason if it fails. Operator recovery before reset after a fault: look at the viewer/CLI state, remove any held or dropped piece, open the gripper, rehome if needed.
- Worker: waits while `paused` or `waiting_reset`; takes `next_queued`; runs layers; stops at first non-`done`; `done` all → ready; `empty` → incomplete; `fault`/exception → incomplete + `paused`. After every finished order state becomes `waiting_reset` unless already `paused` (precedence above). `shortcut: reset is manual; fine for a staffed demo`.

- [ ] **Step 1: Failing tests** (fake makers, `httpx` ASGI client): `test_post_and_poll_until_ready`, `test_post_unknown_item_rejected` (422, book empty), `test_post_bad_json_rejected`, `test_get_unknown_order_404`, `test_empty_marks_incomplete_without_pause`, `test_fault_pauses_until_reset`, `test_maker_exception_is_fault`, `test_orders_run_one_at_a_time` (max concurrency 1), `test_next_order_waits_for_plate_cleared`, `test_fault_not_downgraded_to_waiting_reset`, `test_reset_rejected_while_busy`, `test_reset_from_pause_fails_if_still_holding`, `test_shutdown_marks_current_order_incomplete`.
- [ ] **Step 2:** FAIL. **Step 3:** implement; exceptions logged server-side, API shows only status/step; no CORS (page is same-origin; passport is not a browser). Phone page: menu buttons → POST → poll every 2 s; big text; phone width. **Step 4:** PASS. Commit `feat(sandwich): order API, phone page and worker`.

### Task 4: Tested RUA motions

**Files:** Create `sandwich/sandwich_bot/motions.py`. Test `sandwich/tests/test_motions.py` (fake arm).

**Interfaces:**
- Consumes `Settings`, hebbian-rua: `station.arm(name).preview_pose(...)` (result `PreviewRefused` or outcome `ProjectedPoseOutcome(within_tolerance=...)`), `lease.arm(name).move_to_pose(xyz, GraspOrientation(approach="down", jaw_yaw_radians=0.0), max_joint_speed=...)` → `.completed`, `.was_limited`, `.detail`; `lease.arm(name).set_gripper(opening)` → `.completed` (completes on arrival or contact); `station.arm(name).state().gripper_opening` (may be `None`). Use `hello_robot.py` as the call-pattern reference.
- Produces `MotionResult` dataclass `ok: bool, holding: bool | None, detail: str`; class `Motions(station, lease, settings)`: `async pick_from_slot(ingredient, slot) -> MotionResult`, `async place_on_stack(n_layers_below) -> MotionResult`, `async go_home() -> MotionResult`, `async confirm_empty() -> bool | None` (opens the gripper; `True` if the command completed and measured opening ≥ `grip_open_min`, `False` if opening is lower (something blocks the jaws), `None` if no reading). Grip semantics (SDK opening 0 closed … 1 open): **after a close**, opening ≤ `grip_empty_threshold` → empty, above → holding; **after an open**, opening ≥ `grip_open_min` → released, below → blocked (fault). A completed gripper command alone proves nothing (it also completes on contact).

- [ ] **Step 1: Failing tests** with a fake arm (records calls, scripted results): `test_refused_preview_is_not_ok_and_no_move`, `test_unavailable_preview_is_not_ok`, `test_out_of_tolerance_preview_is_not_ok`, `test_limited_move_is_not_ok`, `test_gripper_command_not_completed_is_not_ok`, `test_pick_reports_empty_when_jaw_closes_fully` (ok True, holding False), `test_grip_lost_during_lift_is_fault` (holding before lift, empty after → ok False, detail "dropped"), `test_none_gripper_reading_is_unknown` (`holding None`), `test_place_opens_and_lifts`, `test_grip_feedback_cases` (empty close 0 → empty; held close 0.3 → holding; released open 1.0 → released; blocked open 0.4 → blocked → place not ok), `test_confirm_empty_none_reading`, `test_preview_and_move_use_same_orientation_and_speed`.
- [ ] **Step 2:** FAIL. **Step 3:** implement: `_move(xyz)` = preview → move; orientation `GraspOrientation(approach="down", jaw_yaw_radians=settings.jaw_yaw_radians)` and speed `settings.move_speed_rad_s` for both preview and move. Pick = open (check completed) → hover → descend to `pick_z()` → close (check completed) → read grip (before lift) → empty: lift, return ok/holding False → else lift → read grip again → lost: `ok False, detail "dropped"` (fault; never try slot B after a drop). Place = hover over plate → descend to `layer_top_z(n)` → open (check completed and released per after-open rule) → lift; ok only if every move and gripper command ok. **Step 4:** PASS.
- [ ] **Step 5: Verify in sim** (throwaway script, not committed): pick bread A → place 0 → pick cheese (its slot) → place 1 → pick from an empty slot; snapshots after each. Expected: 2-block stack; `holding` True on real picks, False on the empty slot. Tune `config/sim.json` (heights, threshold). Commit `feat(sandwich): tested pick and place motions`.

### Task 5: Scripted maker and run command

**Files:** Create `sandwich/sandwich_bot/scripted.py`, `sandwich/sandwich_bot/__main__.py`. Test `sandwich/tests/test_scripted.py` (fake `Motions`).

**Interfaces:**
- Produces `scripted.make_layer(motions) -> LayerMaker`: try slot A; if `holding is False` try B; both False → `empty` only after a live `confirm_empty()` returns True; any `ok False` or `holding None` → `fault`; holding → `place_on_stack(n)`; not ok → `fault`; place must report released, else `fault`; → `done`.
- `python -m sandwich_bot --mode scripted|gemini --settings config/sim.json --port 8800 [--model gemini-4-hydrogen]`: loads repo-root `.env`; connects to the station; **preflight**: arm exists, both configured cameras listed and a snapshot of each succeeds, else exit with a clear message; holds the lease for the whole run with `holding_lease("sandwich-bot", required_cameras=[overview, wrist])` so the station flags camera loss; enables the arm; serves the app; handles shutdown per Outcomes.

- [ ] **Step 1: Failing tests:** `test_slot_b_used_when_a_empty`, `test_both_empty_is_empty`, `test_failed_move_is_fault`, `test_unknown_grip_is_fault`, `test_still_holding_after_place_is_fault`. **Step 2:** FAIL. **Step 3:** implement. **Step 4:** PASS.
- [ ] **Step 5: Verify end to end:** sim `--placement random`; `--mode scripted`; `curl -X POST localhost:8800/orders -H 'Content-Type: application/json' -d '{"item":"the-works"}'`; poll until `ready`; overview snapshot shows a 5-block stack. Restart station + sim + app, `POST /reset`, order `cheese-toastie` from the phone page in a browser. Commit `feat(sandwich): scripted maker and entry point`.

### Task 6: Gemini agent maker

**Files:** Create `sandwich/sandwich_bot/agent.py`. Test `sandwich/tests/test_agent.py`.

**Interfaces:**
- Consumes `Motions`, `station.camera_jpeg(name)`, google-genai `client.aio.models.generate_content(model=..., contents=..., config=GenerateContentConfig(tools=[...], automatic_function_calling disabled))`.
- Produces `agent.make_layer(motions, station, settings, model, client=None) -> LayerMaker`. Tools (names exact): `look(camera: "overview"|"wrist")`, `pick_from_slot(slot: "A"|"B")`, `place_on_stack()`, `layer_done(note)`, `ask_help(reason)`. Ingredient and stack height are fixed by code for the layer.
- Code-enforced layer state (the model cannot bypass it): `pick_from_slot` allowed only when not holding; `place_on_stack` only after a pick with `holding True`, once per layer; `layer_done` → `done` only if the place succeeded (released), and a `look` happened after the place; otherwise the tool returns an error text to the model. Refused tool calls are told to the model, never executed. Any motion result not ok, or `holding None` → stop the layer → `fault`. `ask_help` → `empty` if not holding and no place happened, else `fault`. Budget: `MAX_TOOL_CALLS_PER_LAYER = 12` counted per call (multi-call responses count each, checked before any motion); `settings.layer_deadline_s` wall-clock, checked only between calls (motions run to completion). On budget/deadline: if a place happened or a pick reported holding → `fault`; else call `confirm_empty()` live: `True` → `empty`, anything else → `fault`. Each `generate_content` await is wrapped in `asyncio.wait_for(..., remaining layer time)`; a timeout is handled like the deadline. Motion awaits are never wrapped or cancelled. Actual placement is judged by the post-place `look` (camera), not by the gripper. The clock is injectable for tests. A response with no function call → re-prompt once, then treat as budget exhaustion. Conversation keeps each model `Content` exactly as returned (thought signatures) and answers every function call in the response with a matching function response, in order.

- [ ] **Step 1: Failing tests** (fake client replaying responses, fake motions): `test_picks_slot_b_and_finishes`, `test_place_before_pick_refused`, `test_second_place_refused`, `test_done_without_post_place_look_refused`, `test_ask_help_before_pick_is_empty`, `test_ask_help_while_holding_is_fault`, `test_gives_up_after_tool_budget`, `test_multi_call_response_counts_each`, `test_no_function_call_reprompts_then_gives_up`, `test_unknown_tool_reported_not_executed`, `test_motion_fault_stops_layer`, `test_model_content_preserved_in_history`, `test_deadline_checked_between_calls_not_during_motion`, `test_deadline_with_live_holding_is_fault`, `test_api_error_is_fault_or_empty_by_live_read`, `test_hanging_model_call_times_out` (fake client never returns; layer ends within the deadline).
- [ ] **Step 2:** FAIL. **Step 3:** implement. System prompt: building layer n/total with <ingredient>; it is in slot A or B (say where each is in the overview image); look, pick the occupied slot, place, look again, then `layer_done` or `ask_help`. `look` returns the JPEG as an image part. **Step 4:** PASS.
- [ ] **Step 5: Verify with Gemini** (needs `GEMINI_API_KEY`; if missing, stop and report): sim `--placement random --seed 3`; `--mode gemini`; order `the-works` → `ready`, picks match placement. Record seconds per layer and per sandwich in `docs/PLAN.md` (rule: > ~2 min per sandwich → pitch uses `cheese-toastie`). Commit `feat(sandwich): Gemini agent maker`.

### Task 7: Docs and Sunday checklist

- [ ] `README.md` "Run the sandwich bot": sim launcher, server modes, curl with `Content-Type`, reset. In `docs/PLAN.md`: fix the Order API example to a real item id (`the-works`), mark Thursday done, add **Sunday calibration checklist**: copy `config/sim.json` → `config/real.json`; set arm and camera names from `rua state`/`camera list`; jog to each slot and the plate and record xy; set block thickness, table z and plate top from real measurements; tune `pick_z_offset_m` and `jaw_yaw_radians` by a slow test pick per ingredient; measure `grip_empty_threshold` (close on nothing vs on each food) and `grip_open_min` (open, free); run preflight; 3 scripted runs before any Gemini run. Commit `docs: run guide and Sunday checklist`.
