"""Interactive physical SO-101 workspace calibration & safe single-pick verification over RUA.

Subcommands:
  teach      Torque-OFF teach-by-hand wizard that records plate, discard, all 8 slots
             (including per-slot Z for plates/bowls of different heights), hover Z, and
             gripper thresholds directly into config/real.json.
  verify     Read-only preflight: checks cameras (saves snapshots to /tmp) and runs
             reach_problems() across every target without moving the arm.
  test-pick  Safe slow powered test (<= 0.50 rad/s, default 0.25 rad/s) for one slot,
             optionally placing on the build plate and testing remove_top_layer().
"""

import argparse
import asyncio
import json
from pathlib import Path

from hebbian_rua import StationClient
from hebbian_rua.client.contract.station_api import ArmMode

from sandwich_bot.menu import INGREDIENTS
from sandwich_bot.motions import Motions, RuaArm
from sandwich_bot.settings import SLOT_NAMES, Settings, load

MAX_CALIB_SPEED_RAD_S = 0.50
DEFAULT_CALIB_SPEED_RAD_S = 0.25


def compute_gripper_thresholds(
    open_reading: float, empty_closed: float, thin_held: float
) -> tuple[float, float]:
    """Derive safe grip_open_min and grip_empty_threshold from measured hand readings."""
    if not (0.0 <= empty_closed < thin_held < open_reading <= 1.0):
        raise ValueError(
            f"expected 0 <= empty ({empty_closed}) < held ({thin_held}) < open ({open_reading}) <= 1"
        )
    grip_open_min = round(max(thin_held + 0.05, open_reading * 0.80), 3)
    grip_empty_threshold = round((empty_closed + thin_held) / 2.0, 3)
    return grip_open_min, grip_empty_threshold


def round_xy(pos: tuple[float, float, float]) -> list[float]:
    return [round(float(pos[0]), 4), round(float(pos[1]), 4)]


async def _read_pose_and_opening(arm) -> tuple[tuple[float, float, float], float | None]:
    state = await arm.state()
    if state.tool is None:
        raise RuntimeError(
            "station reported no tool pose; check arm connection and SO-101 calibration"
        )
    pos = state.tool.position
    return (float(pos[0]), float(pos[1]), float(pos[2])), state.gripper_opening


async def _prompt_pose(arm, label: str) -> tuple[float, float, float]:
    input(f"\n>>> {label}\n    Position the limp arm by hand, then press Enter: ")
    pos, opening = await _read_pose_and_opening(arm)
    print(
        f"    Recorded x={pos[0]:.4f} m, y={pos[1]:.4f} m, z={pos[2]:.4f} m "
        f"(gripper={opening if opening is not None else 'n/a'})"
    )
    return pos


async def _prompt_opening(arm, label: str) -> float:
    while True:
        input(f"\n>>> {label}\n    Hold jaws in position, then press Enter: ")
        _, opening = await _read_pose_and_opening(arm)
        if opening is not None:
            print(f"    Recorded gripper_opening={opening:.3f}")
            return float(opening)
        print("    No gripper reading returned; try again.")


def _prompt_float(prompt: str, default: float) -> float:
    raw = input(f"{prompt} [{default}]: ").strip()
    return default if not raw else float(raw)


