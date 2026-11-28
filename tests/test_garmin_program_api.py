import importlib
import json
import unittest
from unittest.mock import patch

serve = importlib.import_module("bin.serve_dashboard")


class FakeSocket:
    def __init__(self, payload):
        self.payload = payload
        self.sent = b""
        self.calls = []

    def __enter__(self): return self
    def __exit__(self, *_): return False
    def settimeout(self, value): self.calls.append(("timeout", value))
    def connect(self, path): self.calls.append(("connect", path))
    def sendall(self, data): self.sent += data
    def shutdown(self, how): self.calls.append(("shutdown", how))
    def recv(self, _size):
        if self.payload is None: return b""
        value, self.payload = self.payload, None
        return value


class GarminProgramApiTests(unittest.TestCase):
    def setUp(self):
        with serve.PROGRAM_PUSH_JOB_LOCK:
            serve.PROGRAM_PUSH_JOB.clear()
            serve.PROGRAM_PUSH_JOB.update({"state": "idle"})

    def test_worker_routes_exact_profile_and_sanitizes_result(self):
        payload = json.dumps({
            "ok": True, "profile": "anais", "sent": 2, "already": 1,
            "blocked": 0, "failed": 0, "secret": "must-not-leak",
        }).encode()
        fake = FakeSocket(payload)
        self.assertTrue(serve.UPDATE_LOCK.acquire(blocking=False))
        try:
            with patch.object(serve.socket, "socket", return_value=fake):
                serve.run_program_push("anais")
            self.assertEqual(fake.sent, b"anais\npush-program\n")
            job = serve.program_push_job("anais")
            self.assertEqual(job["state"], "ok")
            self.assertEqual(job["result"]["sent"], 2)
            self.assertNotIn("secret", job["result"])
            self.assertTrue(serve.UPDATE_LOCK.acquire(blocking=False))
            serve.UPDATE_LOCK.release()
        finally:
            if serve.UPDATE_LOCK.locked(): serve.UPDATE_LOCK.release()

    def test_http_endpoint_routes_selected_profile_and_reports_worker_status(self):
        import socket
        import tempfile
        import threading
        import time
        import urllib.request
        from pathlib import Path
        from http.server import ThreadingHTTPServer

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "profiles.json").write_text(json.dumps({"defaut": "maxence", "profils": {"maxence": {}, "anais": {}}}))
            sock_path = str(root / "worker.sock")
            captured = {}
            def worker():
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
                    server.bind(sock_path); server.listen(1)
                    conn, _ = server.accept()
                    with conn:
                        chunks = []
                        while part := conn.recv(1024): chunks.append(part)
                        captured["request"] = b"".join(chunks)
                        conn.sendall(json.dumps({"ok": True, "profile": "anais", "sent": 3, "already": 1,
                                                 "blocked": 0, "failed": 0}).encode())
            worker_thread = threading.Thread(target=worker, daemon=True); worker_thread.start()
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve.DashboardHandler)
            port = httpd.server_address[1]
            url = f"http://127.0.0.1:{port}"
            with (
                patch.object(serve, "ROOT", root),
                patch.object(serve, "PROXY_IP", "127.0.0.1"),
                patch.object(serve, "HOST", "127.0.0.1"),
                patch.object(serve, "PORT", port),
                patch.object(serve, "PUBLIC_HOST", f"127.0.0.1:{port}"),
                patch.object(serve, "PUBLIC_ORIGIN", url),
                patch.object(serve, "PROGRAM_PUSH_SOCKET", sock_path),
            ):
                http_thread = threading.Thread(target=httpd.serve_forever, daemon=True); http_thread.start()
                try:
                    request = urllib.request.Request(f"{url}/api/programme/garmin-push?p=anais", data=b"", method="POST",
                                                     headers={"Origin": url, "Content-Length": "0"})
                    response = json.loads(urllib.request.urlopen(request, timeout=5).read())
                    self.assertEqual(response["job"]["profile"], "anais")
                    for _ in range(100):
                        status_req = urllib.request.Request(f"{url}/api/programme/garmin-push/status?p=anais")
                        status = json.loads(urllib.request.urlopen(status_req, timeout=5).read())["job"]
                        if status["state"] != "running": break
                        time.sleep(0.02)
                    self.assertEqual(status["state"], "ok")
                    self.assertEqual(status["result"]["sent"], 3)
                    self.assertEqual(captured["request"], b"anais\npush-program\n")
                finally:
                    httpd.shutdown(); httpd.server_close(); http_thread.join(timeout=2)
                    worker_thread.join(timeout=2)

    def test_failed_mcp_worker_is_not_reported_as_success(self):
        payload = json.dumps({"ok": False, "profile": "maxence", "sent": 1, "blocked": 1,
                              "error": "RuntimeError", "private": "not returned"}).encode()
        fake = FakeSocket(payload)
        self.assertTrue(serve.UPDATE_LOCK.acquire(blocking=False))
        try:
            with patch.object(serve.socket, "socket", return_value=fake):
                serve.run_program_push("maxence")
            job = serve.program_push_job("maxence")
            self.assertEqual(job["state"], "error")
            self.assertEqual(job["result"]["sent"], 1)
            self.assertNotIn("private", job["result"])
        finally:
            if serve.UPDATE_LOCK.locked(): serve.UPDATE_LOCK.release()


if __name__ == "__main__":
    unittest.main()
