import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from provision.http import ApiError, Client


class Handler(BaseHTTPRequestHandler):
    hits = []

    def log_message(self, *args):
        pass

    def _send(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/flaky":
            type(self).hits.append(self.path)
            self._send(503 if len(type(self).hits) < 3 else 200, {"ok": True})
        elif self.path == "/missing":
            self._send(404, {"error": "nope"})
        else:
            self._send(200, {"key": self.headers.get("X-Api-Key")})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        body = json.loads(raw) if self.headers.get("Content-Type") == "application/json" else raw.decode()
        self._send(200, {"body": body})


@pytest.fixture(scope="module")
def url():
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_get_with_header(url):
    client = Client(url, headers={"X-Api-Key": "k"})
    assert client.get_json("/x")["key"] == "k"


def test_post_json_and_form(url):
    client = Client(url)
    assert client.post_json("/x", {"a": 1}).json()["body"] == {"a": 1}
    assert client.post_form("/x", {"a": "b"}).json()["body"] == "a=b"


def test_retries_503(url):
    Handler.hits = []
    assert Client(url, backoff=0).get_json("/flaky")["ok"]
    assert len(Handler.hits) == 3


def test_raises_api_error(url):
    with pytest.raises(ApiError) as exc:
        Client(url).get("/missing")
    assert exc.value.status == 404
