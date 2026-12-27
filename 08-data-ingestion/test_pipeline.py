import json
import os
import tempfile
import unittest
from pathlib import Path
import sys

CURRENT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CURRENT_DIR))

from pipeline import ApiIngestionPipeline, BearerTokenAuth, ApiKeyHeaderAuth

class TestApiIngestionPipeline(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.temp_path = Path(self.temp_dir.name)
        self.db_path = self.temp_path / "test_ingestion.sqlite3"
        self.auth = BearerTokenAuth("test_secret_token_123")
        self.pipeline = ApiIngestionPipeline(db_path=self.db_path, auth=self.auth, max_retries=2, base_backoff_sec=0.01)

    def tearDown(self):
        self.pipeline.close()
        self.temp_dir.cleanup()

    def test_auth_header_application(self):
        bearer = BearerTokenAuth("my_token")
        headers = bearer.apply({})
        self.assertEqual(headers["Authorization"], "Bearer my_token")

        api_key = ApiKeyHeaderAuth("xyz987", header_name="X-Custom-Key")
        headers2 = api_key.apply({})
        self.assertEqual(headers2["X-Custom-Key"], "xyz987")

    def test_retry_on_transient_error_then_success(self):
        attempts = 0
        def simulated_flaky_api():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return (429, {"error": "Rate limit exceeded"})
            return (200, {"success": True, "data": "recovered"})

        result = self.pipeline.fetch_with_retry(simulated_flaky_api, endpoint_desc="Flaky_Endpoint")
        self.assertEqual(attempts, 2)
        self.assertEqual(result["data"], "recovered")

    def test_non_retryable_error_raises_immediately(self):
        attempts = 0
        def simulated_bad_request():
            nonlocal attempts
            attempts += 1
            return (400, {"error": "Invalid client request parameters"})

        with self.assertRaises(ValueError):
            self.pipeline.fetch_with_retry(simulated_bad_request, endpoint_desc="Bad_Endpoint")
        self.assertEqual(attempts, 1)

    def test_paginated_ingestion_and_reporting(self):
        # Load sample multi-page data
        sample_path = CURRENT_DIR / "sample_api_response.json"
        with open(sample_path, "r", encoding="utf-8") as f:
            raw_data = json.load(f)

        def mock_page_generator():
            yield raw_data["page_1"]
            yield raw_data["page_2"]

        # Run pipeline
        batch_metrics = self.pipeline.process_paginated_source(mock_page_generator(), source_name="Mock_Stripe_API")
        self.assertEqual(batch_metrics["total_ingested"], 5)
        self.assertEqual(batch_metrics["total_value"], 2993.75)

        # Export CSV
        csv_out = self.temp_path / "output_transactions.csv"
        csv_count = self.pipeline.export_csv(csv_out)
        self.assertEqual(csv_count, 5)
        self.assertTrue(csv_out.exists())

        # Generate summary report
        summary_out = self.temp_path / "summary_report.md"
        report_text = self.pipeline.generate_summary_report(summary_out, batch_metrics)
        self.assertTrue(summary_out.exists())
        self.assertIn("Total Records Ingested:** 5", report_text)
        self.assertIn("Subscriptions", report_text)
        self.assertIn("Enterprise Services", report_text)


if __name__ == "__main__":
    unittest.main()
