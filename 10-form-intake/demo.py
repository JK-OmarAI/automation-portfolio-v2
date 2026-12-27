"""Inspect a replay and a key conflict in an isolated form processor."""
import json
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from idempotency_service import IdempotencyEngine
from validator import WordPressFormProcessor as Form


def demo():
    example = Path(__file__).parent / "sample_payloads/01_valid_inquiry.json"
    payload = json.loads(example.read_bytes())
    with TemporaryDirectory() as temp:
        state = IdempotencyEngine(Path(temp)/"forms.db")
        with patch.object(Form, "engine", state):
            key = {"Idempotency-Key": "example"}
            first = Form.process(payload, key)
            replay = Form.process(payload, key)
            payload["fields"]["message"] += " Updated."
            conflict = Form.process(payload, key)
            return dict(first=first[0], duplicate=replay[1]["duplicate"], conflict=conflict[0],
                        committed=len(state.get_all_records()))


if __name__ == "__main__":
    print(json.dumps(demo(),indent=2))
