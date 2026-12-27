# Event routing and recovery

1. Validate and normalize the event. Compute a stable identity before dispatch.
2. Use a short SQLite write transaction to serialize competing requests for the local destination. A known event with different data is a conflict. Return the existing outcome for an identical replay.
3. On success retain the CRM receipt. A retryable failure enters the queue once. Repeating the event does not replenish its retry budget.
4. Call `process_dlq_retries()` manually after recovery. The default retry limit is three. Inspect exhausted entries before deciding whether to replay.

[Implementation](router.py) · [Recovery demo](demo.py)

This design holds a lock across a fast in-memory mock call. Do not put remote I/O inside that transaction. A production adapter would need separate submission and acknowledgement steps. The queue retains payloads for retry, so only use synthetic data here.
