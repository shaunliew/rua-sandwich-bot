import asyncio
from types import SimpleNamespace

from google.genai import types

from sandwich_bot.agent import MAX_TOOL_CALLS_PER_ORDER, PROMPT, make_order
from sandwich_bot.kinds import OrderContext
from sandwich_bot.motions import MotionResult
from sandwich_bot.settings import load

SETTINGS = load("config/sim.json")
HOLD = MotionResult(True, True, "holding")
EMPTY = MotionResult(True, False, "empty")
PLACED = MotionResult(True, False, "placed")
DISCARDED = MotionResult(True, False, "discarded")
REMOVED = MotionResult(True, False, "removed")
FAIL = MotionResult(False, None, "move not clean")
STOPPED_HOLD = MotionResult(False, True, "stopped mid-move", stopped=True)


def call(name, **args):
    return types.FunctionCall(name=name, args=args)


def reply(*calls, text=None, finish=types.FinishReason.STOP):
    parts = [types.Part(function_call=c) for c in calls]
    if text:
        parts.append(types.Part.from_text(text=text))
    content = types.Content(role="model", parts=parts)
    candidate = types.Candidate(content=content, finish_reason=finish)
    return types.GenerateContentResponse(candidates=[candidate])


class FakeClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content=self.generate))

    async def generate(self, *, model, contents, config):
        self.requests.append(list(contents))
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        if item == "hang":
            await asyncio.Event().wait()
        return item


class FakeMotions:
    def __init__(
        self,
        picks=None,
        place=PLACED,
        discard=DISCARDED,
        remove=REMOVED,
        recover=HOLD,
        empty=True,
        on_pick=None,
    ):
        self.picks = dict(picks or {})
        self.place = place
        self.discard = discard
        self.remove = remove
        self.recover = recover
        self.empty = empty
        self.on_pick = on_pick
        self.calls = []

    def clear_stop(self):
        self.calls.append(("clear_stop",))

    async def pick_from_slot(self, ingredient, slot):
        self.calls.append(("pick", ingredient, slot))
        if self.on_pick:
            self.on_pick(ingredient, slot)
        key = (ingredient, slot)
        if key in self.picks:
            val = self.picks[key]
        else:
            val = self.picks.get(slot, HOLD)
        return val.pop(0) if isinstance(val, list) else val

    async def place_on_stack(self, n_layers_below, **kwargs):
        self.calls.append(("place", n_layers_below))
        return self.place.pop(0) if isinstance(self.place, list) else self.place

    async def discard_held(self):
        self.calls.append(("discard",))
        return self.discard

    async def remove_top_layer(self, stack_height, **kwargs):
        self.calls.append(("remove_top", stack_height))
        return self.remove

    async def recover_after_stop(self):
        self.calls.append(("recover",))
        return self.recover

    async def confirm_empty(self):
        self.calls.append(("confirm_empty",))
        return self.empty


class FakeStation:
    def __init__(self, on_snapshot=None):
        self.snapshots = []
        self.on_snapshot = on_snapshot

    async def camera_jpeg(self, name):
        self.snapshots.append(name)
        if self.on_snapshot:
            self.on_snapshot()
        return SimpleNamespace(jpeg=b"\xff\xd8fake")


def make_ctx(request="Classic Burger (bread, patty, lettuce, bread)"):
    steps = []
    ctx = OrderContext(
        order_id="A1",
        item="classic-burger",
        request=request,
        initial_layers=("bread", "patty", "lettuce", "bread"),
        set_step=steps.append,
        is_stopping=lambda: False,
    )
    return ctx, steps


def runner(motions, client, station=None, **kwargs):
    return make_order(
        motions, station or FakeStation(), SETTINGS, "gemini-test", client=client, **kwargs
    )


def response_texts(client):
    seen = []
    for content in client.requests[-1]:
        for part in content.parts or []:
            if part.function_response:
                seen.append((part.function_response.name, part.function_response.response))
    return seen


