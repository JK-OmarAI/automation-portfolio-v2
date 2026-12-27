"""Local Mock Destination & CRM Server for WordPress Form Intake Pipeline.

Provides CRM receipt logging with CRM-layer idempotency protection and simulation
hooks for network failure (Test F) and ambiguous timeout recovery (Test G).

Listens on http://127.0.0.1:8088
Endpoints:
- POST /v1/leads/intake   (Ingests normalized lead payload)
- GET  /v1/receipts       (Returns all recorded CRM receipts)
- GET  /health            (Health check)
"""

import json
import os
import sys
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from pathlib import Path
from typing import Dict, Any, Set

RECEIPTS_FILE = Path(__file__).parent / "mock_receipts.jsonl"


class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


class MockDestinationHandler(BaseHTTPRequestHandler):
    _lock = threading.Lock()
    _seen_tracking_ids: Set[str] = set()

    @classmethod
    def _load_seen(cls) -> None:
        if RECEIPTS_FILE.exists():
            with open(RECEIPTS_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        try:
                            item = json.loads(line)
                            tid = item.get("tracking_id") or item.get("fingerprint")
                            if tid:
                                cls._seen_tracking_ids.add(tid)
                        except Exception:
                            pass

    def _send_json(self, status_code: int, data: Dict[str, Any]) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send_json(200, {"status": "healthy", "service": "mock-crm"})
        elif self.path == "/v1/receipts":
            receipts = []
            if RECEIPTS_FILE.exists():
                with open(RECEIPTS_FILE, "r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            try:
                                receipts.append(json.loads(line))
                            except Exception:
                                pass
            self._send_json(200, {"count": len(receipts), "receipts": receipts})
        else:
            self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        raw_size = self.headers.get("Content-Length", "0")
        if not raw_size.isdecimal() or len(raw_size) > 6 or int(raw_size) > 65536:
            self._send_json(413, {"error":"Invalid request size"})
            return
        content_length = int(raw_size)
        body = self.rfile.read(content_length)

        if self.path != "/v1/leads/intake":
            self._send_json(404, {"error": "Not found"})
            return

        try:
            payload = json.loads(body.decode("utf-8"))
        except Exception:
            self._send_json(400, {"error": "Invalid JSON"})
            return
        if not isinstance(payload, dict) or not isinstance(payload.get("attribution", {}), dict):
            self._send_json(400, {"error": "Invalid record"})
            return

        # Simulation Hooks
        # Hook 1: Simulate CRM failure before acceptance (Test F)
        sim_failure = (
            self.headers.get("X-Simulate-CRM-Failure", "").lower() == "true"
            or payload.get("sim_failure") is True
            or payload.get("attribution", {}).get("sim_failure") is True
        )
        if sim_failure:
            self._send_json(500, {
                "status": "error",
                "message": "Simulated CRM database failure prior to committing record"
            })
            return

        # Extract primary business key
        tracking_id = payload.get("tracking_id") or payload.get("fingerprint") or payload.get("submission_id")
        if not isinstance(tracking_id, str) or not tracking_id.strip():
            self._send_json(400, {"error": "Missing tracking ID"})
            return

        # Hook 2: Simulate ambiguous timeout (Test G) - Commits record, but loses response
        simulate_timeout = (
            self.headers.get("X-Simulate-CRM-Timeout", "").lower() == "true"
            or payload.get("sim_timeout") is True
            or payload.get("attribution", {}).get("sim_timeout") is True
        )

        with self._lock:
            # Check CRM-layer idempotency
            is_crm_duplicate = tracking_id in self._seen_tracking_ids

            if not is_crm_duplicate:
                try:
                    with open(RECEIPTS_FILE, "a", encoding="utf-8") as f:
                        f.write(json.dumps(payload) + "\n")
                        f.flush()
                        os.fsync(f.fileno())
                except OSError:
                    self._send_json(503, {"error": "Receipt write not confirmed"})
                    return
                self._seen_tracking_ids.add(tracking_id)

        if simulate_timeout:
            # Simulate upstream drop/timeout after commit
            self.send_response(504)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "error", "message": "Gateway Timeout (Simulated lost response)"}')
            return

        self._send_json(200, {
            "status": "success",
            "message": "Mock destination ingested lead" if not is_crm_duplicate else "Duplicate lead acknowledged at CRM layer",
            "duplicate": is_crm_duplicate,
            "received_lead": tracking_id
        })

    def log_message(self, format: str, *args: Any) -> None:
        # Silent logging
        pass


def run_mock_server(port: int = 8088) -> None:
    MockDestinationHandler._load_seen()
    server = ThreadedHTTPServer(("127.0.0.1", port), MockDestinationHandler)
    print(f"MOCK_SERVER_STARTED: http://127.0.0.1:{port}", flush=True)
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8088
    run_mock_server(port=port)
