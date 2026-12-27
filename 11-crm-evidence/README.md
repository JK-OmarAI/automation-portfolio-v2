# 11 · When a receipt goes missing

![Before retry the offline case has no CRM row, but the lost and mismatched response cases each have one. They all end with one record.](evidence/overview.png)

[JK Automation Collection](../README.md) / V2 · Synthetic case study

A successful write and a successful response are different events. This study asks what happens when the connection fails between the two.

## Reproduce locally

Use the [collection environment](../README.md#local-verification) and run from this directory.

```sh
python -B replay.py
```

Keep [09-wordpress-crm](../09-wordpress-crm/README.md) beside this folder. The runner imports its Python outbox, storage and mirror, uses a fresh temporary database per scenario, replaces HTTP with controlled responses and compares [the receipts](receipts.json) to explicit invariants.

| Scenario | First result | CRM rows before retry | HTTP attempts | Final CRM / mock rows |
| --- | --- | ---: | ---: | ---: |
| Accepted | Delivered | 1 | 1 | 1 / 1 |
| Destination offline | Pending | 0 | 2 | 1 / 1 |
| Reply lost after commit | Pending | 1 | 2 | 1 / 1 |
| Wrong receipt ID | Pending | 1 | 2 | 1 / 1 |

A pending sender is ambiguous. In two of the three pending cases the CRM already has a record. Retrying under the same ID allows recovery without creating a second row. The simulations do not establish live WordPress, SMTP, n8n or Google behavior. The [regression checks](test_replay.py) reject incomplete evidence.

## Verify

```sh
python -B -m pytest -q
```