async def cmd_teach(args: argparse.Namespace) -> int:
    async with StationClient() as station:
        state = await station.state()
        arm_names = [a.arm for a in state.arms]
        if not arm_names:
            print("ERROR: station has no connected arms.")
            return 2
        arm_name = args.arm or arm_names[0]
        await station.resolve_arm_name(arm_name)
        arm = station.arm(arm_name)

        # Safety first: ensure torque is OFF before asking the human to touch the arm.
        arm_state = await arm.state()
        if arm_state.mode == ArmMode.holding:
            print(f"Arm {arm_name!r} currently has torque ON (mode=holding).")
            input("SUPPORT THE ARM WITH YOUR HAND, then press Enter to disable torque: ")
            res = await arm.disable()
            if not res.completed:
                print(f"ERROR: could not disable torque: {res.detail}")
                return 2
            print("Torque is OFF. Keep supporting the arm gently when moving it.")

        # Discover cameras and save live test snapshots so user can verify roles.
        cameras = sorted(await station.camera_names())
        print(f"\nDiscovered cameras: {cameras}")
        for cam in cameras:
            try:
                frame = await station.camera_jpeg(cam)
                out_img = Path(f"/tmp/calib_{cam}.jpg")
                out_img.write_bytes(frame.jpeg)
                print(f"  Saved test snapshot -> {out_img}")
            except Exception as err:  # noqa: BLE001
                print(f"  WARNING: camera {cam} snapshot failed: {err}")

        default_overview = cameras[0] if cameras else "overview"
        default_wrist = cameras[1] if len(cameras) > 1 else default_overview
        overview_cam = (
            input(f"Overview camera name [{default_overview}]: ").strip() or default_overview
        )
        wrist_cam = input(f"Wrist camera name [{default_wrist}]: ").strip() or default_wrist

        print("\n=== STEP 1: Build Plate (Torque OFF) ===")
        plate_pos = await _prompt_pose(
            arm,
            "BUILD PLATE center: close jaws and rest fingertips gently on top of the build plate.",
        )
        if args.four_cups:
            # Skip manual discard teaching in 4-cup quick mode; park discard at a safe side spot.
            discard_pos = (round(plate_pos[0], 4), round(plate_pos[1] - 0.18, 4), 0.04)
        else:
            discard_pos = await _prompt_pose(
                arm,
                "DISCARD PLATE/BOWL drop pose: hold jaws above the discard center, clear of any rim.",
            )

        print("\n=== STEP 2: Ingredient Slots ===")
        slots: dict[str, dict[str, list[float]]] = {}
        slot_pick_z: dict[str, dict[str, float]] = {}
        slot_approach: dict[str, dict[str, list[float]]] = {}
        if args.six_cups or args.four_cups:
            print(
                "Cup-rail mode: place each ingredient across its two cups and guide the OPEN jaws\n"
                "into the hollow gap between the cups at the exact grasp height & angle."
            )
            cup_spots = [
                ("bread", "A", "BREAD slot A (Bottom Bun)"),
                ("bread", "B", "BREAD slot B (Top Bun X)"),
                ("patty", "A", "PATTY slot A"),
                ("lettuce", "A", "LETTUCE slot A"),
            ]
            if args.six_cups:
                cup_spots.append(("tomato", "A", "TOMATO slot A"))
            for ing, slot, desc in cup_spots:
                pos = await _prompt_pose(arm, f"{desc}: center jaws in the cup gap around {ing}.")
                st = await arm.state()
                slots.setdefault(ing, {})[slot] = round_xy(pos)
                slot_pick_z.setdefault(ing, {})[slot] = round(pos[2], 4)
                if st.tool is not None:
                    app = [round(float(v), 4) for v in st.tool.orientation.approach]
                    slot_approach.setdefault(ing, {})[slot] = app
        else:
            print(
                "Place each real ingredient on its actual plate/holder. Guide the OPEN jaws around\n"
                "the piece at the exact height you want the robot to grip (clearing the plate below)."
            )
            for ing in INGREDIENTS:
                slots[ing] = {}
                slot_pick_z[ing] = {}
                for slot in SLOT_NAMES:
                    color = "BLUE" if slot == "A" else "ORANGE"
                    pos = await _prompt_pose(
                        arm, f"{ing.upper()} slot {slot} ({color}): center jaws around real {ing}."
                    )
                    slots[ing][slot] = round_xy(pos)
                    slot_pick_z[ing][slot] = round(pos[2], 4)

        print("\n=== STEP 3: Safe Hover Height ===")
        hover_pos = await _prompt_pose(
            arm,
            "HOVER HEIGHT: lift jaws comfortably above your tallest 5-layer burger + plate rims.",
        )

        print("\n=== STEP 4: Gripper Readings (Torque OFF) ===")
        open_val = await _prompt_opening(arm, "Open the gripper jaws FULLY by hand.")
        empty_val = await _prompt_opening(arm, "Close the gripper jaws FULLY EMPTY by hand.")
        thin_val = await _prompt_opening(
            arm, "Close the jaws gently around your THINNEST ingredient (e.g. tomato/lettuce)."
        )
        grip_open_min, grip_empty_threshold = compute_gripper_thresholds(
            open_val, empty_val, thin_val
        )
        print(
            f"  -> Computed grip_open_min={grip_open_min}, "
            f"grip_empty_threshold={grip_empty_threshold}"
        )

        active_ings = [i for i in INGREDIENTS if i in slots]
        print("\n=== STEP 5: Real Ingredient Thicknesses (mm) ===")
        thickness_m: dict[str, float] = {}
        for ing in active_ings:
            mm = _prompt_float(f"  Thickness of real {ing} in mm", 10.0)
            thickness_m[ing] = round(mm / 1000.0, 4)

        default_notes = (
            "Ingredients sit on small plates labeled with blue tape (slot A) and orange tape "
            "(slot B). Build the burger on the main white plate; discard unwanted pieces on the "
            "red-marked discard plate."
        )
        print("\n=== STEP 6: Table Description for Gemini ===")
        scene_notes = input(f"Scene notes [{default_notes}]: ").strip() or default_notes

        avg_pick_z = sum(z for m in slot_pick_z.values() for z in m.values()) / sum(
            len(m) for m in slot_pick_z.values()
        )
        payload = {
            "arm": arm_name,
            "overview_camera": overview_cam,
            "wrist_camera": wrist_cam,
            "slots": slots,
            "slot_pick_z_m": slot_pick_z,
            "slot_approach": slot_approach,
            "allow_single_slot": args.six_cups or args.four_cups,
            "allow_missing_ingredients": args.four_cups,
            "default_approach": [0.5, 0.0, -0.866] if (args.six_cups or args.four_cups) else None,
            "plate_xy": round_xy(plate_pos),
            "discard_xy": round_xy(discard_pos),
            "plate_top_z_m": round(plate_pos[2], 4),
            "slot_surface_z_m": round(avg_pick_z, 4),
            "block_thickness_m": 0.01,
            "ingredient_thickness_m": thickness_m,
            "pick_z_offset_m": 0.0,
            "unstack_z_offset_m": 0.002,
            "pick_xy_offset_m": [0.0, 0.0],
            "jaw_yaw_radians": 1.5708,
            "place_clearance_m": 0.008,
            "discard_release_z_m": round(discard_pos[2], 4),
            "hover_height_m": round(hover_pos[2], 4),
            "grip_empty_threshold": grip_empty_threshold,
            "grip_open_min": grip_open_min,
            "move_speed_rad_s": 0.3,
            "home_speed_rad_s": 0.15,
            "scene_notes": scene_notes,
        }
        # Validate layout spacing and hover height before saving.
        Settings.model_validate(payload)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(payload, indent=2) + "\n")
        print(f"\nSaved valid real-arm settings to {args.out}")
        print(f"Next: uv run python -m sandwich_bot.calibrate verify --settings {args.out}")
        return 0


