# 06 · CRM webhook router

![A failed dispatch is buffered. The retry succeeds and replaying the event produces no new receipt.](evidence/overview.png)

[JK Automation Collection](../README.md) / V2 · Synthetic lab

A retried event should keep its original identity and retry budget. The router makes the dispatch decision and records a local receipt or an entry for retry.

## Reproduce locally

Use the [collection environment](../README.md#local-verification) and run from this directory.

```sh
python -B demo.py
```

The [recorded run](example-result.json) starts with a simulated HTTP 503. A second delivery remains queued. One manual retry succeeds and the next replay returns `DUPLICATE_IGNORED`. Inspect the single receipt and compare the [concurrent delivery tests](test_v2.py).

SQLite protects the short local dispatch. Reusing an event ID for different data produces a conflict. The CRM and alert clients are in-process doubles. A remote connector would need durable handoff and a destination that also implements replay protection.

[Flow and recovery](architecture.md) · [Input samples](sample_payloads.json)

## Verify

```sh
python -B -m pytest -q
```
