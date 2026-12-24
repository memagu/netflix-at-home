import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from provision.http import HttpClient, HttpError


class Handler(BaseHTTPRequestHandler):
    hits = []

    def log_message(self, *args):
        pass

    def _send(self, code, payload=None):
        body = json.dumps(payload or {}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/flaky":
            type(self).hits.append(self.path)
            if len(type(self).hits) < 3:
                self._send(503, {"err": "loading"})
            else:
                self._send(200, {"ok": True})
        elif self.path == "/notfound":
            self._send(404, {"err": "nope"})
        else:
            self._send(200, {"header": self.headers.get("X-Api-Key"), "ok": True})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        ctype = self.headers.get("Content-Type")
        if ctype == "application/json":
            data = json.loads(raw)
        else:
            data = {"form": raw.decode()}
        self._send(200, {"received": data})


class HttpClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_get_and_auth_header(self):
        client = HttpClient(f"http://127.0.0.1:{self.port}", headers={"X-Api-Key": "k"})
        self.assertEqual(client.get_json("/x")["header"], "k")

    def test_post_json_and_form(self):
        client = HttpClient(f"http://127.0.0.1:{self.port}")
        self.assertEqual(client.post_json("/x", {"a": 1}).json()["received"], {"a": 1})
        self.assertIn("form", client.post_form("/x", {"a": "b"}).json()["received"])

    def test_retries_503(self):
        Handler.hits = []
        client = HttpClient(
            f"http://127.0.0.1:{self.port}", retries=2, backoff=0, sleep=lambda _: None
        )
        self.assertTrue(client.get_json("/flaky")["ok"])
        self.assertEqual(len(Handler.hits), 3)

    def test_http_error(self):
        client = HttpClient(f"http://127.0.0.1:{self.port}", retries=0)
        with self.assertRaises(HttpError) as ctx:
            client.get("/notfound")
        self.assertEqual(ctx.exception.status, 404)


if __name__ == "__main__":
    unittest.main()
