import json
import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sync_pipeline import (
    FixtureApiClient,
    InvalidResponseError,
    SyncConfig,
    main,
    run_customer_files,
    synchronize,
)


ROOT = Path(__file__).parent


class SyncPipelineTests(unittest.TestCase):
    def test_success_paginates_retries_normalizes_and_deduplicates(self):
        client = FixtureApiClient(ROOT / "fixtures", transient_failures={2: 1})
        records, summary = synchronize(client, SyncConfig())

        self.assertEqual(summary.status, "SUCCESS")
        self.assertEqual(summary.pages_requested, 3)
        self.assertEqual(summary.records_seen, 6)
        self.assertEqual(summary.records_written, 4)
        self.assertEqual(summary.duplicates_skipped, 1)
        self.assertEqual(summary.invalid_records, 1)
        self.assertEqual(summary.retries, 1)
        self.assertEqual([item["source_id"] for item in records], ["cust-001", "cust-002", "cust-003", "cust-004"])
        self.assertEqual(client.calls[2], 2)

    def test_retry_exhaustion_returns_failure_without_partial_output(self):
        client = FixtureApiClient(ROOT / "fixtures", transient_failures={2: 4})
        records, summary = synchronize(client, SyncConfig(max_retries=2))

        self.assertEqual(records, [])
        self.assertEqual(summary.status, "FAILED")
        self.assertEqual(summary.failures, 1)
        self.assertIn("after 2 retries", summary.error)

    def test_invalid_page_shape_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "page-1.json").write_text(json.dumps({"items": []}), encoding="utf-8")
            client = FixtureApiClient(root)
            records, summary = synchronize(client, SyncConfig())

        self.assertEqual(records, [])
        self.assertEqual(summary.status, "FAILED")
        self.assertIn("records array", summary.error)

    def test_invalid_timeout_is_failure(self):
        client = FixtureApiClient(ROOT / "fixtures")
        records, summary = synchronize(client, SyncConfig(timeout_seconds=0))

        self.assertEqual(records, [])
        self.assertEqual(summary.status, "FAILED")
        self.assertIn("TimeoutError", summary.error)

    def test_normalized_output_is_stable_and_contains_no_secret(self):
        client = FixtureApiClient(ROOT / "fixtures")
        records, _ = synchronize(client, SyncConfig())
        serialized = json.dumps(records)

        self.assertEqual(records[0]["email"], "amina@example.test")
        self.assertNotIn("DEMO_API_TOKEN", serialized)
        self.assertNotIn("token", serialized.lower())

    def test_customer_files_processes_without_demo_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "fixtures", root / "fixtures")

            records, summary = run_customer_files(root)

        self.assertEqual(summary.status, "SUCCESS")
        self.assertEqual(summary.pages_requested, 3)
        self.assertEqual(summary.records_seen, 6)
        self.assertEqual(summary.records_written, 4)
        self.assertEqual(summary.duplicates_skipped, 1)
        self.assertEqual(summary.invalid_records, 1)
        self.assertEqual(summary.retries, 0)
        self.assertEqual(records[1]["source_id"], "cust-002")

    def test_customer_cli_writes_output_and_reports_local_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "fixtures", root / "fixtures")
            output = root / "out.json"
            stdout = io.StringIO()
            with patch.object(sys, "argv", ["sync_pipeline.py", "--mode", "customer-files", "--root", str(root), "--output", str(output)]), contextlib.redirect_stdout(stdout):
                exit_code = main()

            payload = json.loads(stdout.getvalue())
            output_exists = output.exists()

        self.assertEqual(exit_code, 0)
        self.assertTrue(output_exists)
        self.assertEqual(payload["mode"], "customer-files")
        self.assertEqual(payload["summary"]["pages_processed"], 3)
        self.assertEqual(payload["summary"]["records_written"], 4)
        self.assertEqual(payload["summary"]["retry_status"], "NOT_APPLICABLE_LOCAL_FILES")
        self.assertEqual(payload["summary"]["output_path"], str(output))
        self.assertNotIn("retries", payload["summary"])

    def test_customer_cli_invalid_json_fails_without_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixtures = root / "fixtures"
            fixtures.mkdir()
            (fixtures / "page-1.json").write_text("{not-json", encoding="utf-8")
            output = root / "out.json"
            stdout = io.StringIO()
            with patch.object(sys, "argv", ["sync_pipeline.py", "--mode", "customer-files", "--root", str(root), "--output", str(output)]), contextlib.redirect_stdout(stdout):
                exit_code = main()

            payload = json.loads(stdout.getvalue())

        self.assertEqual(exit_code, 1)
        self.assertFalse(output.exists())
        self.assertEqual(payload["summary"]["status"], "FAILED")
        self.assertIsNone(payload["summary"]["output_path"])


if __name__ == "__main__":
    unittest.main()
