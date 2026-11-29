"""Types shared by the server, scripted layer maker, and interruptible Gemini order maker."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal

# done: built and confirmed. empty: ingredient unavailable, arm live-verified safe.
# fault: anything uncertain; the kitchen pauses until an operator resets.
LayerOutcome = Literal["done", "empty", "fault"]
OrderOutcome = LayerOutcome

# (ingredient, n_layers_below, total) -> outcome
LayerMaker = Callable[[str, int, int], Awaitable[LayerOutcome]]

# Returns None when the arm is safe to resume, else the reason it is not.
SafetyCheck = Callable[[], Awaitable[str | None]]
StopArm = Callable[[], Awaitable[None]]


@dataclass
class OrderContext:
    """Live context passed to an OrderMaker, including mid-order customer interrupts."""

    order_id: str
    item: str
    request: str
    initial_layers: tuple[str, ...]
    set_step: Callable[[str], None]
    is_stopping: Callable[[], bool]
    _pending_mods: list[str] = field(default_factory=list)
    mod_event: asyncio.Event = field(default_factory=asyncio.Event)

    def push_modification(self, instruction: str) -> None:
        self._pending_mods.append(instruction)
        self.mod_event.set()

    def has_pending_modifications(self) -> bool:
        return bool(self._pending_mods)

    def pop_modifications(self) -> list[str]:
        mods = list(self._pending_mods)
        self._pending_mods.clear()
        self.mod_event.clear()
        return mods


OrderMaker = Callable[[OrderContext], Awaitable[OrderOutcome]]


def order_maker_from_layers(layer_maker: LayerMaker) -> OrderMaker:
    """Adapt a per-layer maker (e.g. scripted mode or tests) into an OrderMaker."""

    async def make_order(ctx: OrderContext) -> OrderOutcome:
        layers = ctx.initial_layers
        if not layers:
            return "empty"
        for index, ingredient in enumerate(layers):
            if ctx.is_stopping():
                return "empty"
            ctx.set_step(f"{ingredient} {index + 1}/{len(layers)}")
            outcome = await layer_maker(ingredient, index, len(layers))
            if outcome != "done":
                return outcome
        return "done"

    return make_order
