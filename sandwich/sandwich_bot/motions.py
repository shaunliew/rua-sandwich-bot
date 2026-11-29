"""Tested pick, place, discard, unstack and mid-motion stop routines over the RUA SDK.

Code owns every coordinate. Gripper feedback (SDK opening, 0 closed .. 1 open): after a close,
opening at or below grip_empty_threshold means the jaws met nothing; above means holding. After
an open, opening at or above grip_open_min means released; below means something blocks the jaws.
"""

from dataclasses import dataclass
from typing import Protocol

from hebbian_rua.client.contract.station_api import GraspOrientation
from hebbian_rua.client.station_types import ResultOutcome

from sandwich_bot.settings import Settings

OPEN, CLOSED = 1.0, 0.0
XYZ = tuple[float, float, float]


@dataclass(frozen=True)
class MotionResult:
    ok: bool
    holding: bool | None
    detail: str
    stopped: bool = False


class ArmPort(Protocol):
    async def preview_problem(self, xyz: XYZ, orientation, speed: float) -> str | None: ...
    async def move(self, xyz: XYZ, orientation, speed: float) -> tuple[bool, bool, str]: ...
    async def gripper(self, opening: float) -> tuple[bool, bool, str]: ...
    async def opening(self) -> float | None: ...
    async def stop(self) -> None: ...
    async def tool_xyz(self) -> XYZ | None: ...


def preview_problem(result) -> str | None:
    """None if a preview answer is safe to execute, else why not."""
    if getattr(result, "status", None) == "refused":
        return f"preview refused: {result.reason}: {result.detail}"
    outcome = result.outcome
    if outcome.kind == "unavailable":
        return f"preview unavailable: {outcome.reason}"
    if not outcome.within_tolerance:
        return f"preview out of tolerance: {outcome.reason}"
    return None


class RuaArm:
    """ArmPort over a StationClient (reads, previews, stop) and its Lease (motion)."""

    def __init__(self, station, lease, name: str) -> None:
        self.station, self.lease, self.name = station, lease, name

    async def preview_problem(self, xyz: XYZ, orientation, speed: float) -> str | None:
        arm = self.station.arm(self.name)
        return preview_problem(
            await arm.preview_pose(list(xyz), orientation, max_joint_speed=speed)
        )

    async def move(self, xyz: XYZ, orientation, speed: float) -> tuple[bool, bool, str]:
        result = await self.lease.arm(self.name).move_to_pose(
            list(xyz), orientation, max_joint_speed=speed
        )
        stopped = result.outcome == ResultOutcome.STOPPED
        ok = result.completed and not result.was_limited
        return ok, stopped, str(result.detail)

    async def gripper(self, opening: float) -> tuple[bool, bool, str]:
        result = await self.lease.arm(self.name).set_gripper(opening)
        stopped = result.outcome == ResultOutcome.STOPPED
        return result.completed, stopped, str(result.detail)

    async def opening(self) -> float | None:
        return (await self.station.arm(self.name).state()).gripper_opening

    async def stop(self) -> None:
        await self.station.arm(self.name).stop()

    async def tool_xyz(self) -> XYZ | None:
        tool = (await self.station.arm(self.name).state()).tool
        if tool is None:
            return None
        return (float(tool.position[0]), float(tool.position[1]), float(tool.position[2]))


