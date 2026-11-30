# Barber AI — Local MVP

A Brazilian Portuguese appointment assistant with a WhatsApp-inspired local web chat and live demo business dashboard. No Meta account, WhatsApp API, or phone number is required. Uses FastAPI, SQLite and a browser frontend without a build step.

See the [project roadmap](ROADMAP.md) for verified milestones and planned work.

## Run on Windows (PowerShell)

Requires Python 3.11+, SQLite 3.35+ when using SQLite, and pip. Open the extracted project folder in your terminal.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open http://127.0.0.1:8000 (chat and agenda) or http://127.0.0.1:8000/docs (Swagger). Stop with Ctrl+C. No PowerShell execution policy change needed.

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

## Database schema

The local app applies versioned SQLite migrations on startup. The baseline adopts existing unversioned MVP databases and creates any missing feature tables while preserving existing records. Migration statements and the version update commit together. Startup rejects schema versions newer than the application supports. Migration definitions are in `app/migrations.py`.

### Optional PostgreSQL backend

SQLite is the default. To run against a disposable PostgreSQL 17 database, start the test service from PowerShell. If you already have a disposable local PostgreSQL container, use its connection string and skip the Compose command.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-postgres.txt
$env:BARBER_POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
docker compose -f compose.postgres-test.yml up -d --wait
$env:BARBER_POSTGRES_MIGRATION_DSN = "postgresql://barber_test:${env:BARBER_POSTGRES_PASSWORD}@127.0.0.1:55432/barber_test"
.\.venv\Scripts\python.exe -m app.postgres_migrations
.\.venv\Scripts\python.exe -m app.postgres_roles
```

Compose binds to loopback. Its database uses temporary storage and loses its contents when the container stops. If port 55432 is already in use, set `BARBER_POSTGRES_PORT` and use the same port in the connection string. The migration command creates or updates the dedicated `barber` schema. The role command prompts for a password and provisions the `barber_app` login, including access to its required tables and identity sequences. Run it once per database.

Configure `BARBER_POSTGRES_DSN` in the Git-ignored `.env` with the `barber_app` login before starting Uvicorn. Keep the migration credential in a separate operator shell. PostgreSQL startup checks the schema version and stops if the schema is missing or incompatible. Apply migrations with `python -m app.postgres_migrations` before starting a release that requires a new schema version.

```powershell
$env:BARBER_TEST_POSTGRES_DSN = $env:BARBER_POSTGRES_MIGRATION_DSN
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --postgres tests/test_postgres_migrations.py tests/test_postgres_app.py tests/test_postgres_runtime.py
```

Keep connection strings out of Git. The integration tests require a disposable loopback database with a test administrator that can create roles and schemas. They create temporary schemas and restricted app logins. PostgreSQL keeps appointment times as São Paulo wall-clock values. A transaction-scoped lock serializes app writes while provider inference runs outside the transaction. Keep appointment writers behind the app so they follow its overlap checks. Switching backends starts with the data already in the selected database.

### Import a SQLite backup into PostgreSQL

Stop the app before taking a SQLite backup so the backup captures the intended cutover state. Use a PostgreSQL target whose `barber` schema has no application rows. With `BARBER_POSTGRES_MIGRATION_DSN` set for that target, run:

```powershell
.\.venv\Scripts\python.exe -m app.import_sqlite .\data\appointments-backup.db
```

The importer opens the backup read-only and copies appointments, drafts, request receipts, handoffs, and transcript rows. It verifies row counts and advances generated IDs before committing. A failed data import rolls back the copied rows and ID updates. The initialized schema may remain. Transcript expiry still applies on application startup. Keep the SQLite backup until you've checked the PostgreSQL results. A disposable Compose database is suitable for rehearsals and loses its data when stopped.

Before switching the app to the new database, set `BARBER_POSTGRES_DSN` to the target runtime connection and compare the imported data with the same SQLite backup while both databases are idle:

```powershell
.\.venv\Scripts\python.exe -m app.import_sqlite .\data\appointments-backup.db --verify
```

The verifier reads both databases without making changes. It reports row counts and whether the contents match for each table. A mismatch returns exit code 1, even when both databases have the same number of rows. Run it before app startup can expire old transcripts or create new records.

The live import and verification tests run with `--postgres tests/test_postgres_import.py`.

### Rehearse PostgreSQL data transfer

Run the synthetic PostgreSQL-to-Supabase rehearsal from the project folder:

```powershell
.\.venv\Scripts\python.exe -m app.postgres_rehearsal
```

The source uses `BARBER_POSTGRES_DSN` from `data/postgres-local.env`. Start the local PostgreSQL container first. The destination uses `BARBER_SUPABASE_DEV_DSN` from `data/supabase-dev.env` and verifies its TLS certificate with `data/supabase-dev-ca.crt`. These are the same Git-ignored files used for the local cutover and the Supabase setup.

The command creates two temporary schemas, generates fresh synthetic data, compares the copied contents of all five application tables, and checks that a copied request receipt can replay and a copied pending quote can be confirmed. It removes the temporary schemas when it finishes. The active local and hosted `barber` schemas stay outside the rehearsal. The output contains table counts and test statuses.

Use `--local-only` to run the same rehearsal between two temporary schemas on the local server. Use `--source-config` to select a different Git-ignored loopback connection file. The live transfer tests run with `--postgres tests/test_postgres_transfer.py`.

## Local admin access

To protect the local dashboard, generate a token and store it as `BARBER_ADMIN_TOKEN` in your Git-ignored `.env`. Use this command to generate a URL-safe token:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

Restart the app and use **Acesso administrativo** to unlock the agenda and handoff queue. The dashboard keeps the token in page memory and locks again when you sign out or reload. When configured, the token protects the global appointment list, weekly summary, handoff endpoints, and `/metrics`. API clients send it as `Authorization: Bearer <token>` from loopback. Chat and customer history remain available through the browser session.

The existing local demo behavior applies when neither admin mode is configured. Keep this app bound to loopback and use fictional data. Individual sign-in, verified customer identity, and tenant isolation are separate roadmap items.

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

Pilot tenant membership, self-service onboarding and account recovery are future work. In this local mode a confirmed user in the configured Supabase project can use the customer chat of each tenant. Each tenant stores that user's appointments and history separately.

## Local tenant isolation

Tenant mode serves each configured business at its own `/t/<slug>/` URL. Each business uses a dedicated PostgreSQL schema, a restricted database login, and its own Supabase Auth admin UUID allowlist. The app rejects elevated database roles and roles with access to another configured tenant's schema.

Run the migration and role setup with `BARBER_POSTGRES_MIGRATION_DSN` set for the local PostgreSQL administrator. Repeat for each tenant slug:

```powershell
.\.venv\Scripts\python.exe -m app.postgres_migrations --tenant oficina-a
.\.venv\Scripts\python.exe -m app.postgres_roles --tenant oficina-a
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

