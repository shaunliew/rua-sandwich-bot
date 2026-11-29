from sandwich_bot.motions import MotionResult
from sandwich_bot.scripted import make_layer

PLACED = MotionResult(True, False, "placed")


class FakeMotions:
    def __init__(self, picks, place=PLACED, empty=True):
        self.picks = dict(picks)
        self.place = place
        self.empty = empty
        self.calls = []

    async def pick_from_slot(self, ingredient, slot):
        self.calls.append(("pick", ingredient, slot))
        return self.picks[slot]

    async def place_on_stack(self, n_layers_below):
        self.calls.append(("place", n_layers_below))
        return self.place

    async def confirm_empty(self):
        self.calls.append(("confirm_empty",))
        return self.empty


HOLD = MotionResult(True, True, "holding")
EMPTY = MotionResult(True, False, "empty")
FAIL = MotionResult(False, None, "move not clean")


async def test_slot_a_used_when_full():
    motions = FakeMotions({"A": HOLD})
    assert await make_layer(motions)("patty", 1, 3) == "done"
    assert motions.calls == [("pick", "patty", "A"), ("place", 1)]


async def test_slot_b_used_when_a_empty():
    motions = FakeMotions({"A": EMPTY, "B": HOLD})
    assert await make_layer(motions)("patty", 2, 5) == "done"
    assert ("pick", "patty", "B") in motions.calls and ("place", 2) in motions.calls


async def test_both_empty_is_empty():
    motions = FakeMotions({"A": EMPTY, "B": EMPTY})
    assert await make_layer(motions)("patty", 0, 3) == "empty"
    assert motions.calls[-1] == ("confirm_empty",)


async def test_both_empty_but_jaws_blocked_is_fault():
    motions = FakeMotions({"A": EMPTY, "B": EMPTY}, empty=False)
    assert await make_layer(motions)("patty", 0, 3) == "fault"


async def test_failed_move_is_fault():
    motions = FakeMotions({"A": FAIL})
    assert await make_layer(motions)("patty", 0, 3) == "fault"
    assert ("pick", "patty", "B") not in motions.calls


async def test_unknown_grip_is_fault():
    motions = FakeMotions({"A": MotionResult(True, None, "no reading")})
    assert await make_layer(motions)("patty", 0, 3) == "fault"


async def test_failed_place_is_fault():
    motions = FakeMotions({"A": HOLD}, place=MotionResult(False, True, "jaws blocked"))
    assert await make_layer(motions)("patty", 0, 3) == "fault"


async def test_single_empty_slot_never_tries_missing_b():
    from types import SimpleNamespace

    motions = FakeMotions({"A": EMPTY})
    motions.s = SimpleNamespace(slots={"patty": {"A": (0.1, 0.2)}})
    assert await make_layer(motions)("patty", 1, 3) == "empty"
    assert motions.calls == [("pick", "patty", "A"), ("confirm_empty",)]


async def test_missing_ingredient_never_tries_default_slots():
    from types import SimpleNamespace

    motions = FakeMotions({})
    motions.s = SimpleNamespace(slots={})
    assert await make_layer(motions)("patty", 1, 3) == "empty"
    assert motions.calls == [("confirm_empty",)]
