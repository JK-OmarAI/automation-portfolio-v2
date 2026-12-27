# 09 · WordPress to CRM

![The CRM stores the lead once. Identical retries find that row. Changed submissions under the same ID return HTTP 409.](evidence/overview.png)

[JK Automation Collection](../README.md) / V2 · Synthetic lab

A form submission can be saved even if the acknowledgement is lost. The lab separates the WordPress outbox, CRM commit, local mail notification and optional spreadsheet mirror so each boundary can be checked.

## Verify locally

Use the [collection environment](../README.md#local-verification) and run from this directory.

```sh
python -B -m pytest -q tests
node --test tests/test_n8n_workflow.cjs
```

The offline run exercises the Python outbox model, SQLite, FastAPI routes and workflow logic. Same normalized input returns the original record. Changed input with the same submission ID returns HTTP 409 at the CRM API. A late retry cannot reverse delivery in the Python outbox. The mock mirror refuses to overwrite a different row.

[Project 11](../11-crm-evidence/README.md) replays four delivery outcomes. The image below is an independent, seeded SQLite preview with three delivered rows and one pending. No Google account is connected.

[Design](ARCHITECTURE.md) · [Tests](TESTING.md) · [Optional local stack](SETUP.md) · [Mirror](docs/sheets/README.md) · [Boundaries](SECURITY.md) · [Troubleshooting](TROUBLESHOOTING.md) · [Mobile](evidence/delivery-390.png)

![Local mock destination and retry status](evidence/delivery-1440.png)
