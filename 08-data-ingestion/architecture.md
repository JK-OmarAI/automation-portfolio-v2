# Source to report

A supplied page iterator feeds [the pipeline](pipeline.py). Source name and record ID form a composite key. Amounts are represented in minor units for the supported two-decimal inputs. The report groups existing balances by currency and category, while the result object counts work performed in this batch.

All pages share one database transaction. A duplicate revision is skipped, a stale revision is ignored and conflicting values at the same revision abort the batch. Generate exports after commit. Text that could be interpreted as a spreadsheet formula is protected on output.

Each output file is replaced independently. The CSV and Markdown files are not a single atomic unit. Regenerate both from the same committed data if an export fails.
