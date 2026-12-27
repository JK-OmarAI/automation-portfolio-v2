# 08 · Revision-aware ingestion

![Five new rows become five duplicates on replay, with zero additional writes.](evidence/overview.png)

[JK Automation Collection](../README.md) / V2 · Synthetic lab

Two sources can issue the same identifier. A delayed page may also arrive after a newer revision. The pipeline uses source and ID together, compares versions and reports changes separately from balances.

## Reproduce locally

Use the [collection environment](../README.md#local-verification) and run from this directory.

```sh
python -B demo.py
```

[Five fixture rows](sample_api_response.json) total USD 2,993.75. Replaying all five produces [zero new writes](example-result.json). Review the [CSV](sample_output.csv) and [report](sample_summary.md). The totals are synthetic. The demo fixes its ingestion clock for repeatable exports. The pipeline uses real UTC time by default. Currency buckets stay separate, and no exchange rate is assumed.

Use a fresh V2 database. The source interface is injectable. This example does not call an upstream service. [The n8n export](workflow_export.json) is a disconnected manual preview. Transaction handling belongs to Python.

[Storage and publication](architecture.md) · [Recovery](error_handling.md)

## Verify

```sh
python -B -m pytest -q
node --test test_workflow.cjs
```
