import unittest
from unittest.mock import patch
from lead_processor import LeadProcessor

INQUIRY = dict(name="Demo", email="demo@example.test", budget="1200.50",
               timeline="urgent", service_requested="n8n")


class TestQualification(unittest.TestCase):
    def setUp(self):
        self.p = LeadProcessor()
        self.addCleanup(self.p.close)

    def test_string_budget_html_and_honest_scoring(self):
        result = self.p.process_webhook_payload(dict(INQUIRY, name="<b>Demo</b>", raw_notes="A & B"))
        self.assertIn("&lt;b&gt;Demo", result["telegram_notification"])
        self.assertIn("A &amp; B", result["telegram_notification"])
        self.assertFalse(result["enrichment"]["llm_processed_locally"])

    def test_non_numeric_and_non_finite(self):
        for v in [True, float('inf'), 'nan', [], -1]:
            with self.subTest(v=v):
                self.assertEqual(self.p.process_webhook_payload(dict(INQUIRY,budget=v))["status"],"REJECTED_INVALID")
        self.assertEqual(self.p.process_webhook_payload([])["status"],"REJECTED_INVALID")

    def test_racing_duplicate_keeps_one_ledger_event(self):
        event = dict(INQUIRY, budget=1500)
        with patch.object(self.p, "is_duplicate", return_value=False):
            self.p.process_webhook_payload(event)
            self.assertEqual(self.p.process_webhook_payload(event)["status"], "REJECTED_DUPLICATE")
        self.assertEqual(self.p.conn.execute("SELECT COUNT(*) FROM lead_events").fetchone()[0], 1)

    def test_review_is_a_single_audited_transition(self):
        lead = self.p.process_webhook_payload(dict(INQUIRY, budget=1400))
        self.assertEqual(self.p.pending_reviews()[0]["lead_id"], lead["lead_id"])
        self.assertTrue(self.p.review(lead["lead_id"], "ACCEPT"))
        self.assertFalse(self.p.review(lead["lead_id"], "DECLINE"))
        self.assertEqual(self.p.pending_reviews(), [])
        self.assertEqual(self.p.conn.execute("SELECT COUNT(*) FROM lead_events").fetchone()[0], 2)
