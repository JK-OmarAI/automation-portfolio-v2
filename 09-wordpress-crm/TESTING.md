# Validation matrix

From this directory with the [collection environment](../README.md#local-verification) active, run the two offline suites.

```sh
python -B -m pytest -q tests
node --test tests/test_n8n_workflow.cjs
```

| Layer | What the check establishes | What remains separate |
| --- | --- | --- |
| Python | Temporary SQLite persistence, HTTP API validation, outbox recovery, mock mirror, fault handling | Live WordPress, actual scheduler and mail transport |
| Node | Workflow graph, validation code and response logic on fixtures | Execution in a published n8n instance |
| PHP | `php tests/cf7_php_outbox.php` uses the real integration plugin and stubbed WordPress boundaries | Requires a PHP CLI, excluded from the collection run |
| Full local stack | [Guarded runner](tests/e2e_cf7.py) tests CF7, replay, n8n interruption and SMTP recovery | Requires a provisioned, disposable local lab and permission to interrupt services |

For a separate integration review, follow [SETUP.md](SETUP.md), check active destinations and SMTP settings in person, then inspect `python -B tests/e2e_cf7.py --help`. Only use the opt-in fault switches on an isolated lab. Mock mirror checks additionally require `SHEETS_MODE=mock`. Historical integration results do not certify a new version.
