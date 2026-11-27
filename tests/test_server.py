import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from agent_plan.server import DEFAULT_PORT, SECURITY_HEADERS, _bind, make_server
from agent_plan.store import Store


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.directory.name) / ".work")
        self.store.initialize("APP")
        self.server = make_server(self.store, 0)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.addCleanup(self.stop)

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.directory.cleanup()

    def request(self, path, method="GET", body=None, headers=None):
        headers = {"Content-Type": "application/json", **(headers or {})}
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            response = urllib.request.urlopen(request, timeout=5)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            raw = response.read()
            result = json.loads(raw) if response.headers["Content-Type"].startswith("application/json") else raw
            return response.status, result, response.headers

    def test_api_create_read_update_comment_and_conflict(self):
        status, project, _ = self.request("/api/project")
        self.assertEqual(status, 200)
        self.assertEqual(project, {"schema_version": 1, "key": "APP", "is_demo": False, "next_number": 1})
        status, item, _ = self.request("/api/items", "POST", {"type": "phase", "title": "MVP", "actor": "planner"})
        self.assertEqual(status, 201)
        self.assertEqual(item["id"], "APP-1")
        self.assertEqual(item["revision"], 1)
        status, listing, _ = self.request("/api/items")
        self.assertEqual(status, 200)
        self.assertEqual(len(listing["items"]), 1)
        status, _, _ = self.request("/api/items/APP-1", "PATCH", {"status": "in_progress", "revision": 1})
        self.assertEqual(status, 200)
        status, payload, _ = self.request("/api/items/APP-1/comments", "POST", {"body": "Started", "revision": 1})
        self.assertEqual(status, 409)
        self.assertIn("reload", payload["error"])
        status, item, _ = self.request("/api/items/APP-1/comments", "POST", {"body": "Started", "actor": "builder", "revision": 2})
        self.assertEqual(status, 200)
        self.assertEqual(item["comments"][0]["body"], "Started")
        status, _, _ = self.request("/api/items/APP-1", "PATCH", {"status": "done", "revision": 3})
        self.assertEqual(status, 400)
        self.assertEqual(self.store.get("APP-1")["revision"], 3)
        status, _, _ = self.request("/api/items", "POST", {"id": "APP-99", "type": "phase", "title": "Chosen ID"})
        self.assertEqual(status, 400)
        status, item, _ = self.request("/api/items", "POST", {"type": "phase", "title": "Next phase"})
        self.assertEqual(status, 201)
        self.assertEqual(item["id"], "APP-2")

    def test_local_only_requests_validation_and_static_routes(self):
        for headers in ({"Origin": "https://untrusted.example"}, {"Host": "untrusted.example"}):
            status, _, _ = self.request("/api/items", headers=headers)
            self.assertEqual(status, 403)
        for body in ([], {"id": "bad", "type": "phase", "title": "Bad", "unknown": 1}):
            status, _, _ = self.request("/api/items", "POST", body)
            self.assertEqual(status, 400)
        status, _, _ = self.request("/api/items", "POST", {}, {"Content-Type": "text/plain"})
        self.assertEqual(status, 400)
        self.store.create({"type": "phase", "title": "MVP"})
        for revision in (None, True, "1", 0):
            body = {"status": "in_progress"}
            if revision is not None:
                body["revision"] = revision
            status, _, _ = self.request("/api/items/APP-1", "PATCH", body)
            self.assertEqual(status, 400)
        for path in ("/", "/app.js", "/style.css"):
            status, body, headers = self.request(path)
            self.assertEqual(status, 200)
            self.assertTrue(body)
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        status, _, _ = self.request("/api/items/APP-999")
        self.assertEqual(status, 404)
        status, _, _ = self.request("/../store.py")
        self.assertEqual(status, 404)

    def test_security_headers_on_every_response_type(self):
        self.store.create({"type": "phase", "title": "MVP"})
        cases = [
            ("json 200", "/api/project", "GET", None, None, 200),
            ("json 201", "/api/items", "POST", {"type": "phase", "title": "Beta"}, None, 201),
            ("json 400", "/api/items", "POST", [], None, 400),
            ("json 403", "/api/items", "GET", None, {"Origin": "https://untrusted.example"}, 403),
            ("json 404", "/api/items/APP-999", "GET", None, None, 404),
            ("json 409", "/api/items/APP-1", "PATCH", {"title": "Stale", "revision": 99}, None, 409),
            ("html", "/", "GET", None, None, 200),
            ("javascript", "/app.js", "GET", None, None, 200),
            ("css", "/style.css", "GET", None, None, 200),
            ("send_error", "/api/items", "DELETE", None, None, 501),
        ]
        for name, path, method, body, headers, expected in cases:
            with self.subTest(name):
                status, _, response_headers = self.request(path, method, body, headers)
                self.assertEqual(status, expected)
                for header, value in SECURITY_HEADERS.items():
                    self.assertEqual(response_headers[header], value, header)
        self.store.project_path.write_text("{broken", encoding="utf-8")
        status, _, response_headers = self.request("/api/project")
        self.assertEqual(status, 500)
        for header, value in SECURITY_HEADERS.items():
            self.assertEqual(response_headers[header], value, header)
        self.assertEqual(response_headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(response_headers["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertIn("camera=()", response_headers["Permissions-Policy"])

    def test_default_port_falls_back_when_occupied(self):
        try:
            occupied = make_server(self.store, DEFAULT_PORT)
        except OSError:
            self.skipTest("default port already in use")
        try:
            fallback = _bind(self.store, None)
            self.assertGreater(fallback.server_port, DEFAULT_PORT)
            fallback.server_close()
        finally:
            occupied.server_close()

    def test_corrupt_project_metadata_is_reported_as_storage_failure(self):
        self.store.project_path.write_text("{broken", encoding="utf-8")
        for path, method, data in (
            ("/api/project", "GET", None),
            ("/api/items", "POST", {"type": "phase", "title": "Must not create"}),
        ):
            with self.subTest(path=path, method=method):
                status, payload, _ = self.request(path, method, data)
                self.assertEqual(status, 500)
                self.assertIn("Invalid project file", payload["error"])
        self.assertEqual(list(self.store.items_dir.glob("*.json")), [])


if __name__ == "__main__":
    unittest.main()
