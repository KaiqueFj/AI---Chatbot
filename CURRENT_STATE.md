# Current state

**2026-12-23** Windows, `refactor/repository-cleanup`. Benchmark entry points now use `python -m scripts.benchmarks.local`, `python -m scripts.benchmarks.conversation` and `python -m scripts.benchmarks.turn_plan`. See [examples](examples/README.md) and the [task registry](docs/workspace/TASKS.md).

Offline validation with Windows virtualenv Python in UTF-8 mode and `pytest.main -xq --tb=short --show-capture=no -p no:cacheprovider --basetemp <temporary-directory>/suite tests` passed 501 and skipped 62. Starlette emitted one httpx deprecation warning. All three benchmark help commands, `pip check` and local file links in 36 Markdown files passed. PostgreSQL, live providers and the frontend were outside this run.

## Previous checkpoints

**2026-12-22** Windows, `refactor/repository-cleanup`. Completed the seven-phase package cleanup. Four Python files remain directly under `app/` and nine packages hold the domain code. Dashboard and WhatsApp entry points are unchanged. Update external utility callers to use `scripts.simulations.*`, `scripts.database.*` and `app.persistence.postgres_migrations`. See [architecture](docs/knowledge-base/architecture.md).

Focused offline runs passed for WhatsApp (131), utilities (29), business/AI/dialogue (178), booking/persistence/access (153), telemetry (19) and cleanup (69). These runs overlap. Final Windows virtualenv Python with UTF-8 and `pytest.main` using `-xq --tb=short --show-capture=no -p no:cacheprovider --basetemp <temporary-directory>/suite tests` passed 497, skipped 62 and emitted one Starlette/httpx deprecation warning. The configured PostgreSQL startup check failed with an OperationalError. Isolated startup with temporary SQLite passed. PostgreSQL and live integrations remain unverified.

**2026-12-22** Windows, `refactor/repository-cleanup`. Moved intent parsing, slot handling and appointment decisions into `app/dialogue/` and HTTP routes and schemas into `app/api/`. Offline pytest via `.venv/Scripts/python.exe -X utf8` with `-xq -p no:cacheprovider --tb=short --show-capture=no` and isolated temporary directories passed 497 and skipped 62 across two runs (access, booking, turn plan and MVP tests, then the remaining suite). Starlette emitted an httpx deprecation warning. Live providers and PostgreSQL were not tested.

**2026-12-21** Windows, `refactor/repository-cleanup`. Restarted the WhatsApp runtime on localhost port 8001 with compact catalog handling. One guarded inbound requeue cleared the blocked conversation. Both pending messages completed with one processing attempt each and one delivered send each. No incomplete inbound rows remained at verification. Billing was not measured. Offline `.venv/Scripts/python.exe -X utf8 -m pytest -q -p no:cacheprovider --tb=short --basetemp .venv/john-compact-full1 --show-capture=no` passed 497, skipped 62, one Starlette deprecation warning.

## Earlier catalog validation

**2026-12-21** Branch `refactor/repository-cleanup`, Windows. Verified both launchers and rejected missing profiles. Read-only Supabase check rendered all 24 saved services in WhatsApp format. Offline `.venv/Scripts/python.exe -X utf8 -m pytest -q -p no:cacheprovider --tb=short --basetemp .venv/john-offline-2112 --show-capture=no` passed 496, skipped 62, one deprecation warning. No database writes to Supabase or live delivery. Restart both services after confirming shop and queue selection.

**2026-12-18 - `refactor/repository-cleanup` - Windows**

The [Next.js dashboard](frontend/README.md) is the sole web client for single-shop and tenant paths. FastAPI and the separate WhatsApp webhook and worker share the Python conversation engine, scheduling rules and PostgreSQL persistence. See the [migration checklist](docs/knowledge-base/next-dashboard.md) for schema 7, service restarts and pending hosted verification.

Local verification on Windows passed 547 Python tests with `pytest --postgres` against disposable PostgreSQL and SQLite. Eight live Ollama tests were skipped. Frontend lint, type checking and production build passed. Playwright with Chrome and separately started production Next.js and FastAPI fixture servers passed 21 cases with three desktop-only cases skipped on mobile. Hosted Supabase authentication, live Meta delivery and deployment remain unverified.

[Previous cleanup and offline baseline](docs/workspace/00/HANDOFF.md#repository-cleanup)

[Intended-shop sign-off](docs/PILOT_ONBOARDING.md#intended-shop-sign-off) remains the next product gate. Hosted approval from earlier evaluations was exhausted. Cloud deployment and broader SaaS work remain deferred.

Earlier results are maintained with [WhatsApp stabilization](docs/knowledge-base/technical-stabilization.md), [pilot evidence](docs/PILOT_ONBOARDING.md), [AI evaluation](docs/knowledge-base/ai-evaluation.md) and the [roadmap](ROADMAP.md).
