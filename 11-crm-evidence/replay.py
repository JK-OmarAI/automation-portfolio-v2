"""Rehearse four handoffs using the actual sibling CRM and local SQLite stores."""
import json
import os
import sqlite3
import sys
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

LAB = Path(__file__).resolve().parents[1] / "09-wordpress-crm"
sys.path.insert(0, str(LAB))
from crm import database, sheets
from wordpress.cf7_outbox_harness import WordPressCF7OutboxHarness

CASES = {"accepted": (1, 1, "DELIVERED"), "offline": (2, 0, "PENDING"),
         "lost_ack": (2, 1, "PENDING"), "wrong_ack": (2, 1, "PENDING")}


def simulate(case, folder):
    path = folder / "crm.db"
    with patch.dict(os.environ, CRM_DATABASE_PATH=str(path), SHEETS_MODE="mock"):
        database.init_db()
        box = WordPressCF7OutboxHarness(str(folder/"outbox.db"),"http://127.0.0.1/","local-fixture")
        lead = dict(submission_id="demo_"+case, email="fixture@example.invalid",
                    full_name="Synthetic contact", message="Demo workflow")
        def receive(request, timeout):
            first = http.call_count == 1
            if first and case=="offline":
                raise ConnectionRefusedError()
            saved = database.insert_lead(json.loads(request.data))
            if first and case=="lost_ack":
                raise TimeoutError()
            ack = dict(status="COMMITTED", lead_id=saved["id"], submission_id=saved["submission_id"])
            if first and case=="wrong_ack":
                ack["submission_id"] = "unrelated"
            response = BytesIO(json.dumps(ack).encode())
            response.status = 200
            return response

        with patch("urllib.request.urlopen", side_effect=receive) as http:
            initial = box.submit_cf7_form(lead)
            initial_count = database.count_leads()
            box.process_outbox()
            box.submit_cf7_form(lead)
            box.process_outbox()
        sheets.process_one()
        sheets.process_one()
        with closing(sqlite3.connect(path)) as db:
            sheet_rows = db.execute("SELECT COUNT(*) FROM mock_sheet").fetchone()[0]
            jobs = db.execute("SELECT state FROM sheet_jobs").fetchall()
        row, = box.get_outbox_items()
        return dict(case=case, initial=initial["status"], before_retry=initial_count,
                    rows=database.count_leads(), sheet_rows=sheet_rows, attempts=http.call_count,
                    status=row["status"], mirror=jobs==[("DELIVERED",)])


def reproduce():
    rows = []
    with patch("http.client.HTTPSConnection", side_effect=AssertionError("No external destinations")):
        for case in CASES:
            with TemporaryDirectory() as temp:
                rows.append(simulate(case, Path(temp)))
    return rows


def verify(rows):
    if [r.get("case") for r in rows] != list(CASES):
        raise ValueError("Missing or repeated scenario")
    for row in rows:
        attempts, count, initial = CASES[row["case"]]
        expected = dict(case=row["case"], attempts=attempts, before_retry=count,
                        initial=initial, rows=1, sheet_rows=1, status="DELIVERED", mirror=True)
        if row != expected:
            raise ValueError("Evidence mismatch in " + row["case"])


if __name__=="__main__":
    data = reproduce()
    verify(data)
    print(json.dumps(data, indent=2))
