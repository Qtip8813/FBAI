"""Local web server (stdlib only): one page, one SSE stream, a few POSTs. Same protections as the Echo dashboard:
localhost bind, Host check against DNS rebinding, per-process token on every POST against CSRF."""
from __future__ import annotations

import json
import queue
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .room import Busy, Hub

INDEX = Path(__file__).with_name("index.html")
MAX_BODY = 1_000_000


class _Server(ThreadingHTTPServer):
    daemon_threads = True


def make_server(hub: Hub, host: str = "127.0.0.1", port: int = 8770) -> ThreadingHTTPServer:
    token = secrets.token_urlsafe(24)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def _head(self, code: int, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()

        def _json(self, code: int, obj: dict) -> None:
            self._head(code, "application/json")
            self.wfile.write(json.dumps(obj).encode())

        def _host_ok(self) -> bool:
            p = self.server.server_address[1]
            if self.headers.get("Host", "") in {f"127.0.0.1:{p}", f"localhost:{p}"}:
                return True
            self._json(403, {"error": "bad host"})
            return False

        def do_GET(self):
            if not self._host_ok():
                return
            if self.path.split("?")[0] == "/":
                self._head(200, "text/html; charset=utf-8")
                self.wfile.write(INDEX.read_text(encoding="utf-8").replace("__TOKEN__", token).encode())
            elif self.path == "/api/events":
                self._events()
            else:
                self._json(404, {"error": "not found"})

        def _events(self) -> None:
            q = hub.subscribe()  # first event is a full snapshot, so a reconnect simply resyncs
            try:
                self._head(200, "text/event-stream")
                while True:
                    try:
                        data = f"data: {json.dumps(q.get(timeout=15))}\n\n"
                    except queue.Empty:
                        data = ": ping\n\n"
                    self.wfile.write(data.encode())
                    self.wfile.flush()
            except OSError:
                pass  # tab closed
            finally:
                hub.unsubscribe(q)

        def do_POST(self):
            if not self._host_ok():
                return
            if not secrets.compare_digest(self.headers.get("X-Chat-Token", "").encode(), token.encode()):
                return self._json(403, {"error": "forbidden"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 <= n <= MAX_BODY:
                    return self._json(413, {"error": "message too large"})
                d = json.loads(self.rfile.read(n))
                self._act(d)
            except Busy:
                self._json(409, {"error": "still replying; press Stop first"})
            except (KeyError, TypeError, ValueError, AttributeError):
                self._json(400, {"error": "bad request"})
            else:
                self._json(200, {"ok": True})

        def _act(self, d: dict) -> None:
            if self.path == "/api/send":
                text, mode, rounds = d["text"].strip(), d.get("mode", "together"), int(d.get("rounds", 1))
                if not text or mode not in ("together", "turns"):
                    raise ValueError
                hub.post(d["room"], text, mode, rounds)
            elif self.path == "/api/stop":
                hub.stop(d["room"])
            elif self.path == "/api/clear":
                hub.clear(d["room"])
            elif self.path == "/api/away":
                if d["name"] not in hub.buddies:
                    raise ValueError
                hub.set_away(d["name"], bool(d["away"]))
            else:
                raise ValueError

    srv = _Server((host, port), H)
    srv.token = token  # type: ignore[attr-defined]
    return srv
