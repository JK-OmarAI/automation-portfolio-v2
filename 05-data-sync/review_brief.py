"""Read the bundled synthetic brief only. No account or operational state is used."""
import json
from pathlib import Path
from evidence_match import assess


if __name__ == "__main__":
    sample = Path(__file__).with_name("sample-brief.json")
    print(json.dumps(assess(json.loads(sample.read_bytes())), indent=2))