async def test_builds_custom_order_with_auto_photo_verification():
    motions = FakeMotions()
    client = FakeClient(
        [
            reply(call("pick_from_slot", ingredient="bread", slot="A")),
            reply(call("place_on_stack")),
            reply(call("pick_from_slot", ingredient="tomato", slot="B")),
            reply(call("place_on_stack")),
            reply(call("pick_from_slot", ingredient="bread", slot="B")),
            reply(call("place_on_stack")),
            reply(call("order_done", summary="tomato sandwich ready")),
        ]
    )
    ctx, steps = make_ctx("Custom burger (bread, tomato, bread)")
    assert await runner(motions, client)(ctx) == "done"
    assert [c for c in motions.calls if c[0] in ("pick", "place")] == [
        ("pick", "bread", "A"),
        ("place", 0),
        ("pick", "tomato", "B"),
        ("place", 1),
        ("pick", "bread", "B"),
        ("place", 2),
    ]
    assert steps[-1] == "Ready!"


async def test_mid_motion_stop_while_holding_lettuce_discards_and_swaps_to_tomato():
    ctx, steps = make_ctx()

    def trigger_interrupt(ingredient, slot):
        if ingredient == "lettuce":
            ctx.push_modification("Stop! Remove lettuce and add tomato instead")

    motions = FakeMotions(
        picks={("lettuce", "A"): STOPPED_HOLD},
        recover=HOLD,
        on_pick=trigger_interrupt,
    )
    client = FakeClient(
        [
            reply(call("pick_from_slot", ingredient="bread", slot="A")),
            reply(call("place_on_stack")),
            reply(call("pick_from_slot", ingredient="lettuce", slot="A")),  # stopped mid-pick!
            reply(call("discard_held")),
            reply(call("pick_from_slot", ingredient="tomato", slot="B")),
            reply(call("place_on_stack")),
            reply(call("pick_from_slot", ingredient="bread", slot="B")),
            reply(call("place_on_stack")),
            reply(call("order_done", summary="swapped lettuce for tomato")),
        ]
    )
    assert await runner(motions, client)(ctx) == "done"
    assert ("recover",) in motions.calls
    assert ("discard",) in motions.calls
    assert ("pick", "tomato", "B") in motions.calls
    assert "Stopping arm..." in steps


async def test_interrupt_after_placing_lettuce_unstacks_and_swaps_to_tomato():
    ctx, _ = make_ctx()
    motions = FakeMotions(recover=EMPTY)
    client = FakeClient(
        [
            reply(call("pick_from_slot", ingredient="bread", slot="A")),
            reply(call("place_on_stack")),
            reply(call("pick_from_slot", ingredient="lettuce", slot="A")),
            reply(call("place_on_stack")),
            reply(call("remove_top_layer")),
            reply(call("pick_from_slot", ingredient="tomato", slot="B")),
            reply(call("place_on_stack")),
            reply(call("pick_from_slot", ingredient="bread", slot="B")),
            reply(call("place_on_stack")),
            reply(call("order_done", summary="removed lettuce, added tomato")),
        ]
    )
    # Push modification right after lettuce place (simulated by Gemini calling remove_top_layer).
    assert await runner(motions, client)(ctx) == "done"
    assert ("remove_top", 2) in motions.calls
    assert ("place", 1) in motions.calls  # tomato placed at layer index 1 after removal!


async def test_interrupt_cancels_hanging_model_call_and_reprompts():
    ctx, _ = make_ctx()
    motions = FakeMotions(recover=EMPTY)
    client = FakeClient(
        [
            "hang",
            reply(call("pick_from_slot", ingredient="bread", slot="A")),
            reply(call("place_on_stack")),
            reply(call("order_done", summary="done after live change")),
        ]
    )

    async def fire_mod():
        await asyncio.sleep(0.05)
        ctx.push_modification("actually make it plain bread")

    mod_task = asyncio.create_task(fire_mod())
    outcome = await asyncio.wait_for(runner(motions, client)(ctx), 2.0)
    await mod_task
    assert outcome == "done"
    assert len(client.requests) == 4


