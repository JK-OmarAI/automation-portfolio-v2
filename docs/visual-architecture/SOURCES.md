# Automation Collection V2 · implementation map

Each row is a separate exercise. The replay study uses the WordPress CRM model.

Based on `0938d903a189d4862d40a98705c75c98293e5c55`. These diagrams summarize selected source paths. They do not certify a deployed environment.

| Diagram | PNG | Editable SVG |
| --- | --- | --- |
| Workflow Light | [Open](workflow-light.png) | [Edit](workflow-light.svg) |
| Workflow Dark | [Open](workflow-dark.png) | [Edit](workflow-dark.svg) |
| Architecture | [Open](architecture.png) | [Edit](architecture.svg) |
| Linkedin | [Open](linkedin.png) | [Edit](linkedin.svg) |

[Shared diagram data](diagram.json) defines the labels, order, branches and source keys for both themes. The SVGs retain text. The PNGs preserve the intended typography.

## Reading the arrows

The rows below pair each transition with its implementation references. Numbers refer to the source table. Dashed connectors show conditional paths or related outcomes.

| View | From | To | Condition or operation | Sources |
| --- | --- | --- | --- | --- |
| 03   Returns | Reviewer | Check version | Compare case events | 1 |
| 03   Returns | Check version | Save decision | Add event | 1 |
| 05   Data sync | Local pages | Normalize rows | Compare IDs | 2 |
| 05   Data sync | Normalize rows | JSON snapshot | Success only | 2 |
| 06   CRM routing | Webhook model | Score and route | Mock CRM dispatch | 3 |
| 06   CRM routing | Score and route | Save receipt | Mark delivered | 3 |
| 07   Qualification | Lead data | Score by rule | Explain ranking | 4 |
| 07   Qualification | Score by rule | Review queue | Selected leads | 4 |
| 08   Ingestion | Source pages | Compare revisions | Source and ID | 5 |
| 08   Ingestion | Compare revisions | SQLite upsert | Export totals | 5 |
| 09   WordPress CRM | CF7 outbox | n8n + mock CRM | Validate and store | 6 |
| 09   WordPress CRM | n8n + mock CRM | Notify Mailpit | n8n sends receipt | 6 |
| 10   Form intake | Form checks | CRM dispatch | Check result | 7 |
| 10   Form intake | CRM dispatch | Commit receipt | Verify lease owner | 7 |
| 11   Replay study | Local harness | Replay outbox | Run mock mirror | 8 |
| 11   Replay study | Replay outbox | Compare results | Count stored rows | 8 |
| Local verification | Lab folders | Offline runner | Python and Node | 9 |
| Local verification | Offline runner | Snapshot checks | Compare evidence | 9 |
| Replay boundary | Python harness | CRM database | Store synthetic lead | 6, 8 |
| Replay boundary | CRM database | Mock sheet | Inspect saved rows | 6, 8 |
| Overview | Independent example | Returns | Block a decision based on a stale case. | 1, 5, 8 |
| Overview | Independent example | Data ingestion | Skip a transaction already on file. | 1, 5, 8 |
| Overview | Independent example | CRM replay | Compare saved rows after a lost receipt. | 1, 5, 8 |

## Source references

| Key | Responsibility | Files at the reviewed revision |
| --- | --- | --- |
| 1 | Returns | [03-smart-returns/app/store.py L660–714](../../03-smart-returns/app/store.py#L660-L714) · [03-smart-returns/app/server.py L167–184](../../03-smart-returns/app/server.py#L167-L184) |
| 2 | Sync | [05-data-sync/sync_pipeline.py L136–190](../../05-data-sync/sync_pipeline.py#L136-L190) · [05-data-sync/sync_pipeline.py L223–249](../../05-data-sync/sync_pipeline.py#L223-L249) |
| 3 | Routing | [06-crm-router/router.py L490–550](../../06-crm-router/router.py#L490-L550) · [06-crm-router/router.py L555–603](../../06-crm-router/router.py#L555-L603) |
| 4 | Scoring | [07-lead-qualification/lead_processor.py L205–294](../../07-lead-qualification/lead_processor.py#L205-L294) |
| 5 | Ingestion | [08-data-ingestion/pipeline.py L232–340](../../08-data-ingestion/pipeline.py#L232-L340) |
| 6 | CRM | [09-wordpress-crm/crm/app.py L91–108](../../09-wordpress-crm/crm/app.py#L91-L108) · [09-wordpress-crm/n8n/workflow.json L1–222](../../09-wordpress-crm/n8n/workflow.json#L1-L222) · [09-wordpress-crm/wordpress/plugins/cf7-n8n-integration/cf7-n8n-integration.php L169–263](../../09-wordpress-crm/wordpress/plugins/cf7-n8n-integration/cf7-n8n-integration.php#L169-L263) |
| 7 | Lease | [10-form-intake/workflow.json L1–491](../../10-form-intake/workflow.json#L1-L491) · [10-form-intake/idempotency_service.py L111–289](../../10-form-intake/idempotency_service.py#L111-L289) |
| 8 | Replay | [11-crm-evidence/replay.py L17–76](../../11-crm-evidence/replay.py#L17-L76) |
| 9 | Checks | [verify.py L56–100](../../verify.py#L56-L100) · [verify.py L121–145](../../verify.py#L121-L145) |

## Boundaries

- **03   Returns** — Closed cases and outdated versions return 409.
- **05   Data sync** — Conflicting IDs fail the batch. Invalid rows are counted separately.
- **06   CRM routing** — Ignore delivered keys. Queue transient failures for retry. Fatal failures stop.
- **07   Qualification** — Reject duplicate fingerprints. Qualified and conditional leads need review.
- **08   Ingestion** — Skip replays and older rows. Conflicting revisions abort the batch.
- **09   WordPress CRM** — A missing or mismatched receipt leaves the outbox eligible for retry.
- **10   Form intake** — Conflicts return 409. Dispatch failure follows the 502 path. Expired owners cannot commit.
- **11   Replay study** — Compare success, offline delivery, a lost reply and a mismatched receipt.
- **Local verification** — The runner also checks gallery scripts and recorded counts. A mismatch fails verification.
- **Replay boundary** — The local harness substitutes the HTTP response. This path does not send email.
