# 05 · Paginated data sync

![The sample writes four records, skips one duplicate and rejects one invalid row.](evidence/overview.png)

[JK Automation Collection](../README.md) / V2 · Synthetic lab

A snapshot is useful only if all its pages belong together. This local adapter validates each page and records the coordinates of rejected rows without printing their content.

## Reproduce locally

Use the [collection environment](../README.md#local-verification) and run from this directory.

```sh
python -B sync_pipeline.py
python -B evidence_match.py "n8n CRM webhooks"
python -B review_brief.py
```

The first command reads three pages, exercises one simulated throttle retry and publishes four records from six inputs after one duplicate and one invalid row. Inspect `example-output/normalized-records.json`. A conflicting ID or a pagination limit aborts the run. A failed replacement retains the last valid file.

[Snapshot tests](test_v2.py) cover bounded pagination, conflict handling and a locked output. The demo has no network connection. Run it in an empty working copy. The separate customer-files mode reads local inputs and is excluded from the example.

The second command is an optional catalog lookup. It ranks up to three available sibling projects using explicit English keywords, marks all results synthetic and leaves selection to a reviewer. It never submits a proposal or contacts anyone.

The last command reads [one synthetic opportunity](sample-brief.json) and produces a detached [evidence note](brief-result.json). Four requested terms map to project 09. Salesforce is outside the demonstrated set, so one requirement stays unsupported. The note counts gaps across at most three suggestions and distinguishes combined coverage from a single matching example. Titles, contact details, unknown tags and private metadata are omitted. No status, budget, score, external action or approval is inferred. The recorded result requires the complete collection.

## Verify

```sh
python -B -m pytest -q
```
