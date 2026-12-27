"""
Lead Qualification · local rules and human review
Handles webhook-based lead intake, schema validation, deduplication,
rule-based scoring, human review queueing, SQLite persistence, and a Telegram-format preview.
"""

from __future__ import annotations

import math
import uuid
from html import escape
import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class LeadProcessor:
    def __init__(self, db_path: Path | str = ":memory:"):
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_db()

    def _init_db(self) -> None:
        with self.conn:
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS leads (
                    lead_id TEXT PRIMARY KEY,
                    fingerprint TEXT UNIQUE,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    company TEXT,
                    budget REAL,
                    timeline TEXT,
                    service_requested TEXT,
                    raw_notes TEXT,
                    score INTEGER,
                    qualification_status TEXT,
                    requires_human_review INTEGER,
                    telegram_dispatched INTEGER,
                    created_at TEXT NOT NULL
                )
            """)
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS lead_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    lead_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)

    def compute_fingerprint(self, email: str, company: Optional[str]) -> str:
        clean_email = email.strip().lower()
        clean_company = (company or "").strip().lower()
        token = f"{clean_email}:{clean_company}"
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def validate_payload(self, raw: Dict[str, Any]) -> Tuple[bool, List[str]]:
        if not isinstance(raw, dict):
            return False, ["Expected an object."]
        errors = []
        for field in ("name", "email", "timeline", "service_requested", "company", "raw_notes"):
            value = raw.get(field, "")
            if not isinstance(value, str) or len(value) > (4000 if field == "raw_notes" else 255):
                errors.append(f"Invalid {field}.")
        if not raw.get("name") or not str(raw["name"]).strip():
            errors.append("Field 'name' is required and cannot be empty.")
        
        email = str(raw.get("email", "")).strip()
        if not email:
            errors.append("Field 'email' is required.")
        elif not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            errors.append("Invalid email format.")

        budget = raw.get("budget")
        if budget is not None:
            try:
                b_val = float(budget)
                if isinstance(budget, bool) or not math.isfinite(b_val) or b_val < 0:
                    errors.append("Budget must be a finite nonnegative number.")
            except (ValueError, OverflowError, TypeError):
                errors.append("Invalid numerical budget.")

        return (len(errors) == 0, errors)

    def is_duplicate(self, fingerprint: str) -> bool:
        cur = self.conn.cursor()
        cur.execute("SELECT 1 FROM leads WHERE fingerprint = ?", (fingerprint,))
        return cur.fetchone() is not None

    def calculate_score(self, lead: Dict[str, Any]) -> Tuple[int, Dict[str, int], str]:
        """
        Rule-Based Lead Scoring (0-100 scale):
        - Budget (35%): >= $1,000 (35 pts), >= $500 (25 pts), >= $250 (15 pts), < $250 (5 pts)
        - Service Fit (30%): Core automation keywords (30 pts), Secondary (15 pts), General/Vague (5 pts)
        - Timeline (20%): Immediate/1-2 weeks (20 pts), 1 month (10 pts), Exploring (5 pts)
        - Business Email Domain (15%): Corporate domain (15 pts), Generic gmail/yahoo (5 pts)
        """
        breakdown = {}
        
        # 1. Budget
        budget = float(lead.get("budget", 0) or 0)
        if budget >= 1000:
            b_score = 35
        elif budget >= 500:
            b_score = 25
        elif budget >= 250:
            b_score = 15
        elif budget > 0:
            b_score = 5
        else:
            b_score = 0
        breakdown["budget"] = b_score

        # 2. Service Fit
        srv = str(lead.get("service_requested", "")).lower()
        notes = str(lead.get("raw_notes", "")).lower()
        text = f"{srv} {notes}"
        core_keywords = ["n8n", "api", "webhook", "automation", "workflow", "python", "agent", "pipeline"]
        if any(kw in text for kw in core_keywords):
            s_score = 30
        elif any(kw in text for kw in ["data", "integration", "sheets", "excel"]):
            s_score = 20
        else:
            s_score = 10
        breakdown["service_fit"] = s_score

        # 3. Timeline
        timeline = str(lead.get("timeline", "")).lower()
        if any(kw in timeline for kw in ["immediate", "urgent", "asap", "1-2 weeks", "this month"]):
            t_score = 20
        elif any(kw in timeline for kw in ["flexible", "next month", "planning"]):
            t_score = 10
        else:
            t_score = 5
        breakdown["timeline"] = t_score

        # 4. Domain Authority
        email = str(lead.get("email", "")).lower()
        generic_domains = ["gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "icloud.com"]
        domain = email.split("@")[-1] if "@" in email else ""
        if domain and domain not in generic_domains:
            d_score = 15
        else:
            d_score = 5
        breakdown["domain_authority"] = d_score

        total_score = sum(breakdown.values())
        
        # Qualification classification
        if total_score >= 70:
            status = "QUALIFIED"
        elif total_score >= 45:
            status = "CONDITIONAL"
        else:
            status = "UNQUALIFIED"

        return total_score, breakdown, status

    def summarize_intent(self, lead: Dict[str, Any]) -> Dict[str, Any]:
        """Classify explicit keywords and prepare a local review summary."""
        notes = lead.get("raw_notes", "")
        summary = f"Client requested {lead.get('service_requested', 'automation')} with budget ${lead.get('budget', 0):,.2f}."
        if "sync" in notes.lower() or "connect" in notes.lower():
            intent = "System Integration"
        elif "scrape" in notes.lower() or "extract" in notes.lower():
            intent = "Data Extraction"
        else:
            intent = "Process Automation"

        return {
            "primary_intent": intent,
            "executive_summary": summary,
            "method": "keyword_rules_v2",
            "llm_processed_locally": False
        }

    def format_telegram_alert(self, lead: Dict[str, Any], score: int, status: str, breakdown: Dict[str, int]) -> str:
        lead = {k: escape(v) if isinstance(v, str) else v for k, v in lead.items()}
        icon = "🔥" if status == "QUALIFIED" else "🟡" if status == "CONDITIONAL" else "⚪"
        return (
            f"<b>{icon} FIRST DOLLAR — INBOUND LEAD: {status}</b>\n\n"
            f"<b>Name:</b> {lead.get('name')}\n"
            f"<b>Company:</b> {lead.get('company', 'Not specified')}\n"
            f"<b>Email:</b> {lead.get('email')}\n"
            f"<b>Budget:</b> ${float(lead.get('budget', 0) or 0):,.2f}\n"
            f"<b>Service:</b> {lead.get('service_requested')}\n"
            f"<b>Timeline:</b> {lead.get('timeline')}\n"
            f"<b>Score:</b> {score}/100 (Budget:{breakdown['budget']} Fit:{breakdown['service_fit']} Time:{breakdown['timeline']} Domain:{breakdown['domain_authority']})\n\n"
            f"<b>Notes:</b> {lead.get('raw_notes', '')[:120]}\n\n"
            f"<i>Action: Review in First Dollar OS Human Queue</i>"
        )

    def process_webhook_payload(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        timestamp = now_utc_iso()
        
        # 1. Validation
        is_valid, errors = self.validate_payload(payload)
        if not is_valid:
            return {
                "success": False,
                "status": "REJECTED_INVALID",
                "errors": errors,
                "timestamp": timestamp
            }

        # 2. Duplicate Detection
        payload = dict(payload, email=payload["email"].strip().lower(),
                       budget=float(payload.get("budget") or 0),
                       name=payload["name"].strip(), company=payload.get("company", "").strip())
        fingerprint = self.compute_fingerprint(payload["email"], payload.get("company"))
        score, breakdown, qual_status = self.calculate_score(payload)

        # 4. Deterministic intent summary
        enrichment = self.summarize_intent(payload)

        # 5. Review & Dispatch Determination
        requires_review = 1 if qual_status in ["QUALIFIED", "CONDITIONAL"] else 0
        lead_id = "LEAD-" + uuid.uuid4().hex.upper()
        telegram_msg = self.format_telegram_alert(payload, score, qual_status, breakdown)

        # 7. Persistence
        with self.conn:
            inserted = self.conn.execute("""
                INSERT INTO leads (
                    lead_id, fingerprint, name, email, company, budget,
                    timeline, service_requested, raw_notes, score,
                    qualification_status, requires_human_review,
                    telegram_dispatched, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(fingerprint) DO NOTHING
            """, (
                lead_id, fingerprint, payload["name"], payload["email"],
                payload.get("company", ""), float(payload.get("budget", 0) or 0),
                payload.get("timeline", ""), payload.get("service_requested", ""),
                payload.get("raw_notes", ""), score, qual_status,
                requires_review, 0, timestamp
            ))

            if inserted.rowcount != 1:
                return {"success": False, "status": "REJECTED_DUPLICATE",
                        "message": "Lead already exists.", "fingerprint": fingerprint, "timestamp": timestamp}
            self.conn.execute("""
                INSERT INTO lead_events (lead_id, event_type, payload, created_at)
                VALUES (?, ?, ?, ?)
            """, (lead_id, "LEAD_INGESTED", json.dumps({"score": score, "breakdown": breakdown, "enrichment": enrichment}), timestamp))

        return {
            "success": True,
            "lead_id": lead_id,
            "qualification_status": qual_status,
            "score": score,
            "score_breakdown": breakdown,
            "requires_human_review": bool(requires_review),
            "enrichment": enrichment,
            "telegram_notification": telegram_msg,
            "timestamp": timestamp
        }

    def pending_reviews(self, limit: int = 50) -> list[dict]:
        if not 1 <= limit <= 500:
            raise ValueError("limit outside 1..500")
        return [dict(row) for row in self.conn.execute("""
            SELECT lead_id, score, qualification_status, created_at FROM leads
            WHERE requires_human_review=1 ORDER BY score DESC, created_at, lead_id LIMIT ?
        """, (limit,))]

    def review(self, lead_id: str, decision: str) -> bool:
        """Record a local human decision. This never initiates outreach."""
        if decision not in ("ACCEPT", "DECLINE"):
            raise ValueError("Unknown decision")
        with self.conn:
            changed = self.conn.execute("""
                UPDATE leads SET requires_human_review=0
                WHERE lead_id=? AND requires_human_review=1
            """, (lead_id,))
            if not changed.rowcount:
                return False
            self.conn.execute("""
                INSERT INTO lead_events(lead_id,event_type,payload,created_at)
                VALUES (?, 'HUMAN_REVIEW', ?, ?)
            """, (lead_id, json.dumps({"decision": decision}), now_utc_iso()))
        return True

    def close(self) -> None:
        self.conn.close()
