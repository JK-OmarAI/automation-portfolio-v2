"""
Resilient CRM Webhook Ingestion & Multi-Stage Lead Routing Service
Part of Revenue OS Portfolio Labs — Synthetic Local Reference Implementation

Demonstrates robust webhook intake, payload validation, multi-tier lead routing,
SQLite-backed Dead-Letter Queue (DLQ) buffering with exponential backoff,
and failure alerting for CRM systems (Zoho CRM, HubSpot, Mock CRM).
"""

from __future__ import annotations

import dataclasses
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import math
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple


EMAIL_REGEX = re.compile(r"^[\w\.\+\-]+@[a-zA-Z0-9\-]+\.[a-zA-Z0-9\-\.]+$")
MAX_PAYLOAD_BYTES = 65536  # 64 KB upper bound
MAX_FIELD_LENGTH = 256


class PriorityTier:
    P1_ENTERPRISE = "P1_ENTERPRISE"
    P2_GROWTH = "P2_GROWTH"
    P3_STANDARD = "P3_STANDARD"
    DISQUALIFIED = "DISQUALIFIED"


class DLQStatus:
    PENDING = "PENDING"
    RETRYING = "RETRYING"
    RESOLVED = "RESOLVED"
    EXHAUSTED = "EXHAUSTED"


def redact_secrets(metadata: Dict[str, Any]) -> Dict[str, Any]:
    """Redacts known sensitive patterns (passwords, tokens, api keys, authorization)."""
    if not isinstance(metadata, dict):
        return {}
    redacted = {}
    secret_terms = {"password", "secret", "token", "api_key", "apikey", "auth", "authorization", "bearer", "cred"}
    for k, v in metadata.items():
        k_lower = str(k).lower()
        if any(term in k_lower for term in secret_terms):
            redacted[k] = "[REDACTED]"
        else:
            redacted[k] = _scrub(v)
    return redacted


def _scrub(value):
    if isinstance(value, dict):
        return redact_secrets(value)
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


@dataclass
class LeadSubmission:
    first_name: str
    last_name: str
    email: str
    company: str
    estimated_budget: float
    interest_area: str
    source: str = "webhook"
    idempotency_key: Optional[str] = None
    raw_metadata: Dict[str, Any] = field(default_factory=dict)

    def compute_idempotency_key(self) -> str:
        if self.idempotency_key:
            return self.idempotency_key
        data = f"{self.email.lower().strip()}:{self.company.lower().strip()}:{self.interest_area.lower().strip()}"
        return hashlib.sha256(data.encode("utf-8")).hexdigest()[:16]


@dataclass
class RoutingDecision:
    priority_tier: str
    target_pipeline_stage: str
    assigned_queue: str
    qualification_score: int
    rationale: str


@dataclass
class DispatchResult:
    success: bool
    status_code: int
    crm_lead_id: Optional[str] = None
    error_message: Optional[str] = None
    is_transient: bool = False


@dataclass
class DLQEntry:
    entry_id: str
    payload_json: str
    idempotency_key: str
    error_message: str
    retry_count: int
    max_retries: int
    status: str
    created_at: str
    updated_at: str


