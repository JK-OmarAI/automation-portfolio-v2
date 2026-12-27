# Diagnose a local run

| Symptom | First check |
| --- | --- |
| Port 8088 occupied | Check for another local lab, including project 10. Avoid interrupting unrelated work. |
| WordPress has no form | Confirm the fresh-site installer finished and check plugin activation and the lab theme. |
| Webhook rejected | Compare the expected route and the local secret configuration without printing values. Check the published workflow. |
| CRM row exists but outbox is pending | Inspect Mailpit and the matching receipt. Retain the submission ID for retries. |
| 409 on lead creation | The stored request differs. Resolve the event identity before submitting again. |
| Preview gives 404 | The local mirror is disabled by default. See [mock mode](docs/sheets/README.md). |
| Occupied mirror row | Compare synthetic submission identifiers. Preserve the existing row and investigate the mismatch. |

Keep persistent volumes intact. Avoid resetting a database to hide an error.
