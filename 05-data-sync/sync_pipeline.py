"""Deterministic local demonstration of a reliable paginated API sync.

This module deliberately uses an injectable client. The default client reads
local JSON fixtures, so the demonstration never contacts a real API.
"""

from __future__ import annotations

import argparse
import tempfile
import math
import re
import json
import logging
import os
import time
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Any, Protocol


LOGGER = logging.getLogger("api_data_sync")


class ApiError(Exception):
    """Base error for source/API failures."""


class RateLimitError(ApiError):
    """A retryable rate-limit response."""


class InvalidResponseError(ApiError):
    """A source response does not match the expected contract."""


class ApiClient(Protocol):
    def fetch_page(self, page: int, timeout_seconds: float) -> dict[str, Any]: ...


@dataclass(frozen=True)
class SyncConfig:
    timeout_seconds: float = 2.0
    max_pages: int = 1000
    max_rows: int = 100_000
    max_retries: int = 3
    backoff_base_seconds: float = 0.0
    api_base_url: str = "local://fixture-api"

    @classmethod
    def from_environment(cls) -> "SyncConfig":
        """Read safe, non-secret controls from environment variables.

        DEMO_API_TOKEN is intentionally not returned or logged. A real adapter
        would pass it to a transport layer that owns secret handling.
        """

        return cls(
            timeout_seconds=float(os.getenv("DEMO_API_TIMEOUT_SECONDS", "2")),
            max_retries=int(os.getenv("DEMO_API_MAX_RETRIES", "3")),
            backoff_base_seconds=float(os.getenv("DEMO_API_BACKOFF_SECONDS", "0")),
            api_base_url=os.getenv("DEMO_API_BASE_URL", "local://fixture-api"),
        )


@dataclass
class SyncSummary:
    status: str
    pages_requested: int = 0
    records_seen: int = 0
    records_written: int = 0
    duplicates_skipped: int = 0
    invalid_records: int = 0
    retries: int = 0
    failures: int = 0
    error: str | None = None
    rejected: list[dict[str, Any]] = field(default_factory=list)


class FixtureApiClient:
    """Local deterministic API client with optional transient failures."""

    def __init__(self, fixture_dir: Path, transient_failures: dict[int, int] | None = None):
        self.fixture_dir = fixture_dir
        self.transient_failures = dict(transient_failures or {})
        self.calls: dict[int, int] = {}

    def fetch_page(self, page: int, timeout_seconds: float) -> dict[str, Any]:
        self.calls[page] = self.calls.get(page, 0) + 1
        if self.calls[page] <= self.transient_failures.get(page, 0):
            raise RateLimitError(f"fixture page {page} returned rate_limit")
        path = self.fixture_dir / f"page-{page}.json"
        if not path.exists():
            raise InvalidResponseError(f"fixture page {page} not found")
        # Keep timeout in the interface even though the local fixture is instant.
        if timeout_seconds <= 0:
            raise TimeoutError("request timeout must be positive")
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise InvalidResponseError(f"fixture page {page} is not valid JSON") from exc


def _validate_page(payload: Any, page: int) -> tuple[list[dict[str, Any]], int | None]:
    if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
        raise InvalidResponseError(f"page {page} must contain a records array")
    records = payload["records"]
    if not all(isinstance(item, dict) for item in records):
        raise InvalidResponseError(f"page {page} records must be objects")
    next_page = payload.get("next_page")
    if next_page is not None and (not isinstance(next_page, int) or next_page <= page):
        raise InvalidResponseError(f"page {page} has invalid next_page")
    return records, next_page


def _normalize_record(record: dict[str, Any]) -> dict[str, Any] | None:
    source_id = record.get("id")
    name = record.get("name")
    email = record.get("email")
    if (type(source_id) not in (int, str) or not str(source_id).strip()
            or not isinstance(name, str) or not name.strip()
            or not isinstance(email, str)
            or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip())):
        return None
    tags = record.get("tags", [])
    if not isinstance(tags, list):
        tags = []
    return {
        "source_id": str(source_id).strip(),
        "name": " ".join(name.split()),
        "email": email.strip().lower(),
        "tags": sorted({str(tag).strip().lower() for tag in tags if str(tag).strip()}),
    }