async def cmd_verify(args: argparse.Namespace) -> int:
    settings = load(args.settings)
    async with StationClient() as station:
        await station.resolve_arm_name(settings.arm)
        print(f"Arm {settings.arm!r}: OK")
        for cam in (settings.overview_camera, settings.wrist_camera):
            frame = await station.camera_jpeg(cam)
            out_img = Path(f"/tmp/calib_check_{cam}.jpg")
            out_img.write_bytes(frame.jpeg)
            print(f"Camera {cam!r}: OK ({len(frame.jpeg)} bytes -> {out_img})")
        problems = await Motions(RuaArm(station, None, settings.arm), settings).reach_problems()
        if problems:
            print("\nUNREACHABLE TARGETS (scoot these plates closer or adjust jaw_yaw_radians):")
            for p in problems:
                print(f"  - {p}")
            return 1
        print("\nALL TARGETS REACHABLE! Ready for slow test-pick:")
        print(
            f"  uv run python -m sandwich_bot.calibrate test-pick --settings {args.settings} "
            f"--ingredient bread --slot A --place"
        )
        return 0


async def cmd_test_pick(args: argparse.Namespace) -> int:
    if args.speed > MAX_CALIB_SPEED_RAD_S:
        print(f"Refusing speed {args.speed} > safe calibration cap {MAX_CALIB_SPEED_RAD_S} rad/s")
        return 2
    settings = load(args.settings).model_copy(update={"move_speed_rad_s": args.speed})
    async with StationClient() as station:
        await station.resolve_arm_name(settings.arm)
        problems = await Motions(RuaArm(station, None, settings.arm), settings).reach_problems()
        if problems:
            print("Aborting — unreachable targets:\n  " + "\n  ".join(problems))
            return 2
        cameras = [settings.overview_camera, settings.wrist_camera]
        async with station.holding_lease("sandwich-calib", required_cameras=cameras) as lease:
            arm = station.arm(settings.arm)
            if (await arm.state()).mode != ArmMode.holding:
                input("Clear hands from workspace, then press Enter to enable arm torque: ")
                enabled = await arm.enable()
                if not enabled.completed:
                    print(f"ERROR enabling arm: {enabled.detail}")
                    return 2
            motions = Motions(RuaArm(station, lease, settings.arm), settings)
            try:
                home = await motions.go_home()
                if not home.ok:
                    print(f"ERROR homing: {home.detail}")
                    return 2
                print(
                    f"Testing slow pick ({args.speed} rad/s): "
                    f"{args.ingredient} slot {args.slot}..."
                )
                picked = await motions.pick_from_slot(args.ingredient, args.slot)
                opening = (await arm.state()).gripper_opening
                print(f"  pick result: {picked} (live gripper_opening={opening})")
                if not picked.ok or not picked.holding:
                    return 1
                if args.place:
                    placed = await motions.place_on_stack(0, stack=(), ingredient=args.ingredient)
                    print(f"  place result: {placed}")
                    if not placed.ok:
                        return 1
                    if args.unstack:
                        removed = await motions.remove_top_layer(1, stack=(args.ingredient,))
                        print(f"  unstack->discard result: {removed}")
                        if not removed.ok:
                            return 1
                else:
                    discarded = await motions.discard_held()
                    print(f"  discard result: {discarded}")
                return 0
            finally:
                # Never exit while low near plates/holders; return safely to hover.
                await motions.go_home()


