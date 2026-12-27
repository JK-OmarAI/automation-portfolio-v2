import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mock_destination as m
from idempotency_service import IdempotencyEngine


class TestFinality(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.engine = IdempotencyEngine(self.home / 'claims.db')

    def test_late_timeout_cannot_reopen_delivered_lead(self):
        _, first = self.engine.claim('form', 'body', 't1')
        token = first['owner_token']
        self.assertEqual(self.engine.complete('form', token, {'id': 7})[0], 200)
        late, _ = self.engine.fail('form', token, 'late timeout')
        _, replay = self.engine.claim('form', 'body', 't2')
        self.assertEqual(replay['action'], 'RETURN_EXISTING')
        self.assertEqual(replay['tracking_id'], 't1')
        self.assertEqual(replay['response'], {'id': 7})
        self.assertIn(late, (403, 409))

    def test_expired_worker_cannot_write_before_or_after_reassignment(self):
        _, first = self.engine.claim('form', 'body', 't1')
        token = first['owner_token']
        with sqlite3.connect(self.home / "claims.db") as db:
            db.execute("UPDATE idempotency_records SET expires_at='2000-01-01T00:00:00+00:00'")
        db.close()
        self.assertEqual(self.engine.complete("form", token, {"id": 7})[0], 403)
        _, second = self.engine.claim('form', 'body', 't2')
        self.assertNotEqual(second["owner_token"], token)
        self.assertEqual(self.engine.fail("form", token)[0], 403)
        self.assertEqual(self.engine.complete("form", second["owner_token"], {})[0], 200)
        self.assertEqual(self.engine.claim("form", "body", "t3")[1]["response"], {})

    def test_receipt_write_error_allows_retry(self):
        h = object.__new__(m.MockDestinationHandler)
        h.path = '/v1/leads/intake'
        h._seen_tracking_ids = set()
        replies = []
        h._send_json = lambda code, body: replies.append((code, body))
        def post():
            raw = b'{"tracking_id":"t1"}'
            h.rfile = io.BytesIO(raw)
            h.headers = {'Content-Length': str(len(raw))}
            h.do_POST()
        path = self.home / 'r.jsonl'
        with patch.object(m, 'RECEIPTS_FILE', path):
            with patch('builtins.open', side_effect=OSError('disk full')):
                post()
            post()
            self.assertEqual([r[0] for r in replies], [503, 200])
            self.assertFalse(replies[-1][1]['duplicate'])
            self.assertEqual(len(path.read_text().splitlines()), 1)

    def test_message_tail_and_company_are_part_of_identity(self):
        from validator import WordPressFormProcessor as wp
        event = dict(work_email="demo@example.test", message="a"*100, full_name="Mary Jane")
        key = wp.validate_payload(event)["submission_hash"]
        for change in (dict(message="a"*100+"x"),dict(company="B")):
            self.assertNotEqual(wp.validate_payload(dict(event,**change))["submission_hash"], key)

    def test_invalid_operation_cannot_return_success(self):
        from validator import WordPressFormProcessor as wp
        event = dict(work_email="demo@example.test", message="help", full_name="Mary Jane")
        with patch.object(wp,"engine", self.engine), patch.object(self.engine,"complete",return_value=(403,{})):
            self.assertEqual(wp.process(event)[0],409)
        for data in [None, [], {"fields":[]}, {"fields":{"full_name":None}}]:
            self.assertEqual(wp.process(data)[0],400)

    def test_two_explicit_requests_with_same_contact_get_independent_receipts(self):
        from validator import WordPressFormProcessor as wp
        data = dict(work_email="demo@example.test", message="hello", full_name="Demo")
        with patch.object(wp, "engine", self.engine):
            a = wp.process(data, {"Idempotency-Key":"a"})[1]
            b = wp.process(data, {"Idempotency-Key":"b"})[1]
            self.assertNotEqual(a["tracking_id"], b["tracking_id"])
