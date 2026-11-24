import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .store import ConflictError, NotFoundError, StorageError, Store, ValidationError


WEB = Path(__file__).parent / "web"
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
MAX_BODY = 1024 * 1024


def make_server(store: Store, port=8765):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, payload, content_type="application/json"):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if content_type == "application/json" else payload
            self.send_response(status)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(body)

        def _body(self):
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                raise ValidationError("Content-Type must be application/json")
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise ValidationError("Invalid Content-Length") from exc
            if length < 1 or length > MAX_BODY:
                raise ValidationError("Request body must be between 1 byte and 1 MiB")
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeError) as exc:
                raise ValidationError("Request body must be valid JSON") from exc
            if not isinstance(body, dict):
                raise ValidationError("Request body must be a JSON object")
            return body

        def _route(self):
            allowed_hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            if self.headers.get("Host") not in allowed_hosts:
                self._send(403, {"error": "Only local Host headers are allowed"})
                return
            origin = self.headers.get("Origin")
            if origin is not None and origin not in {"http://" + host for host in allowed_hosts}:
                self._send(403, {"error": "Cross-origin requests are not allowed"})
                return
            path = urlsplit(self.path).path
            if self.command == "GET" and path in STATIC:
                name, content_type = STATIC[path]
                self._send(200, (WEB / name).read_bytes(), content_type)
                return
            if self.command == "GET" and path == "/api/project":
                self._send(200, store.project())
                return
            if self.command == "GET" and path == "/api/items":
                self._send(200, {"items": store.list()})
                return
            if self.command == "POST" and path == "/api/items":
                body = self._body()
                actor = body.pop("actor", "agent")
                self._send(201, store.create(body, actor))
                return
            parts = path.strip("/").split("/")
            if len(parts) in (3, 4) and parts[:2] == ["api", "items"]:
                item_id = parts[2]
                if len(parts) == 3 and self.command == "GET":
                    self._send(200, store.get(item_id))
                    return
                if (len(parts) == 3 and self.command == "PATCH") or (
                    len(parts) == 4 and parts[3] == "comments" and self.command == "POST"
                ):
                    body = self._body()
                    if "revision" not in body or type(body["revision"]) is not int:
                        raise ValidationError("An integer revision is required; GET the item first")
                    revision = body.pop("revision")
                    actor = body.pop("actor", "agent")
                    if len(parts) == 4:
                        if set(body) != {"body"}:
                            raise ValidationError("Comment requires only body, actor and revision")
                        result = store.comment(item_id, body["body"], actor, revision)
                    else:
                        result = store.update(item_id, body, actor, revision)
                    self._send(200, result)
                    return
            self._send(404, {"error": "Unknown route"})

        def _handle(self):
            self.connection.settimeout(10)
            try:
                self._route()
            except NotFoundError as exc:
                self._send(404, {"error": str(exc)})
            except ConflictError as exc:
                self._send(409, {"error": str(exc)})
            except ValidationError as exc:
                status = 400
                if self.command == "GET" or isinstance(exc, StorageError):
                    status = 500
                    print(f"Store error: {exc}", file=sys.stderr)
                self._send(status, {"error": str(exc)})
            except OSError as exc:
                print(f"Storage/connection error: {exc}", file=sys.stderr)
                self._send(500, {"error": "Storage or connection failure; see server log"})

        do_GET = _handle
        do_POST = _handle
        do_PATCH = _handle

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def run(store, port):
    server = make_server(store, port)
    print(f"Agent Plan: http://127.0.0.1:{server.server_port} (data: {store.root})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
    finally:
        server.server_close()
