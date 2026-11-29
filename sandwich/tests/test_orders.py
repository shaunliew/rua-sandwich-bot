from sandwich_bot.orders import OrderBook


def test_order_lifecycle():
    book = OrderBook()
    order = book.create("classic-burger")
    assert (order.status, order.step) == ("queued", "")
    book.start(order.id)
    assert book.get(order.id).status == "making"
    book.set_step(order.id, "patty", 2, 5)
    assert book.get(order.id).step == "patty 2/5"
    book.finish(order.id, True)
    assert book.get(order.id).status == "ready"
    other = book.create("plain-burger")
    book.start(other.id)
    book.finish(other.id, False)
    assert book.get(other.id).status == "incomplete"
    assert book.get("nope") is None


def test_next_queued_is_fifo_and_skips_started():
    book = OrderBook()
    first, second = book.create("classic-burger"), book.create("plain-burger")
    assert first.id != second.id
    assert book.next_queued().id == first.id
    book.start(first.id)
    assert book.next_queued().id == second.id
    book.start(second.id)
    assert book.next_queued() is None
