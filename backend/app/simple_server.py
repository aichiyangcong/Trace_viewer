from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from app.repositories import TraceRepository
from app.scanner import LangfuseLikeClient, run_once


class _Handler(BaseHTTPRequestHandler):
    repo: TraceRepository
    client: LangfuseLikeClient

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self._send_json({"ok": True})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/scan/run-once":
            self._send_json(run_once(self.repo, self.client))
            return
        self._send_json({"error": "not found"}, status=404)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/sessions":
            self._send_json({"items": self.repo.list_sessions()})
            return
        parts = [part for part in path.split("/") if part]
        if len(parts) == 3 and parts[:2] == ["api", "sessions"]:
            detail = self.repo.get_session_detail(parts[2])
            self._send_json(detail if detail else {"error": "not found"}, status=200 if detail else 404)
            return
        if len(parts) == 6 and parts[:2] == ["api", "sessions"] and parts[3] == "steps" and parts[5] == "raw":
            detail = self.repo.get_session_detail(parts[2])
            if not detail:
                self._send_json({"error": "not found"}, status=404)
                return
            step_id = int(parts[4])
            step = next((item for item in detail["steps"] if int(item["id"]) == step_id), None)
            if not step:
                self._send_json({"error": "not found"}, status=404)
                return
            raw_id = step.get("raw_output_id") or step.get("raw_input_id")
            payload = self.repo.get_raw_payload(int(raw_id)) if raw_id else None
            self._send_json(payload if payload is not None else {"error": "not found"}, status=200 if payload is not None else 404)
            return
        self._send_json({"error": "not found"}, status=404)

    def log_message(self, format: str, *args: Any) -> None:
        return


def create_server(address: tuple[str, int], repo: TraceRepository, client: LangfuseLikeClient) -> ThreadingHTTPServer:
    class Handler(_Handler):
        pass

    Handler.repo = repo
    Handler.client = client
    return ThreadingHTTPServer(address, Handler)