Set `BARBER_TENANTS_PATH=./data/tenants.json` alongside the existing Supabase Auth URL, publishable key, and mode. Use each business's real dev Auth UUID in its own list. Optional `schedule_path` and `catalog_path` entries resolve from the manifest directory and use the same JSON formats described above. Restart and open `http://127.0.0.1:8000/t/oficina-a/` or the corresponding URL for your tenant.

Tenant mode serves application API routes only beneath configured tenant mounts. The existing single-business database stays available through the normal root app when you run without a tenant manifest. The browser keeps separate chat session IDs for different mounts. Keep the server on loopback and use synthetic records while customer identity is pending.

## Modes

- **demo** (default): deterministic Portuguese intent parser; no AI, no credentials, no API charges, works offline after installing dependencies.
- **ollama**: optional local LLM. Install Ollama from https://ollama.com/, run `ollama pull qwen2.5:3b`, then change `.env` to `AI_MODE=ollama`, `AI_MODEL=qwen2.5:3b`, `OLLAMA_BASE_URL=http://localhost:11434/v1`. Ensure Ollama is running, restart the FastAPI server. Model availability and speed depend on your machine; 3B is a modest starting point. No cloud inference in this mode.
- **openai**: optional cloud LLM. Set `AI_MODE=openai`, `AI_MODEL=gpt-4.1-mini` (or a compatible model available to your account), and `OPENAI_API_KEY` in `.env`, then restart. Separate API billing applies; Plus does not include API credits. Messages are sent to the selected provider. Use only fictional customer data for now.