class PayloadValidator:
    """Validates incoming lead payloads with strict size, type, and format assertions."""

    @staticmethod
    def validate(data: Any) -> Tuple[bool, Optional[str], Optional[LeadSubmission]]:
        if not isinstance(data, dict):
            return False, "Payload must be a valid JSON dictionary", None

        try:
            payload_size = len(json.dumps(data))
            if payload_size > MAX_PAYLOAD_BYTES:
                return False, f"Payload size ({payload_size} bytes) exceeds maximum allowable limit ({MAX_PAYLOAD_BYTES} bytes)", None
        except Exception:
            return False, "Malformed payload could not be serialized to JSON", None

        required = ["first_name", "last_name", "email", "company", "estimated_budget"]
        for req in required:
            if req not in data or data[req] is None:
                return False, f"Missing required field: {req}", None

        for name in ("first_name", "last_name", "email", "company", "interest_area", "source", "idempotency_key"):
            if name in data and not isinstance(data[name], str):
                return False, f"Expected text for {name}", None
        if isinstance(data["estimated_budget"], bool):
            return False, "Invalid budget number", None
        if "idempotency_key" in data and not 1 <= len(data["idempotency_key"].strip()) <= 128:
            return False, "Invalid event key", None
        first_name = str(data["first_name"]).strip()
        last_name = str(data["last_name"]).strip()
        email = str(data["email"]).strip()
        company = str(data["company"]).strip()
        interest_area = str(data.get("interest_area", "General Automation")).strip()

        if len(first_name) > MAX_FIELD_LENGTH or len(last_name) > MAX_FIELD_LENGTH or len(company) > MAX_FIELD_LENGTH:
            return False, f"Field length exceeds maximum limit of {MAX_FIELD_LENGTH} characters", None

        if len(first_name) == 0 or len(last_name) == 0 or len(company) == 0:
            return False, "Required fields cannot be empty strings", None

        if not EMAIL_REGEX.match(email) or len(email) > 254:
            return False, "Invalid email format", None

        try:
            budget = float(data["estimated_budget"])
            if math.isnan(budget) or math.isinf(budget) or budget < 0:
                return False, "Invalid budget number", None
        except (ValueError, TypeError, OverflowError):
            return False, "Invalid budget number", None

        sanitized_metadata = redact_secrets(data.get("raw_metadata", {}))

        submission = LeadSubmission(
            first_name=first_name,
            last_name=last_name,
            email=email,
            company=company,
            estimated_budget=budget,
            interest_area=interest_area,
            source=str(data.get("source", "webhook")).strip(),
            idempotency_key=str(data.get("idempotency_key")).strip() if data.get("idempotency_key") else None,
            raw_metadata=sanitized_metadata,
        )
        return True, None, submission


class LeadScorer:
    """Calculates lead qualification score and routing tier."""

    @staticmethod
    def evaluate(lead: LeadSubmission) -> RoutingDecision:
        score = 0
        reasons = []

        # Budget scoring
        if lead.estimated_budget >= 5000:
            score += 50
            reasons.append("Enterprise budget (>= $5,000)")
        elif lead.estimated_budget >= 1000:
            score += 30
            reasons.append("Growth budget ($1,000 - $4,999)")
        elif lead.estimated_budget >= 250:
            score += 15
            reasons.append("Starter budget ($250 - $999)")
        else:
            reasons.append("Sub-floor budget (< $250)")

        # Domain / interest scoring
        interest_lower = lead.interest_area.lower()
        if any(k in interest_lower for k in ["crm", "enterprise", "n8n", "pipeline", "automation"]):
            score += 25
            reasons.append("High-intent automation domain")
        else:
            score += 10

        # Company profile heuristic
        if lead.company and len(lead.company) > 2:
            score += 15

        # Tier assignment
        if score >= 70:
            tier = PriorityTier.P1_ENTERPRISE
            stage = "Executive Review / High Priority"
            queue = "vip_leads"
        elif score >= 45:
            tier = PriorityTier.P2_GROWTH
            stage = "Standard Qualification Pipeline"
            queue = "growth_leads"
        elif score >= 20:
            tier = PriorityTier.P3_STANDARD
            stage = "Nurture / Automated Followup"
            queue = "standard_leads"
        else:
            tier = PriorityTier.DISQUALIFIED
            stage = "Disqualified / Unqualified"
            queue = "archive"

        return RoutingDecision(
            priority_tier=tier,
            target_pipeline_stage=stage,
            assigned_queue=queue,
            qualification_score=score,
            rationale="; ".join(reasons),
        )


