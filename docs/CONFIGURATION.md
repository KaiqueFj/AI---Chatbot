# Local configuration

## Single-shop saved profile (2026-12-21)

Set `BARBER_POSTGRES_DSN` and `BARBER_POSTGRES_SCHEMA` in the shared root `.env` for the dashboard and WhatsApp. Use a restricted role for the intended shop, leave `DB_PATH` and `BARBER_TENANTS_PATH` unset, and select `barber` or an existing `barber_tenant_<slug>` schema (hyphens become underscores). An explicit schema requires an existing saved profile with a business name. Without this setting the default remains `barber` with file or demo fallback.

Verify the phone number belongs to that shop before restarting. The selected schema also scopes bookings, conversations, WhatsApp queues and replay records. Nothing is copied between schemas. Check outstanding deliveries before switching. Restart both processes after a profile edit or schema change and verify the active revision in the dashboard.

Configure opening hours, services, storage, and access for AtendeFlow. See [local development](LOCAL_DEVELOPMENT.md) to start the app and run tests.

## Private web deployment

Run FastAPI on loopback port 8000 with the intended migrated PostgreSQL database. Keep WhatsApp on its separate listener and configure both Python processes for the same single shop. SQLite is available for offline demos. In `frontend/` run `npm ci`, `npm run build`, then `npm run start` on the same host. Check FastAPI at `/api/health`, then verify login, agenda and chat at `http://127.0.0.1:3000/`. See [frontend setup](../frontend/README.md).

Set server-only `ATENDEFLOW_BACKEND_URL` in the Next.js environment for a different HTTP loopback port. It defaults to `http://127.0.0.1:8000`. Use the same-origin [dashboard proxy](knowledge-base/dashboard-api.md). No cross-origin browser access to FastAPI is required. Keep both private ports out of the webhook tunnel. Public dashboard hosting and remote proxy targets are unsupported.

## Hosted TurnPlan provider

Set `AI_MODE=openai`, `AI_MODEL=gpt-6.2-sol`, and `OPENAI_API_KEY` in the local environment to select the hosted evaluation candidate. Use fictional customer data for evaluation. The planner uses Chat Completions with strict Structured Outputs and marks absent action arguments as `null`. The existing TurnPlan validators still enforce argument semantics and action combinations. GPT-6.2 requests use standard processing, low reasoning effort, and a limit of 768 completion tokens including reasoning. Each provider call has a 45-second SDK timeout and zero SDK retries. Select `AI_MODE=ollama` for local development.

## Business hours and booking rules

The default schedule is Monday through Saturday, 09:00–20:00, with a start time every 30 minutes and a 60-day booking horizon. To change it, save a UTF-8 JSON file and set `BUSINESS_SCHEDULE_PATH=./business-schedule.json` in `.env`, then restart the server. Relative paths start at the directory you launch Uvicorn from.

```json
{
  "weekdays": [1, 2, 3, 4, 5],
  "opens_at": "10:00",
  "closes_at": "19:30",
  "slot_minutes": 15,
  "booking_horizon_days": 30
}
```

Weekdays run from Monday (0) to Sunday (6). All listed days use the same hours in São Paulo time. Slots start at opening, and the full service must fit before or at closing. The booking horizon includes its last day. Set it to 0 to accept bookings for today only. Omitted fields use the defaults. A missing or invalid configured file prevents startup.

The chat, local agenda, booking, and rescheduling use the configured hours. Existing appointments keep their stored time, duration, and price when the file changes. Pending bookings and reschedules are checked against the current schedule before confirmation.

## Services and professionals

Save a UTF-8 JSON file such as `data/business-catalog.json`, set `BUSINESS_CATALOG_PATH=./data/business-catalog.json` in `.env`, and restart the server. The file replaces the demo catalog. A missing or invalid configured file prevents startup.

```json
{
  "services": {
    "hidratacao": {
      "name": "Hidratação capilar",
      "aliases": ["hidratar o cabelo"],
      "price": 75,
      "minutes": 60
    }
  },
  "professionals": ["Júlia Nunes", "Caio"]
}
```

Use stable lowercase service IDs. Prices use whole reais and durations use whole minutes. In chat, customers can name a configured service or use one of its optional aliases. The current database identifies professionals by name, ignoring case and accents for availability and overlaps. Keep each professional's name stable while they have appointments. A different name identifies a different professional.

