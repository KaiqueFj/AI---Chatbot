# Current state

**2026-12-18 - `refactor/repository-cleanup` - Windows**

The [Next.js dashboard](frontend/README.md) is the sole web client for single-shop and tenant paths. FastAPI and the separate WhatsApp webhook and worker share the Python conversation engine, scheduling rules and PostgreSQL persistence. See the [migration checklist](docs/knowledge-base/next-dashboard.md) for schema 7, service restarts and pending hosted verification.

Local verification on Windows passed 547 Python tests with `pytest --postgres` against disposable PostgreSQL and SQLite. Eight live Ollama tests were skipped. Frontend lint, type checking and production build passed. Playwright with Chrome and separately started production Next.js and FastAPI fixture servers passed 21 cases with three desktop-only cases skipped on mobile. Hosted Supabase authentication, live Meta delivery and deployment remain unverified.

[Completed milestone and next objective](ACTIVE_TASK.md) - [Previous cleanup and offline baseline](docs/workspace/00/HANDOFF.md#repository-cleanup)

[Intended-shop sign-off](docs/PILOT_ONBOARDING.md#intended-shop-sign-off) remains the next product gate. Hosted approval from earlier evaluations was exhausted. Cloud deployment and broader SaaS work remain deferred.

Earlier results are maintained with [WhatsApp stabilization](docs/knowledge-base/technical-stabilization.md), [pilot evidence](docs/PILOT_ONBOARDING.md), [AI evaluation](docs/knowledge-base/ai-evaluation.md) and the [roadmap](ROADMAP.md).
