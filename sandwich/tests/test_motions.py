from types import SimpleNamespace

from sandwich_bot.motions import Motions, preview_problem
from sandwich_bot.settings import load

SETTINGS = load("config/sim.json")


class FakeArm:
    """Scripted stand-in for RuaArm. Openings are read in order from `readings`."""

    def __init__(
        self,
        readings=(),
        preview=None,
        move_ok=True,
        limited_at=None,
        stopped_at=None,
        grip_ok=True,
        grip_stopped_at=None,
        tool_pos=(0.22, 0.02, 0.03),
    ):
        self.readings = list(readings)
        self.preview = preview
        self.move_ok = move_ok
        self.limited_at = limited_at
        self.stopped_at = stopped_at
        self.grip_ok = grip_ok
        self.grip_stopped_at = grip_stopped_at
        self.tool_pos = tool_pos
        self.calls = []

    async def preview_problem(self, xyz, orientation, speed):
        self.calls.append(("preview", xyz, orientation, speed))
        return self.preview

    async def move(self, xyz, orientation, speed):
        self.calls.append(("move", xyz, orientation, speed))
        moves = sum(1 for c in self.calls if c[0] == "move")
        if self.stopped_at == moves:
            return False, True, "stopped"
        if self.limited_at == moves:
            return False, False, "limited"
        return self.move_ok, False, "completed"

    async def gripper(self, opening):
        self.calls.append(("gripper", opening))
        grips = sum(1 for c in self.calls if c[0] == "gripper")
        if self.grip_stopped_at == grips:
            return False, True, "Stopped and holding"
        return self.grip_ok, False, "completed" if self.grip_ok else "failed"

    async def opening(self):
        self.calls.append(("read",))
        return self.readings.pop(0)

    async def stop(self):
        self.calls.append(("stop",))

    async def tool_xyz(self):
        self.calls.append(("tool_xyz",))
        return self.tool_pos

    def kinds(self):
        return [c[0] for c in self.calls]


def projection(kind="projected", within=True, reason=None):
    return SimpleNamespace(
        outcome=SimpleNamespace(kind=kind, within_tolerance=within, reason=reason)
    )


def test_preview_problem_accepts_within_tolerance():
    assert preview_problem(projection()) is None


def test_refused_preview_is_a_problem():
    refused = SimpleNamespace(status="refused", reason="not_enabled", detail="arm off")
    assert "refused" in preview_problem(refused)


def test_unavailable_preview_is_a_problem():
    assert "unavailable" in preview_problem(projection(kind="unavailable", reason="no model"))


def test_out_of_tolerance_preview_is_a_problem():
    assert "tolerance" in preview_problem(projection(within=False, reason="self collision"))


async def test_refused_preview_is_not_ok_and_no_move():
    arm = FakeArm(readings=[1.0], preview="refused: not_enabled")
    result = await Motions(arm, SETTINGS).pick_from_slot("patty", "A")
    assert not result.ok
    assert "move" not in arm.kinds()


async def test_limited_move_is_not_ok():
    arm = FakeArm(readings=[1.0], limited_at=2)
    result = await Motions(arm, SETTINGS).pick_from_slot("patty", "A")
    assert not result.ok and not result.stopped
    assert arm.kinds().count("move") == 2


async def test_stopped_move_reports_stopped():
    arm = FakeArm(readings=[1.0, 0.3], stopped_at=2)
    result = await Motions(arm, SETTINGS).pick_from_slot("patty", "A")
    assert not result.ok and result.stopped and result.holding is True


async def test_stopped_with_open_jaws_reports_not_holding():
    arm = FakeArm(readings=[1.0, 1.0], stopped_at=1)
    result = await Motions(arm, SETTINGS).pick_from_slot("patty", "A")
    assert not result.ok and result.stopped and result.holding is False


async def test_stopped_gripper_reports_stopped():
    arm = FakeArm(readings=[1.0, 0.0], grip_stopped_at=2)
    result = await Motions(arm, SETTINGS).pick_from_slot("bread", "B")
    assert not result.ok and result.stopped and result.holding is False


async def test_recover_after_stop_lifts_straight_up_and_reads_grip():
    arm = FakeArm(readings=[0.35], tool_pos=(0.18, -0.05, 0.02))
    motions = Motions(arm, SETTINGS)
    await motions.request_stop()
    res = await motions.recover_after_stop()
    assert res.ok and res.holding is True
    moves = [c[1] for c in arm.calls if c[0] == "move"]
    assert moves == [(0.18, -0.05, SETTINGS.hover_height_m)]


