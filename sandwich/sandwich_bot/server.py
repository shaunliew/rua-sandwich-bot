"""Order API, phone page and the worker that builds one interruptible order at a time."""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from sandwich_bot.kinds import (
    LayerMaker,
    OrderContext,
    OrderMaker,
    SafetyCheck,
    StopArm,
    order_maker_from_layers,
)
from sandwich_bot.menu import DISPLAY_NAMES, FILLINGS, MENU, custom_layers
from sandwich_bot.orders import Order, OrderBook

log = logging.getLogger(__name__)
PAGE = Path(__file__).with_name("static") / "index.html"

KitchenState = Literal["idle", "busy", "waiting_reset", "paused"]


class OrderRequest(BaseModel):
    item: str | None = None
    fillings: list[str] | None = None
    request: str | None = None


class ModifyRequest(BaseModel):
    instruction: str


async def _noop_stop() -> None:
    return None


class Kitchen:
    """Runs queued orders through the maker. Precedence: paused > busy > waiting_reset > idle."""

    def __init__(
        self,
        book: OrderBook,
        order_maker: OrderMaker,
        check_safe: SafetyCheck,
        stop_arm: StopArm = _noop_stop,
    ) -> None:
        self.book = book
        self.order_maker = order_maker
        self.check_safe = check_safe
        self.stop_arm = stop_arm
        self.state: KitchenState = "idle"
        self.detail = ""
        self.stopping = False
        self.changed = asyncio.Event()
        self._active_ctx: OrderContext | None = None

    def poke(self) -> None:
        self.changed.set()

    async def modify(self, order_id: str, instruction: str) -> Order:
        order = self.book.get(order_id)
        if order is None:
            raise HTTPException(404, "unknown order")
        if order.status in ("ready", "incomplete"):
            raise HTTPException(409, f"order {order_id} is already {order.status}")
        updated = self.book.add_modification(order_id, instruction)
        if self._active_ctx is not None and self._active_ctx.order_id == order_id:
            self._active_ctx.push_modification(instruction)
            self.book.set_step_text(order_id, "Stopping arm...")
            try:
                await self.stop_arm()
            except Exception:
                log.exception("stop_arm failed during modify for %s", order_id)
        return updated

    async def run(self) -> None:
        while not self.stopping:
            order = self.book.next_queued() if self.state == "idle" else None
            if order is None:
                await self.changed.wait()
                self.changed.clear()
                continue
            await self._make(order)

    async def _make(self, order: Order) -> None:
        order_id = order.id
        self.book.start(order_id)
        self.state, self.detail = "busy", f"making {order_id}"
        ctx = OrderContext(
            order_id=order_id,
            item=order.item,
            request=order.request,
            initial_layers=order.layers,
            set_step=lambda text: self.book.set_step_text(order_id, text),
            is_stopping=lambda: self.stopping,
        )
        # Carry over any modifications submitted while the order was still queued.
        current = self.book.get(order_id)
        if current is not None:
            for mod in current.modifications:
                ctx.push_modification(mod)
        self._active_ctx = ctx
        try:
            try:
                outcome = await self.order_maker(ctx)
            except asyncio.CancelledError:
                # Forced stop (e.g. a second Ctrl+C): never leave the order "making".
                self.book.finish(order_id, False)
                self.state, self.detail = "paused", f"stopped while making {order_id}; check arm"
                raise
            except Exception:
                log.exception("order %s failed", order_id)
                outcome = "fault"
        finally:
            self._active_ctx = None
        if self.stopping and outcome == "done":
            outcome = "empty"
        self.book.finish(order_id, outcome == "done")
        if outcome == "fault":
            self.state, self.detail = "paused", f"fault while making {order_id}; check the arm"
        else:
            self.state, self.detail = "waiting_reset", "clear the plate and refill, then reset"

    async def reset(self) -> None:
        if self.state == "busy":
            raise HTTPException(409, "busy making an order")
        if self.state == "paused":
            reason = await self.check_safe()
            if reason is not None:
                self.detail = f"still paused: {reason}"
                raise HTTPException(409, self.detail)
        self.state, self.detail = "idle", ""
        self.poke()


def create_app(
    maker: OrderMaker | LayerMaker,
    *,
    check_safe: SafetyCheck,
    stop_arm: StopArm = _noop_stop,
    is_order_maker: bool = True,
) -> FastAPI:
    book = OrderBook()
    order_maker: OrderMaker = maker if is_order_maker else order_maker_from_layers(maker)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        kitchen = Kitchen(book, order_maker, check_safe, stop_arm=stop_arm)
        app.state.kitchen = kitchen
        worker = asyncio.create_task(kitchen.run())
        try:
            yield
        finally:
            kitchen.stopping = True
            kitchen.poke()
            await worker

    app = FastAPI(title="Sandwich Bot", lifespan=lifespan)
    app.state.book = book

    @app.post("/orders")
    async def post_order(req: OrderRequest) -> dict:
        if req.item is not None:
            if req.item not in MENU:
                raise HTTPException(422, f"unknown item {req.item!r}; see /menu")
            order = book.create(req.item)
        elif req.fillings is not None:
            try:
                layers = custom_layers(req.fillings)
            except ValueError as error:
                raise HTTPException(422, str(error)) from error
            extra = f" — note: {req.request.strip()}" if req.request and req.request.strip() else ""
            text = f"Custom burger ({', '.join(layers)}){extra}"
            order = book.create("custom", layers=layers, request=text)
        elif req.request is not None and req.request.strip():
            order = book.create("custom", layers=(), request=req.request.strip())
        else:
            raise HTTPException(422, "provide item, fillings, or request")
        app.state.kitchen.poke()
        return {"id": order.id}

    @app.post("/orders/{order_id}/modify")
    async def modify_order(order_id: str, req: ModifyRequest) -> dict:
        instruction = req.instruction.strip()
        if not instruction:
            raise HTTPException(422, "instruction must not be empty")
        order = await app.state.kitchen.modify(order_id, instruction)
        return {"id": order.id, "status": order.status, "instruction": instruction}

    @app.get("/orders/{order_id}")
    async def get_order(order_id: str) -> dict:
        order = book.get(order_id)
        if order is None:
            raise HTTPException(404, "unknown order")
        # Keep response compact (<256 bytes) for the ESP32-C3 pager's fixed HTTP buffer.
        return {
            "status": order.status,
            "step": order.step,
            "item": order.item,
            "modified": bool(order.modifications),
        }

    @app.get("/menu")
    async def menu() -> list[dict]:
        return [
            {"id": item, "name": DISPLAY_NAMES[item], "layers": list(layers)}
            for item, layers in MENU.items()
        ]

    @app.get("/fillings")
    async def fillings() -> list[str]:
        return list(FILLINGS)

    @app.get("/station")
    async def station() -> dict:
        kitchen = app.state.kitchen
        return {"state": kitchen.state, "detail": kitchen.detail}

    @app.post("/reset")
    async def reset() -> dict:
        await app.state.kitchen.reset()
        return {"state": app.state.kitchen.state}

    @app.get("/")
    async def page() -> FileResponse:
        return FileResponse(PAGE)

    return app
