"""
Tests for Resilient CRM Webhook Ingestion & Multi-Stage Lead Routing Service
Part of Revenue OS Portfolio Labs — Synthetic Local Reference Implementation
"""

import json
import math
import os
import shutil
import tempfile
import unittest

from router import (
    AlertDispatcher,
    DeadLetterQueue,
    DLQStatus,
    LeadRoutingEngine,
    LeadScorer,
    LeadSubmission,
    MockCrmClient,
    PayloadValidator,
    PriorityTier,
    redact_secrets,
)


class TestPayloadValidator(unittest.TestCase):
    def test_valid_payload(self):
        data = {
            "first_name": "Jane",
            "last_name": "Doe",
            "email": "jane@enterprise.com",
            "company": "Acme Corp",
            "estimated_budget": 6000,
            "interest_area": "CRM Workflow Automation",
        }
        valid, err, lead = PayloadValidator.validate(data)
        self.assertTrue(valid)
        self.assertIsNone(err)
        self.assertIsNotNone(lead)
        self.assertEqual(lead.first_name, "Jane")
        self.assertEqual(lead.estimated_budget, 6000.0)

    def test_non_dict_payload(self):
        for invalid_input in ["not a dict", [1, 2, 3], None, 12345]:
            valid, err, lead = PayloadValidator.validate(invalid_input)
            self.assertFalse(valid)
            self.assertIn("valid JSON dictionary", err)
            self.assertIsNone(lead)

    def test_missing_required_field(self):
        data = {
            "first_name": "Jane",
            "email": "jane@enterprise.com",
            # missing company and last_name
        }
        valid, err, lead = PayloadValidator.validate(data)
        self.assertFalse(valid)
        self.assertIn("Missing required field", err)

    def test_empty_string_required_field(self):
        data = {
            "first_name": "",
            "last_name": "Doe",
            "email": "jane@enterprise.com",
            "company": "Acme",
            "estimated_budget": 1000,
        }
        valid, err, lead = PayloadValidator.validate(data)
        self.assertFalse(valid)
        self.assertIn("cannot be empty strings", err)

    def test_invalid_email(self):
        data = {
            "first_name": "Jane",
            "last_name": "Doe",
            "email": "not-an-email",
            "company": "Acme Corp",
            "estimated_budget": 1000,
        }
        valid, err, lead = PayloadValidator.validate(data)
        self.assertFalse(valid)
        self.assertIn("Invalid email format", err)

    def test_budget_nan_inf_negative(self):
        for bad_budget in [float("nan"), float("inf"), float("-inf"), -500.0, "not_a_number"]:
            data = {
                "first_name": "Jane",
                "last_name": "Doe",
                "email": "jane@enterprise.com",
                "company": "Acme Corp",
                "estimated_budget": bad_budget,
            }
            valid, err, lead = PayloadValidator.validate(data)
            self.assertFalse(valid)
            self.assertIn("Invalid budget number", err)

    def test_payload_size_limit(self):
        huge_text = "x" * 70000
        data = {
            "first_name": "Jane",
            "last_name": "Doe",
            "email": "jane@enterprise.com",
            "company": "Acme Corp",
            "estimated_budget": 1000,
            "raw_metadata": {"bloat": huge_text},
        }
        valid, err, lead = PayloadValidator.validate(data)
        self.assertFalse(valid)
        self.assertIn("exceeds maximum allowable limit", err)

    def test_field_length_limit(self):
        data = {
            "first_name": "A" * 300,
            "last_name": "Doe",
            "email": "jane@enterprise.com",
            "company": "Acme Corp",
            "estimated_budget": 1000,
        }
        valid, err, lead = PayloadValidator.validate(data)
        self.assertFalse(valid)
        self.assertIn("Field length exceeds maximum limit", err)

    def test_secret_redaction(self):
        raw_meta = {
            "client_api_key": "sk_live_1234567890",
            "admin_password": "SuperSecretPassword123!",
            "auth_token": "Bearer abcdef123456",
            "region": "US-East",
            "nested": {
                "service_secret": "my-secret-val",
                "public_metric": 42,
            },
        }
        redacted = redact_secrets(raw_meta)
        self.assertEqual(redacted["client_api_key"], "[REDACTED]")
        self.assertEqual(redacted["admin_password"], "[REDACTED]")
        self.assertEqual(redacted["auth_token"], "[REDACTED]")
        self.assertEqual(redacted["region"], "US-East")
        self.assertEqual(redacted["nested"]["service_secret"], "[REDACTED]")
        self.assertEqual(redacted["nested"]["public_metric"], 42)


