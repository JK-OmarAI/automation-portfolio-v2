"""Reproduce the handoff of one queued event without contacting a provider."""
from pathlib import Path
import json
from router import LeadRoutingEngine, MockCrmClient


def demo():
    event = json.loads(Path(__file__).with_name("sample_payloads.json").read_bytes())["valid_enterprise_lead"]
    engine = LeadRoutingEngine(crm_client=MockCrmClient("TRANSIENT_503"))
    try:
        initial = engine.process_webhook(event)
        queued = engine.process_webhook(event)
        engine.crm_client.mode = "SUCCESS"
        retry = engine.process_dlq_retries()
        replay = engine.process_webhook(event)
        return dict(first=initial["status"], while_pending=queued["status"],
                    retries=retry["retried"], replay=replay["status"],
                    receipts=len(engine.crm_client.dispatched_leads))
    finally:
        engine.dlq.close()


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2))
