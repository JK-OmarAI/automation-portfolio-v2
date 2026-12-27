# SQLite mirror walkthrough

![The CRM stores a lead, the mirror waits on a transient error, and the retry checks a fixed spreadsheet row.](overview.png)

Keep `SHEETS_MODE=off` for the base configuration. To review a local mirror, set `SHEETS_MODE=mock` in the new lab's private `.env` before starting the [dedicated stack](../../SETUP.md). Open `http://127.0.0.1:8000/mock-sheet` after submitting a synthetic lead. Existing leads are never backfilled by a mode change.

The mirror uses a deterministic row, checks the stored values and rejects conflicting contents. The sender can receive a CRM acknowledgement while a mirror job is still pending. In offline tests, transient errors are simulated. [Preview](../../evidence/delivery-1440.png) and [replay evidence](../../../11-crm-evidence/receipts.json) use separate synthetic fixtures.

This bundle does not supply a Google credential, token mount or external connection. Keep sandbox mode disabled. A shared spreadsheet with concurrent editors would require separate review of ownership and write races.
