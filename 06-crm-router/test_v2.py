import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Lock
from time import sleep
from router import DeadLetterQueue, LeadRoutingEngine, MockCrmClient, PayloadValidator

EVENT = dict(first_name="Sam", last_name="Lee", email="sam@example.test",
             estimated_budget=1500, company="Test", idempotency_key="demo-1")


class TestRouting(unittest.TestCase):
    def setUp(self):
        self.engine = LeadRoutingEngine()
        self.addCleanup(self.engine.dlq.close)

    def test_pending_replay_does_not_refill_attempts_or_dispatch_twice(self):
        e = self.engine
        e.crm_client.mode = "TRANSIENT_503"
        e.process_webhook(EVENT)
        e.process_dlq_retries()
        e.process_webhook(EVENT)
        self.assertEqual(e.dlq.get_pending()[0].retry_count, 1)
        e.crm_client.mode = "SUCCESS"
        e.process_webhook(EVENT)
        e.process_dlq_retries()
        self.assertEqual(len(e.crm_client.dispatched_leads), 1)
        self.assertEqual(e.dlq.get_pending(), [])

    def test_changed_payload_is_a_conflict_before_and_after_recovery(self):
        e = self.engine
        e.crm_client.mode = "TRANSIENT_503"
        e.process_webhook(EVENT)
        changed = dict(EVENT, estimated_budget=0)
        self.assertEqual(e.process_webhook(changed)["code"], 409)
        e.crm_client.mode = "SUCCESS"
        e.process_dlq_retries()
        self.assertEqual(e.process_webhook(changed)["code"], 409)

    def test_nested_secret_and_boolean_budget(self):
        lead = PayloadValidator.validate(dict(EVENT, raw_metadata={"outer":[{"api_key":"test"}]}))[2]
        self.assertEqual(lead.raw_metadata["outer"][0]["api_key"], "[REDACTED]")
        self.assertFalse(PayloadValidator.validate(dict(EVENT, estimated_budget=True))[0])

    def test_concurrent_deliveries_share_a_database(self):
        path = str(Path(self.enterContext(tempfile.TemporaryDirectory())) / "case.db")
        barrier = Barrier(4, timeout=8)
        client = MockCrmClient()
        delayed = client.dispatch
        def dispatch(*args):
            sleep(.04)
            return delayed(*args)
        client.dispatch = dispatch
        db = DeadLetterQueue(path)
        db.close()
        def deliver(_):
            queue = DeadLetterQueue(path)
            try:
                barrier.wait()
                return LeadRoutingEngine(queue, client).process_webhook(EVENT)["code"]
            finally:
                queue.close()
        with ThreadPoolExecutor(max_workers=4) as pool:
            codes = list(pool.map(deliver, range(4)))
        self.assertEqual(codes.count(201), 1)
        self.assertEqual(len(client.dispatched_leads), 1)
