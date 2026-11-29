"""Run Hebbian's MuJoCo fixture with our scene: a plate and ingredient blocks at their slots.

Run from sandwich/ with the fixture's environment:
  uv run --project ../../rua/examples/mujoco_sim python sim/run_sim.py \
    --socket-directory /tmp/hebbian-station --settings config/sim.json --placement random
"""

import argparse
import functools
import json
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE.parents[2] / "rua" / "examples" / "mujoco_sim"
sys.path.insert(0, str(FIXTURE))
sys.path.insert(0, str(HERE.parent))

import run
from mujoco_runtime import mujoco
from settings import MujocoSettings

from sandwich_bot.settings import load

ENVIRONMENT = HERE / "sandwich_environment.xml"
PLATE_HALF_HEIGHT_M = 0.0025
# Holder rails sit under the block's x edges; the ~13 mm-wide fingers pass between them.
RAIL_OFFSET_X_M = 0.0125
BLOCK_LOG_PERIOD_S = 0.5
WINDOW_PERIOD_S = 1 / 30  # redraw the 3D window at about 30 fps
FIXED_SLOTS = {"bread_1": ("bread", "A"), "bread_2": ("bread", "B")}
CHOSEN = ("patty", "lettuce", "tomato")


def block_positions(settings, placement: str, rng: random.Random) -> dict[str, tuple]:
    z = settings.slot_surface_z_m + settings.block_thickness_m / 2
    picks = dict(FIXED_SLOTS)
    for ingredient in CHOSEN:
        slot = placement if placement in ("A", "B") else rng.choice(("A", "B"))
        picks[f"{ingredient}_1"] = (ingredient, slot)
    return {body: (*settings.slots[ing][slot], z) for body, (ing, slot) in picks.items()}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--settings", type=Path, required=True)
    parser.add_argument("--placement", choices=("A", "B", "random"), default="A")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument(
        "--log-blocks", type=Path, default=None, help="write true block positions here (testing)"
    )
    parser.add_argument(
        "--window", action="store_true", help="open a live 3D window (macOS: run with mjpython)"
    )
    parser.add_argument(
        "--studio",
        action="store_true",
        help="stream the live 3D simulation to the Antigravity MuJoCo Studio sidecar",
    )
    args, rest = parser.parse_known_args()
    settings = load(args.settings)
    positions = block_positions(settings, args.placement, random.Random(args.seed))
    print("block positions:", {b: tuple(round(v, 3) for v in p) for b, p in positions.items()})

    original_build = run.build_scene

    def build_scene(configs, mujoco_settings):
        model, data = original_build(configs, mujoco_settings)
        size = model.geom("patty_1").size
        if abs(2 * size[2] - settings.block_thickness_m) > 1e-6:
            raise SystemExit("block_thickness_m does not match the scene's block geometry")
        model.body("plate").pos[:] = (
            *settings.plate_xy,
            settings.plate_top_z_m - PLATE_HALF_HEIGHT_M,
        )
        model.body("discard").pos[:] = (
            *settings.discard_xy,
            settings.plate_top_z_m - PLATE_HALF_HEIGHT_M,
        )
        for ingredient, slots in settings.slots.items():
            for slot, (x, y) in slots.items():
                for side, dx in (("l", -RAIL_OFFSET_X_M), ("r", RAIL_OFFSET_X_M)):
                    name = f"holder_{ingredient}_{slot}_{side}"
                    half_height = model.geom(name).size[2]
                    if abs(2 * half_height - settings.slot_surface_z_m) > 1e-6:
                        raise SystemExit("slot_surface_z_m does not match the holder height")
                    model.body(name).pos[:] = (x + dx, y, half_height)
        for body, xyz in positions.items():
            address = int(model.joint(body).qposadr[0])
            data.qpos[address : address + 7] = (*xyz, 1.0, 0.0, 0.0, 0.0)
        mujoco.mj_forward(model, data)
        return model, data

    original_serve = run.serve_plants

    def serve_plants(model, data, arms, socket_directory, *, after_step=None, **kwargs):
        from contextlib import ExitStack

        last = [0.0]
        drawn = [0.0]
        window = None
        studio = None
        with ExitStack() as stack:
            if args.studio:
                from sim.studio_viewer import open_studio

                studio = stack.enter_context(open_studio(model, data, HERE))
            elif args.window:
                import mujoco.viewer

                window = mujoco.viewer.launch_passive(model, data)
                stack.callback(window.close)

            def step_hook():
                if after_step is not None:
                    after_step()
                due = time.monotonic() - drawn[0] >= WINDOW_PERIOD_S
                if studio is not None and due and studio.is_running():
                    drawn[0] = time.monotonic()
                    studio.sync(model, data)
                elif window is not None and due and window.is_running():
                    drawn[0] = time.monotonic()
                    window.sync()
                if args.log_blocks is not None and time.monotonic() - last[0] > BLOCK_LOG_PERIOD_S:
                    last[0] = time.monotonic()
                    # x, y, z and how flat the block lies (1.0 flat, 0.0 on its edge)
                    truth = {
                        b: [round(float(v), 4) for v in (*data.body(b).xpos, data.body(b).xmat[8])]
                        for b in positions
                    }
                    args.log_blocks.write_text(json.dumps(truth))

            return original_serve(
                model, data, arms, socket_directory, after_step=step_hook, **kwargs
            )

    # run.py binds these by name, so patch the run module itself.
    run.build_scene = build_scene
    run.serve_plants = serve_plants
    run.MujocoSettings = functools.partial(MujocoSettings, environment=ENVIRONMENT)
    run.command_line(rest)


if __name__ == "__main__":
    main()
