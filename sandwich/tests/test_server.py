import asyncio
import time

from fastapi.testclient import TestClient

from sandwich_bot.server import create_app


async def safe():
    return None


def make_app(maker, check_safe=safe, *, stop_arm=None, is_order_maker=False):
    kwargs = {"check_safe": check_safe, "is_order_maker": is_order_maker}
    if stop_arm is not None:
        kwargs["stop_arm"] = stop_arm
    return create_app(maker, **kwargs)


def done_maker(record=None):
    async def maker(ingredient, n_below, total):
        if record is not None:
            record.append((ingredient, n_below, total))
        await asyncio.sleep(0.01)
        return "done"

    return maker


def wait_status(client, order_id, statuses, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/orders/{order_id}").json()
        if body["status"] in statuses:
            return body
        time.sleep(0.01)
    raise AssertionError(f"order {order_id} never reached {statuses}: {body}")


def station_state(client):
    return client.get("/station").json()["state"]


def test_post_and_poll_until_ready():
    record = []
    with TestClient(make_app(done_maker(record))) as client:
        response = client.post("/orders", json={"item": "plain-burger"})
        assert response.status_code == 200
        order_id = response.json()["id"]
        body = wait_status(client, order_id, {"ready"})
        assert body["status"] == "ready"
        assert body["step"] == "bread 3/3"
        assert record == [("bread", 0, 3), ("patty", 1, 3), ("bread", 2, 3)]
        assert station_state(client) == "waiting_reset"


def test_post_custom_fillings_order():
    record = []
    with TestClient(make_app(done_maker(record))) as client:
        response = client.post("/orders", json={"fillings": ["patty", "tomato"]})
        assert response.status_code == 200
        order_id = response.json()["id"]
        body = wait_status(client, order_id, {"ready"})
        assert body["status"] == "ready"
        assert record == [
            ("bread", 0, 4),
            ("patty", 1, 4),
            ("tomato", 2, 4),
            ("bread", 3, 4),
        ]


def test_post_free_text_custom_request():
    seen = []

    async def order_maker(ctx):
        seen.append(ctx.request)
        ctx.set_step("Making custom")
        return "done"

    with TestClient(make_app(order_maker, is_order_maker=True)) as client:
        res = client.post("/orders", json={"request": "burger with tomato only"})
        assert res.status_code == 200
        wait_status(client, res.json()["id"], {"ready"})
        assert seen == ["burger with tomato only"]


def test_live_modify_stops_arm_and_notifies_active_order():
    stopped = []
    received = []
    ready_to_mod = asyncio.Event()

    async def stop_arm():
        stopped.append(True)

    async def order_maker(ctx):
        ready_to_mod.set()
        await asyncio.wait_for(ctx.mod_event.wait(), timeout=2.0)
        received.extend(ctx.pop_modifications())
        return "done"

    with TestClient(make_app(order_maker, stop_arm=stop_arm, is_order_maker=True)) as client:
        order_id = client.post("/orders", json={"item": "classic-burger"}).json()["id"]
        wait_status(client, order_id, {"making"})
        mod_res = client.post(
            f"/orders/{order_id}/modify",
            json={"instruction": "remove lettuce and add tomato"},
        )
        assert mod_res.status_code == 200
        body = wait_status(client, order_id, {"ready"})
        assert body["modified"] is True
        assert stopped == [True]
        assert received == ["remove lettuce and add tomato"]


def test_modify_errors_for_unknown_empty_or_finished():
    with TestClient(make_app(done_maker())) as client:
        assert client.post("/orders/Z99/modify", json={"instruction": "hi"}).status_code == 404
        order_id = client.post("/orders", json={"item": "plain-burger"}).json()["id"]
        assert (
            client.post(f"/orders/{order_id}/modify", json={"instruction": "  "}).status_code == 422
        )
        wait_status(client, order_id, {"ready"})
        assert (
            client.post(f"/orders/{order_id}/modify", json={"instruction": "too late"}).status_code
            == 409
        )


def test_post_unknown_item_rejected():
    app = make_app(done_maker())
    with TestClient(app) as client:
        assert client.post("/orders", json={"item": "pizza"}).status_code == 422
        assert client.post("/orders", json={}).status_code == 422
        assert app.state.book.next_queued() is None


def test_get_unknown_order_404():
    with TestClient(make_app(done_maker())) as client:
        assert client.get("/orders/Z99").status_code == 404


def test_menu_lists_all_five_presets():
    with TestClient(make_app(done_maker())) as client:
        ids = [entry["id"] for entry in client.get("/menu").json()]
        assert ids == ["classic-burger", "tomato-burger", "the-works", "veggie", "plain-burger"]
        assert client.get("/fillings").json() == ["patty", "lettuce", "tomato"]


def test_phone_page_served():
    with TestClient(make_app(done_maker())) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "Stop &amp; Change Mid-Build" in response.text


def test_empty_marks_incomplete_without_pause():
    async def maker(ingredient, n_below, total):
        return "empty" if n_below == 1 else "done"

    with TestClient(make_app(maker)) as client:
        order_id = client.post("/orders", json={"item": "classic-burger"}).json()["id"]
        body = wait_status(client, order_id, {"incomplete"})
        assert body["step"] == "patty 2/4"
        assert station_state(client) == "waiting_reset"


def test_fault_pauses_until_reset():
    calls = []

    async def maker(ingredient, n_below, total):
        calls.append(n_below)
        return "fault" if len(calls) == 1 else "done"

    with TestClient(make_app(maker)) as client:
        first = client.post("/orders", json={"item": "plain-burger"}).json()["id"]
        wait_status(client, first, {"incomplete"})
        second = client.post("/orders", json={"item": "plain-burger"}).json()["id"]
        time.sleep(0.1)
        assert client.get(f"/orders/{second}").json()["status"] == "queued"
        assert station_state(client) == "paused"
        assert client.post("/reset").status_code == 200
        wait_status(client, second, {"ready"})


def test_reset_from_pause_fails_if_still_holding():
    async def maker(ingredient, n_below, total):
        return "fault"

    async def holding():
        return "gripper is not empty"

    with TestClient(make_app(maker, check_safe=holding)) as client:
        order_id = client.post("/orders", json={"item": "plain-burger"}).json()["id"]
        wait_status(client, order_id, {"incomplete"})
        response = client.post("/reset")
        assert response.status_code == 409
        assert "gripper is not empty" in response.json()["detail"]
        assert station_state(client) == "paused"


def test_shutdown_marks_current_order_incomplete():
    async def maker(ingredient, n_below, total):
        await asyncio.sleep(0.2)
        return "done"

    app = make_app(maker)
    with TestClient(app) as client:
        order_id = client.post("/orders", json={"item": "classic-burger"}).json()["id"]
        wait_status(client, order_id, {"making"})
    assert app.state.book.get(order_id).status == "incomplete"
