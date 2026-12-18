---
status: current
category: architecture
last_updated: 2026-12-18
---

# Next.js migration checklist

Next.js serves chat and administration. FastAPI serves the API and no longer serves a dashboard at its root. Both chat and the separate WhatsApp service use Python conversation state, scheduling and persistence.

## Private rollout

1. Back up the database and stop writers. Follow the [PostgreSQL setup](../CONFIGURATION.md#optional-postgresql-backend) for each database. Apply schema 7 and refresh runtime grants before starting either Python service. The new single-row business profile stores validated settings and a revision. Existing file settings supply initial values.
2. Follow [private deployment](../CONFIGURATION.md#private-web-deployment) and [frontend setup](../../frontend/README.md). Check FastAPI health and business configuration before opening Next.js. Keep both listeners private. Only the separate WhatsApp callback belongs in a webhook tunnel.
3. Open `/` for one shop or `/t/<slug>` for a configured tenant on port 3000. The [same-origin proxy](dashboard-api.md) forwards only allowed routes to `/api/...` or `/t/<slug>/api/...` on the configured loopback backend. No CORS expansion is needed.
4. Sign in again after switching origins. Demo session identifiers are scoped by origin and shop. Moving from port 8000 to 3000 does not transfer local storage. These identifiers grant no administrative authority.
5. Where the backend advertises profile editing, verify the saved and active revisions. Reload after a stale edit (409). Restart both single-shop Python services after saving to activate changes. Review configured FAQ text for outdated facts. Confirm a fresh proposal after a profile change.

## Verification

Run the [browser suite](../../frontend/README.md) with fictional data. Check tenant isolation, denied access, explicit confirmation, replay, rescheduling, cancellation, agenda totals, handoff, held replies and profile editing. Calendar regressions live in [calendar.spec.ts](../../frontend/tests/calendar.spec.ts).

Run the [Python regressions](../LOCAL_DEVELOPMENT.md) including disposable PostgreSQL, migration and signed webhook tests. Browser fixtures use SQLite. Simulated authentication and WhatsApp delivery leave hosted sign-in, actual tenant grants and live delivery to be checked separately before rollout.
