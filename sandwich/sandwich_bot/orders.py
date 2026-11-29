"""In-memory order book. shortcut: in-memory, lost on restart; fine for a demo."""

import itertools
import time
from dataclasses import dataclass, replace
from typing import Literal

from sandwich_bot.menu import DISPLAY_NAMES, MENU

Status = Literal["queued", "making", "ready", "incomplete"]


@dataclass(frozen=True)
class Order:
    id: str
    item: str
    status: Status
    step: str
    created: float
    layers: tuple[str, ...] = ()
    request: str = ""
    modifications: tuple[str, ...] = ()


class OrderBook:
    def __init__(self) -> None:
        self._orders: dict[str, Order] = {}
        self._numbers = itertools.count(1)

    def create(
        self,
        item: str,
        *,
        layers: tuple[str, ...] | None = None,
        request: str | None = None,
    ) -> Order:
        resolved_layers = layers if layers is not None else MENU.get(item, ())
        if request is not None:
            resolved_request = request
        elif item in DISPLAY_NAMES:
            resolved_request = f"{DISPLAY_NAMES[item]} ({', '.join(resolved_layers)})"
        elif resolved_layers:
            resolved_request = f"Custom burger ({', '.join(resolved_layers)})"
        else:
            resolved_request = item
        order = Order(
            f"A{next(self._numbers)}",
            item,
            "queued",
            "",
            time.time(),
            layers=resolved_layers,
            request=resolved_request,
        )
        self._orders[order.id] = order
        return order

    def get(self, order_id: str) -> Order | None:
        return self._orders.get(order_id)

    def next_queued(self) -> Order | None:
        return next((o for o in self._orders.values() if o.status == "queued"), None)

    def start(self, order_id: str) -> None:
        self._update(order_id, status="making")

    def set_step(self, order_id: str, ingredient: str, number: int, total: int) -> None:
        self._update(order_id, step=f"{ingredient} {number}/{total}")

    def set_step_text(self, order_id: str, text: str) -> None:
        self._update(order_id, step=text)

    def add_modification(self, order_id: str, instruction: str) -> Order:
        order = self._orders[order_id]
        updated = replace(order, modifications=(*order.modifications, instruction))
        self._orders[order_id] = updated
        return updated

    def finish(self, order_id: str, ok: bool) -> None:
        self._update(order_id, status="ready" if ok else "incomplete")

    def _update(self, order_id: str, **changes) -> None:
        self._orders[order_id] = replace(self._orders[order_id], **changes)