def _retry_fetch(client: ApiClient, page: int, config: SyncConfig, summary: SyncSummary) -> dict[str, Any]:
    attempts = 0
    while True:
        try:
            return client.fetch_page(page, config.timeout_seconds)
        except (RateLimitError, TimeoutError) as exc:
            if attempts >= config.max_retries:
                raise InvalidResponseError(f"page {page} failed after {attempts} retries: {type(exc).__name__}") from exc
            delay = config.backoff_base_seconds * (2**attempts)
            attempts += 1
            summary.retries += 1
            LOGGER.warning("retryable source failure page=%s attempt=%s reason=%s", page, attempts, type(exc).__name__)
            if delay > 0:
                time.sleep(min(delay, 30))


def synchronize(client: ApiClient, config: SyncConfig) -> tuple[list[dict[str, Any]], SyncSummary]:
    """Fetch, validate, normalize, and idempotently combine all source pages."""

    summary = SyncSummary(status="SUCCESS")
    normalized_by_id: dict[str, dict[str, Any]] = {}
    page: int | None = 1
    try:
        if (not 0 <= config.max_retries <= 8 or not 0 <= config.backoff_base_seconds <= 30
                or not math.isfinite(config.timeout_seconds) or config.timeout_seconds <= 0):
            raise InvalidResponseError("TimeoutError or invalid retry configuration")
        while page is not None:
            if summary.pages_requested >= config.max_pages:
                raise InvalidResponseError("Page limit reached")
            current = page
            summary.pages_requested += 1
            payload = _retry_fetch(client, page, config, summary)
            records, page = _validate_page(payload, page)
            summary.records_seen += len(records)
            if summary.records_seen > config.max_rows:
                raise InvalidResponseError("Row limit reached")
            for position, record in enumerate(records, start=1):
                normalized = _normalize_record(record)
                if normalized is None:
                    summary.invalid_records += 1
                    summary.rejected.append({"page": current, "row": position, "reason": "invalid_record"})
                    continue
                if normalized["source_id"] in normalized_by_id:
                    if normalized_by_id[normalized["source_id"]] != normalized:
                        raise InvalidResponseError(f"Conflicting ID on page {current}, row {position}")
                    summary.duplicates_skipped += 1
                    continue
                normalized_by_id[normalized["source_id"]] = normalized
        summary.records_written = len(normalized_by_id)
        return list(normalized_by_id.values()), summary
    except (ApiError, TimeoutError, OSError, ValueError) as exc:
        summary.status = "FAILED"
        summary.failures = 1
        summary.error = str(exc) if isinstance(exc, InvalidResponseError) else type(exc).__name__
        return [], summary


def write_json(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as out:
            staged = Path(out.name)
            json.dump(records, out, indent=2, sort_keys=True, allow_nan=False)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(staged, path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def run_fixture_demo(root: Path) -> tuple[list[dict[str, Any]], SyncSummary]:
    fixture_dir = root / "fixtures"
    client = FixtureApiClient(fixture_dir, transient_failures={2: 1})
    return synchronize(client, SyncConfig.from_environment())


def run_customer_files(root: Path) -> tuple[list[dict[str, Any]], SyncSummary]:
    """Process local customer files without demonstration-only failures."""

    fixture_dir = root / "fixtures"
    client = FixtureApiClient(fixture_dir)
    return synchronize(client, SyncConfig.from_environment())


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the local API synchronization demonstration.")
    parser.add_argument("--root", type=Path, default=Path(__file__).parent)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--mode", choices=("demo", "customer-files"), default="demo")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.mode == "customer-files":
        records, summary = run_customer_files(args.root)
        output = args.output or args.root / "cleaned-records.json"
        if summary.status == "SUCCESS":
            write_json(output, records)
        customer_summary = asdict(summary)
        customer_summary["pages_processed"] = customer_summary.pop("pages_requested")
        customer_summary.pop("retries")
        customer_summary["retry_status"] = "NOT_APPLICABLE_LOCAL_FILES"
        customer_summary["output_path"] = str(output) if summary.status == "SUCCESS" else None
        print(json.dumps({"mode": args.mode, "summary": customer_summary}, indent=2))
        return 0 if summary.status == "SUCCESS" else 1

    records, summary = run_fixture_demo(args.root)
    output = args.output or args.root / "example-output" / "normalized-records.json"
    if summary.status == "SUCCESS":
        write_json(output, records)
    print(json.dumps({"summary": asdict(summary), "output": str(output) if summary.status == "SUCCESS" else None}, indent=2))
    return 0 if summary.status == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
