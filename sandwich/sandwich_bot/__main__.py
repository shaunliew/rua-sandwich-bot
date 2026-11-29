"""Run the sandwich bot: python -m sandwich_bot --mode scripted|gemini --settings config/sim.json"""

import argparse
import asyncio
import logging
import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from hebbian_rua import StationClient
from hebbian_rua.client.contract.station_api import ArmMode

from sandwich_bot import scripted
from sandwich_bot.motions import Motions, RuaArm
from sandwich_bot.server import create_app
from sandwich_bot.settings import Settings, load

log = logging.getLogger("sandwich_bot")
REPO_ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT_ATTEMPTS = 3


async def camera_problem(station, settings: Settings) -> str | None:
    """None if both configured cameras are listed and return a snapshot."""
    cameras = {settings.overview_camera, settings.wrist_camera}
    listed = set(await station.camera_names())
    if missing := cameras - listed:
        return f"cameras not listed by the station: {sorted(missing)} (listed: {sorted(listed)})"
    for camera in sorted(cameras):
        for attempt in range(SNAPSHOT_ATTEMPTS):
            try:
                await station.camera_jpeg(camera)
                break
            # The media companion fails in varied ways (timeouts, HTTP errors); we report it.
            except Exception as error:  # noqa: BLE001
                if attempt == SNAPSHOT_ATTEMPTS - 1:
                    return f"camera {camera} gives no snapshot: {error}"
                await asyncio.sleep(1)
    return None


async def run(args: argparse.Namespace) -> int:
    settings = load(args.settings)
    if args.mode == "gemini" and not os.environ.get("GEMINI_API_KEY"):
        log.error("gemini mode needs GEMINI_API_KEY in %s", REPO_ROOT / ".env")
        return 2
    async with StationClient() as station:
        try:
            await station.resolve_arm_name(settings.arm)
        except ValueError as error:
            log.error("arm %r not served by the station: %s", settings.arm, error)
            return 2
        if problem := await camera_problem(station, settings):
            log.error("preflight failed: %s", problem)
            return 2
        reach = await Motions(RuaArm(station, None, settings.arm), settings).reach_problems()
        if reach:
            log.error("preflight failed, unreachable targets:\n  %s", "\n  ".join(reach))
            return 2
        cameras = [settings.overview_camera, settings.wrist_camera]
        async with station.holding_lease("sandwich-bot", required_cameras=cameras) as lease:
            arm = station.arm(settings.arm)
            if (await arm.state()).mode != ArmMode.holding:
                enabled = await arm.enable()
                if not enabled.completed:
                    log.error("could not enable the arm: %s", enabled.detail)
                    return 2
            motions = Motions(RuaArm(station, lease, settings.arm), settings)
            home = await motions.go_home()
            if not home.ok:
                log.error("could not reach home: %s", home.detail)
                return 2

            async def check_safe() -> str | None:
                if (await arm.state()).mode != ArmMode.holding:
                    return "arm is not enabled"
                # Read only: commanding an open here could drop a piece still in the jaws.
                if await motions.jaws_free() is not True:
                    return (
                        "gripper is not open and empty. This app holds the arm: stop it (Ctrl+C), "
                        "open the gripper / rehome with the viewer or CLI, restart it, re-order"
                    )
                return await camera_problem(station, settings)

            if args.mode == "gemini":
                from sandwich_bot import agent

                maker = agent.make_order(motions, station, settings, args.model)
            else:
                maker = scripted.make_order(motions)
            app = create_app(maker, check_safe=check_safe, stop_arm=motions.request_stop)
            server = uvicorn.Server(uvicorn.Config(app, host=args.host, port=args.port))
            log.info("serving on http://%s:%s (%s mode)", args.host, args.port, args.mode)
            await server.serve()
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="sandwich_bot")
    parser.add_argument("--mode", choices=("scripted", "gemini"), default="scripted")
    parser.add_argument("--settings", type=Path, default=Path("config/sim.json"))
    parser.add_argument(
        "--host", default="0.0.0.0", help="0.0.0.0 so phones on the hotspot can order"
    )
    parser.add_argument("--port", type=int, default=8000)  # the passport pager calls :8000
    parser.add_argument("--model", default="gemini-4-hydrogen")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    load_dotenv(REPO_ROOT / ".env")
    try:
        raise SystemExit(asyncio.run(run(args)))
    except KeyboardInterrupt:
        # uvicorn re-raises Ctrl+C after its graceful shutdown; the lease is already returned.
        log.info("stopped")


if __name__ == "__main__":
    main()
