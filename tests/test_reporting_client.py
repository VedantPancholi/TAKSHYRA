import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from takshyra.client import ReportingClient, ReportingError


@pytest.mark.parametrize("url", [
    "http://example.com", "https://user:password@example.com", "https://example.com/path",
    "https://example.com?secret=value", "https://example.com#fragment", "file:///tmp/api",
])
def test_client_rejects_unsafe_origins(url):
    with pytest.raises(ValueError):
        ReportingClient(url, tenant="demo-a", username="demo", password="test-only")


def test_client_wire_format_replay_and_no_redirect_credentials():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, self.headers["X-Tenant-Slug"], data))
            if data.get("name") == "redirect":
                self.send_response(307)
                self.send_header("Location", "/credential-trap")
                self.end_headers()
            elif data.get("name") == "error":
                self.send_response(503)
                self.end_headers()
                self.wfile.write(b"DO_NOT_ECHO")
            elif data.get("name") == "truncated":
                self.send_response(200)
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                self.wfile.write(b"20\r\nshort")
                self.close_connection = True
            else:
                self.send_response(201)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"created":true}')

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = ReportingClient(f"http://127.0.0.1:{server.server_port}", tenant="demo-a",
                             username="demo", password="test-only")
    try:
        assert client.register("orders") == {"created": True}
        report = {"external_run_id": "attempt-1", "execution_status": "FAILED"}
        for _ in range(2):
            client.report("00000000-0000-0000-0000-000000000001", report)
        assert calls[1] == calls[2]
        assert calls[0] == ("/api/v1/pipelines", "demo-a", {"name": "orders"})
        with pytest.raises(ReportingError) as error:
            client.register("redirect")
        assert error.value.status == 307
        assert not any(path == "/credential-trap" for path, _, _ in calls)
        with pytest.raises(ReportingError) as error:
            client.register("error")
        assert error.value.status == 503 and "DO_NOT_ECHO" not in str(error.value)
        with pytest.raises(ReportingError) as error:
            client.register("truncated")
        assert error.value.status is None
        count = len(calls)
        with pytest.raises(ValueError):
            client.report("00000000-0000-0000-0000-000000000001", {"data": "x" * 8192})
        assert len(calls) == count
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    with pytest.raises(ReportingError) as error:
        client.register("offline")
    assert error.value.status is None