A pending booking keeps the price and duration shown in its confirmation prompt, even if the catalog changes before the customer replies. Confirmation uses the current schedule, checks for overlaps using the quoted duration, and requires an active service and professional. Pending drafts created before quotes were stored need a fresh proposal. Existing appointments keep their stored price and duration and can still be rescheduled when their service is removed from the catalog.

### Business details and FAQs

A catalog can also set `business_name`, `address`, and `faqs`. The single-business app and simulator use the configured name. A tenant manifest still supplies its own display name.

Each FAQ has a `questions` list and an `answer` string. Add the phrasings customers are likely to use. Matching ignores case, accents, extra spaces, and trailing punctuation. Phrases must be unique across the catalog. In Ollama mode, the model interprets the turn and FAQ answers are supplied as validated business facts; ordinary matching does not bypass planning.

Keep group class times and memberships in FAQs if customers only need information. Use `services` for appointments the booking engine can actually reserve. See the [fictional martial arts gym](../examples/martial_arts_gym/catalog.json) and [local walkthrough](LOCAL_DEVELOPMENT.md#try-a-fictional-martial-arts-gym).

### Receptionist voice

The optional `voice` object in each catalog controls the Brazilian Portuguese wording used in the browser chat and local WhatsApp conversation. Use the [sample voice catalog](../examples/barbershop_voice/catalog.json) as a starting point. Set only the fields you want to change. Text fields are trimmed and limited to 240 characters.

| Fields | What they control |
| --- | --- |
| `greeting`, `fallback` | The browser welcome, standalone greetings in chat, the first WhatsApp response, and the reply when the assistant cannot identify a supported request. |
| `ask_service`, `ask_day`, `ask_professional`, `ask_slot`, `no_availability` | The main booking questions. The engine adds current services and professional options where needed. |
| `booking_proposal`, `reschedule_proposal`, `cancellation_proposal` | A short question before the backend’s recap and fixed instruction to reply **sim**. |
| `booking_success`, `reschedule_success`, `cancellation_success` | The wording of a successful operation. The backend sends these messages after it commits the appointment change. |
| `focused_information` | Set to `true` to answer clear price and opening-hours questions directly. The schedule supplies day-specific answers, and the catalog supplies prices and durations. |

Keep the wording brief and use one question per prompt. Put actual prices, dates, and policy facts in the catalog and schedule. In Ollama mode, one bounded structured planning call interprets each ordinary natural-language turn. Validated plan actions are resolved through allowlisted business operations; customer identity, authorization, database access, proposal confirmation, and writes remain in the application. Responses still use deterministic configured copy or existing defaults. Invalid or ambiguous plans receive clarification rather than an appointment listing.

### Fictional Barbearia Ponto Certo profile

The [catalog](../examples/barbershop_profile/catalog.json) and [schedule](../examples/barbershop_profile/schedule.json) are independently loadable. The catalog answers duration questions from the configured services and explains how to request a booking change. It flags unconfirmed payment, walk-in, holiday, cancellation fee, deposit, late arrival, and children's service information. The [review notes](../examples/barbershop_profile/policies_to_review.json) are kept outside the app configuration. An explicit human handoff request creates a local ticket without promising a human response.

For a single-business run, point `BUSINESS_CATALOG_PATH` and `BUSINESS_SCHEDULE_PATH` to the two files. For an existing tenant manifest, point its `catalog_path` and `schedule_path` to the corresponding files. Use one set per business. A tenant’s manifest supplies that tenant’s display name.

Service starts follow the 30-minute grid. Design de sobrancelha occupies 15 actual minutes, so a 09:30 appointment ends at 09:45 and 10:00 is the next grid start. The engine checks overlaps for both the professional and customer using actual durations.

Package aliases take priority over individual names inside the same phrase. Independent alternatives such as **corte ou barba** require the customer to pick one. For an informational FAQ, use an `answer` or a supported configuration source. Use `"source": "hours"` for opening hours and `"source": "duration", "service": "corte"` for a configured service’s duration. Booking, confirmation, cancellation, and handoff requests still go through the conversation engine.

The schedule currently uses one opening window across the selected weekdays and a common catalog and prices for all professionals. Holiday exceptions, professional breaks, staff-specific services and prices, deposits, and custom cancellation cutoffs belong in the review notes until supported and approved.

For recognized questions about holiday hours and cancellation fees, the assistant says the policy is unconfirmed unless a matching catalog FAQ supplies an answer. A FAQ provides information to the customer. It does not change the booking schedule or apply a fee.

## Database schema

Before upgrading, stop the API and WhatsApp workers and back up the database. Version 7 initially leaves the profile table empty. Single-shop runtimes validate their configured files on startup and use the saved profile when present. Saving from the authenticated dashboard changes the database revision. Restart **both** Python processes together to activate it. Existing files remain required when configured. Use a matching database backup with the previous release for rollback. Keep production credentials out of frontend variables.

The local app applies versioned SQLite migrations on startup. The baseline adopts existing unversioned MVP databases and creates any missing feature tables while preserving existing records. Migration statements and the version update commit together. Startup rejects schema versions newer than the application supports. Migration definitions are in `app/persistence/migrations.py`.

### Optional PostgreSQL backend

SQLite is the default. To run against a disposable PostgreSQL 17 database, start the test service from PowerShell. If you already have a disposable local PostgreSQL container, use its connection string and skip the Compose command.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-postgres.txt
$env:BARBER_POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
docker compose -f compose.postgres-test.yml up -d --wait
$env:BARBER_POSTGRES_MIGRATION_DSN = "postgresql://barber_test:${env:BARBER_POSTGRES_PASSWORD}@127.0.0.1:55432/barber_test"
.\.venv\Scripts\python.exe -m app.persistence.postgres_migrations
.\.venv\Scripts\python.exe -m scripts.database.postgres_roles
```

Compose binds to loopback. Its database uses temporary storage and loses its contents when the container stops. If port 55432 is already in use, set `BARBER_POSTGRES_PORT` and use the same port in the connection string. The migration command creates or updates the dedicated `barber` schema. The role command prompts for a password and provisions the `barber_app` login, including access to its required tables and identity sequences. Run it once per database.

Configure `BARBER_POSTGRES_DSN` in the Git-ignored `.env` with the `barber_app` login before starting Uvicorn. Keep the migration credential in a separate operator shell. PostgreSQL startup checks the schema version and stops if the schema is missing or incompatible. For an existing runtime login, apply the migration and refresh its grants from the operator shell before starting this release. The refresh keeps the existing password.

```powershell
.\.venv\Scripts\python.exe -m app.persistence.postgres_migrations
.\.venv\Scripts\python.exe -m scripts.database.postgres_roles --refresh-grants
```

For a tenant schema, pass the same `--tenant <slug>` to both commands. Schema version 7 adds the singleton business profile and its revision. The runtime needs SELECT, INSERT and UPDATE on this table. Version 6 added the durable pause marker to handoff tickets. Version 5 added the confirmation button ID to the WhatsApp outbox. Earlier queued replies keep their text payloads. Stop the WhatsApp service before migrating or transferring either queue, refresh the restricted runtime grants, and restart the service and dashboard on the same schema. Protect backups containing unresolved message content and delivery identifiers. For the private recovery panel, configure the dashboard with the same `BARBER_WHATSAPP_PHONE_NUMBER_ID` as the single-shop service and enable its existing administrative authentication.

```powershell
$env:BARBER_TEST_POSTGRES_DSN = $env:BARBER_POSTGRES_MIGRATION_DSN
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --postgres tests/postgres/test_postgres_migrations.py tests/postgres/test_postgres_app.py tests/postgres/test_postgres_runtime.py
```

Keep connection strings out of Git. The integration tests require a disposable loopback database with a test administrator that can create roles and schemas. They create temporary schemas and restricted app logins. PostgreSQL keeps appointment times as São Paulo wall-clock values. A transaction-scoped lock serializes app writes while provider inference runs outside the transaction. Keep appointment writers behind the app so they follow its overlap checks. Switching backends starts with the data already in the selected database.

### Import a SQLite backup into PostgreSQL

Stop the app before taking a SQLite backup so the backup captures the intended cutover state. Use a PostgreSQL target whose `barber` schema has no application rows. With `BARBER_POSTGRES_MIGRATION_DSN` set for that target, run:

```powershell
.\.venv\Scripts\python.exe -m scripts.database.import_sqlite .\data\appointments-backup.db
```

The importer opens the backup read-only and copies appointments, drafts, request receipts, handoffs, transcripts and available WhatsApp queue records. Both SQLite import and PostgreSQL transfer preserve the saved business profile and revision from schema 7. Earlier schemas have no profile row, so retain the shop configuration files for initial startup. It verifies row counts and advances generated IDs before committing. A failed data import rolls back the copied rows and ID updates. The initialized schema may remain. Transcript expiry still applies on application startup. Keep the SQLite backup until you've checked the PostgreSQL results. A disposable Compose database is suitable for rehearsals and loses its data when stopped.

Before switching the app to the new database, set `BARBER_POSTGRES_DSN` to the target runtime connection and compare the imported data with the same SQLite backup while both databases are idle:

```powershell
.\.venv\Scripts\python.exe -m scripts.database.import_sqlite .\data\appointments-backup.db --verify
```

The verifier reads both databases without making changes. It reports row counts and whether the contents match for each table. A mismatch returns exit code 1, even when both databases have the same number of rows. Run it before app startup can expire old transcripts or create new records.

The live import and verification tests run with `--postgres tests/postgres/test_postgres_import.py`.

### Rehearse PostgreSQL data transfer

Run the synthetic PostgreSQL-to-Supabase rehearsal from the project folder:

```powershell
.\.venv\Scripts\python.exe -m scripts.database.postgres_rehearsal
```

The source uses `BARBER_POSTGRES_DSN` from `data/postgres-local.env`. Start the local PostgreSQL container first. The destination uses `BARBER_SUPABASE_DEV_DSN` from `data/supabase-dev.env` and verifies its TLS certificate with `data/supabase-dev-ca.crt`. These are the same Git-ignored files used for the local cutover and the Supabase setup.

The command creates two temporary schemas, generates fresh synthetic data, compares the copied contents of the application tables, and checks that a copied request receipt can replay and a copied pending quote can be confirmed. It removes the temporary schemas when it finishes. The active local and hosted `barber` schemas stay outside the rehearsal. The output contains table counts and test statuses.

Use `--local-only` to run the same rehearsal between two temporary schemas on the local server. Use `--source-config` to select a different Git-ignored loopback connection file. The live transfer tests run with `--postgres tests/postgres/test_postgres_transfer.py`.

## Local admin access

To protect the local dashboard, generate a token and store it as `BARBER_ADMIN_TOKEN` in your Git-ignored `.env`. Use this command to generate a URL-safe token:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

Restart the app and use **Acesso administrativo** to unlock the agenda and handoff queue. The dashboard keeps the token in page memory and locks again when you sign out or reload. When configured, the token protects the global appointment list, weekly summary, handoff endpoints, and `/metrics`. API clients send it as `Authorization: Bearer <token>` from loopback. Chat and customer history remain available through the browser session.

The appointment list and metrics require a loopback connection and a loopback request hostname in every admin mode. When a request includes an Origin header, it must match the server origin. Keep this app bound to loopback and use fictional data. Individual sign-in, verified customer identity, and tenant isolation are separate roadmap items.

### Individual admin sign-in with Supabase Auth

For a local smoke test, create a fictional admin account in the Supabase dev project's Authentication → Users page and copy its user UUID. Use the dev project's HTTPS URL and publishable key from its Connect dialog. [Supabase Auth and API keys](https://supabase.com/docs/guides/getting-started/api-keys)

Add these settings to the local, Git-ignored `.env` and restart the app:

```dotenv
BARBER_ADMIN_AUTH_MODE=supabase
BARBER_SUPABASE_AUTH_URL=https://PROJECT_REF.supabase.co
BARBER_SUPABASE_AUTH_KEY=sb_publishable_YOUR_KEY
BARBER_ADMIN_USER_IDS=SUPABASE_AUTH_USER_UUID
```

Open **Acesso administrativo** and sign in with that account's email and password. Separate multiple allowed UUIDs with commas. Every protected request verifies the user's token with Supabase Auth and checks the UUID allowlist. The page holds the access token in memory until sign-out, expiry, or reload. Provider outages deny protected admin requests. Customer sign-in is independently configurable.

### Customer sign-in with Supabase Auth

To try verified customer identity on loopback, enable **Confirm email** in the Supabase dev project's Email provider and use two fictional accounts with confirmed email addresses and passwords. Add `BARBER_CUSTOMER_AUTH_MODE=supabase` to the Git-ignored `.env` alongside the existing `BARBER_SUPABASE_AUTH_URL` and `BARBER_SUPABASE_AUTH_KEY`, then restart. Customer sign-in also requires a configured admin token or Supabase admin allowlist to protect the global dashboard. [Supabase Auth configuration](https://supabase.com/docs/guides/auth/general-configuration)

Open the chat and sign in under **Acesse seu atendimento**. Make a booking with the first customer, sign out, then sign in as the second customer and check that **Meus horários** is empty. Sign back in as the first customer and verify the appointment is still there. Use **Histórico da conversa** to repeat the isolation check if transcript storage is enabled. The same flow applies to each configured `/t/<slug>/` URL.

The server verifies the bearer token with Supabase before every protected customer request and uses the confirmed account UUID to scope drafts, appointments, receipts and conversation history. The browser holds the token in page memory and clears it on sign-out or reload. Supabase controls the access token's expiry. Existing browser-session records stay under their original identity. Leave `BARBER_CUSTOMER_AUTH_MODE` unset for the existing demo flow.

A verified customer can use each tenant that grants them access. Each tenant stores their appointments and history separately. See [invite-only customer access](#invite-only-customer-access) to restrict access to named customers. The [hosted pilot onboarding plan](PILOT_ONBOARDING.md) describes the remaining account setup and rollout work.

## Local tenant isolation

Tenant mode serves each configured business at its own `/t/<slug>/` URL. Each business uses a dedicated PostgreSQL schema, a restricted database login, and its own Supabase Auth admin UUID allowlist. The app rejects elevated database roles and roles with access to another configured tenant's schema.

Run the migration and role setup with `BARBER_POSTGRES_MIGRATION_DSN` set for the local PostgreSQL administrator. Repeat for each tenant slug:

```powershell
.\.venv\Scripts\python.exe -m app.persistence.postgres_migrations --tenant oficina-a
.\.venv\Scripts\python.exe -m scripts.database.postgres_roles --tenant oficina-a
```

For `oficina-a`, these commands create the `barber_tenant_oficina_a` schema and the `barber_tenant_oficina_a_app` login. Put that login's connection string in a Git-ignored `.env` setting such as `BARBER_TENANT_OFICINA_A_DSN`. Give each tenant a separate login and connection setting.

Save a manifest such as `data/tenants.json`:

```json
{
  "oficina-a": {
    "name": "Barbearia A",
    "database_env": "BARBER_TENANT_OFICINA_A_DSN",
    "admin_user_ids": ["11111111-1111-4111-8111-111111111111"]
  },
  "oficina-b": {
    "name": "Barbearia B",
    "database_env": "BARBER_TENANT_OFICINA_B_DSN",
    "admin_user_ids": ["22222222-2222-4222-8222-222222222222"]
  }
}
```

Set `BARBER_TENANTS_PATH=./data/tenants.json` alongside the existing Supabase Auth URL, publishable key, and mode. Use each business's real dev Auth UUID in its own list. Optional `schedule_path` and `catalog_path` entries resolve from the manifest directory and use the same JSON formats described above. Restart and open `http://127.0.0.1:3000/t/oficina-a` or the corresponding URL for your tenant.

Keep `ATENDEFLOW_BACKEND_URL` at the FastAPI origin without a path. Next.js forwards the validated tenant prefix to FastAPI. Tenant profile configuration remains file-based. Tenant mode serves application API routes only beneath configured tenant mounts. The existing single-business database stays available through the normal root app when you run without a tenant manifest. The browser keeps separate chat session IDs for different mounts. Keep this setup on loopback and use synthetic records.

### Invite-only customer access

Set `BARBER_CUSTOMER_AUTH_MODE=supabase` in the app environment and add a separate `customer_user_ids` array to each tenant entry you want to restrict. Use the verified Supabase account UUIDs of customers invited to that shop. The following line belongs inside a tenant entry.

```json
"customer_user_ids": ["33333333-3333-4333-8333-333333333333"]
```

An empty array denies all customer access while preserving the tenant's admin access. An omitted field keeps legacy local behavior, so include the field for each shop you intend to make invite-only. The app rejects a manifest with this field when customer Supabase Auth is disabled. Admin and customer grants are independent.

Apply grant changes with an app restart. To revoke the last customer grant, leave `customer_user_ids` set to an empty array. After restart, that account's existing token can no longer access that shop's customer APIs. Its appointments and history stay in the database. Keep the manifest private.
