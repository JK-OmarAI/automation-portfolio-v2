# 03 · Smart Returns

![Two reviewers open a case. The first saves a final decision and the old version is rejected with HTTP 409.](evidence/overview.png)

[JK Automation Collection](../README.md) / V2 · Synthetic lab

A reviewer can explore a different exchange policy without changing open returns. The dashboard compares the refund and exchange paths, then leaves the final wording and decision with a person.

## Reproduce locally

Use the [collection environment](../README.md#local-verification) and run from this directory.

```sh
python -m uvicorn app.server:app --host 127.0.0.1 --port 8010
```

Open [the dashboard](http://127.0.0.1:8010/) and switch between Arabic and English. Select an open case, compare a policy in the simulator, then close the case in the demo. Try saving a second, older view of that case. The API rejects it with HTTP 409.

The UI supplies `expected_version` on review. Legacy callers may omit it, so they should adopt it to detect stale edits. Closed cases reject subsequent reviews either way. No payment, stock or customer message is sent. The six seeded cases and all displayed values are synthetic. Exchange potential measures a scenario, not income.

[Local setup and reset limits](SETUP.md) · [Review regression](tests/test_v2.py) · [English desktop](evidence/overview-1440.png) · [Arabic mobile](evidence/arabic-390.png)

![Arabic dashboard, six simulated cases](evidence/arabic-1440.png)

## Verify

```sh
python -B -m pytest -q
```