async def test_gripper_command_not_completed_is_not_ok():
    arm = FakeArm(grip_ok=False)
    result = await Motions(arm, SETTINGS).pick_from_slot("patty", "A")
    assert not result.ok


async def test_pick_reports_empty_when_jaw_closes_fully():
    arm = FakeArm(readings=[1.0, 0.0])
    result = await Motions(arm, SETTINGS).pick_from_slot("patty", "A")
    assert (result.ok, result.holding) == (True, False)


async def test_pick_holding_after_lift():
    arm = FakeArm(readings=[1.0, 0.3, 0.3])
    result = await Motions(arm, SETTINGS).pick_from_slot("tomato", "B")
    assert (result.ok, result.holding) == (True, True)
    moves = [c[1] for c in arm.calls if c[0] == "move"]
    hover, down = moves[0], moves[1]
    x, y = SETTINGS.slots["tomato"]["B"]
    dx, dy = SETTINGS.pick_xy_offset_m
    assert hover == (x + dx, y + dy, SETTINGS.hover_height_m)
    assert down == (x + dx, y + dy, SETTINGS.pick_z())


async def test_grip_lost_during_lift_is_fault():
    arm = FakeArm(readings=[1.0, 0.3, 0.0])
    result = await Motions(arm, SETTINGS).pick_from_slot("patty", "A")
    assert not result.ok
    assert "dropped" in result.detail


async def test_none_gripper_reading_is_unknown():
    arm = FakeArm(readings=[1.0, None])
    result = await Motions(arm, SETTINGS).pick_from_slot("patty", "A")
    assert result.holding is None
    assert not result.ok


async def test_blocked_open_before_pick_is_not_ok():
    arm = FakeArm(readings=[0.4])
    result = await Motions(arm, SETTINGS).pick_from_slot("patty", "A")
    assert not result.ok
    assert "move" not in arm.kinds()


async def test_place_opens_and_lifts():
    arm = FakeArm(readings=[1.0])
    result = await Motions(arm, SETTINGS).place_on_stack(2)
    assert (result.ok, result.holding) == (True, False)
    assert arm.kinds()[-1] == "move"
    down = [c[1] for c in arm.calls if c[0] == "move"][1]
    (x, y), (dx, dy) = SETTINGS.plate_xy, SETTINGS.pick_xy_offset_m
    assert down == (x + dx, y + dy, SETTINGS.layer_top_z(2) + SETTINGS.place_clearance_m)


async def test_discard_held_moves_to_discard_and_opens():
    arm = FakeArm(readings=[1.0])
    result = await Motions(arm, SETTINGS).discard_held()
    assert (result.ok, result.holding) == (True, False)
    moves = [c[1] for c in arm.calls if c[0] == "move"]
    (x, y), (dx, dy) = SETTINGS.discard_xy, SETTINGS.pick_xy_offset_m
    assert moves[1] == (x + dx, y + dy, SETTINGS.discard_release_z())


async def test_remove_top_layer_grips_shallow_and_discards():
    # open before grip (1.0), close on top layer (0.3), lifted (0.3), open on discard (1.0)
    arm = FakeArm(readings=[1.0, 0.3, 0.3, 1.0])
    result = await Motions(arm, SETTINGS).remove_top_layer(3)
    assert (result.ok, result.holding) == (True, False)
    moves = [c[1] for c in arm.calls if c[0] == "move"]
    (px, py), (dx, dy) = SETTINGS.plate_xy, SETTINGS.pick_xy_offset_m
    assert moves[1] == (px + dx, py + dy, SETTINGS.unstack_z(3))
    rx, ry = SETTINGS.discard_xy
    assert moves[4] == (rx + dx, ry + dy, SETTINGS.discard_release_z())


async def test_confirm_empty():
    assert await Motions(FakeArm(readings=[1.0]), SETTINGS).confirm_empty() is True
    assert await Motions(FakeArm(readings=[0.4]), SETTINGS).confirm_empty() is False
    assert await Motions(FakeArm(readings=[None]), SETTINGS).confirm_empty() is None
    assert await Motions(FakeArm(grip_ok=False), SETTINGS).confirm_empty() is None