AI modes use validated JSON intent extraction through a Chat Completions endpoint. Ollama receives the current message and a JSON schema for intent and service classification. The application resolves explicit dates, times, professionals and cancellation IDs, keeps booking context, and formats replies from the catalog and booking store. The LLM cannot write the database directly. The domain state machine validates and confirms every booking. The chat is intentionally structured; it is not yet an unrestricted general-purpose AI assistant. The offline suite uses scripted provider replies. The live Ollama check runs separately.

## Demo scenario

1. `Quais são os preços?`
2. `Quero cortar o cabelo amanhã depois das 18h` (if tomorrow is Sunday, choose another day).
3. `19h com Pedro` (choose a free time).
4. `sim` — the booking is written to SQLite and shown on the dashboard.
5. `Meus agendamentos` — see your bookings.
6. `Cancelar 1` (substitute your actual ID), then `sim`.

The sample business opens Monday–Saturday, 09:00–20:00, has two professionals and three services. Booking durations and overlap checks are enforced server-side; the same client cannot double-book themselves. Appointments and structured conversation drafts persist in `data/appointments.db` by default. The chat transcript is kept in the current page by default. The demo uses a browser session ID and has no identity verification.

### My appointments

Open **Meus horários** in the chat to view appointments linked to the signed-in account or to the current browser session in demo mode. The list shows confirmed and canceled appointments in creation order, newest first. Use **Carregar anteriores** to reach older appointments. You can still type `meus agendamentos` in the chat.

The history reads from the configured appointment store. In demo mode, changing browser profiles or clearing site data loses access to the original browser session. Continue to use only fictional customer data.

### Weekly agenda summary

The local agenda shows confirmed and canceled appointments and **Valor agendado** for the selected Monday–Sunday week in São Paulo. The totals use each appointment's scheduled start and current status. Scheduled value adds the stored prices of confirmed appointments in that week. Payment collection is outside this summary.

Navigate between weeks to compare totals. A reschedule moves the appointment to its new week, and a cancellation removes its price from the scheduled value.

### Optional conversation history

Set `CONVERSATION_HISTORY_ENABLED=1` in `.env` and restart to enable **Histórico da conversa** for local tests with fictional messages. The dialog shows the last 30 successful turns for the current browser session or signed-in customer, up to seven days old. Saved replies are capped at 4,000 characters. A replay with the same request ID does not create another turn. The transcript is separate from the messages on the current page and is never sent back to the model.

History is off by default. Disabling it stops new transcript writes and hides saved turns. Expired transcript rows are removed at startup or on the next successful history write. While the server is idle, expired rows may still exist on disk and are excluded from reads. This rule applies to transcript rows only. Appointment records, booking drafts, and request receipts retain their existing lifecycles.

### Follow up on availability

After the assistant lists availability, reply `a primeira opção`, `a segunda opção`, or `a terceira opção` to select that option's time and professional. If several professionals are offered at the same time, the order shown determines the ordinal. The assistant checks current SQLite availability before presenting the proposal. Send `sim` only after checking the proposed details.

- `esse horário não vai dar` asks for alternatives to the pending proposal.
- `tem algo mais cedo?` looks for times before the pending proposal or, if there is no proposal, before the first time on the current availability list. The assistant asks for a reference when it has neither.
- `qualquer barbeiro serve` lets the assistant select an available professional for a time you already gave. If you have given the service and day, it can also list available choices across professionals.
- `hj` means `hoje`. In AI modes, descriptions such as `aparar as pontas` and `aparar os pelos faciais` can match a haircut or beard trim when the model identifies the corresponding service.

These follow-ups apply to the active draft. Use the appointment number to cancel or reschedule an existing booking.

### Correct a draft or reuse a professional

These standalone phrases are handled locally.

- `tem horário hj?` asks about today in São Paulo. If the service is missing, the assistant asks which one you want.
- `queria dar um trato no cabelo` selects a haircut.
- `na verdade prefiro sexta` changes the day of the draft. `esquece, quero só a barba` changes its service. Both phrases clear the old time and any pending confirmation. Review the fresh availability and confirm only after the assistant presents a new proposal.

