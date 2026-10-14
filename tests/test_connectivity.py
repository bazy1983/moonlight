import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from moonlight.connectivity import ClockWatcher, internet_ok


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/204":
            self.send_response(204)
            self.end_headers()
        elif self.path == "/portal":  # hotel Wi-Fi style redirect to a login page
            self.send_response(302)
            self.send_header("Location", "/204")
            self.end_headers()
        else:
            body = b"<html>Login required</html>"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


@pytest.fixture
def base():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_expected_answer_is_online(base):
    assert internet_ok([(base + "/204", 204, b"")], timeout=2)


def test_redirect_or_login_page_is_offline(base):
    assert not internet_ok([(base + "/portal", 204, b"")], timeout=2)
    assert not internet_ok([(base + "/other", 200, b"Success")], timeout=2)


def test_any_endpoint_is_enough(base):
    assert internet_ok([("http://127.0.0.1:9/x", 204, b""), (base + "/204", 204, b"")], timeout=2)


def test_clock_watcher_latches():
    answers = iter([False, True, False])
    clock = ClockWatcher(lambda: next(answers))
    assert clock() is False
    assert clock() is True
    assert clock() is True  # never asks again
