import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from sync_pipeline import SyncConfig, synchronize, write_json


class TestSnapshot(unittest.TestCase):
    def test_conflicting_versions_cannot_silently_discard_a_customer(self):
        class Source:
            def fetch_page(self, page, timeout):
                return {"records": [{"name": "Demo", "email": f"test{page}@example.test", "id": "1"}],
                        "next_page": 2 if page == 1 else None}
        rows, result = synchronize(Source(), SyncConfig())
        self.assertEqual((rows, result.status), ([], 'FAILED'))
        self.assertNotIn('@', result.error)

    def test_maximum_page_count_even_for_monotone_cursor(self):
        class Source:
            def fetch_page(self, page, timeout):
                assert page <= 2
                return dict(records=[], next_page=page+1)
        rows, state = synchronize(Source(), SyncConfig(max_pages=2))
        self.assertEqual((rows, state.status, state.pages_requested), ([], "FAILED", 2))

    def test_failed_publish_preserves_previous_snapshot(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        target = folder / 'report.json'
        target.write_text('[]')
        with patch("os.replace", side_effect=OSError("locked")):
            with self.assertRaises(OSError):
                write_json(target, [{"id": 8}])
        self.assertEqual(target.read_text(), '[]')
        self.assertEqual(list(folder.iterdir()), [target])

    def test_quarantine_does_not_store_raw_payloads(self):
        class Source:
            def fetch_page(self, page, timeout):
                return {"records": [{"id": 5, "email": "john@example.test", "name": "  "}]}
        rows, result = synchronize(Source(), SyncConfig())
        self.assertEqual(rows, [])
        self.assertEqual(result.rejected, [{"page": 1, "row": 1, "reason": "invalid_record"}])
