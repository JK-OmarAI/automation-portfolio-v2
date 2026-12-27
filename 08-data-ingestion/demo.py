"""Export a disposable fixture run, then replay it without double counting."""
from pathlib import Path
import json
from unittest.mock import patch
from pipeline import ApiIngestionPipeline


def demo():
    dest = Path(__file__).parent/"example-output"
    raw = json.loads(Path(__file__).with_name("sample_api_response.json").read_bytes())
    db = ApiIngestionPipeline()
    try:
        # Fix only the demo clock so the exported CSV is reproducible.
        with patch("pipeline.now_utc_iso", return_value="2026-11-05T11:00:00+00:00"):
            first = db.process_paginated_source(iter(raw.values()), "fixture")
        db.export_csv(dest/"transactions.csv")
        db.generate_summary_report(dest/"report.md",first)
        second = db.process_paginated_source(iter(raw.values()),"fixture")
        return {"new":first["total_ingested"],"totals":first["totals_by_currency"],
                "replay_writes":second["total_ingested"],"duplicates":second["duplicates"]}
    finally:
        db.close()


if __name__=="__main__":
    print(json.dumps(demo(),indent=2))
