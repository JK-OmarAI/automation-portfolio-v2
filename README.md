# JK · Automation Collection V2

![A stale return update is rejected, replaying a five-row batch adds zero rows, and a lost receipt leaves one CRM record.](docs/overview.png)

Seven runnable labs and one reproducible case study. Each shows how a system behaves when a request repeats, a dependency fails or two updates disagree. All examples use synthetic data. The numbers are stable workspace references.

[Download the gallery and code](https://github.com/JK-OmarAI/automation-portfolio-v2/archive/refs/heads/main.zip) · [Test results](verification.json) · [Run the checks](verify.py) · [WordPress integration](https://github.com/JK-OmarAI/wordpress-cf7-n8n-crm-integration-lab)

**بالعربي** — نزّل المجموعة وفكّ الضغط، ثم افتح `index.html`. ابحث برقم المشروع أو اسمه، وجرّب حالات فقدان الرد في المشروع 11. المعرض يعمل محليًا بدون تسجيل دخول.

## Explore three failure cases

- **Two people review the same return.** [Compare the rules](03-smart-returns/tests/test_v2.py) that block a stale edit and keep a closed decision final.
- **A batch is delivered twice.** [Inspect the export](08-data-ingestion/sample_summary.md) and the [second run](08-data-ingestion/example-result.json). Five transactions are preserved with zero replay writes.
- **The CRM saves a lead, but its response is lost.** [Compare four recorded outcomes](11-crm-evidence/README.md) and see why an acknowledgement must match the original submission.

## Project index

| Project | Question to try | Python | Node.js |
| --- | --- | ---: | ---: |
| [03 · Smart Returns](03-smart-returns/README.md) | Can two reviewers commit the same revision? | 31 | — |
| [05 · Data sync](05-data-sync/README.md) | Can a snapshot survive a conflict and a brief surface missing evidence? | 19 | — |
| [06 · CRM routing](06-crm-router/README.md) | Can concurrent retries dispatch twice? | 25 | — |
| [07 · Lead qualification](07-lead-qualification/README.md) | What explains the ranking, and who makes the decision? | 13 | 2 |
| [08 · Ingestion](08-data-ingestion/README.md) | Can a late revision distort a currency total? | 9 | 2 |
| [09 · WordPress CRM](09-wordpress-crm/README.md) | Can the CRM commit even when the response is lost? | 46 | 14 |
| [10 · Form intake](10-form-intake/README.md) | Can a worker finish an expired lease? | 17 | 6 |
| [11 · Replay study](11-crm-evidence/README.md) | How many rows survive four different delivery outcomes? | 3 | — |
| **Local checks** | Python counts include pytest subtests. | **163** | **24** |

<!-- BW-VA1 -->
## Workflow map

Each row is a separate exercise. The replay study uses the WordPress CRM model.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/visual-architecture/workflow-dark.png">
  <img src="docs/visual-architecture/workflow-light.png" alt="Automation Collection V2 · 03   Returns · 05   Data sync · 06   CRM routing · 07   Qualification · 08   Ingestion · 09   WordPress CRM · 10   Form intake · 11   Replay study" width="100%">
</picture>

[Light SVG](docs/visual-architecture/workflow-light.svg) · [Dark SVG](docs/visual-architecture/workflow-dark.svg) · [Source references](docs/visual-architecture/SOURCES.md) · [Editable data](docs/visual-architecture/diagram.json)

<details>
<summary>System architecture</summary>

![Automation Collection V2 components and boundaries](docs/visual-architecture/architecture.png)

[Open architecture SVG](docs/visual-architecture/architecture.svg)

</details>

<!-- /BW-VA1 -->

## Local verification

Extract the entire collection into a new folder. Double-click `index.html` to browse the examples and inspect screenshots without a server. To reproduce the checks, use Python 3.11 in a fresh virtual environment and Node.js 24 on PATH. The following commands run at the collection root.

```sh
python -m pip install -r requirements-dev.txt
python -B verify.py
```

Dependency installation may need network access. The runner itself uses disposable copies, local fixtures and ephemeral loopback ports. It checks the Python suites, selected JavaScript workflow branches, browser script syntax, generated exports, replay evidence and the gallery data. A nonzero exit indicates a failed check. The first run may take longer on a machine that scans each temporary file.

To explore a failure without deploying anything, run `python -B 11-crm-evidence/replay.py` from this folder. In the lost-reply case the sender is pending while the CRM already has one row. The second attempt recovers the acknowledgement without inserting again.

### Inside the returns lab

Compare the open cases and simulated outcomes before a reviewer saves a decision.

![The synthetic returns dashboard](03-smart-returns/evidence/overview-1440.png)

## Review boundaries

- The gallery shows saved results and real local screenshots. It never executes a workflow. The labs do not describe paid work or measured client outcomes.
- The n8n exports are inactive. Projects 07 and 08 include manual fixture previews. Projects 09 and 10 describe separate local integrations. Keep port 8088 free if starting either lab separately.
- Python and Node checks do not certify a running WordPress site, PHP execution, Docker services, n8n execution, SMTP delivery or Google access. See the [integration matrix](09-wordpress-crm/TESTING.md).
- Keep 09 and 11 together. Project 05's optional evidence lookup depends on sibling folders. The data sync demo itself runs independently.
- All entries carry local agent instructions and the six JK standard references. Preserve component licenses, including the bundled Contact Form 7 plugin and the accompanying font licenses. No blanket redistribution license is granted by this overview.

## Working with the examples

Use the numbered directories as independent starting points. When reporting an issue, include the project number, command, expected result and a minimal synthetic input. Keep real contact details, account tokens and operational databases out of issues and commits.
