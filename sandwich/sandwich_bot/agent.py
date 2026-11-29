"""Interruptible order-level Gemini agent.

Gemini decides which slots hold each ingredient, builds dynamic/custom orders, and replans
when a customer interrupts mid-motion or mid-build (discarding held pieces or unstacking
top layers). Code owns every coordinate, enforces safety checks, and tracks physical state.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from google import genai
from google.genai import types

from sandwich_bot.kinds import OrderContext, OrderMaker, OrderOutcome
from sandwich_bot.menu import INGREDIENTS
from sandwich_bot.settings import Settings

log = logging.getLogger(__name__)
MAX_TOOL_CALLS_PER_ORDER = 40
SLOTS = ("A", "B")
CAMERAS = ("overview", "wrist")

TOOLS = [
    types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name="look",
                description="Take a fresh photo from a camera. overview sees the whole table.",
                parameters_json_schema={
                    "type": "object",
                    "properties": {"camera": {"type": "string", "enum": list(CAMERAS)}},
                    "required": ["camera"],
                },
            ),
            types.FunctionDeclaration(
                name="pick_from_slot",
                description="Pick an ingredient from slot A (blue rails) or slot B (orange rails). "
                "Reports whether the gripper is now holding it.",
                parameters_json_schema={
                    "type": "object",
                    "properties": {
                        "ingredient": {"type": "string", "enum": list(INGREDIENTS)},
                        "slot": {"type": "string", "enum": list(SLOTS)},
                    },
                    "required": ["ingredient", "slot"],
                },
            ),
            types.FunctionDeclaration(
                name="place_on_stack",
                description="Place the currently held ingredient on top of the burger on the "
                "white plate. Automatically attaches a fresh overview photo afterwards.",
                parameters_json_schema={"type": "object", "properties": {}},
            ),
            types.FunctionDeclaration(
                name="discard_held",
                description="Drop the currently held ingredient onto the red discard tray "
                "(use when interrupted while holding an unwanted ingredient). Automatically "
                "attaches a fresh overview photo afterwards.",
                parameters_json_schema={"type": "object", "properties": {}},
            ),
            types.FunctionDeclaration(
                name="remove_top_layer",
                description="Pick the top layer off the burger stack on the white plate and drop "
                "it onto the red discard tray (use to undo/remove a placed layer). Automatically "
                "attaches a fresh overview photo afterwards.",
                parameters_json_schema={"type": "object", "properties": {}},
            ),
            types.FunctionDeclaration(
                name="order_done",
                description="Finish the order once the fresh overview photo confirms every "
                "requested layer is stacked on the white plate in order.",
                parameters_json_schema={
                    "type": "object",
                    "properties": {"summary": {"type": "string"}},
                    "required": ["summary"],
                },
            ),
            types.FunctionDeclaration(
                name="ask_help",
                description="Stop and ask a person for help if an ingredient is missing or "
                "something cannot be recovered safely.",
                parameters_json_schema={
                    "type": "object",
                    "properties": {"reason": {"type": "string"}},
                    "required": ["reason"],
                },
            ),
        ]
    )
]

PROMPT = """You run a sandwich robot arm. Build this customer order on the white plate:
Order request: {request}

Table guide:
- Configured ingredient slots: {slot_guide}. Only use these slots.
- In the sim, slot A rails are BLUE and slot B rails are ORANGE.
- Ingredients:
  * bread: square light-tan slice with brown crust (two slices on table: bottom + top).
  * patty: round dark-brown disc with grill marks.
  * lettuce: green leafy cluster.
  * tomato: bright red round disc with light center.
- White disc = plate where you build the burger (bottom bread first, fillings in middle, top bread last; max {max_layers} layers).
- Red disc with white X = discard tray (handled automatically by discard_held and remove_top_layer).

Rules:
- Call exactly ONE tool per turn.
- Look at the attached overview photo to find whether each needed ingredient sits in slot A (blue) or slot B (orange).
- After place_on_stack, discard_held, or remove_top_layer, a fresh overview photo is attached automatically so you can verify the stack and immediately take the next step.
- If the customer interrupts you mid-order with a change (e.g., "remove lettuce and add tomato"):
  * Check your current holding state, stack list, and the fresh overview photo.
  * If holding an unwanted ingredient, call discard_held().
  * If an unwanted ingredient is already on the plate stack, call remove_top_layer() (repeat if another layer is above it), then pick and place the replacement ingredient, and finish with top bread.
- If a requested ingredient is not on either holder, call ask_help.
- Call order_done only once the final fresh photo shows the completed burger matching the customer's latest request."""


