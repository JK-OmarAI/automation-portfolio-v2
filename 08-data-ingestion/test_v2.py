import csv
from pathlib import Path
import tempfile
import unittest
from pipeline import ApiIngestionPipeline

ROW = dict(id="r1", amount="15.12", timestamp="2026-01-15T00:00:00Z", currency="USD")


class TestIngestion(unittest.TestCase):
    def setUp(self):
        self.pipe = ApiIngestionPipeline()
        self.addCleanup(self.pipe.close)
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def batch(self, *rows, source="A"):
        return self.pipe.process_paginated_source(iter([dict(items=list(rows))]),source)

    def test_midstream_failure_leaves_previous_snapshot(self):
        self.batch(ROW)
        def pages():
            yield {"items":[dict(ROW,id="b")]}
            raise TimeoutError()
        with self.assertRaises(TimeoutError):
            self.pipe.process_paginated_source(pages(), "A")
        self.assertEqual(self.pipe.export_csv(self.home/'x.csv'),1)

    def test_empty_malformed_page_and_truncation(self):
        for page in [{}, {"items":[],"has_more":True}, {"items":[dict(ROW,amount="nan")]}]:
            with self.assertRaises(ValueError):
                self.pipe.process_paginated_source(iter([page]))
        self.assertEqual(self.batch()["total_ingested"], 0)

    def test_zero_source_namespace_and_currency_separation(self):
        self.batch(ROW)
        data = self.batch(ROW,dict(ROW,id="r2",amount=0,details={"total":100},currency="EUR"),source="B")
        self.assertEqual(data["totals_by_currency"], {"EUR":"0.00", "USD":"15.12"})
        self.assertIsNone(data["total_value"])
        self.assertEqual(self.pipe.export_csv(self.home/'x.csv'),3)

    def test_duplicate_stale_and_conflicting_updates(self):
        self.assertEqual(self.batch(ROW,ROW)["total_ingested"],1)
        self.assertEqual(self.batch(ROW)["total_ingested"],0)
        self.assertEqual(self.batch(dict(ROW, timestamp="2025-11-01T10:00:00Z"))["stale"],1)
        with self.assertRaises(ValueError):
            self.batch(dict(ROW,amount=20))

    def test_untrusted_export_and_diagnostic(self):
        self.batch(dict(ROW,category="=1+1"))
        path = self.home/'x.csv'
        self.pipe.export_csv(path)
        with path.open(newline="") as stream:
            self.assertEqual(next(csv.DictReader(stream))["Category"], "'=1+1")
        with self.assertRaises(ValueError) as err:
            self.pipe.fetch_with_retry(lambda:(401,{"private":"secret response"}))
        self.assertNotIn("secret response",str(err.exception))