class TestLeadScorer(unittest.TestCase):
    def test_enterprise_lead_scoring(self):
        lead = LeadSubmission(
            first_name="Alice",
            last_name="Smith",
            email="alice@megacorp.com",
            company="MegaCorp",
            estimated_budget=10000,
            interest_area="Enterprise Zoho CRM Integration",
        )
        decision = LeadScorer.evaluate(lead)
        self.assertEqual(decision.priority_tier, PriorityTier.P1_ENTERPRISE)
        self.assertGreaterEqual(decision.qualification_score, 70)
        self.assertEqual(decision.assigned_queue, "vip_leads")

    def test_growth_lead_scoring(self):
        lead = LeadSubmission(
            first_name="Bob",
            last_name="Jones",
            email="bob@startup.io",
            company="StartupIO",
            estimated_budget=2500,
            interest_area="Webhook integration",
        )
        decision = LeadScorer.evaluate(lead)
        self.assertEqual(decision.priority_tier, PriorityTier.P2_GROWTH)
        self.assertGreaterEqual(decision.qualification_score, 45)
        self.assertEqual(decision.assigned_queue, "growth_leads")

    def test_sub_floor_scoring(self):
        lead = LeadSubmission(
            first_name="Charlie",
            last_name="Brown",
            email="charlie@test.com",
            company="CB",
            estimated_budget=50,
            interest_area="General",
        )
        decision = LeadScorer.evaluate(lead)
        self.assertIn(decision.priority_tier, [PriorityTier.P3_STANDARD, PriorityTier.DISQUALIFIED])