`com o mesmo da última vez` looks up the professional from the current session's most recent confirmed appointment whose scheduled end has passed. The elapsed appointment indicates its scheduled time only. The application keeps any service, date, and time already specified in the draft. It checks availability again and asks for confirmation if it can offer a new proposal. When no usable prior professional is available, the assistant asks you to choose a professional or time. The assistant asks for clarification if you say `o mesmo da última vez` without specifying what to repeat, or `com o mesmo barbeiro?` without saying whether you mean the current draft or the previous appointment.

The lookup runs in SQLite for the current session. Appointment history stays in SQLite. The history lookup is handled entirely by the application.

## Tests

Use PowerShell to run the offline suite.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

The suite uses synthetic customers and temporary SQLite databases, including the database initialized when FastAPI is imported. The Portuguese conversation tests exercise the HTTP API and provider-response validation with scripted model replies. They check the replies and persisted rows after corrections, ambiguous requests, malformed responses, and repeated confirmations.

Use Node.js to run the standalone calendar checks.

```powershell
node --test tests/test_calendar.mjs
```

To run the live conversation evaluation, start Ollama locally and make sure `qwen2.5:3b` is installed.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --live-ollama tests/test_live_ollama.py
```

The live test uses `http://127.0.0.1:11434/v1` and a fixed São Paulo calendar date. It checks where each model response comes from, confirms that an indirectly described service reaches the booking, and reads SQLite after booking and cancellation. When explicitly enabled, a provider or model failure fails the test.

## API / architecture

- `POST /api/chat` — `{ "session_id": "UUID", "message": "...", "request_id": "UUID" }`. The request ID is optional. In customer auth mode send `Authorization: Bearer <access_token>` and omit `session_id`.
- `POST /api/customer/sign-in` — exchange email and password for an access token when customer auth is enabled
- `POST /api/customer/appointments` and `POST /api/customer/conversation` — customer history. In customer auth mode send the bearer token and use an empty JSON object or include the optional `before_id` cursor for appointments.
- `GET /api/business` — catalog, active mode and customer sign-in requirement
- `GET /api/appointments` — local demo dashboard data
- `GET /api/handoffs` — pending local handoff requests
- `POST /api/handoffs/resolve` — close a request by `ticket_id`
- `GET /api/health` — health check
- `GET /metrics` — process-local Prometheus metrics

FastAPI resolves the customer identity before passing each browser message to the conversation layer. The conversation layer calls the agent and commits draft and appointment changes through the configured SQLite or PostgreSQL store. A future WhatsApp adapter will map sender identity to a verified internal customer and call the same conversation layer.

## Reschedule an appointment

Send `reagendar #1` with the appointment number from `meus agendamentos`. A request such as `preciso mudar meu horário de amanhã` starts the change when that date has exactly one future confirmed appointment in the current session. If there are several, the assistant asks which number to use.

Choose a new day and time. You can also name a different professional. Review the original and proposed slots, then reply `sim`. The update preserves the appointment number, service, price, and duration. SQLite checks ownership and both professional and customer overlaps when committing. The original slot remains booked if the proposed change fails. Reuse the same request ID when retrying a confirmation with an uncertain outcome.

## Browse the appointment calendar

**Agenda** opens on today in São Paulo. Use the arrows to move a week, select a day to see its confirmed and cancelled appointments, and use **Hoje** to return to the current date. The totals above the calendar still cover all confirmed appointments. Booking, rescheduling, and cancellation refresh the calendar without changing the selected day.

## Request human assistance

Send `quero falar com um atendente` or use **Falar com atendente**. The chat returns a ticket number once it has saved the request. The same session gets one open ticket at a time. A new ticket can be opened after the previous one is closed.

In the local dashboard, **Fila de atendimento** shows the ticket number and creation time. An operator can use **Encerrar** to remove the ticket from the pending queue. This demo registers and tracks requests locally. Operator notifications and replies are future work. The queue keeps a session ID internally for deduplication and shows only ticket number and time on the dashboard. Registering a handoff clears any active booking draft. Keep the queue on loopback with synthetic data.

