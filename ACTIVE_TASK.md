# Active task

**Milestone `hosted-single-shop-admin` · Complete for the private loopback dashboard backed by Supabase dev**

## Objective and scope

Rehearse private hosted admin access for one fictional barbershop using the existing dashboard, loopback boundary, and Supabase dev allowlist. This is the [single-shop admin item](ROADMAP.md#4-saas-foundation). The browser stays private and the host uses synthetic records.

## Acceptance and validation

1. Verify that the designated staging database has the schema required by this checkout. Identify the private browser access path and designated allowlisted and non-allowlisted Supabase dev accounts. Establish a safe way to access the dedicated test records before opening the rehearsal.
2. From the private browser path, sign in as the allowlisted admin and open the agenda and handoff queue. On the same target, verify that an unauthenticated session and a verified account outside the admin allowlist are denied protected data. Verify that sign-out or an invalid session denies subsequent requests. Keep the dashboard listener private and preserve the loopback and same-origin boundary.
3. Verify the operator can see the intended fictional shop and test records. Record outcomes by check and environment, keeping account details and credentials out of evidence. Close the roadmap item only after the hosted checks pass.

## Context, limits, and progress

- Use [pilot onboarding](docs/PILOT_ONBOARDING.md#rehearsal), [admin configuration](docs/CONFIGURATION.md#individual-admin-sign-in-with-supabase-auth), and [admin access tests](tests/test_admin_access.py). Keep the existing single-shop access model. Customer signup, multi-shop rehearsal, and Live Meta delivery are separate tasks.
- On December 7, 2026, the Windows local preflight passed **93 tests** using disposable SQLite and mocked Supabase. It covered loopback and same-origin enforcement, allowlisting, token revalidation, and provider failure handling.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -p no:cacheprovider --basetemp=.venv/hosted-admin-preflight tests/test_admin_access.py tests/test_supabase_admin_auth.py --tb=short -rs
```

- On December 7, 2026, the documented Supabase dev session-pooler connection succeeded with hostname-verified TLS. A read-only transaction returned `1` for `SELECT 1`, found the appointment relation and migration metadata, and reported the `barber` schema at version 1. This checkout requires version 4. The test used the documented administrative database connection and checked schema metadata without reading appointment records.
- On December 7, 2026, the authorized [upgrade](docs/CONFIGURATION.md#optional-postgresql-backend) applied migrations 2 through 4. Preflight found no application rows, runtime connections, or application write locks. A schema-scoped PostgreSQL 17 archive passed catalog inspection before the change. Postflight verified versions 1 through 4, all 26 expected table privileges and six sequence grants for the existing runtime role, and denied schema creation and appointment deletion. A backup restore and a direct runtime login were outside this check.
- On December 8, 2026, read-only Supabase MCP SQL confirmed migration versions 1 through 4, restricted login attributes, schema usage without creation, all 26 expected table privileges with no extra privileges among the seven checked per table, and all six required sequence usage grants. The agenda and handoff tables were empty. These catalog checks leave direct runtime authentication, app startup, and browser access pending.
- The existing `.env` has Supabase admin auth and an allowlist configured for the MCP project. The documented loopback startup timed out because its application DSN points to local PostgreSQL. A loopback preview with process-only demo and disposable SQLite overrides returned HTTP 200 for the frontend and health check and HTTP 401 for unauthenticated admin access, appointments, and handoffs. This verifies local serving and unauthenticated access only.
- The user approved switching development to Supabase without transferring local PostgreSQL data and rotating the Supabase dev `barber_app` password. The rotation updated the ignored local environment. A read-only login through the session pooler verified TLS, the restricted role, and schema version 4. A separate Supabase MCP check confirmed schema version 4, restricted schema access, and the agenda and handoff read grants.
- The dashboard started on the private loopback address `http://127.0.0.1:8002` against Supabase dev. Port 8000 was already in use. The frontend and health check returned HTTP 200. Signed-out admin, agenda, and handoff requests returned HTTP 401, as did agenda and handoff requests with an invalid bearer token.
- The Windows Chrome rehearsal used that loopback dashboard as the private browser target. The allowlisted dev admin signed in and saw the intended fictional shop, its confirmed test appointment, and its open handoff. The deterministic demo conversation created the appointment after an explicit confirmation and opened the handoff. Supabase MCP confirmed both records persisted.
- Both verified non-admin accounts signed in successfully as customers and received HTTP 403 from the agenda and handoff endpoints using their customer sessions. Both were denied by the browser admin form. Browser sign-out hid the dashboard, cleared the appointment and handoff views, and subsequent signed-out requests returned HTTP 401.
- The rehearsal used a Windows loopback application process and hosted Supabase dev for persistence and Auth. Deployment to a separate application host and public ingress are outside this validation.
- **Checkpoint** All private single-shop rehearsal checks passed. The fictional appointment and handoff remain in Supabase dev for operator inspection.
