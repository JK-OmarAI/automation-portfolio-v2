"""Two ephemeral loopback handlers. All persistence is per-test."""
from contextlib import contextmanager
from http.client import HTTPConnection
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import json
import unittest
from unittest.mock import patch

from idempotency_service import IdempotencyHTTPHandler, IdempotencyEngine, ThreadedHTTPServer
import mock_destination


@contextmanager
def serve(handler):
    with ThreadedHTTPServer(("127.0.0.1", 0), handler) as server:
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .03}, daemon=True)
        worker.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            worker.join(timeout=3)


def request(port, path, body=None):
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET" if body is None else "POST", path,
                           None if body is None else json.dumps(body),
                           {"Content-Type":"application/json"})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


class LocalHTTP(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.engine = IdempotencyEngine(path/"lease.db")
        class Handler(IdempotencyHTTPHandler):
            engine = self.engine
        self.port = self.enterContext(serve(Handler))
        self.claim = dict(idempotency_key="demo",payload_hash="abc",tracking_id="tracking")

    def test_concurrent_then_restart(self):
        def send(_):
            return request(self.port,"/idempotency/claim",self.claim)[1]
        with ThreadPoolExecutor(6) as pool:
            responses = list(pool.map(send, range(6)))
        owners=[item for item in responses if item["action"]=="PROCEED"]
        self.assertEqual(len(owners),1)
        token=owners[0]["owner_token"]
        self.assertNotIn(token, json.dumps(request(self.port, "/idempotency/records")))
        self.assertEqual(request(self.port,"/idempotency/complete",dict(
            idempotency_key="demo", owner_token=token,response_payload={"ok":True}))[0],200)
        restarted=IdempotencyEngine(self.engine.db_path)
        self.assertEqual(restarted.claim("demo","abc","tracking")[1]["response"],{"ok":True})

    def test_reject_invalid_lease(self):
        for ttl in (-1, True, 4000, "a"):
            self.assertEqual(request(self.port,"/idempotency/claim",dict(self.claim,ttl_seconds=ttl))[0],400)

    def test_lost_ack_and_restart(self):
        path=self.engine.db_path.parent/"receipts.jsonl"
        with patch.object(mock_destination,"RECEIPTS_FILE",path):
            class Destination(mock_destination.MockDestinationHandler):
                _seen_tracking_ids=set()
            with serve(Destination) as port:
                self.assertEqual(request(port,"/v1/leads/intake",dict(tracking_id="one",sim_timeout=True))[0],504)
            Destination._seen_tracking_ids.clear()
            Destination._load_seen()
            with serve(Destination) as port:
                self.assertTrue(request(port,"/v1/leads/intake",dict(tracking_id="one"))[1]["duplicate"])
                self.assertEqual(request(port,"/v1/reset",{})[0],404)
                self.assertEqual(len(path.read_text().splitlines()),1)

    def test_http_reset_is_disabled(self):
        request(self.port,"/idempotency/claim",self.claim)
        self.assertEqual(request(self.port,"/idempotency/reset",{})[0],404)
        self.assertEqual(len(self.engine.get_all_records()),1)
