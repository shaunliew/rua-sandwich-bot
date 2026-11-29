"""Scripted layer maker: no model. Try slot A, then B, then place. Testing and stage backup."""

import logging

from sandwich_bot.kinds import LayerMaker, LayerOutcome, OrderMaker, order_maker_from_layers

log = logging.getLogger(__name__)
SLOTS = ("A", "B")


def make_layer(motions) -> LayerMaker:
    async def make(ingredient: str, n_layers_below: int, total: int) -> LayerOutcome:
        slots_map = getattr(getattr(motions, "s", None), "slots", None)
        slots = slots_map.get(ingredient, {}) if slots_map is not None else SLOTS
        for slot in slots:
            picked = await motions.pick_from_slot(ingredient, slot)
            log.info("pick %s %s: %s", ingredient, slot, picked.detail)
            if not picked.ok or picked.holding is None:
                return "fault"
            if picked.holding:
                placed = await motions.place_on_stack(n_layers_below)
                log.info("place layer %s: %s", n_layers_below + 1, placed.detail)
                return "done" if placed.ok else "fault"
        # Both slots empty: only call it "empty" if the jaws are verifiably free.
        return "empty" if await motions.confirm_empty() is True else "fault"

    return make


def make_order(motions) -> OrderMaker:
    return order_maker_from_layers(make_layer(motions))
