# Ingestion recovery

| Condition | Response |
| --- | --- |
| Temporary source failure | Use the bounded retry helper with an injected fetch function |
| Invalid page or record | Abort and roll back this batch |
| Equal timestamp with conflicting data | Resolve the source conflict before resubmitting |
| Old page arrives late | Keep the current row |
| File replacement fails | Check the output path and locks, then regenerate |

Use a new V2 database. No legacy database migration is included. See [the revision tests](test_v2.py).
