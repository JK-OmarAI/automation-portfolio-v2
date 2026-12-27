"""Dedicated Atomic Idempotency Service for WordPress Form Intake Pipeline.

Provides transaction-safe atomic reservation, expiration recovery, and deduplication
backed by an isolated SQLite database independent of n8n internal state.

Endpoints:
- POST /idempotency/claim    (Atomically reserves key or returns duplicate/conflict/in-progress)
- POST /idempotency/complete (Marks key COMPLETED with cached response)
- POST /idempotency/fail     (Marks key FAILED to allow controlled retry)
- GET  /idempotency/records  (Lists all records for audit evidence)
- GET  /health               (Health check)
"""

import json
import os
import sqlite3
import sys
import threading
import uuid
from datetime import datetime, timedelta, timezone
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from pathlib import Path
from typing import Dict, Any, Tuple, Optional

BASE_DIR = Path(__file__).parent.resolve()
RUNTIME_DIR = BASE_DIR / "runtime"
DEFAULT_DB_PATH = RUNTIME_DIR / "idempotency.sqlite3"


class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    """Multi-threaded HTTP server capable of handling true concurrent requests."""
    daemon_threads = True


class IdempotencyEngine:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path or DEFAULT_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=10.0,
            isolation_level=None  # Explicit transaction management
        )
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 10000;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        return conn

    def _init_db(self) -> None:
        conn = self._get_connection()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS idempotency_records (
                    idempotency_key TEXT PRIMARY KEY,
                    payload_hash TEXT NOT NULL,
                    status TEXT NOT NULL, /* 'PROCESSING', 'COMPLETED', 'FAILED' */
                    tracking_id TEXT NOT NULL,
                    owner_token TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    response_payload TEXT
                );
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_idempotency_status 
                ON idempotency_records(status);
            """)
        finally:
            conn.close()

    def reset(self) -> None:
        conn = self._get_connection()
        try:
            conn.execute("DELETE FROM idempotency_records;")
        finally:
            conn.close()

    def get_all_records(self) -> list:
        conn = self._get_connection()
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT idempotency_key, payload_hash, status, tracking_id, 
                       owner_token, created_at, updated_at, expires_at, response_payload
                FROM idempotency_records
                ORDER BY created_at ASC;
            """)
            rows = cur.fetchall()
            records = []
            for r in rows:
                records.append({
                    "idempotency_key": r[0],
                    "payload_hash": r[1],
                    "status": r[2],
                    "tracking_id": r[3],
                    "owner_token": r[4],
                    "created_at": r[5],
                    "updated_at": r[6],
                    "expires_at": r[7],
                    "response_payload": json.loads(r[8]) if r[8] else None
                })
            return records
        finally:
            conn.close()

    def claim(
        self,
        idempotency_key: str,
        payload_hash: str,
        tracking_id: str,
        ttl_seconds: int = 30
    ) -> Tuple[int, Dict[str, Any]]:
        """Atomically claim an idempotency key.
        
        Returns (http_status, response_dict).
        """
        if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= 3600:
            return 400, {"error": "Invalid lease duration"}
        if not all(isinstance(s, str) and 1 <= len(s.strip()) <= 256
                   for s in (idempotency_key, payload_hash, tracking_id)):
            return 400, {"error": "idempotency_key and payload_hash are required"}

        owner_token = str(uuid.uuid4())
        conn = self._get_connection()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            now = datetime.now(timezone.utc)
            now_iso = now.isoformat()
            expires_at = (now + timedelta(seconds=ttl_seconds)).isoformat()
            cur = conn.cursor()
            cur.execute("""
                SELECT idempotency_key, payload_hash, status, tracking_id, 
                       owner_token, expires_at, response_payload
                FROM idempotency_records
                WHERE idempotency_key = ?;
            """, (idempotency_key,))
            row = cur.fetchone()

            # Case A: Brand new key -> Atomically reserve it
            if row is None:
                cur.execute("""
                    INSERT INTO idempotency_records (
                        idempotency_key, payload_hash, status, tracking_id, 
                        owner_token, created_at, updated_at, expires_at
                    ) VALUES (?, ?, 'PROCESSING', ?, ?, ?, ?, ?);
                """, (idempotency_key, payload_hash, tracking_id, owner_token, now_iso, now_iso, expires_at))
                conn.execute("COMMIT;")
                return 200, {
                    "action": "PROCEED",
                    "status": "PROCESSING",
                    "owner_token": owner_token,
                    "tracking_id": tracking_id,
                    "is_duplicate": False,
                    "message": "Key atomically reserved; proceed with CRM dispatch"
                }

            # Key already exists: inspect state
            _, existing_hash, existing_status, existing_tracking_id, _, existing_expires, existing_resp = row

            # Case E: Key reused with a different payload -> 409 Conflict
            if existing_hash != payload_hash:
                conn.execute("ROLLBACK;")
                return 409, {
                    "action": "REJECT",
                    "status": "CONFLICT",
                    "status_code": 409,
                    "error": "Payload conflict: Idempotency-Key already used with a different payload",
                    "idempotency_key": idempotency_key
                }

            # Case B: Already COMPLETED -> return cached result, do NOT dispatch to CRM
            if existing_status == "COMPLETED":
                conn.execute("ROLLBACK;")
                return 200, {
                    "action": "RETURN_EXISTING",
                    "status": "COMPLETED",
                    "tracking_id": existing_tracking_id,
                    "is_duplicate": True,
                    "message": "Duplicate submission acknowledged; existing record retained",
                    "response": json.loads(existing_resp) if existing_resp else None
                }

            # Case C: Currently PROCESSING
            if existing_status == "PROCESSING":
                is_expired = False
                try:
                    exp_dt = datetime.fromisoformat(existing_expires)
                    if now >= exp_dt:
                        is_expired = True
                except Exception:
                    is_expired = True

                if not is_expired:
                    # Still in flight -> reject duplicate dispatch
                    conn.execute("ROLLBACK;")
                    return 200, {
                        "action": "IN_PROGRESS",
                        "status": "PROCESSING",
                        "tracking_id": existing_tracking_id,
                        "is_duplicate": True,
                        "message": "Submission is currently in progress; CRM dispatch bypassed"
                    }
                else:
                    # Case D: Reservation expired -> take over reservation
                    cur.execute("""
                        UPDATE idempotency_records
                        SET status = 'PROCESSING', owner_token = ?, updated_at = ?, expires_at = ?
                        WHERE idempotency_key = ?;
                    """, (owner_token, now_iso, expires_at, idempotency_key))
                    conn.execute("COMMIT;")
                    return 200, {
                        "action": "PROCEED",
                        "status": "PROCESSING",
                        "owner_token": owner_token,
                        "tracking_id": existing_tracking_id,
                        "is_duplicate": False,
                        "recovered_from_timeout": True,
                        "message": "Prior reservation expired; acquired ownership for retry"
                    }

            # Case D: Prior execution FAILED -> allow controlled retry
            if existing_status == "FAILED":
                cur.execute("""
                    UPDATE idempotency_records
                    SET status = 'PROCESSING', owner_token = ?, updated_at = ?, expires_at = ?
                    WHERE idempotency_key = ?;
                """, (owner_token, now_iso, expires_at, idempotency_key))
                conn.execute("COMMIT;")
                return 200, {
                    "action": "PROCEED",
                    "status": "PROCESSING",
                    "owner_token": owner_token,
                    "tracking_id": existing_tracking_id,
                    "is_duplicate": False,
                    "retried_after_failure": True,
                    "message": "Prior execution failed; re-reserved for retry"
                }

            conn.execute("ROLLBACK;")
            return 500, {"error": f"Unknown idempotency state: {existing_status}"}

        except sqlite3.OperationalError as e:
            conn.rollback()
            return 503, {"error": "Database busy or locked"}
        finally:
            conn.close()

    def complete(
        self,
        idempotency_key: str,
        owner_token: str,
        response_payload: Optional[Dict[str, Any]] = None
    ) -> Tuple[int, Dict[str, Any]]:
        """Atomically transition state from PROCESSING to COMPLETED."""
        conn = self._get_connection()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            cur = conn.cursor()
            now_iso = datetime.now(timezone.utc).isoformat()
            resp_str = json.dumps(response_payload) if response_payload is not None else None

            cur.execute("""
                UPDATE idempotency_records
                SET status = 'COMPLETED', response_payload = ?, updated_at = ?
                WHERE idempotency_key = ? AND owner_token = ?
                  AND status = 'PROCESSING' AND expires_at > ?;
            """, (resp_str, now_iso, idempotency_key, owner_token, now_iso))

            if cur.rowcount == 1:
                conn.execute("COMMIT;")
                return 200, {
                    "status": "COMPLETED",
                    "idempotency_key": idempotency_key,
                    "message": "Idempotency record completed successfully"
                }
            else:
                conn.execute("ROLLBACK;")
                return 403, {
                    "error": "Owner token mismatch or key not in active processing state",
                    "idempotency_key": idempotency_key
                }
        except Exception as e:
            conn.rollback()
            return 500, {"error": "Local commit failed"}
        finally:
            conn.close()

    def fail(
        self,
        idempotency_key: str,
        owner_token: str,
        error_details: Optional[str] = None
    ) -> Tuple[int, Dict[str, Any]]:
        """Atomically transition state from PROCESSING to FAILED to allow clean retry."""
        conn = self._get_connection()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            cur = conn.cursor()
            now_iso = datetime.now(timezone.utc).isoformat()

            cur.execute("""
                UPDATE idempotency_records
                SET status = 'FAILED', updated_at = ?
                WHERE idempotency_key = ? AND owner_token = ?
                  AND status = 'PROCESSING' AND expires_at > ?;
            """, (now_iso, idempotency_key, owner_token, now_iso))

            if cur.rowcount == 1:
                conn.execute("COMMIT;")
                return 200, {
                    "status": "FAILED",
                    "idempotency_key": idempotency_key,
                    "message": "Idempotency record transitioned to FAILED; retry unlocked"
                }
            else:
                conn.execute("ROLLBACK;")
                return 403, {
                    "error": "Owner token mismatch or key not in active processing state",
                    "idempotency_key": idempotency_key
                }
        except Exception as e:
            conn.rollback()
            return 500, {"error": "Local commit failed"}
        finally:
            conn.close()


