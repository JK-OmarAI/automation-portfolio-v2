import unittest
from evidence_match import recommend


class EvidenceMatchTests(unittest.TestCase):
    def test_multi_intent_and_boundaries(self):
        rows = recommend("N8N + Python CRM webhooks", available={"06","07","09"})
        self.assertIn("09", {r["number"] for r in rows})
        self.assertIn("06", {r["number"] for r in rows})
        self.assertEqual(recommend("capital"), [])
        self.assertEqual(recommend("telegram assistant"), [])

    def test_never_offer_private_projects(self):
        for r in recommend("routing leads automation crm api pipeline"):
            self.assertEqual(r["evidence"], "synthetic")
            self.assertNotIn(r["number"], ("01","02","04"))

    def test_local_references_must_exist(self):
        self.assertEqual(recommend("n8n", available=set()), [])
        self.assertEqual([r["number"] for r in recommend("crm", available={"09"})], ["09"])