async def test_go_home_moves_slowly():
    arm = FakeArm()
    result = await Motions(arm, SETTINGS).go_home()
    assert result.ok
    speeds = {c[3] for c in arm.calls if c[0] in ("preview", "move")}
    assert speeds == {SETTINGS.home_speed_rad_s}
    assert SETTINGS.home_speed_rad_s < SETTINGS.move_speed_rad_s


async def test_reach_problems_checks_every_target():
    arm = FakeArm()
    assert await Motions(arm, SETTINGS).reach_problems() == []
    targets = {c[1] for c in arm.calls if c[0] == "preview"}
    slots = sum(len(s) for s in SETTINGS.slots.values())
    # slots (hover+pick) + plate (hover+max_layers) + unstack (max_layers) + discard (hover+drop)
    assert len(targets) >= 2 * slots + 1 + SETTINGS.max_layers + 2


async def test_reach_problems_reports_unreachable():
    arm = FakeArm(preview="preview out of tolerance: joint limit")
    problems = await Motions(arm, SETTINGS).reach_problems()
    assert problems and all("out of tolerance" in p for p in problems)


async def test_jaws_free_is_passive():
    arm = FakeArm(readings=[1.0])
    assert await Motions(arm, SETTINGS).jaws_free() is True
    assert "gripper" not in arm.kinds()
    assert await Motions(FakeArm(readings=[0.2]), SETTINGS).jaws_free() is False
    assert await Motions(FakeArm(readings=[None]), SETTINGS).jaws_free() is None


async def test_stopped_angled_pick_recovers_without_rotating():
    settings = SETTINGS.model_copy(update={"slot_approach": {"patty": {"A": (0.5, 0.0, -0.866)}}})
    arm = FakeArm(readings=[1.0, 0.3, 0.3], stopped_at=2)
    motions = Motions(arm, settings)
    assert (await motions.pick_from_slot("patty", "A")).stopped
    assert (await motions.recover_after_stop()).ok
    moves = [c for c in arm.calls if c[0] == "move"]
    assert moves[-1][1] == (*arm.tool_pos[:2], settings.hover_height_m)
    assert moves[-1][2].approach.root == [0.5, 0.0, -0.866]


async def test_per_slot_orientation_used_for_pick_and_preview():
    settings = SETTINGS.model_copy(update={"slot_approach": {"patty": {"A": (0.5, 0.0, -0.866)}}})
    arm = FakeArm(readings=[1.0, 0.3, 0.3])
    motions = Motions(arm, settings)
    assert (await motions.pick_from_slot("patty", "A")).holding
    assert all(
        c[2].approach.root == [0.5, 0.0, -0.866] for c in arm.calls if c[0] in ("move", "preview")
    )
    arm.calls.clear()
    assert await motions.reach_problems() == []
    assert arm.calls[4][2].approach.root == [0.5, 0.0, -0.866]


async def test_failed_recovery_lift_does_not_move_sideways():
    arm = FakeArm(readings=[0.3], preview="cup obstructs lift")
    result = await Motions(arm, SETTINGS).recover_after_stop()
    assert not result.ok
    previews = [c for c in arm.calls if c[0] == "preview"]
    assert len(previews) == 1
    assert previews[0][1][:2] == arm.tool_pos[:2]
    assert "move" not in arm.kinds()


async def test_plate_approach_used_for_place_unstack_home_and_preflight():
    for approach in (None, (0.2, 0.02, -0.98)):
        settings = type(SETTINGS).model_validate(
            {**SETTINGS.model_dump(), "plate_approach": approach}
        )
        arm = FakeArm(readings=[1.0, 1.0, 0.3, 0.3, 1.0])
        motions = Motions(arm, settings)
        assert (await motions.place_on_stack(0)).ok
        assert (await motions.remove_top_layer(1)).ok
        assert (await motions.go_home()).ok
        assert await motions.reach_problems() == []
        plate_xy = motions._grip_xy(settings.plate_xy)
        discard_xy = motions._grip_xy(settings.discard_xy)
        for call in arm.calls:
            if call[0] not in ("preview", "move"):
                continue
            if call[1][:2] in (plate_xy, settings.plate_xy):
                expected = list(approach) if approach else motions.orientation.approach
                actual = call[2].approach
                assert (actual.root if approach else actual) == expected
            elif call[1][:2] == discard_xy:
                assert call[2] == motions.orientation