def main() -> None:
    parser = argparse.ArgumentParser(prog="sandwich_bot.calibrate")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_teach = sub.add_parser("teach", help="Torque-OFF teach-by-hand calibration wizard")
    p_teach.add_argument("--out", type=Path, default=Path("config/real.json"))
    p_teach.add_argument("--arm", default=None)
    p_teach.add_argument(
        "--six-cups",
        action="store_true",
        help="Teach 6-plate cup-rail layout (1 slot each for patty/lettuce/tomato, A+B for bread)",
    )
    p_teach.add_argument(
        "--four-cups",
        action="store_true",
        help="Teach 4-cup classic-burger layout (bread A+B, patty A, lettuce A; no tomato)",
    )

    p_verify = sub.add_parser("verify", help="Read-only camera & reachability preflight")
    p_verify.add_argument("--settings", type=Path, default=Path("config/real.json"))

    p_pick = sub.add_parser("test-pick", help="Slow powered single pick/place/unstack test")
    p_pick.add_argument("--settings", type=Path, default=Path("config/real.json"))
    p_pick.add_argument("--ingredient", choices=INGREDIENTS, required=True)
    p_pick.add_argument("--slot", choices=SLOT_NAMES, default="A")
    p_pick.add_argument("--place", action="store_true", help="Place picked piece on build plate")
    p_pick.add_argument(
        "--unstack", action="store_true", help="Also test peeling it off into the discard plate"
    )
    p_pick.add_argument("--speed", type=float, default=DEFAULT_CALIB_SPEED_RAD_S)

    args = parser.parse_args()
    fn = {"teach": cmd_teach, "verify": cmd_verify, "test-pick": cmd_test_pick}[args.cmd]
    raise SystemExit(asyncio.run(fn(args)))


if __name__ == "__main__":
    main()
