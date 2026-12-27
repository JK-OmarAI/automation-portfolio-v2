"""Score local fixtures without exporting personal data or contacting anyone."""
from pathlib import Path
import json
from lead_processor import LeadProcessor


def demo():
    processor=LeadProcessor()
    try:
        result=[]
        for item in json.loads(Path(__file__).with_name("sample_input.json").read_bytes()):
            row=processor.process_webhook_payload(item["payload"])
            result.append(dict(status=row.get("qualification_status",row.get("status")),
                               score=row.get("score"), factors=row.get("score_breakdown")))
        return dict(decisions=result, pending=len(processor.pending_reviews()))
    finally:
        processor.close()


if __name__ == "__main__":
    print(json.dumps(demo(),indent=2))
