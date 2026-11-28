"""Local dashboard server (stdlib only). Read-only except one action: the KILL button, which can only REDUCE risk
(flatten + stop trading). Bound to localhost; Host header is checked (DNS-rebinding) and the kill POST needs a
per-process token that is only embedded in the page served by this process (CSRF)."""
from __future__ import annotations

import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..state import StateStore

INDEX = Path(__file__).with_name("index.html")


def recent_decisions(journal_dir: Path, limit: int = 40) -> list[dict]:
    rows: list[dict] = []
    files = sorted(journal_dir.glob("????-??-??.jsonl"), reverse=True)[:2]
    for f in files:
        for line in reversed(f.read_text().splitlines()[-200:]):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            rows.append({
                "at": d["decided_at"], "asset": d["asset"], "direction": d["direction"], "action": d["action"],
                "mode": d["mode"], "research_score": d.get("research_score"), "risk_score": d.get("risk_score"),
                "reasons": [{"code": r["code"], "detail": r.get("detail", "")} for r in d.get("reasons", [])],
                "order": d.get("order"),
                "reports": [{"role": r["role"], "bias": r["bias"], "score": r["confidence_score"],
                             "points": r.get("key_points", [])[:5]} for r in d.get("reports", [])],
            })
        if len(rows) >= limit:
            break
    return rows[:limit]


def recent_executions(journal_dir: Path, limit: int = 20) -> list[dict]:
    f = journal_dir / "execution.jsonl"
    if not f.exists():
        return []
    out = []
    for line in reversed(f.read_text().splitlines()[-limit:]):
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def make_server(store: StateStore, journal_dir: str | Path, host: str = "127.0.0.1", port: int = 8765):
    token = secrets.token_urlsafe(24)
    jdir = Path(journal_dir)
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self' 'unsafe-inline'; connect-src 'self'")
            self.end_headers()
            self.wfile.write(body)

        def _host_ok(self) -> bool:
            if self.headers.get("Host", "") in allowed_hosts:
                return True
            self._send(403, b'{"error":"bad host"}')
            return False

        def do_GET(self):
            if not self._host_ok():
                return
            path = self.path.split("?")[0]
            if path == "/":
                html = INDEX.read_text().replace("__TOKEN__", token)
                self._send(200, html.encode(), "text/html; charset=utf-8")
            elif path == "/api/status":
                try:
                    body = store.status_path.read_bytes()
                except FileNotFoundError:
                    body = b'{"action":"not started"}'
                self._send(200, body)
            elif path == "/api/decisions":
                self._send(200, json.dumps(recent_decisions(jdir)).encode())
            elif path == "/api/executions":
                self._send(200, json.dumps(recent_executions(jdir)).encode())
            else:
                self._send(404, b'{"error":"not found"}')

        def do_POST(self):
            if not self._host_ok():
                return
            if self.path == "/api/kill" and self.headers.get("X-Echo-Token") == token:
                store.set_kill()
                self._send(200, b'{"ok":true}')
            else:
                self._send(403, b'{"error":"forbidden"}')

    srv = ThreadingHTTPServer((host, port), H)
    srv.token = token  # type: ignore[attr-defined]
    return srv
