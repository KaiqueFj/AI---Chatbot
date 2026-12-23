# Current state

**2026-12-23** Windows, refactor/repository-cleanup. The dashboard now groups agenda and settings components by feature. The Playwright fixture uses current Python modules and seeds appointments with professionals from the example catalog.

In `frontend/`, `npm run lint`, `npm run typecheck`, `npm run build` and `npm test` passed. Local Chrome ran 12 desktop and 9 mobile checks with 3 intentional mobile skips on disposable SQLite. Playwright needed manual shutdown of its two local servers after the checks. Live services were outside scope.

Shared [workstreams](docs/workspace/WORKSTREAMS.md) and [handoffs](docs/workspace/HANDOFF.md) replace the numbered folders. See [local development](docs/LOCAL_DEVELOPMENT.md#windows-terminal-workspace) for the launcher and [architecture](docs/knowledge-base/architecture.md#architecture-decision-records) for decisions.

Documentation checks passed for all 20 non-frontend Markdown files, including local links and section targets. PowerShell Open, Start (00 through 05) and Resume previews passed. Windows virtualenv Python ran pytest on tests/business/test_examples.py with four passes and one Starlette warning.

The preceding offline Python baseline passed 501 tests with 62 skips and one Starlette warning. PostgreSQL and live integrations were outside that run.

[Intended-shop sign-off](docs/PILOT_ONBOARDING.md#intended-shop-sign-off) remains the next product gate. Hosted approval from earlier evaluations was exhausted. Cloud deployment and broader SaaS work remain deferred.

Earlier results are maintained with [WhatsApp stabilization](docs/knowledge-base/technical-stabilization.md), [pilot evidence](docs/PILOT_ONBOARDING.md), [AI evaluation](docs/knowledge-base/ai-evaluation.md) and the [roadmap](ROADMAP.md).
