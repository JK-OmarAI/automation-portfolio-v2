"""
Project B: API Data Ingestion & Reporting Pipeline Engine
Robust REST API data ingestion with multi-auth, pagination, exponential backoff,
schema validation, structured logging, SQLite + CSV export, and summary reporting.
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
import random
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Structured JSON Logger
# ---------------------------------------------------------------------------
@contextmanager
def publish(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8",
                                         newline="", delete=False) as out:
            stage = Path(out.name)
            yield out
            out.flush()
            os.fsync(out.fileno())
        os.replace(stage, path)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


def safe_cell(value):
    text = str(value)
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


class StructuredLogger:
    def __init__(self, log_file: Optional[Path | str] = None):
        self.log_file = Path(log_file) if log_file else None
        if self.log_file:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def log(self, level: str, message: str, context: Optional[Dict[str, Any]] = None) -> None:
        entry = {
            "timestamp": now_utc_iso(),
            "level": level.upper(),
            "message": message,
            "context": context or {}
        }
        log_line = json.dumps(entry)
        print(log_line)
        if self.log_file:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(log_line + "\n")

    def info(self, msg: str, **ctx: Any) -> None:
        self.log("INFO", msg, ctx)

    def warning(self, msg: str, **ctx: Any) -> None:
        self.log("WARNING", msg, ctx)

    def error(self, msg: str, **ctx: Any) -> None:
        self.log("ERROR", msg, ctx)


# ---------------------------------------------------------------------------
# Authentication Interfaces
# ---------------------------------------------------------------------------
class BaseAuth:
    def apply(self, headers: Dict[str, str]) -> Dict[str, str]:
        return headers


class BearerTokenAuth(BaseAuth):
    def __init__(self, token: str):
        self.token = token

    def apply(self, headers: Dict[str, str]) -> Dict[str, str]:
        headers["Authorization"] = f"Bearer {self.token}"
        return headers


class ApiKeyHeaderAuth(BaseAuth):
    def __init__(self, key: str, header_name: str = "X-API-Key"):
        self.key = key
        self.header_name = header_name

    def apply(self, headers: Dict[str, str]) -> Dict[str, str]:
        headers[self.header_name] = self.key
        return headers


# ---------------------------------------------------------------------------
# Ingestion Pipeline
# ---------------------------------------------------------------------------
class ApiIngestionPipeline:
    def __init__(
        self,
        db_path: Path | str = ":memory:",
        auth: Optional[BaseAuth] = None,
        max_retries: int = 3,
        base_backoff_sec: float = 0.5,
        timeout_sec: float = 10.0,
        logger: Optional[StructuredLogger] = None
    ):
        self.db_path = str(db_path)
        self.auth = auth or BaseAuth()
        if not (0 <= max_retries <= 8 and 0 <= base_backoff_sec <= 30 and 0 < timeout_sec <= 120):
            raise ValueError("Invalid request limits")
        self.max_retries = max_retries
        self.base_backoff_sec = base_backoff_sec
        self.timeout_sec = timeout_sec
        self.logger = logger or StructuredLogger()
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_db()

    def _init_db(self) -> None:
        with self.conn:
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS ingested_records (
                    record_id TEXT NOT NULL, source_system TEXT NOT NULL, event_timestamp TEXT NOT NULL,
                    category TEXT NOT NULL, amount_minor INTEGER NOT NULL, currency TEXT NOT NULL,
                    status TEXT NOT NULL, ingested_at TEXT NOT NULL,
                    PRIMARY KEY (source_system, record_id)
                )""")
            columns = {r[1] for r in self.conn.execute("PRAGMA table_info(ingested_records)")}
            if "amount_minor" not in columns:
                raise ValueError("V1 database detected. Rebuild V2 from source into a fresh path.")

    def fetch_with_retry(
        self,
        request_fn: Callable[[], Tuple[int, Dict[str, Any]] | Tuple[int, Dict[str, Any], int]],
        endpoint_desc: str = "API"
    ) -> Dict[str, Any]:
        """
        Executes request_fn with exponential backoff and jitter for transient errors (429, 5xx).
        """
        endpoint_desc = endpoint_desc if re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", endpoint_desc) else "API"
        attempt = 0
        while attempt <= self.max_retries:
            attempt += 1
            try:
                result = request_fn()
                status_code, response_data = result[:2]
                retry_after = result[2] if len(result) > 2 else None
                if 200 <= status_code < 300:
                    self.logger.info("API request successful", endpoint=endpoint_desc, status_code=status_code, attempt=attempt)
                    if not isinstance(response_data, dict):
                        raise ValueError("Expected a JSON object")
                    return response_data
                elif status_code in (429, 500, 502, 503, 504):
                    if attempt > self.max_retries:
                        self.logger.error("Max retries exceeded for transient error", endpoint=endpoint_desc, status_code=status_code, attempts=attempt)
                        raise RuntimeError(f"HTTP {status_code} after {attempt} attempts")
                    
                    delay = self.base_backoff_sec * (2 ** (attempt - 1)) + random.uniform(0.05, 0.2)
                    if retry_after is not None:
                        if not str(retry_after).isdigit() or int(retry_after) > 60:
                            raise RuntimeError("Retry-After outside this run's wait budget")
                        delay = max(delay, int(retry_after))
                    self.logger.warning("Transient error encountered; backing off", endpoint=endpoint_desc, status_code=status_code, attempt=attempt, backoff_delay_sec=round(delay, 2))
                    time.sleep(min(delay, 60))
                else:
                    self.logger.error("Non-retryable client error", endpoint=endpoint_desc, status_code=status_code)
                    raise ValueError(f"HTTP {status_code} Non-retryable error")
            except (TimeoutError, ConnectionError) as net_err:
                if attempt > self.max_retries:
                    self.logger.error("Max retries exceeded for network timeout", endpoint=endpoint_desc, error=type(net_err).__name__)
                    raise RuntimeError("Transport retries exhausted") from None
                delay = self.base_backoff_sec * (2 ** (attempt - 1))
                self.logger.warning("Network timeout; retrying", endpoint=endpoint_desc, attempt=attempt, delay=delay)
                time.sleep(min(delay, 60))

        raise RuntimeError("Unexpected pipeline loop exit")

    def normalize_record(self, raw_item, source):
        if not isinstance(raw_item, dict):
            raise ValueError("Expected a record object")
        details = raw_item.get("details", {})
        if not isinstance(details, dict):
            raise ValueError("Invalid details")
        rid = next((raw_item[k] for k in ("id", "transaction_id", "order_id") if k in raw_item), None)
        if type(rid) not in (int, str) or not str(rid).strip():
            raise ValueError("A stable source identifier is required")
        ts = raw_item.get("timestamp", raw_item.get("created_at"))
        if not isinstance(ts, str):
            raise ValueError("Source timestamp required")
        event = datetime.fromisoformat(ts)
        if event.tzinfo is None:
            raise ValueError("Timestamp must include a timezone")
        currency = raw_item.get("currency", details.get("currency"))
        if not isinstance(currency, str) or currency.upper() not in ("USD", "EUR", "GBP", "EGP", "CAD", "AUD"):
            raise ValueError("Unknown or unsupported currency precision")
        value = raw_item.get("amount", details.get("total"))
        try:
            amount = Decimal(str(value))
            if (not amount.is_finite() or abs(amount) > 10**12 or
                    amount != amount.quantize(Decimal("0.01"))):
                raise ValueError("Invalid amount or currency precision")
        except InvalidOperation:
            raise ValueError("Invalid amount") from None
        category = raw_item.get("category", details.get("category", "General"))
        status = raw_item.get("status", details.get("state", "UNKNOWN"))
        for text in (source, str(rid), category, status):
            if (not isinstance(text, str) or not text.strip() or len(text)>200
                    or any(ord(char) < 32 for char in text)):
                raise ValueError("Invalid text field")
        return dict(record_id=str(rid).strip(), source_system=source.strip(),
                    event_timestamp=event.astimezone(timezone.utc).isoformat(),
                    category=category, amount_minor=int(amount * 100),
                    currency=currency.upper(), status=status)

    def process_paginated_source(self, pages_generator, source_name="External_API"):
        """Validate one bounded input batch before opening the write transaction."""
        started = time.monotonic()
        newest = {}
        stale = duplicates = seen = pages = 0
        more = False
        expected = None
        for pages, page in enumerate(pages_generator, 1):
            if pages > 1000 or not isinstance(page, dict):
                raise ValueError("Malformed page or page limit exceeded")
            if more is False and pages > 1:
                raise ValueError("Unexpected page after terminal cursor")
            if type(page.get("page", pages)) is not int or page.get("page", pages) != pages:
                raise ValueError("Missing or repeated page")
            if "total_pages" in page:
                count = page["total_pages"]
                if type(count) is not int or count < pages or count > 1000 or expected not in (None, count):
                    raise ValueError("Inconsistent page count")
                expected = count
            more = page.get("has_more")
            if more is not None and type(more) is not bool:
                raise ValueError("Invalid cursor flag")
            if expected is not None and (pages > expected or (more is not None and more != (pages < expected))):
                raise ValueError("Cursor disagrees with page count")
            items = page.get("items", page.get("data"))
            if not isinstance(items, list) or seen + len(items) > 100_000:
                raise ValueError("Expected a bounded items array")
            seen += len(items)
            for raw in items:
                record = self.normalize_record(raw, source_name)
                key = record["record_id"]
                prev = newest.get(key)
                if prev:
                    if record == prev:
                        duplicates += 1
                        continue
                    if prev["event_timestamp"] == record["event_timestamp"]:
                        raise ValueError("Conflicting source revision")
                    stale += 1
                    if record["event_timestamp"] < prev["event_timestamp"]:
                        continue
                newest[key] = record
        if not pages or more or expected not in (None, pages):
            raise ValueError("Incomplete batch")
        written, totals = [], {}
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            for record in newest.values():
                row = self.conn.execute("""SELECT * FROM ingested_records
                    WHERE source_system=:source_system AND record_id=:record_id""", record).fetchone()
                if row and row["event_timestamp"] > record["event_timestamp"]:
                    stale += 1
                    continue
                if row and row["event_timestamp"] == record["event_timestamp"]:
                    if any(row[k] != v for k,v in record.items()):
                        raise ValueError("Conflicting stored revision")
                    duplicates += 1
                    continue
                self.conn.execute("""INSERT INTO ingested_records VALUES
                    (:record_id,:source_system,:event_timestamp,:category,:amount_minor,:currency,:status,:ingested_at)
                    ON CONFLICT(source_system,record_id) DO UPDATE SET
                    event_timestamp=excluded.event_timestamp, category=excluded.category,
                    amount_minor=excluded.amount_minor, currency=excluded.currency,
                    status=excluded.status, ingested_at=excluded.ingested_at""",
                    dict(record, ingested_at=now_utc_iso()))
                currency = record["currency"]
                totals[currency] = totals.get(currency, 0) + record["amount_minor"]
                written.append(record)
        return dict(pages=pages, seen=seen, stale=stale, duplicates=duplicates,
                    total_ingested=len(written), records=written,
                    totals_by_currency={k: f"{Decimal(v)/100:.2f}" for k,v in totals.items()},
                    total_value=next(iter(totals.values()),0) / 100 if len(totals) <= 1 else None,
                    duration_sec=round(time.monotonic()-started, 3))

    def export_csv(self, output_path):
        count = 0
        with publish(output_path) as out:
            writer = csv.writer(out)
            writer.writerow(["Record_ID","Source_System","Event_Timestamp","Category",
                             "Amount","Currency","Status","Ingested_At"])
            for row in self.conn.execute("""SELECT * FROM ingested_records
                    ORDER BY event_timestamp DESC, source_system, record_id"""):
                cells = [safe_cell(row[k]) for k in ("record_id","source_system","event_timestamp","category")]
                writer.writerow(cells + [f"{Decimal(row['amount_minor'])/100:.2f}", row["currency"],
                                           safe_cell(row["status"]), row["ingested_at"]])
                count += 1
        return count

    def generate_summary_report(self, output_path, batch_metrics):
        from html import escape
        m = batch_metrics
        totals = " · ".join(f"{k} {v}" for k,v in sorted(m["totals_by_currency"].items()))
        lines = ["# Ingestion report", "", f"**Total Records Ingested:** {m['total_ingested']}",
                 f"Changed rows by currency — {totals or 'No changes'}",
                 f"Rows read {m['seen']} · Replays {m['duplicates']} · Older versions {m['stale']}",
                 "", "## Stored balances by category", "",
                 "| Category | Records | Gross amount | Currency |", "|---|---:|---:|---|"]
        summary = {}
        for category,currency,value in self.conn.execute(
                "SELECT category,currency,amount_minor FROM ingested_records"):
            n, balance = summary.get((category,currency), (0,0))
            summary[category,currency] = n+1, balance+value
        for (category,currency),(n,balance) in sorted(summary.items()):
            label = escape(category).replace("|", "&#124;").replace("[","&#91;")
            lines.append(f"| {label} | {n} | {Decimal(balance)/100:,.2f} | {currency} |")
        text = "\n".join(lines)+"\n"
        with publish(output_path) as out:
            out.write(text)
        return text

    def close(self):
        self.conn.close()
