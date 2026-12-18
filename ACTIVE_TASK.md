# Next.js migration and backend reconciliation

Local acceptance complete on December 18, 2026 on `refactor/repository-cleanup`.

Recovered Next.js and the required profile API and schema from `8940927`. Added tenant routing and retired the static dashboard after local browser checks. FastAPI remains authoritative for credentials, chat and bookings across channels. See the [rollout checks](docs/knowledge-base/next-dashboard.md). Local commits `c7ace06` and `817a891` capture the backend and frontend changes. See [current state](CURRENT_STATE.md) for the accepted validation results.

## Next objective

Prepare [intended-shop sign-off](docs/PILOT_ONBOARDING.md#intended-shop-sign-off) using fictional data. Verify hosted Supabase admin and customer access across tenants in an authorized staging environment before rollout. Live provider and Meta checks, database upgrades and deployment require separate approval.

[Previous cleanup](docs/workspace/00/HANDOFF.md#repository-cleanup) - [Task registry](docs/workspace/TASKS.md)
