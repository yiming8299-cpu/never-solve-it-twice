"""Zero-dependency web UI + JSON API. Run: python3 -m app.server [port]"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .agents import SupportTeam
from .meko_adapter import MekoAdapter, MirroringMemory
from .memory import SharedMemory

STATIC = Path(__file__).parent / "static"
TICKETS = [
    {"id": "T-101", "symptom_id": "vpn-timeout",
     "symptom": "VPN drops every 10 minutes when idle"},
    {"id": "T-102", "symptom_id": "password-loop",
     "symptom": "SSO login loops back to the password prompt"},
    {"id": "T-103", "symptom_id": "vpn-timeout",
     "symptom": "VPN timeout again for a new hire, same idle disconnect"},
    {"id": "T-104", "symptom_id": "slow-dashboard",
     "symptom": "Analytics dashboard takes 40s to load"},
    {"id": "T-105", "symptom_id": "password-loop",
     "symptom": "Another user stuck in the SSO password loop"},
]


def make_team() -> SupportTeam:
    meko = MekoAdapter.from_env()
    memory = MirroringMemory(SharedMemory(), meko)
    team = SupportTeam(memory=memory)  # type: ignore[arg-type]
    team.seed_conflict_demo()
    return team


class Handler(BaseHTTPRequestHandler):
    team: SupportTeam = make_team()
    next_ticket = 0

    def log_message(self, *args):  # keep demo output clean
        pass

    def _json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            body = (STATIC / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/api/state":
            snap = self.team.memory.snapshot()
            snap["trace"] = self.team.trace
            snap["tickets"] = self.team.tickets_done
            snap["next_ticket"] = (TICKETS[self.next_ticket]
                                   if self.next_ticket < len(TICKETS) else None)
            snap["meko_mirroring"] = self.team.memory.meko is not None
            snap["mirror_log"] = self.team.memory.mirror_log
            self._json(snap)
        elif parsed.path == "/api/search":
            query = parse_qs(parsed.query).get("q", [""])[0]
            self._json({"query": query,
                        "results": self.team.memory.search(query)})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/api/run-next":
            if self.next_ticket >= len(TICKETS):
                return self._json({"error": "no tickets left; reset the demo"}, 409)
            result = self.team.handle(TICKETS[self.next_ticket])
            type(self).next_ticket += 1
            self._json(result)
        elif self.path == "/api/run-all":
            results = []
            while self.next_ticket < len(TICKETS):
                results.append(self.team.handle(TICKETS[self.next_ticket]))
                type(self).next_ticket += 1
            self._json({"results": results})
        elif self.path == "/api/memory":
            try:
                record = self.team.memory.write(
                    key=payload["key"], value=payload["value"],
                    agent=payload.get("agent", "human"),
                    source=payload.get("source", "human_confirmed"),
                    confidence=float(payload.get("confidence", 0.9)),
                    evidence=payload.get("evidence", "added from the web UI"))
            except (KeyError, ValueError) as exc:
                return self._json({"error": str(exc)}, 400)
            self._json(record.to_dict())
        elif self.path == "/api/reset":
            type(self).team = make_team()
            type(self).next_ticket = 0
            self._json({"ok": True})
        else:
            self._json({"error": "not found"}, 404)


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"Never Solve It Twice — http://127.0.0.1:{port} "
          f"(Meko mirroring: {'on' if Handler.team.memory.meko else 'off, local store'})")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
