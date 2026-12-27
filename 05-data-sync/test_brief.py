import copy
import json
import unittest

from evidence_match import assess


class BriefTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(status="INSPECTED", platform="direct-lead",
                        title="Data sync", description="confidential@example.invalid",
                        platform_metadata={"required_skills": ["n8n", "CRM", "Webhooks"]})

    def test_scoped_evidence_does_not_change_or_export_the_opportunity(self):
        old = copy.deepcopy(self.row)
        result = assess(self.row, available={"06", "09"})
        self.assertEqual(self.row, old)
        self.assertEqual(result["evidence_match"][0]["number"], "09")
        self.assertTrue(result["single_example_covers_terms"])
        self.assertTrue(result["human_review"])
        self.assertNotIn("confidential", json.dumps(result))
        self.assertNotIn("status", result)

    def test_combined_coverage_never_implies_one_project_did_it(self):
        self.row["platform_metadata"]["required_skills"] = ["api", "crm"]
        result = assess(self.row, available={"05", "06"})
        self.assertEqual(result["unsupported_count"], 0)
        self.assertFalse(result["single_example_covers_terms"])

    def test_unknowns_and_missing_examples_are_visible(self):
        self.row["platform_metadata"]["required_skills"] = ["CRM", "Salesforce"]
        self.assertEqual(assess(self.row, available={"06"})["unsupported_count"], 1)
        self.assertEqual(assess(self.row, available=set())["evidence_match"], [])
        self.row["platform_metadata"] = {}
        self.assertIsNone(assess(self.row)["unsupported_count"])
        self.assertFalse(assess(self.row)["single_example_covers_terms"])

    def test_malformed_skill_list_is_not_treated_as_an_empty_brief(self):
        for invalid in ("CRM", [False], ["  "], ["n8n"] * 65):
            self.row["platform_metadata"]["required_skills"] = invalid
            with self.assertRaises(ValueError):
                assess(self.row)
