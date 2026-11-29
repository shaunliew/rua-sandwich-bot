"""Mock sandwich-bot order API for testing the passport pager without the robot.

POST /orders {"item": ...} -> 201 {"id": "<prefix><n>"}
GET  /orders/<id>          -> 200 {"status", "step"}: queued, then making, then ready
                              (incomplete with --fail-orders); unknown id -> 404
POST /_down, POST /_up     -> while down, /orders requests return 503 (state is kept)
"""

import argparse
import json
import random
import string
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

QUEUED_S = 4.0
MAKING_S = 12.0
STEPS = ["bread 1/4", "patty 2/4", "lettuce 3/4", "bread 4/4"]


class OrderBook:
    def __init__(self, prefix, speed, fail_orders):
        self.prefix = prefix
        self.speed = speed
        self.fail_orders = fail_orders
        self.down = False
        self.orders = {}
        self.next_n = 1
        self.lock = threading.Lock()

    def create(self, item):
        with self.lock:
            order_id = f"{self.prefix}{self.next_n}"
            self.next_n += 1
            self.orders[order_id] = (item, time.monotonic())
        return order_id

    def status(self, order_id):
        with self.lock:
            entry = self.orders.get(order_id)
        if entry is None:
            return None
        age = (time.monotonic() - entry[1]) * self.speed
        if age < QUEUED_S:
            return {"status": "queued", "step": ""}
        if age < MAKING_S:
            index = int((age - QUEUED_S) / (MAKING_S - QUEUED_S) * len(STEPS))
            return {"status": "making", "step": STEPS[min(index, len(STEPS) - 1)]}
        return {"status": "incomplete" if self.fail_orders else "ready", "step": ""}


def make_handler(book):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, body=None):
            data = json.dumps(body).encode() if body is not None else b""
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def read_json(self):
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                return None
            return body if isinstance(body, dict) else None

        def do_POST(self):
            if self.path in ("/_down", "/_up"):
                book.down = self.path == "/_down"
                self.reply(200, {"down": book.down})
                return
            if self.path != "/orders":
                self.reply(404)
                return
            if book.down:
                self.reply(503)
                return
            body = self.read_json()
            item = body.get("item") if body else None
            if not isinstance(item, str) or not item:
                self.reply(400, {"error": "item required"})
                return
            self.reply(201, {"id": book.create(item)})

        def do_GET(self):
            if not self.path.startswith("/orders/"):
                self.reply(404)
                return
            if book.down:
                self.reply(503)
                return
            status = book.status(self.path[len("/orders/") :])
            if status is None:
                self.reply(404)
            else:
                self.reply(200, status)

        def log_message(self, fmt, *args):
            print(f"{self.address_string()} {fmt % args}", flush=True)

    return Handler


def make_server(port=8000, prefix=None, speed=1.0, fail_orders=False, host="0.0.0.0"):
    # shortcut: random 2-letter prefix makes id reuse after a restart unlikely, not impossible;
    # pass --prefix in tests that restart the server.
    prefix = prefix or "".join(random.choices(string.ascii_uppercase, k=2))
    book = OrderBook(prefix, speed, fail_orders)
    return ThreadingHTTPServer((host, port), make_handler(book))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--prefix", help="order id prefix (default: 2 random letters)")
    parser.add_argument("--speed", type=float, default=1.0, help="time multiplier")
    parser.add_argument("--fail-orders", action="store_true", help="orders end incomplete")
    args = parser.parse_args()
    server = make_server(args.port, args.prefix, args.speed, args.fail_orders)
    print(f"mock orders on :{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