# ==============================================================================
# HTTP Handler & Server
# ==============================================================================

class IdempotencyHTTPHandler(BaseHTTPRequestHandler):
    engine: IdempotencyEngine

    def _send_json(self, status_code: int, data: Dict[str, Any]) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send_json(200, {"status": "healthy", "service": "idempotency-engine"})
        elif self.path == "/idempotency/records":
            records = self.engine.get_all_records()
            for row in records:
                row.pop("owner_token", None)
            self._send_json(200, {"count": len(records), "records": records})
        else:
            self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        length = self.headers.get("Content-Length", "0")
        if not length.isdecimal() or len(length) > 6 or int(length) > 65536:
            self._send_json(413, {"error": "Invalid request length"})
            return
        content_length = int(length)
        body_bytes = self.rfile.read(content_length)
        try:
            data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        except Exception:
            self._send_json(400, {"error": "Invalid JSON body"})
            return

        if not isinstance(data, dict):
            self._send_json(400, {"error": "JSON object required"})
            return
        if self.path == "/idempotency/claim":
            key = data.get("idempotency_key")
            phash = data.get("payload_hash")
            tid = data.get("tracking_id", f"LEAD-{uuid.uuid4().hex[:10].upper()}")
            ttl = data.get("ttl_seconds", 30)
            code, resp = self.engine.claim(key, phash, tid, ttl_seconds=ttl)
            self._send_json(code, resp)

        elif self.path == "/idempotency/complete":
            key = data.get("idempotency_key")
            token = data.get("owner_token")
            resp_payload = data.get("response_payload")
            code, resp = self.engine.complete(key, token, response_payload=resp_payload)
            self._send_json(code, resp)

        elif self.path == "/idempotency/fail":
            key = data.get("idempotency_key")
            token = data.get("owner_token")
            err = data.get("error_details")
            code, resp = self.engine.fail(key, token, error_details=err)
            self._send_json(code, resp)

        else:
            self._send_json(404, {"error": "Not found"})

    def log_message(self, format: str, *args: Any) -> None:
        # Silent by default to avoid console noise during high concurrency tests
        pass


def run_service(port: int = 8089, db_path: Optional[Path] = None) -> None:
    IdempotencyHTTPHandler.engine = IdempotencyEngine(db_path=db_path)
    server = ThreadedHTTPServer(("127.0.0.1", port), IdempotencyHTTPHandler)
    print(f"IDEMPOTENCY_SERVICE_STARTED: http://127.0.0.1:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8089
    run_service(port=port)
