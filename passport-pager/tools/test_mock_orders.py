"""Tests for the mock order server. Run from passport-pager/: python3 -m unittest tools/test_mock_orders.py"""

import json
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mock_orders import make_server


class MockOrdersTest(unittest.TestCase):
    def start(self, **kwargs):
        server = make_server(port=0, **kwargs)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_address[1]}"

    def request(self, url, method="GET", body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=2) as resp:
                return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as err:
            return err.code, None

    def test_post_returns_id(self):
        base = self.start(prefix="AB")
        status, body = self.request(f"{base}/orders", "POST", {"item": "cheese-toastie"})
        self.assertEqual(status, 201)
        self.assertEqual(body["id"], "AB1")
        _, body = self.request(f"{base}/orders", "POST", {"item": "cheese-toastie"})
        self.assertEqual(body["id"], "AB2")

    def test_prefix_flag_sets_ids(self):
        base = self.start(prefix="QX")
        _, body = self.request(f"{base}/orders", "POST", {"item": "the-works"})
        self.assertEqual(body["id"], "QX1")

    def test_status_walks_to_ready(self):
        base = self.start(prefix="AB", speed=100.0)
        _, body = self.request(f"{base}/orders", "POST", {"item": "cheese-toastie"})
        url = f"{base}/orders/{body['id']}"
        self.assertEqual(self.request(url)[1]["status"], "queued")
        time.sleep(0.06)
        self.assertEqual(self.request(url)[1]["status"], "making")
        time.sleep(0.1)
        self.assertEqual(self.request(url)[1]["status"], "ready")

    def test_unknown_id_404(self):
        base = self.start(prefix="AB")
        self.assertEqual(self.request(f"{base}/orders/NOPE")[0], 404)

    def test_fail_orders_incomplete(self):
        base = self.start(prefix="AB", speed=100.0, fail_orders=True)
        _, body = self.request(f"{base}/orders", "POST", {"item": "cheese-toastie"})
        time.sleep(0.16)
        self.assertEqual(self.request(f"{base}/orders/{body['id']}")[1]["status"], "incomplete")

    def test_down_returns_503_and_up_restores(self):
        base = self.start(prefix="AB")
        _, body = self.request(f"{base}/orders", "POST", {"item": "cheese-toastie"})
        url = f"{base}/orders/{body['id']}"
        self.request(f"{base}/_down", "POST", {})
        self.assertEqual(self.request(url)[0], 503)
        self.assertEqual(self.request(f"{base}/orders", "POST", {"item": "x"})[0], 503)
        self.request(f"{base}/_up", "POST", {})
        self.assertEqual(self.request(url)[0], 200)

    def test_post_rejects_missing_item(self):
        base = self.start(prefix="AB")
        self.assertEqual(self.request(f"{base}/orders", "POST", {})[0], 400)


if __name__ == "__main__":
    unittest.main()