class TestLeadRoutingEngine(unittest.TestCase):
    def setUp(self):
        self.dlq = DeadLetterQueue(":memory:")
        self.crm_client = MockCrmClient(mode="SUCCESS")
        self.alert_dispatcher = AlertDispatcher()
        self.engine = LeadRoutingEngine(
            dlq=self.dlq,
            crm_client=self.crm_client,
            alert_dispatcher=self.alert_dispatcher,
        )

    def tearDown(self):
        self.dlq.close()

    def test_successful_intake_and_dispatch(self):
        data = {
            "first_name": "Elena",
            "last_name": "Rostova",
            "email": "elena@techfleet.com",
            "company": "TechFleet Logistics",
            "estimated_budget": 8500,
            "interest_area": "n8n Webhook CRM Automation",
        }
        res = self.engine.process_webhook(data)
        self.assertEqual(res["status"], "DELIVERED")
        self.assertEqual(res["tier"], PriorityTier.P1_ENTERPRISE)
        self.assertEqual(len(self.crm_client.dispatched_leads), 1)

    def test_deduplication_prevention(self):
        data = {
            "first_name": "Elena",
            "last_name": "Rostova",
            "email": "elena@techfleet.com",
            "company": "TechFleet Logistics",
            "estimated_budget": 8500,
            "interest_area": "n8n Webhook CRM Automation",
        }
        res1 = self.engine.process_webhook(data)
        self.assertEqual(res1["status"], "DELIVERED")

        # Second submission with same lead info
        res2 = self.engine.process_webhook(data)
        self.assertEqual(res2["status"], "DUPLICATE_IGNORED")
        self.assertEqual(len(self.crm_client.dispatched_leads), 1)

    def test_transient_failure_buffers_to_dlq(self):
        self.crm_client.mode = "TRANSIENT_503"
        data = {
            "first_name": "Marcus",
            "last_name": "Vance",
            "email": "marcus@vancecapital.com",
            "company": "Vance Capital",
            "estimated_budget": 4500,
            "interest_area": "Zoho CRM Pipeline Automation",
            "raw_metadata": {"auth_token": "secret-token-123"},
        }
        res = self.engine.process_webhook(data)
        self.assertEqual(res["status"], "BUFFERED_IN_DLQ")
        self.assertTrue(res["dlq_entry_id"].startswith("DLQ-"))

        # Verify DLQ state & secret redaction in DLQ
        pending = self.dlq.get_pending()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].status, DLQStatus.PENDING)
        stored_payload = json.loads(pending[0].payload_json)
        self.assertEqual(stored_payload["raw_metadata"]["auth_token"], "[REDACTED]")

    def test_rate_limit_429_buffers_to_dlq(self):
        self.crm_client.mode = "RATE_LIMIT_429"
        data = {
            "first_name": "RateLimit",
            "last_name": "Tester",
            "email": "ratelimit@example.com",
            "company": "HighVolume LLC",
            "estimated_budget": 2000,
        }
        res = self.engine.process_webhook(data)
        self.assertEqual(res["status"], "BUFFERED_IN_DLQ")
        self.assertEqual(res["code"], 202)
        self.assertIn("Rate Limit", res["error"])

    def test_fatal_400_is_rejected_without_dlq(self):
        self.crm_client.mode = "FATAL_400"
        data = {
            "first_name": "Fatal",
            "last_name": "Tester",
            "email": "fatal@example.com",
            "company": "BadFormat Inc",
            "estimated_budget": 2000,
        }
        res = self.engine.process_webhook(data)
        self.assertEqual(res["status"], "FAILED_FATAL")
        self.assertEqual(res["code"], 422)
        self.assertEqual(len(self.dlq.get_pending()), 0)

    def test_dlq_recovery_and_retry_flow(self):
        # Step 1: Ingest during 503 outage
        self.crm_client.mode = "TRANSIENT_503"
        data = {
            "first_name": "Sarah",
            "last_name": "Connor",
            "email": "sarah@cyberdyne-defense.com",
            "company": "Cyberdyne Defense",
            "estimated_budget": 12000,
            "interest_area": "Enterprise Webhook Pipeline",
        }
        res = self.engine.process_webhook(data)
        self.assertEqual(res["status"], "BUFFERED_IN_DLQ")

        # Step 2: CRM recovers
        self.crm_client.mode = "SUCCESS"

        # Step 3: Run DLQ retry batch
        stats = self.engine.process_dlq_retries()
        self.assertEqual(stats["retried"], 1)
        self.assertEqual(stats["resolved"], 1)
        self.assertEqual(stats["exhausted"], 0)

        # Step 4: Verify no more pending in DLQ
        pending_after = self.dlq.get_pending()
        self.assertEqual(len(pending_after), 0)

    def test_dlq_exhaustion_triggers_alert(self):
        # Always failing CRM
        self.crm_client.mode = "TRANSIENT_503"
        data = {
            "first_name": "David",
            "last_name": "Miller",
            "email": "david@urgent.com",
            "company": "Urgent Corp",
            "estimated_budget": 3000,
            "interest_area": "Automation",
        }
        self.engine.process_webhook(data)

        # Retry 3 times (max_retries = 3)
        self.engine.process_dlq_retries()  # retry 1
        self.engine.process_dlq_retries()  # retry 2
        stats = self.engine.process_dlq_retries()  # retry 3 -> exhausted

        self.assertEqual(stats["exhausted"], 1)
        self.assertEqual(len(self.alert_dispatcher.alerts), 1)
        self.assertIn("CRITICAL", self.alert_dispatcher.alerts[0]["subject"])

    def test_telegram_alert_failure_resilience(self):
        """Verify that when Telegram alerting fails, the retry loop does NOT crash."""
        failing_alert_dispatcher = AlertDispatcher(simulate_network_failure=True)
        engine = LeadRoutingEngine(
            dlq=self.dlq,
            crm_client=MockCrmClient(mode="TRANSIENT_503"),
            alert_dispatcher=failing_alert_dispatcher,
        )
        data = {
            "first_name": "FailAlert",
            "last_name": "User",
            "email": "alert_fail@example.com",
            "company": "NetworkFail Co",
            "estimated_budget": 1500,
        }
        engine.process_webhook(data)

        engine.process_dlq_retries()
        engine.process_dlq_retries()
        stats = engine.process_dlq_retries()

        self.assertEqual(stats["exhausted"], 1)
        self.assertEqual(stats["alert_errors"], 1)  # Resiliently recorded error without raising


class TestIsolatedDiskDatabase(unittest.TestCase):
    """Verifies SQLite WAL mode, multi-instance persistence, transaction safety, and clean closure on disk."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="lab025_test_")
        self.db_path = os.path.join(self.temp_dir, "test_dlq.sqlite3")

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_file_persistence_and_wal_mode(self):
        dlq1 = DeadLetterQueue(self.db_path)
        lead = LeadSubmission(
            first_name="Persistent",
            last_name="Tester",
            email="persist@test.com",
            company="DiskCo",
            estimated_budget=4000,
            interest_area="CRM Ingestion",
        )
        entry_id = dlq1.enqueue(lead, "Simulated network timeout (HTTP 504)")
        dlq1.close()

        # Reopen with new instance to verify durable on-disk persistence
        dlq2 = DeadLetterQueue(self.db_path)
        pending = dlq2.get_pending()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].entry_id, entry_id)
        self.assertEqual(pending[0].status, DLQStatus.PENDING)

        # Verify WAL mode was configured
        cur = dlq2._conn.execute("PRAGMA journal_mode;")
        journal_mode = cur.fetchone()[0]
        self.assertEqual(journal_mode.lower(), "wal")

        dlq2.close()


if __name__ == "__main__":
    unittest.main()
