# Local lab boundaries

Use synthetic contacts only. The CRM includes unauthenticated list and detail routes for inspection. Keep every host binding on loopback and preserve the isolated Docker network. Never attach a tunnel, relay, shared editor or public webhook.

The webhook uses a shared secret. Generate disposable values in a new lab. Keep `.env`, raw execution history, SQLite files, backups, user profiles and credential exports outside source control. The local n8n configuration permits environment access for workflow validation. Only import reviewed code in a dedicated editor.

Leave the optional mirror off or use `mock`. The sandbox adapter in source has no token mount in this stack. Never paste account tokens into an export. Check the [failure matrix](TESTING.md) before considering any other environment.

Keep third-party notices when redistributing. The included Contact Form 7 plugin and local fonts retain their upstream licensing. The [lab license](LICENSE) is scoped to this lab.