## Conversation state and retries

SQLite stores the booking draft, pending proposal, and up to ten options from the most recent availability list by session ID. These structured details can survive an app restart when the same browser session and database are used. A new turn clears the saved list or replaces it with fresh options. A reset or provider failure clears the old options. If the list or proposal is no longer visible, ask for availability again or send `recomeçar` to clear the draft and start again. The server keeps no raw chat transcript.

For each new chat message, generate a new `request_id`. To retry a request with an uncertain outcome, reuse its session ID, request ID, and message. The server compares the message after trimming leading and trailing whitespace.

- A matching retry returns the original `reply` without running inference or applying another appointment change. The response reports the currently configured `mode`.
- Reusing a request ID in the same session with different text returns HTTP 409.
- Clients may omit the request ID. Unkeyed requests do not get replay protection.
- The web chat sends a request ID and retries the same request once if the network request fails. An HTTP error is shown in the chat.

A successful appointment change, draft update, and receipt for a keyed request commit in the same SQLite transaction. Receipts retain the SHA-256 digest of the trimmed message and the reply. The raw message and browser transcript are not retained. Receipts stay in the database until explicitly removed, and there is no automatic pruning.

Use one application worker for the local MVP. Requests in the same session run one at a time, and requests from other sessions can proceed while inference runs. Use the dashboard on loopback with synthetic data. Configure the local admin token or Supabase Auth to require administrative authorization.

## Local observability

The local start command disables Uvicorn access logs so the structured application events provide request diagnostics without logging raw URLs. [Log correlation, metrics, and benchmark commands](docs/OBSERVABILITY.md)

## Local validation

The audited Windows workspace is `C:\dev\coding\barber-ai-mvp`. The installed virtual environment used Python 3.14.5. `pip check` reported no broken requirements.

Use a separate SQLite path for manual conversations. The FastAPI module initializes its configured database at import time.

```powershell
$barberPriorDb = $env:DB_PATH
$env:DB_PATH = Join-Path ([System.IO.Path]::GetTempPath()) ("barber-audit-" + [guid]::NewGuid() + ".db")
try {
    .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
} finally {
    $env:DB_PATH = $barberPriorDb
}
```

With Ollama running, `Invoke-RestMethod http://localhost:11434/api/tags` lists local models. Verify `qwen2.5:3b` and check `GET /api/health` for the configured mode. Health only checks the application process. Submit an availability question such as `Tem horário amanhã depois das 18h?` to exercise the provider path. Explicit price questions and standalone catalog or opening-hours questions, such as `vocês abrem no sábado?`, use the local catalog directly. If Ollama is unreachable or its response fails validation, the chat returns HTTP 502. Confirmations are handled locally by the booking state machine.

The optional JSON catalog replaces the built-in demo services and professionals. Availability, customer-scoped bookings and cancellation status are read from SQLite. Availability excludes overlaps for the selected professional and the current customer. The final insert checks for overlaps with an atomic SQLite transaction. A new message invalidates a pending confirmation unless it explicitly confirms the proposal. Successful confirmations consume their proposal. When the original request ID is reused, the server replays its reply.

For a weekday such as **sexta**, the assistant selects the next matching calendar day, including today if it matches. It asks for clarification when multiple date references conflict or a spoken time such as **sete e meia** lacks a day period. Time parsing covers common phrases such as **sete e meia da noite**, and cancellation by date or time requires the customer to supply an appointment number.

The assistant uses heuristics for ambiguous language. Reminders and external handoff routing are planned in the [roadmap](ROADMAP.md).

The initial traced Ollama run used `qwen2.5:3b` over its local Chat Completions endpoint. A multi-turn booking, competing-slot rejection, appointment listing and cancellation all reached the expected SQLite state. Six provider calls took 4.9–10.4 seconds each in the final run. The price lookup and confirmations each completed in under 70 ms through the test client. The offline suite passed 19 tests with one Starlette TestClient deprecation warning. Ollama reported about 2.29 GiB of loaded model size and 0.49 GiB in VRAM. These are local observations with a small sample.
