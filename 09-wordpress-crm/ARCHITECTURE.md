# Delivery contract

```text
CF7 → WordPress outbox → n8n → CRM lead + optional mirror job
                          ↳ Mailpit       ↳ SQLite mirror worker
        ← committed receipt
```

The [WordPress integration](wordpress/plugins/cf7-n8n-integration/cf7-n8n-integration.php) persists the first payload for a submission ID before dispatch. A replay uses that stored payload. Outbox completion requires a structured receipt with a matching ID and positive lead ID. The [Python model](wordpress/cf7_outbox_harness.py) allows deterministic interruption and retry experiments without a running site.

The [workflow](n8n/workflow.json) checks its shared secret and input, submits to the local CRM and routes the notification to Mailpit. A lost response can leave the CRM committed and the sender pending. Retrying can repeat a notification.

The [CRM](crm/app.py) returns 201 on creation, 200 on an identical normalized replay and 409 for conflicting data submitted directly under an existing ID. Storage retains the first record. In mock mode the lead and mirror job share a transaction. The [worker](crm/sheets.py) reserves a due job, writes a deterministic row and checks the result before confirming it. This job is outside the sender's acknowledgement path.

[Replay the four cases](../11-crm-evidence/README.md) · [Test boundaries](TESTING.md)
