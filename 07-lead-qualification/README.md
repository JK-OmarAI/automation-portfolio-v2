# 07 · Lead review queue

![Budget contributes 35 points, service fit 30, timeline 20 and domain authority 15.](evidence/overview.png)

[JK Automation Collection](../README.md) / V2 · Synthetic lab

A reviewer needs to know why one enquiry ranks above another. Each result includes the weight of budget, service fit, timeline and domain. All decisions use deterministic rules.

## Reproduce locally

Use the [collection environment](../README.md#local-verification) and run from this directory.

```sh
python -B demo.py
```

[Four inputs](sample_input.json) give [two ranked entries](example-result.json) at 100 and 60, one duplicate and one invalid submission. Inspect `pending_reviews()` and `review()` in [lead_processor.py](lead_processor.py). A second decision on an already reviewed item cannot take effect.

The message is a local HTML preview. No LLM inference, Telegram message or contact takes place. [The n8n export](workflow_export.json) is a manual fixture preview. Python owns persistence and review.

[Scoring and handoff](architecture.md) · [Failure handling](error_handling.md)

## Verify

```sh
python -B -m pytest -q
node --test test_workflow.cjs
```