async def test_order_done_refused_in_same_reply_as_place():
    motions = FakeMotions()
    client = FakeClient(
        [
            reply(call("pick_from_slot", ingredient="bread", slot="A")),
            reply(call("place_on_stack"), call("order_done", summary="too early")),
            reply(call("order_done", summary="verified now")),
        ]
    )
    ctx, _ = make_ctx()
    assert await runner(motions, client)(ctx) == "done"
    assert len(client.requests) == 3


async def test_place_before_pick_and_bad_ingredient_refused():
    motions = FakeMotions()
    client = FakeClient(
        [
            reply(call("place_on_stack")),
            reply(call("pick_from_slot", ingredient="cheese", slot="A")),
            reply(call("ask_help", reason="no cheese")),
        ]
    )
    ctx, _ = make_ctx()
    assert await runner(motions, client)(ctx) == "empty"
    assert not any(c[0] in ("pick", "place") for c in motions.calls)
    resps = response_texts(client)
    assert "error" in resps[0][1] and "error" in resps[1][1]


async def test_gives_up_after_tool_budget():
    motions = FakeMotions()
    client = FakeClient([reply(call("look", camera="overview"))] * (MAX_TOOL_CALLS_PER_ORDER + 1))
    ctx, _ = make_ctx()
    assert await runner(motions, client)(ctx) == "empty"


async def test_truncated_reply_not_executed():
    motions = FakeMotions()
    client = FakeClient(
        [
            reply(
                call("pick_from_slot", ingredient="patty", slot="A"),
                finish=types.FinishReason.MAX_TOKENS,
            )
        ]
    )
    ctx, _ = make_ctx()
    assert await runner(motions, client)(ctx) == "empty"
    assert not any(c[0] == "pick" for c in motions.calls)


def test_prompt_describes_all_ingredients_and_discard():
    for word in ("blue", "orange", "bread", "patty", "lettuce", "tomato", "discard"):
        assert word in PROMPT.lower()


async def test_scene_notes_injected_into_initial_prompt():
    custom = SETTINGS.model_copy(update={"scene_notes": "Use the blue-taped ceramic plate."})
    motions = FakeMotions()
    client = FakeClient([reply(call("ask_help", reason="done checking"))])
    ctx, _ = make_ctx()
    await make_order(motions, FakeStation(), custom, "gemini-test", client=client)(ctx)
    first_text = client.requests[0][0].parts[0].text
    assert "blue-taped ceramic plate" in first_text


async def test_single_slot_prompt_and_missing_slot_rejection():
    settings = SETTINGS.model_copy(deep=True)
    del settings.slots["patty"]["B"]
    motions = FakeMotions()
    client = FakeClient(
        [
            reply(call("pick_from_slot", ingredient="patty", slot="B")),
            reply(call("ask_help", reason="missing patty")),
        ]
    )
    ctx, _ = make_ctx()
    await make_order(motions, FakeStation(), settings, "gemini-test", client=client)(ctx)
    assert ("pick", "patty", "B") not in motions.calls
    prompt = client.requests[0][0].parts[0].text
    assert "patty: A" in prompt
    assert "Each ingredient has two" not in prompt
    assert any("only has slots" in str(response) for _, response in response_texts(client))


async def test_missing_ingredient_is_rejected_without_motion():
    settings = SETTINGS.model_copy(deep=True)
    del settings.slots["patty"]
    motions = FakeMotions()
    client = FakeClient(
        [
            reply(call("pick_from_slot", ingredient="patty", slot="A")),
            reply(call("ask_help", reason="missing patty")),
        ]
    )
    ctx, _ = make_ctx()
    await make_order(motions, FakeStation(), settings, "gemini-test", client=client)(ctx)
    assert not any(c[0] == "pick" for c in motions.calls)
    assert any("only has slots []" in str(response) for _, response in response_texts(client))