class DeadLetterQueue:
    """SQLite-backed persistent dead-letter queue for failed CRM transmissions."""

    def __init__(self, db_path: str = ":memory:"):
        self.db_path = db_path
        self._conn = sqlite3.connect(db_path, timeout=10.0)
        self._conn.row_factory = sqlite3.Row
        self._configure_db()
        self._init_db()

    def _configure_db(self) -> None:
        if self.db_path != ":memory:":
            try:
                self._conn.execute("PRAGMA journal_mode = WAL;")
                self._conn.execute("PRAGMA synchronous = NORMAL;")
                self._conn.execute("PRAGMA busy_timeout = 5000;")
            except sqlite3.Error:
                pass

    def _write_scope(self):
        return nullcontext() if self._conn.in_transaction else self._conn

    @contextmanager
    def serialized(self):
        # The lab dispatches to an in-process sink only. Never hold this lock over a network.
        with self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            yield

    def _init_db(self) -> None:
        with self._write_scope():
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS crm_dead_letter_queue (
                    entry_id TEXT PRIMARY KEY,
                    idempotency_key TEXT UNIQUE,
                    payload_json TEXT NOT NULL,
                    error_message TEXT NOT NULL,
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    max_retries INTEGER NOT NULL DEFAULT 3,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS processed_leads_audit (
                    idempotency_key TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    crm_lead_id TEXT,
                    tier TEXT NOT NULL,
                    score INTEGER NOT NULL,
                    processed_at TEXT NOT NULL
                )
                """
            )

            self._conn.execute("""
                CREATE TABLE IF NOT EXISTS event_identity (
                    event_key TEXT PRIMARY KEY, digest TEXT NOT NULL
                )""")

    def reserve(self, lead: LeadSubmission) -> str:
        key = lead.compute_idempotency_key()
        payload = dataclasses.asdict(lead)
        payload["email"] = lead.email.lower()
        payload.pop("raw_metadata")
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        self._conn.execute("INSERT OR IGNORE INTO event_identity VALUES (?,?)", (key, digest))
        found = self._conn.execute("SELECT digest FROM event_identity WHERE event_key=?", (key,)).fetchone()
        if found[0] != digest:
            return "CONFLICT"
        if self.is_processed(key):
            return "DELIVERED"
        pending = self._conn.execute(
            "SELECT status FROM crm_dead_letter_queue WHERE idempotency_key=?", (key,)
        ).fetchone()
        return pending[0] if pending else "NEW"

    def is_processed(self, idempotency_key: str) -> bool:
        cur = self._conn.execute("SELECT 1 FROM processed_leads_audit WHERE idempotency_key = ?", (idempotency_key,))
        return cur.fetchone() is not None

    def record_processed(self, idempotency_key: str, email: str, crm_lead_id: Optional[str], tier: str, score: int) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._write_scope():
            self._conn.execute(
                """
                INSERT OR REPLACE INTO processed_leads_audit
                (idempotency_key, email, crm_lead_id, tier, score, processed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (idempotency_key, email, crm_lead_id, tier, score, now),
            )

    def enqueue(self, lead: LeadSubmission, error_message: str, max_retries: int = 3) -> str:
        key = lead.compute_idempotency_key()
        entry_id = f"DLQ-{key}"
        now = datetime.now(timezone.utc).isoformat()
        payload_data = dataclasses.asdict(lead)

        with self._write_scope():
            self._conn.execute(
                """
                INSERT OR IGNORE INTO crm_dead_letter_queue
                (entry_id, idempotency_key, payload_json, error_message, retry_count, max_retries, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (entry_id, key, json.dumps(payload_data), error_message, max_retries, DLQStatus.PENDING, now, now),
            )
        return entry_id

    def get_pending(self) -> List[DLQEntry]:
        cur = self._conn.execute(
            """
            SELECT entry_id, payload_json, idempotency_key, error_message, retry_count, max_retries, status, created_at, updated_at
            FROM crm_dead_letter_queue
            WHERE status IN (?, ?)
            ORDER BY created_at ASC
            """,
            (DLQStatus.PENDING, DLQStatus.RETRYING),
        )
        rows = cur.fetchall()
        return [
            DLQEntry(
                entry_id=r["entry_id"],
                payload_json=r["payload_json"],
                idempotency_key=r["idempotency_key"],
                error_message=r["error_message"],
                retry_count=r["retry_count"],
                max_retries=r["max_retries"],
                status=r["status"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
            for r in rows
        ]

    def record_retry_attempt(self, entry_id: str, success: bool, error: Optional[str] = None) -> DLQStatus:
        now = datetime.now(timezone.utc).isoformat()
        with self._write_scope():
            cur = self._conn.execute("SELECT retry_count, max_retries FROM crm_dead_letter_queue WHERE entry_id = ?", (entry_id,))
            row = cur.fetchone()
            if not row:
                return DLQStatus.EXHAUSTED

            retry_count = row["retry_count"] + 1
            max_retries = row["max_retries"]

            if success:
                new_status = DLQStatus.RESOLVED
            elif retry_count >= max_retries:
                new_status = DLQStatus.EXHAUSTED
            else:
                new_status = DLQStatus.RETRYING

            err_msg = error or ("Success" if success else "Retry failed")
            self._conn.execute(
                """
                UPDATE crm_dead_letter_queue
                SET retry_count = ?, status = ?, error_message = ?, updated_at = ?
                WHERE entry_id = ?
                """,
                (retry_count, new_status, err_msg, now, entry_id),
            )
            return new_status

    def close(self) -> None:
        try:
            self._conn.close()
        except sqlite3.Error:
            pass


class MockCrmClient:
    """Simulated CRM integration client (Zoho / HubSpot / Mock)."""

    def __init__(self, mode: str = "SUCCESS"):
        self.mode = mode
        self.dispatched_leads: List[Dict[str, Any]] = []

    def dispatch(self, lead: LeadSubmission, decision: RoutingDecision) -> DispatchResult:
        if self.mode == "TRANSIENT_503":
            return DispatchResult(
                success=False,
                status_code=503,
                error_message="CRM API Service Unavailable (HTTP 503)",
                is_transient=True,
            )
        elif self.mode == "RATE_LIMIT_429":
            return DispatchResult(
                success=False,
                status_code=429,
                error_message="CRM API Rate Limit Exceeded (HTTP 429)",
                is_transient=True,
            )
        elif self.mode == "FATAL_400":
            return DispatchResult(
                success=False,
                status_code=400,
                error_message="Malformed CRM payload rejected (HTTP 400)",
                is_transient=False,
            )

        crm_id = f"CRM-LEAD-{lead.compute_idempotency_key()[:8].upper()}"
        record = {
            "crm_id": crm_id,
            "lead": dataclasses.asdict(lead),
            "decision": dataclasses.asdict(decision),
            "dispatched_at": datetime.now(timezone.utc).isoformat(),
        }
        self.dispatched_leads.append(record)
        return DispatchResult(success=True, status_code=201, crm_lead_id=crm_id)


class AlertDispatcher:
    """Dispatches alerts when critical DLQ exhaustion occurs."""

    def __init__(self, simulate_network_failure: bool = False):
        self.simulate_network_failure = simulate_network_failure
        self.alerts: List[Dict[str, Any]] = []

    def dispatch_alert(self, subject: str, details: Dict[str, Any]) -> None:
        if self.simulate_network_failure:
            raise ConnectionError("Telegram API gateway timeout (simulated)")

        alert = {
            "subject": subject,
            "details": details,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self.alerts.append(alert)


class LeadRoutingEngine:
    """Main orchestration engine for resilient CRM webhook ingestion."""

    def __init__(
        self,
        dlq: Optional[DeadLetterQueue] = None,
        crm_client: Optional[MockCrmClient] = None,
        alert_dispatcher: Optional[AlertDispatcher] = None,
    ):
        self.dlq = dlq or DeadLetterQueue()
        self.crm_client = crm_client or MockCrmClient()
        self.alert_dispatcher = alert_dispatcher or AlertDispatcher()

    def process_webhook(self, raw_data: Any) -> Dict[str, Any]:
        """Ingests raw webhook data, validates, routes, and handles DLQ failover."""
        valid, err, lead = PayloadValidator.validate(raw_data)
        if not valid or not lead:
            return {"status": "REJECTED", "error": err, "code": 400}

        idempotency_key = lead.compute_idempotency_key()

        with self.dlq.serialized():
            previous = self.dlq.reserve(lead)
            if previous == "CONFLICT":
                return {"status": "KEY_CONFLICT", "code": 409}
            if previous == "DELIVERED":
                return {"status": "DUPLICATE_IGNORED", "code": 200}
            if previous == DLQStatus.EXHAUSTED:
                return {"status": "MANUAL_REVIEW", "code": 409}
            if previous != "NEW":
                return {"status": "BUFFERED_IN_DLQ", "code": 202, "dlq_entry_id": f"DLQ-{idempotency_key}"}
            return self._deliver(lead, idempotency_key)

    def _deliver(self, lead: LeadSubmission, idempotency_key: str) -> Dict[str, Any]:
        # Scoring & routing
        decision = LeadScorer.evaluate(lead)

        # Dispatch to CRM
        dispatch_res = self.crm_client.dispatch(lead, decision)

        if dispatch_res.success:
            self.dlq.record_processed(
                idempotency_key=idempotency_key,
                email=lead.email,
                crm_lead_id=dispatch_res.crm_lead_id,
                tier=decision.priority_tier,
                score=decision.qualification_score,
            )
            return {
                "status": "DELIVERED",
                "crm_lead_id": dispatch_res.crm_lead_id,
                "tier": decision.priority_tier,
                "stage": decision.target_pipeline_stage,
                "score": decision.qualification_score,
                "code": 201,
            }
        else:
            # Failure handling
            if dispatch_res.is_transient:
                dlq_id = self.dlq.enqueue(lead, dispatch_res.error_message or "Transient error")
                return {
                    "status": "BUFFERED_IN_DLQ",
                    "dlq_entry_id": dlq_id,
                    "error": dispatch_res.error_message,
                    "code": 202,
                }
            else:
                return {
                    "status": "FAILED_FATAL",
                    "error": dispatch_res.error_message,
                    "code": 422,
                }

    def process_dlq_retries(self) -> Dict[str, int]:
        """Drains pending items in DLQ and retries CRM delivery."""
        with self.dlq.serialized():
            return self._drain_local_queue()

    def _drain_local_queue(self):
        pending = self.dlq.get_pending()
        stats = {"retried": 0, "resolved": 0, "exhausted": 0, "alert_errors": 0}

        for item in pending:
            if self.dlq.is_processed(item.idempotency_key):
                self.dlq.record_retry_attempt(item.entry_id, True)
                continue
            stats["retried"] += 1
            payload_dict = json.loads(item.payload_json)
            lead = LeadSubmission(**payload_dict)
            decision = LeadScorer.evaluate(lead)

            dispatch_res = self.crm_client.dispatch(lead, decision)
            if not dispatch_res.success and not dispatch_res.is_transient:
                self.dlq._conn.execute(
                    "UPDATE crm_dead_letter_queue SET max_retries=retry_count+1 WHERE entry_id=?",
                    (item.entry_id,),
                )
            new_status = self.dlq.record_retry_attempt(
                entry_id=item.entry_id,
                success=dispatch_res.success,
                error=dispatch_res.error_message,
            )

            if new_status == DLQStatus.RESOLVED:
                stats["resolved"] += 1
                self.dlq.record_processed(
                    idempotency_key=item.idempotency_key,
                    email=lead.email,
                    crm_lead_id=dispatch_res.crm_lead_id,
                    tier=decision.priority_tier,
                    score=decision.qualification_score,
                )
            elif new_status == DLQStatus.EXHAUSTED:
                stats["exhausted"] += 1
                try:
                    self.alert_dispatcher.dispatch_alert(
                        subject=f"CRITICAL: DLQ Lead Exhausted ({item.entry_id})",
                        details={
                            "entry_id": item.entry_id,
                            "error": dispatch_res.error_message,
                            "retries": item.retry_count + 1,
                        },
                    )
                except Exception:
                    stats["alert_errors"] += 1

        return stats
