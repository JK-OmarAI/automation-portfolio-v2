# Claim, send, confirm

1. Validate the body and honeypot. Normalize contact fields and calculate the request identity from the full message and normalized fields.
2. Claim work in [SQLite](idempotency_service.py) under a bounded lease. An identical completed replay can be acknowledged without dispatch. An in-progress request is distinct from a completed one. Changed content under the same key produces a conflict.
3. Send to the [local mock](mock_destination.py). Require the correct tracking ID in its receipt. A stale owner cannot complete or fail another worker's lease.
4. Confirm the local completion before returning a final success. An unconfirmed completion must be retried under the same key.

The Python demo models the dispatch decision. Its output is distinct from a remote receipt. The HTTP tests run isolated services and the workflow tests execute selected JavaScript branches. The mock uses a single-process append log. A crash between separate local writes is not covered by a distributed transaction. Do not reuse this as an exactly-once delivery guarantee.
