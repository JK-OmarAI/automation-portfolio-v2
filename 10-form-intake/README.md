# 10 · WordPress form intake

![The first request succeeds. An exact retry is marked duplicate and a changed request receives HTTP 409.](evidence/overview.png)

[JK Automation Collection](../README.md) / V2 · Synthetic lab

A client can time out while its first submission is still being processed. This lab separates a work lease from the final receipt so that a late worker cannot falsely report success.

## Reproduce locally

Use the [collection environment](../README.md#local-verification) and run from this directory.

```sh
python -B demo.py
```

[The simulation](example-result.json) records an accepted event, an identical replay and a changed request under the same key. The last response is HTTP 409. [Loopback tests](test_http.py) exercise the local services on temporary ports. The [Node checks](test_workflow.cjs) execute workflow code and acknowledgement expressions.

[workflow.json](workflow.json) is inactive. The example uses loopback services on 8088 and 8089 in the same network namespace as n8n and needs the Node crypto module. Port 8088 is also used by the optional project 09 stack. Run the tests without starting either stack. No public webhook or third-party destination is configured.

[Lease states and limitations](architecture.md) · [Fixture requests](sample_payloads/)

## Verify

```sh
python -B -m pytest -q
node --test test_workflow.cjs
```