@dataclass
class OrderAgentState:
    holding: bool = False
    holding_item: str | None = None
    stack: list[str] = field(default_factory=list)
    photo_pending: bool = False
    verified_after_action: bool = False


def make_order(
    motions,
    station,
    settings: Settings,
    model: str,
    *,
    client=None,
    clock: Callable[[], float] = time.monotonic,
) -> OrderMaker:
    client = client or genai.Client()
    config = types.GenerateContentConfig(
        tools=TOOLS,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    camera_names = {"overview": settings.overview_camera, "wrist": settings.wrist_camera}

    async def snapshot_content(camera: str, caption: str) -> types.Content | None:
        try:
            frame = await station.camera_jpeg(camera_names[camera])
        except Exception as error:  # noqa: BLE001 - camera errors go back to the model
            log.warning("camera %s snapshot failed: %s", camera, error)
            return None
        return types.Content(
            role="user",
            parts=[
                types.Part.from_text(text=caption),
                types.Part.from_bytes(data=frame.jpeg, mime_type="image/jpeg"),
            ],
        )

    async def give_up(state: OrderAgentState, why: str) -> OrderOutcome:
        log.info("order given up: %s", why)
        if state.holding:
            return "fault"
        return "empty" if await motions.confirm_empty() is True else "fault"

    async def run_order(ctx: OrderContext) -> OrderOutcome:
        state = OrderAgentState()
        motions.clear_stop()
        ctx.set_step("Looking at table...")

        slot_guide = "; ".join(
            f"{ingredient}: {', '.join(slots)}" for ingredient, slots in settings.slots.items()
        )
        prompt_text = PROMPT.format(
            request=ctx.request, max_layers=settings.max_layers, slot_guide=slot_guide
        )
        if settings.scene_notes.strip():
            prompt_text += f"\n\nPhysical table notes (follow these over the default sim guide):\n{settings.scene_notes.strip()}"
        initial_parts = [types.Part.from_text(text=prompt_text)]
        try:
            first_frame = await station.camera_jpeg(camera_names["overview"])
            initial_parts.append(types.Part.from_text(text="Initial photo from overview camera:"))
            initial_parts.append(
                types.Part.from_bytes(data=first_frame.jpeg, mime_type="image/jpeg")
            )
        except Exception as error:  # noqa: BLE001
            log.warning("initial overview snapshot failed: %s", error)
        history: list[types.Content] = [types.Content(role="user", parts=initial_parts)]

        deadline = clock() + settings.order_deadline_s
        tool_calls = 0
        reprompted = False

        async def handle_interrupt(
            state: OrderAgentState, reason: str, *, need_recover: bool
        ) -> tuple[dict, types.Content | None, OrderOutcome | None]:
            ctx.set_step("Stopping arm...")
            if need_recover:
                rec = await motions.recover_after_stop()
                if not rec.ok or rec.holding is None:
                    return {"error": rec.detail}, None, "fault"
                state.holding = rec.holding
                if not state.holding:
                    state.holding_item = None
            else:
                motions.clear_stop()
            mods = ctx.pop_modifications()
            ctx.set_step("Changing order...")
            state.verified_after_action = False
            image = await snapshot_content(
                "overview", "Fresh overview photo right after mid-order interrupt:"
            )
            payload = {
                "interrupted": True,
                "reason": reason,
                "holding": state.holding,
                "holding_item": state.holding_item,
                "stack": list(state.stack),
                "new_customer_instructions": mods,
            }
            return payload, image, None

        async def run_tool(
            name: str, args: dict
        ) -> tuple[dict, types.Content | None, OrderOutcome | None]:
            if name == "look":
                camera = args.get("camera")
                if camera not in camera_names:
                    return {"error": f"camera must be one of {list(CAMERAS)}"}, None, None
                image = await snapshot_content(camera, f"Photo from the {camera} camera:")
                if image is None:
                    return {"error": f"camera {camera} snapshot failed"}, None, None
                state.photo_pending = True
                return {"result": "photo attached below"}, image, None

            if name == "pick_from_slot":
                ingredient = args.get("ingredient")
                slot = args.get("slot")
                if ingredient not in INGREDIENTS:
                    return {"error": f"ingredient must be one of {list(INGREDIENTS)}"}, None, None
                allowed_slots = settings.slots.get(ingredient, {})
                if slot not in allowed_slots:
                    return (
                        {"error": f"{ingredient} only has slots {sorted(allowed_slots)}"},
                        None,
                        None,
                    )
                if state.holding:
                    return (
                        {"error": f"already holding {state.holding_item}; place or discard first"},
                        None,
                        None,
                    )
                ctx.set_step(f"Picking {ingredient} ({slot})")
                picked = await motions.pick_from_slot(ingredient, slot)
                if picked.stopped:
                    payload, image, outcome = await handle_interrupt(
                        state, f"stopped while picking {ingredient} from {slot}", need_recover=True
                    )
                    if outcome is None and state.holding:
                        state.holding_item = ingredient
                        payload["holding_item"] = ingredient
                    return payload, image, outcome
                if not picked.ok or picked.holding is None:
                    return {"error": picked.detail}, None, "fault"
                state.holding = picked.holding
                state.holding_item = ingredient if picked.holding else None
                state.verified_after_action = False
                return (
                    {
                        "result": picked.detail,
                        "holding": state.holding,
                        "holding_item": state.holding_item,
                    },
                    None,
                    None,
                )

            if name == "place_on_stack":
                if not state.holding:
                    return {"error": "not holding anything; pick an ingredient first"}, None, None
                if len(state.stack) >= settings.max_layers:
                    return (
                        {
                            "error": f"stack already at max {settings.max_layers} layers; "
                            "remove_top_layer or discard_held first"
                        },
                        None,
                        None,
                    )
                item = state.holding_item or "layer"
                ctx.set_step(f"Placing {item}")
                placed = await motions.place_on_stack(
                    len(state.stack), stack=tuple(state.stack), ingredient=state.holding_item
                )
                if placed.stopped:
                    payload, image, outcome = await handle_interrupt(
                        state, f"stopped while placing {item}", need_recover=True
                    )
                    if outcome is None and not state.holding:
                        state.stack.append(item)
                        payload["stack"] = list(state.stack)
                    return payload, image, outcome
                if not placed.ok:
                    return {"error": placed.detail}, None, "fault"
                state.stack.append(item)
                state.holding, state.holding_item = False, None
                state.verified_after_action = False
                image = await snapshot_content(
                    "overview", f"Overview photo after placing {item} (stack: {state.stack}):"
                )
                if image is not None:
                    state.photo_pending = True
                return (
                    {
                        "result": placed.detail,
                        "stack": list(state.stack),
                        "photo_attached": image is not None,
                    },
                    image,
                    None,
                )

            if name == "discard_held":
                if not state.holding:
                    return {"error": "not holding anything to discard"}, None, None
                item = state.holding_item or "item"
                ctx.set_step(f"Discarding {item}")
                discarded = await motions.discard_held()
                if discarded.stopped:
                    return await handle_interrupt(
                        state, f"stopped while discarding {item}", need_recover=True
                    )
                if not discarded.ok:
                    return {"error": discarded.detail}, None, "fault"
                state.holding, state.holding_item = False, None
                state.verified_after_action = False
                image = await snapshot_content(
                    "overview", f"Overview photo after discarding {item}:"
                )
                if image is not None:
                    state.photo_pending = True
                return (
                    {
                        "result": discarded.detail,
                        "stack": list(state.stack),
                        "photo_attached": image is not None,
                    },
                    image,
                    None,
                )

            if name == "remove_top_layer":
                if state.holding:
                    return (
                        {"error": f"still holding {state.holding_item}; discard or place it first"},
                        None,
                        None,
                    )
                if not state.stack:
                    return {"error": "stack is empty; nothing to remove"}, None, None
                top = state.stack[-1]
                ctx.set_step(f"Removing {top}")
                removed = await motions.remove_top_layer(len(state.stack), stack=tuple(state.stack))
                if removed.stopped:
                    payload, image, outcome = await handle_interrupt(
                        state, f"stopped while removing {top}", need_recover=True
                    )
                    if outcome is None and state.holding:
                        # Already lifted the top layer off the stack before stopping.
                        state.holding_item = state.stack.pop()
                        payload["holding_item"] = state.holding_item
                        payload["stack"] = list(state.stack)
                    return payload, image, outcome
                if not removed.ok:
                    return {"error": removed.detail}, None, "fault"
                state.stack.pop()
                state.verified_after_action = False
                image = await snapshot_content(
                    "overview", f"Overview photo after removing {top} (stack: {state.stack}):"
                )
                if image is not None:
                    state.photo_pending = True
                return (
                    {
                        "result": removed.detail,
                        "removed": top,
                        "stack": list(state.stack),
                        "photo_attached": image is not None,
                    },
                    image,
                    None,
                )

            if name == "order_done":
                if state.holding:
                    return (
                        {"error": f"still holding {state.holding_item}; place or discard it first"},
                        None,
                        None,
                    )
                if ctx.has_pending_modifications():
                    return (
                        {"error": "a new customer modification just arrived; address it first"},
                        None,
                        None,
                    )
                if not state.stack:
                    return {"error": "plate is empty; build the order first"}, None, None
                if not state.verified_after_action:
                    return (
                        {"error": "look at the fresh photo after your last move before finishing"},
                        None,
                        None,
                    )
                summary = args.get("summary", "order complete")
                log.info("order %s done: %s (stack=%s)", ctx.order_id, summary, state.stack)
                ctx.set_step("Ready!")
                return {"result": "order finished"}, None, "done"

            if name == "ask_help":
                return (
                    {"result": "a person will help"},
                    None,
                    await give_up(state, f"ask_help: {args.get('reason', '')}"),
                )

            return {"error": f"unknown tool {name!r}"}, None, None

        async def inject_pending_modifications() -> OrderOutcome | None:
            if not ctx.has_pending_modifications():
                return None
            payload, image, outcome = await handle_interrupt(
                state, "customer modified order", need_recover=True
            )
            if outcome is not None:
                return outcome
            msg = (
                "LIVE CUSTOMER INTERRUPT! "
                f"New instructions: {payload['new_customer_instructions']}. "
                f"Current holding={payload['holding']} ({payload['holding_item']}), "
                f"current stack on plate={payload['stack']}. "
                "Adjust the burger to satisfy the customer's updated order."
            )
            history.append(types.Content(role="user", parts=[types.Part.from_text(text=msg)]))
            if image is not None:
                history.append(image)
            return None

        while True:
            if ctx.is_stopping():
                return await give_up(state, "server stopping")
            if outcome := await inject_pending_modifications():
                return outcome
            remaining = deadline - clock()
            if remaining <= 0:
                return await give_up(state, "order deadline")

            gen_task = asyncio.create_task(
                client.aio.models.generate_content(model=model, contents=history, config=config)
            )
            mod_task = asyncio.create_task(ctx.mod_event.wait())
            try:
                done, pending = await asyncio.wait(
                    {gen_task, mod_task}, timeout=remaining, return_when=asyncio.FIRST_COMPLETED
                )
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                if not done:
                    return await give_up(state, "model call hit the order deadline")
                if mod_task in done and gen_task not in done:
                    log.info("cancelled in-flight model call for live customer interrupt")
                    continue
                response = gen_task.result()
            except Exception:
                log.exception("model call failed")
                return await give_up(state, "model call failed")

            # If a modification arrived right as the model returned, discard the stale tool plan.
            if ctx.has_pending_modifications():
                continue

            candidate = response.candidates[0] if response.candidates else None
            finish = candidate.finish_reason if candidate else None
            if candidate is not None and finish != types.FinishReason.STOP:
                return await give_up(state, f"incomplete model reply: {finish}")
            content = candidate.content if candidate else None
            calls = (
                [p.function_call for p in (content.parts or []) if p.function_call]
                if content
                else []
            )
            if any(c.partial_args or c.will_continue or not c.name for c in calls):
                return await give_up(state, "incomplete function call in model reply")
            if not calls:
                if reprompted:
                    return await give_up(state, "model made no tool call twice")
                reprompted = True
                if content is not None:
                    history.append(content)
                history.append(
                    types.Content(
                        role="user", parts=[types.Part.from_text(text="Call one of the tools.")]
                    )
                )
                continue
            reprompted = False
            # Keep the model's content as returned: thought signatures may be on any part.
            history.append(content)
            responses: list[types.Part] = []
            images: list[types.Content] = []
            for function_call in calls:
                tool_calls += 1
                if tool_calls > MAX_TOOL_CALLS_PER_ORDER:
                    return await give_up(state, "tool call budget used up")
                if clock() >= deadline:
                    return await give_up(state, "order deadline")
                result, image, outcome = await run_tool(
                    function_call.name, dict(function_call.args or {})
                )
                log.info("%s(%s) -> %s", function_call.name, function_call.args or {}, result)
                if outcome is not None:
                    return outcome
                responses.append(
                    types.Part(
                        function_response=types.FunctionResponse(
                            id=function_call.id, name=function_call.name, response=result
                        )
                    )
                )
                if image is not None:
                    images.append(image)
            history.append(types.Content(role="user", parts=responses))
            history.extend(images)
            if state.photo_pending:
                state.verified_after_action = True
                state.photo_pending = False

    return run_order
