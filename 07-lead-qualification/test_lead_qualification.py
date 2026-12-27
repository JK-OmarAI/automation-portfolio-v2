import json
import os
import unittest
from pathlib import Path
import sys

# Ensure local imports work
CURRENT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CURRENT_DIR))

from lead_processor import LeadProcessor

class TestLeadQualificationEngine(unittest.TestCase):
    def setUp(self):
        self.processor = LeadProcessor(":memory:")

    def tearDown(self):
        self.processor.close()

    def test_valid_qualified_lead(self):
        payload = {
            "name": "Sarah Jenkins",
            "email": "s.jenkins@apexlogistics.io",
            "company": "Apex Logistics Solutions",
            "budget": 1200.00,
            "timeline": "1-2 weeks",
            "service_requested": "n8n Workflow Automation",
            "raw_notes": "We need to connect our Shopify webhook orders to Google Sheets and dispatch Telegram alerts."
        }
        res = self.processor.process_webhook_payload(payload)
        self.assertTrue(res["success"])
        self.assertEqual(res["qualification_status"], "QUALIFIED")
        self.assertGreaterEqual(res["score"], 70)
        self.assertTrue(res["requires_human_review"])
        self.assertIn("s.jenkins@apexlogistics.io", res["telegram_notification"])

    def test_duplicate_rejection(self):
        payload = {
            "name": "Duplicate User",
            "email": "dup@example.com",
            "company": "Example Corp",
            "budget": 500,
            "timeline": "Immediate",
            "service_requested": "Python Automation",
            "raw_notes": "First attempt"
        }
        res1 = self.processor.process_webhook_payload(payload)
        self.assertTrue(res1["success"])

        # Second submission
        res2 = self.processor.process_webhook_payload(payload)
        self.assertFalse(res2["success"])
        self.assertEqual(res2["status"], "REJECTED_DUPLICATE")

    def test_invalid_payload_handling(self):
        # Missing name and invalid email
        payload = {
            "name": "",
            "email": "not-an-email",
            "budget": -100
        }
        res = self.processor.process_webhook_payload(payload)
        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "REJECTED_INVALID")
        self.assertGreaterEqual(len(res["errors"]), 2)

    def test_conditional_lead_classification(self):
        payload = {
            "name": "Small Shop Owner",
            "email": "owner@gmail.com",
            "company": "Bakery",
            "budget": 300,
            "timeline": "Planning",
            "service_requested": "Data Cleaning",
            "raw_notes": "Just exploring options"
        }
        res = self.processor.process_webhook_payload(payload)
        self.assertTrue(res["success"])
        self.assertIn(res["qualification_status"], ["CONDITIONAL", "UNQUALIFIED"])
        self.assertLess(res["score"], 70)

if __name__ == "__main__":
    unittest.main()
