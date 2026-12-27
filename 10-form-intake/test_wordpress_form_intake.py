"""Automated Test Suite for WordPress Form Intake & Normalization Pipeline.

Tests all synthetic sample payloads, edge cases, and stateful idempotency deduplication.
"""

import json
import unittest
import threading
import tempfile
from unittest.mock import patch
from idempotency_service import IdempotencyEngine
from pathlib import Path
from validator import WordPressFormProcessor


class TestWordPressFormIntake(unittest.TestCase):
    """Test suite verifying validation, honeypot traps, data normalization, and idempotency."""

    @classmethod
    def setUpClass(cls):
        cls.base_dir = Path(__file__).parent
        cls.payloads_dir = cls.base_dir / "sample_payloads"

        with open(cls.payloads_dir / "01_valid_inquiry.json", "r", encoding="utf-8") as f:
            cls.valid_payload = json.load(f)

        with open(cls.payloads_dir / "02_missing_required_fields.json", "r", encoding="utf-8") as f:
            cls.missing_payload = json.load(f)

        with open(cls.payloads_dir / "03_invalid_email_format.json", "r", encoding="utf-8") as f:
            cls.invalid_email_payload = json.load(f)

        with open(cls.payloads_dir / "04_bot_honeypot_spam.json", "r", encoding="utf-8") as f:
            cls.honeypot_payload = json.load(f)

    def setUp(self):
        """Reset idempotency registry before each test to guarantee isolation."""
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(WordPressFormProcessor, "engine", IdempotencyEngine(Path(temp)/"case.db")))

    def test_01_valid_inquiry_processing(self):
        """Verify that a complete, valid form payload returns HTTP 200, duplicate=False, and normalized lead data."""
        status_code, response = WordPressFormProcessor.process(self.valid_payload)
        self.assertEqual(status_code, 200)
        self.assertEqual(response["status"], "success")
        self.assertFalse(response["duplicate"])
        self.assertTrue(response["dispatched_to_crm"])
        self.assertTrue(response["tracking_id"].startswith("LEAD-"))
        self.assertEqual(response["priority"], "HIGH")  # Due to budget >= $5,000

        lead = response["lead_data"]
        self.assertEqual(lead["contact"]["full_name"], "Sarah Jenkins")  # Extra spaces trimmed
        self.assertEqual(lead["contact"]["email"], "sarah.jenkins@acmefinance.example.test")
        self.assertEqual(lead["contact"]["phone"], "+15552345678")  # Normalized phone
        self.assertEqual(lead["attribution"]["utm_source"], "google_ads")
        self.assertEqual(lead["attribution"]["utm_campaign"], "q4_automation_enterprise")

    def test_02_missing_fields_rejection(self):
        """Verify that missing full_name, email, and message are flagged with HTTP 400."""
        status_code, response = WordPressFormProcessor.process(self.missing_payload)
        self.assertEqual(status_code, 400)
        self.assertEqual(response["status"], "error")
        errors = response["errors"]
        self.assertIn("Field 'full_name' is required", errors)
        self.assertIn("Field 'work_email' is required", errors)
        self.assertIn("Field 'message' is required", errors)

    def test_03_malformed_email_rejection(self):
        """Verify that an invalid email structure is rejected with HTTP 400."""
        status_code, response = WordPressFormProcessor.process(self.invalid_email_payload)
        self.assertEqual(status_code, 400)
        self.assertEqual(response["status"], "error")
        self.assertIn("Field 'work_email' contains an invalid email format", response["errors"])

    def test_04_honeypot_bot_trap(self):
        """Verify that an automated submission filling the hidden honeypot field is intercepted."""
        status_code, response = WordPressFormProcessor.process(self.honeypot_payload)
        self.assertEqual(status_code, 400)
        self.assertEqual(response["status"], "error")
        self.assertIn("Bot detected via honeypot trap", response["errors"])

    def test_05_deterministic_deduplication_fingerprint(self):
        """Verify that identical submissions produce the identical SHA-256 fingerprint."""
        res1 = WordPressFormProcessor.validate_payload(self.valid_payload)
        res2 = WordPressFormProcessor.validate_payload(self.valid_payload)
        self.assertEqual(res1["submission_hash"], res2["submission_hash"])
        self.assertEqual(len(res1["submission_hash"]), 64)

    def test_06_duplicate_bypasses_crm_and_returns_duplicate_flag(self):
        """Verify that a second submission of the same payload returns duplicate=True and bypasses CRM dispatch."""
        # First submission
        status1, resp1 = WordPressFormProcessor.process(self.valid_payload)
        self.assertEqual(status1, 200)
        self.assertFalse(resp1["duplicate"])
        self.assertTrue(resp1["dispatched_to_crm"])
        original_tracking_id = resp1["tracking_id"]

        # Duplicate submission (same payload)
        status2, resp2 = WordPressFormProcessor.process(self.valid_payload)
        self.assertEqual(status2, 200)
        self.assertTrue(resp2["duplicate"])
        self.assertFalse(resp2["dispatched_to_crm"])  # CRUCIAL: CRM dispatch bypassed
        self.assertEqual(resp2["tracking_id"], original_tracking_id)
        self.assertEqual(resp2["message"], "Duplicate submission acknowledged; existing record retained")

    def test_07_concurrent_duplicate_handling(self):
        """Verify thread-safe idempotency under concurrent submissions: exactly 1 dispatch, others flagged duplicate."""
        results = []
        threads = []

        def worker():
            status, resp = WordPressFormProcessor.process(self.valid_payload)
            results.append((status, resp))

        for _ in range(10):
            t = threading.Thread(target=worker)
            threads.append(t)

        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(len(results), 10)
        dispatched_count = sum(1 for status, resp in results if resp.get("dispatched_to_crm") is True)
        duplicate_count = sum(1 for status, resp in results if resp.get("duplicate") is True)

        self.assertEqual(dispatched_count, 1)
        self.assertEqual(duplicate_count, 9)
        tracking_ids = {resp["tracking_id"] for status, resp in results}
        self.assertEqual(len(tracking_ids), 1)  # All share the identical tracking ID


if __name__ == "__main__":
    unittest.main()