class Motions:
    def __init__(self, arm: ArmPort, settings: Settings) -> None:
        self.arm = arm
        self.s = settings
        self.orientation = GraspOrientation(
            approach=list(settings.default_approach) if settings.default_approach else "down",
            jaw_yaw_radians=settings.jaw_yaw_radians,
        )
        self.plate_orientation = (
            GraspOrientation(
                approach=list(settings.plate_approach), jaw_yaw_radians=settings.jaw_yaw_radians
            )
            if settings.plate_approach is not None
            else self.orientation
        )
        self._stop_requested = False
        self._active_orientation = self.orientation

    def _orientation_for(
        self, ingredient: str | None = None, slot: str | None = None
    ) -> GraspOrientation:
        if ingredient and slot:
            app = self.s.slot_approach.get(ingredient, {}).get(slot)
            yaw = self.s.slot_yaw_radians.get(ingredient, {}).get(slot, self.s.jaw_yaw_radians)
            if app is not None or yaw != self.s.jaw_yaw_radians:
                return GraspOrientation(
                    approach=list(app) if app is not None else self.orientation.approach,
                    jaw_yaw_radians=yaw,
                )
        return self.orientation

    def _grip_xy(self, centre: tuple[float, float]) -> tuple[float, float]:
        dx, dy = self.s.pick_xy_offset_m
        return centre[0] + dx, centre[1] + dy

    async def request_stop(self) -> None:
        """Halt the active motion immediately while keeping torque holding in place."""
        self._stop_requested = True
        await self.arm.stop()

    def clear_stop(self) -> None:
        self._stop_requested = False

    async def _holding_now(self) -> bool | None:
        opening = await self.arm.opening()
        if opening is None:
            return None
        return self.s.grip_empty_threshold < opening < self.s.grip_open_min

    async def _move(
        self,
        xyz: XYZ,
        speed: float | None = None,
        *,
        ignore_stop: bool = False,
        orientation: GraspOrientation | None = None,
    ) -> MotionResult | None:
        """None on success, else the failed or stopped result."""
        if not ignore_stop and self._stop_requested:
            return MotionResult(False, await self._holding_now(), "stopped before move", True)
        speed = speed or self.s.move_speed_rad_s
        orient = orientation or self.orientation
        problem = await self.arm.preview_problem(xyz, orient, speed)
        if problem is not None:
            return MotionResult(False, None, f"{problem} at {xyz}")
        self._active_orientation = orient
        ok, stopped, detail = await self.arm.move(xyz, orient, speed)
        if stopped or (not ignore_stop and self._stop_requested and not ok):
            return MotionResult(
                False, await self._holding_now(), f"stopped moving to {xyz}: {detail}", True
            )
        return None if ok else MotionResult(False, None, f"move to {xyz} not clean: {detail}")

    async def _open_released(self) -> MotionResult | None:
        """Open the jaws and check they opened freely. None on success."""
        if self._stop_requested:
            return MotionResult(False, await self._holding_now(), "stopped before open", True)
        completed, stopped, detail = await self.arm.gripper(OPEN)
        if stopped or (self._stop_requested and not completed):
            return MotionResult(
                False, await self._holding_now(), f"stopped while opening: {detail}", True
            )
        if not completed:
            return MotionResult(False, None, f"open did not complete: {detail}")
        opening = await self.arm.opening()
        if opening is None:
            return MotionResult(False, None, "no gripper reading after open")
        if opening < self.s.grip_open_min:
            return MotionResult(False, True, f"jaws blocked after open (opening {opening:.2f})")
        return None

    async def _sequence(
        self, *points: XYZ, orientation: GraspOrientation | None = None
    ) -> MotionResult | None:
        for xyz in points:
            if failed := await self._move(xyz, orientation=orientation):
                return failed
        return None

    async def recover_after_stop(self) -> MotionResult:
        """After an in-flight stop, lift straight up to hover and report live grip state."""
        self._stop_requested = False
        pos = await self.arm.tool_xyz()
        if pos is not None and pos[2] < self.s.hover_height_m - 0.005:
            lift = (pos[0], pos[1], self.s.hover_height_m)
            failed = await self._move(lift, ignore_stop=True, orientation=self._active_orientation)
            if failed is not None:
                return failed
        holding = await self._holding_now()
        if holding is None:
            return MotionResult(False, None, "no gripper reading after stop recovery")
        return MotionResult(True, holding, f"recovered at hover (holding={holding})")

    async def pick_from_slot(self, ingredient: str, slot: str) -> MotionResult:
        x, y = self._grip_xy(self.s.slots[ingredient][slot])
        z = self.s.pick_z(ingredient, slot)
        orient = self._orientation_for(ingredient, slot)
        app = self.s.slot_approach.get(ingredient, {}).get(slot)
        if app is not None and app[2] > -0.5:
            # Horizontal slide-in: approach from 6 cm in front of the cup gap, slide in, lift.
            ax, ay = app[0], app[1]
            norm = max((ax * ax + ay * ay) ** 0.5, 1e-6)
            standoff = (x - 0.06 * ax / norm, y - 0.06 * ay / norm, z + 0.015)
            approach_seq = (standoff, (x, y, z))
            lift_pose = (x, y, min(z + 0.03, self.s.hover_height_m + 0.02))
        else:
            hover = (x, y, self.s.hover_height_m)
            approach_seq = (hover, (x, y, z))
            lift_pose = hover
        if failed := await self._open_released() or await self._sequence(
            *approach_seq, orientation=orient
        ):
            return failed
        if self._stop_requested:
            return MotionResult(False, False, "stopped before closing jaws", True)
        completed, stopped, detail = await self.arm.gripper(CLOSED)
        if stopped or (self._stop_requested and not completed):
            return MotionResult(
                False, await self._holding_now(), f"stopped while closing: {detail}", True
            )
        if not completed:
            return MotionResult(False, None, f"close did not complete: {detail}")
        closed = await self.arm.opening()
        if closed is None:
            return MotionResult(False, None, "no gripper reading after close")
        if failed := await self._move(lift_pose, orientation=orient):
            return failed
        if closed <= self.s.grip_empty_threshold:
            return MotionResult(True, False, f"{ingredient} slot {slot} is empty")
        lifted = await self.arm.opening()
        if lifted is None:
            return MotionResult(False, None, "no gripper reading after lift")
        if lifted <= self.s.grip_empty_threshold:
            return MotionResult(False, False, f"dropped {ingredient} while lifting from {slot}")
        return MotionResult(True, True, f"holding {ingredient} from slot {slot}")

    async def place_on_stack(
        self,
        n_layers_below: int,
        *,
        stack: tuple[str, ...] | list[str] | None = None,
        ingredient: str | None = None,
    ) -> MotionResult:
        x, y = self._grip_xy(self.s.plate_xy)
        release_z = (
            self.s.layer_top_z(n_layers_below, stack=stack, placing=ingredient)
            + self.s.place_clearance_m
        )
        hover, down = (x, y, self.s.hover_height_m), (x, y, release_z)
        if failed := await self._sequence(hover, down, orientation=self.plate_orientation):
            return failed
        if failed := await self._open_released():
            return MotionResult(False, failed.holding, f"place: {failed.detail}", failed.stopped)
        if failed := await self._move(hover, orientation=self.plate_orientation):
            return failed
        return MotionResult(True, False, f"placed layer {n_layers_below + 1}")

    async def discard_held(self) -> MotionResult:
        """Carry whatever is in the jaws to the discard tray, release, and lift clear."""
        x, y = self._grip_xy(self.s.discard_xy)
        hover, drop = (x, y, self.s.hover_height_m), (x, y, self.s.discard_release_z())
        if failed := await self._sequence(hover, drop):
            return failed
        if failed := await self._open_released():
            return MotionResult(False, failed.holding, f"discard: {failed.detail}", failed.stopped)
        if failed := await self._move(hover):
            return failed
        return MotionResult(True, False, "discarded held ingredient")

    async def remove_top_layer(
        self,
        stack_height: int,
        *,
        stack: tuple[str, ...] | list[str] | None = None,
    ) -> MotionResult:
        """Pick the top layer off a stack of `stack_height` (>= 1) and drop it on discard."""
        if stack_height < 1:
            return MotionResult(False, False, "stack is already empty")
        x, y = self._grip_xy(self.s.plate_xy)
        hover = (x, y, self.s.hover_height_m)
        down = (x, y, self.s.unstack_z(stack_height, stack=stack))
        if failed := await self._open_released() or await self._sequence(
            hover, down, orientation=self.plate_orientation
        ):
            return failed
        if self._stop_requested:
            return MotionResult(False, False, "stopped before unstack grip", True)
        completed, stopped, detail = await self.arm.gripper(CLOSED)
        if stopped or (self._stop_requested and not completed):
            return MotionResult(
                False, await self._holding_now(), f"stopped while unstack closing: {detail}", True
            )
        if not completed:
            return MotionResult(False, None, f"unstack close did not complete: {detail}")
        closed = await self.arm.opening()
        if closed is None:
            return MotionResult(False, None, "no gripper reading after unstack close")
        if failed := await self._move(hover, orientation=self.plate_orientation):
            return failed
        if closed <= self.s.grip_empty_threshold:
            return MotionResult(True, False, f"top of stack (layer {stack_height}) was empty")
        lifted = await self.arm.opening()
        if lifted is None:
            return MotionResult(False, None, "no gripper reading after unstack lift")
        if lifted <= self.s.grip_empty_threshold:
            return MotionResult(False, False, f"dropped layer {stack_height} while unstacking")
        discarded = await self.discard_held()
        if not discarded.ok:
            return discarded
        return MotionResult(True, False, f"removed layer {stack_height} to discard tray")

    async def reach_problems(self) -> list[str]:
        """Preview every target the motions use; describe each one the arm cannot reach."""
        hover = self.s.hover_height_m
        targets = []
        for ingredient, slots in self.s.slots.items():
            for slot, centre in slots.items():
                x, y = self._grip_xy(centre)
                orient = self._orientation_for(ingredient, slot)
                targets += [
                    (f"{ingredient} {slot}", (x, y, hover), orient),
                    (f"{ingredient} {slot}", (x, y, self.s.pick_z(ingredient, slot)), orient),
                ]
        x, y = self._grip_xy(self.s.plate_xy)
        targets.append(("plate", (x, y, hover), self.plate_orientation))
        for n in range(self.s.max_layers):
            targets.append(
                (
                    "plate",
                    (x, y, self.s.layer_top_z(n) + self.s.place_clearance_m),
                    self.plate_orientation,
                )
            )
        for height in range(1, self.s.max_layers + 1):
            targets.append(("unstack", (x, y, self.s.unstack_z(height)), self.plate_orientation))
        dx, dy = self._grip_xy(self.s.discard_xy)
        targets += [
            ("discard", (dx, dy, hover), self.orientation),
            ("discard", (dx, dy, self.s.discard_release_z()), self.orientation),
        ]
        problems = []
        for label, xyz, orient in targets:
            problem = await self.arm.preview_problem(xyz, orient, self.s.move_speed_rad_s)
            if problem is not None:
                problems.append(f"{label} at {tuple(round(v, 4) for v in xyz)}: {problem}")
        return problems

    async def go_home(self) -> MotionResult:
        x, y = self.s.plate_xy
        home = (x, y, self.s.hover_height_m)
        return await self._move(
            home, self.s.home_speed_rad_s, orientation=self.plate_orientation
        ) or MotionResult(True, None, "home")

    async def jaws_free(self) -> bool | None:
        """Passive check, no command: True if the jaws read open and free."""
        opening = await self.arm.opening()
        return None if opening is None else opening >= self.s.grip_open_min

    async def confirm_empty(self) -> bool | None:
        completed, _, _ = await self.arm.gripper(OPEN)
        opening = await self.arm.opening() if completed else None
        return None if opening is None else opening >= self.s.grip_open_min
