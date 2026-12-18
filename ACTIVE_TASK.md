# Active task

## Professional selection · 2026-12-16

Targeted stabilization on `feature/conversation-reliability` covers choosing an offered time and professional, asking about uncertain spellings and maintaining explicit confirmation. Keep inference advisory, recheck availability and preserve proposal binding. No agent split, schema changes or live delivery. [Validation and remaining limitations](docs/knowledge-base/conversational-intelligence.md)

## Conversational interpretation and replies · 2026-12-15

Local evaluation complete with a **partial pass** on `feature/conversation-reliability`. Improve grounded Brazilian Portuguese replies without changing booking protections, Supabase or delivery. All three location regressions and all 50 signed journeys passed with Ollama 3B. Raw plans missed 98% validity and p95 exceeded 15 seconds. Keep customer use on hold pending model and latency validation. [Evidence, commands and test limits](docs/knowledge-base/conversational-intelligence.md)

## Windows launcher

Completed on 2026-12-15. Both online commands now use the root `.env`. The focused suite below passed 58 tests with six skips after provider selection changes (five PostgreSQL cases and live Ollama). All three modes were checked without live inference. Read-only checks confirmed the same restricted connection and unchanged appointment count. Restart the launcher to apply the login settings. Root npm scripts supervise the existing processes in one terminal.

- `npm run dev:whatsapp` requires the same restricted development database and Supabase admin login as the development dashboard. The explicit test channel shares the dashboard AI_MODE from the root .env and can resume pending replies for the configured number after confirmation. The default development webhook still requires synthetic settings and mocked Meta.
- `python -m pytest -q -rs tests/test_dev_launcher.py tests/test_supabase_development.py tests/test_whatsapp_runtime.py tests/test_whatsapp_http.py tests/test_supabase_admin_auth.py` passed 50 tests and skipped five PostgreSQL cases and one live Ollama case. `python -m pytest --postgres -q tests/test_supabase_development.py` passed all six cases on disposable PostgreSQL 17, including signed booking, authenticated agenda visibility, restart and duplicate replay. Both runs reported the Starlette TestClient deprecation warning.
- Both launcher environments selected the same hosted development DSN. Read-only checks verified the restricted role, schema and saved profile. `npm run dev:whatsapp -- --check` validated local settings and detected the existing listeners on 8000 and 3000. No hosted test booking, live delivery or public tunnel was attempted.

- Follow-up on 2026-12-15. Restored automatic selection of the isolated PostgreSQL profile for FastAPI. `npm run dev -- --check` passed. The restricted role and schema checks passed in read-only transactions. Normal startup includes history expiry, which a read-only transaction rejected. With only that cleanup mocked, FastAPI TestClient returned HTTP 200 for `/api/business`. Full interactive startup against hosted development was not tested.
- `python -m pytest -q -rs tests/test_dev_launcher.py tests/test_whatsapp_runtime.py tests/test_whatsapp_http.py tests/test_supabase_development.py` passed 27 checks. Four local PostgreSQL checks and one live Ollama check were skipped.
- Both npm commands with `-- --check` detected occupied Windows ports and left existing processes intact. The channel profile passed local format checks.
- An isolated offline smoke test used ports 18562 and 13562 with a disposable frontend copy. FastAPI and the Next.js proxy returned the same Studio profile and an empty agenda. The first page request exceeded 90 seconds. The retry returned HTTP 200 and both test ports were released after a simulated interrupt.
- `python -m pytest -q -rs tests/test_dev_launcher.py tests/test_whatsapp_runtime.py tests/test_whatsapp_http.py` passed 25 checks and skipped one opt-in live Ollama check. Channel startup and tunnel output were tested with doubles. No public tunnel or live Meta delivery was tested in this change.

## Dashboard review

**Independent Next.js dashboard · Studio John Moraes**

Implementation and local acceptance completed on 2026-12-09. Human review is pending before legacy retirement.

The dashboard runs from `frontend/` and uses the existing FastAPI browser API through a same-origin loopback proxy. FastAPI continues to serve the original dashboard at its root. Preserve both entrypoints and the current Windows WhatsApp callback through human review.

The production build, lint, TypeScript check and Windows Chrome acceptance passed against disposable SQLite. The reference comparison covered both dashboards at 1440×960 and 390×844. The five legacy calendar tests also passed. Live Meta, staging and hosted inference were outside local acceptance.

[Verification and parity checklist](docs/knowledge-base/next-dashboard.md) · [Startup and rollback](frontend/README.md) · [API contract](docs/knowledge-base/dashboard-api.md)

## Supabase development integration

The local Next.js app uses the same authenticated FastAPI API with PostgreSQL-backed profile settings. The isolated `studio-john-moraes-dev` startup path requires a dedicated database login and Supabase admin authentication. The scoped seed inserts the Studio John Moraes profile and three fictional appointments. The synthetic WhatsApp runtime reads the same saved profile with demo inference and mocked Meta transport.

Read-only checks on 2026-12-09 confirmed hostname-verified TLS, stable PostgreSQL sessions across transactions, prepared statements and session advisory locks through Supabase's session pooler. The shared `barber` schema is at migration 4 and contains existing records. The approved isolated schema was provisioned at migration 7 with a dedicated restricted login. The first seed inserted the Studio profile and three fictional appointments. A second seed added nothing. Standalone FastAPI served the Studio profile and returned 401 for unauthenticated profile, administrator and appointment access.

Production-mode Next.js and standalone FastAPI passed a Chrome run against disposable PostgreSQL with a restricted runtime login and mocked Supabase Auth. The API rejected unauthenticated requests. The calendar showed seeded appointments, the overview matched stored weekly counts and prices, and a price update from the dashboard persisted after restarting FastAPI. After restarting FastAPI against hosted development, both local apps served the same seeded configuration and the Next.js proxy still returned 401 for private endpoints. A read-only query confirmed profile revision 1, two confirmed appointments worth BRL 160 and one cancelled appointment.

The backend regression suite (`python -m pytest -q -p no:cacheprovider --postgres tests`) passed 588 tests with 8 skips against disposable databases.

The focused development and WhatsApp suite passed 31 tests with one skip on disposable databases. The operator WhatsApp rehearsal also passed against hosted development. It rejected the unsigned event, deduplicated the signed replay and persisted a single delivery through mocked Meta using profile revision 1.

Hosted dashboard verification in Brave passed Supabase admin sign-in after removing an inherited `BARBER_ADMIN_USER_IDS` from the backend terminal. Agenda showed two appointments on December 10 and one on December 11. The overview matched the hosted records with two confirmed on Thursday, one cancelled on Friday and BRL 160 in confirmed appointment value. The authenticated hosted dashboard saved Corte de franja at BRL 36 (previously BRL 35). A read-only SQL query confirmed revision 2 and the new price in the isolated schema. A fresh FastAPI process using the hosted development configuration returned BRL 36 from the business API and returned 401 for unauthenticated profile access. After the operator restarted Uvicorn, the new process and the live Next.js dashboard proxy both returned BRL 36 from the business API. Supabase development acceptance is complete.

[Supabase setup, verification and rollback](docs/CONFIGURATION.md#isolated-supabase-development-database)

## Original dashboard baseline

**Private business dashboard redesign · Studio John Moraes**

Completed locally on 2026-12-09. Awaiting human review.

The authenticated dashboard opens in Agenda and gives the operator separate views for weekly indicators, conversations and human takeover, business settings and catalog, assistant customization, and technical administration. The calendar supports day, week and month views, date navigation, professional filtering, and read-only appointment details. The light and dark palettes use the browser preference until the operator selects a theme.

The dashboard uses the existing authenticated APIs and profile editor. The overview measures the current Monday–Sunday week in São Paulo by appointment start and stored status. Scheduled value sums the stored price of confirmed appointments. Payments are outside the dashboard's scope. Appointment writes continue through the existing confirmation and booking operations.

### Dashboard verification

- Windows Chrome at 1440×960 and 390×844, against disposable SQLite on loopback, verified navigation, date and view controls, professional filters, appointment details, profile edits and reload persistence, and handoff actions. The local WhatsApp fixture verified pause and resume without a delivery worker. The dashboard rejected an invalid token and the unauthenticated appointments API returned 401. Mobile checks also covered dark-theme persistence and page width.
- Compared **Visão geral** against the authenticated database summary for the same week. The fixture had 10 confirmed appointments, 2 cancelled appointments and R$ 650,00 of scheduled value. A booking outside the week was excluded. Editing a service price did not change the stored booking value.
- `node --test tests/test_calendar.mjs` passed 5 tests. JavaScript module syntax checks passed. The offline profile, handoff and admin auth suite passed 36 tests under Windows Python 3.14 with demo mode and dotenv loading disabled.
- Six screenshots are attached to the local review in Codex, covering the desktop agenda, appointment details, overview and paused takeover, plus mobile week and dark month views. No hosted inference or live Meta sends were used.

[Operator guide](docs/LOCAL_DEVELOPMENT.md#browse-the-appointment-calendar) · [Accepted business management baseline](#accepted-business-management-and-customization)

## Accepted business management and customization

Implemented and verified locally on 2026-12-09 within five focused iterations. The operator accepted this milestone before the dashboard redesign.

The owner can edit business details, services, prices, durations, professionals, shared hours, FAQs, policy replies and assistant messages in the authenticated local dashboard. Seed the fictional Studio John Moraes from the existing examples. Save into single-shop SQLite and apply the same snapshot to the dashboard and WhatsApp service after both restart.

The owner walkthrough found that the private dashboard could operate bookings and display the current catalog. Routine edits required opening the profile JSON and finding the correct service, hours, FAQ or message sections. The editor brings those settings together with server validation and a restart notice. Studio uses one shared schedule for the team. Policy entries supply approved replies and do not change booking, payment or cancellation rules.

Acceptance covers an owner save and reopen in the browser, rejected invalid and unauthorized requests, restart with updated facts in signed replay, preserved appointments and customer isolation, explicit confirmation, and a controlled replay of the frozen 50 journeys. The prior signed acceptance is approved. Preserve Ollama for local development and OpenAI as the hosted candidate.

Use at most five focused iterations, disposable SQLite and mocked Meta. Keep hosted spend at $0. Stop for human review on completion or an execution boundary. Live Meta, cloud deployment, billing and multi-tenancy are outside this checkpoint.

[Owner workflow](docs/LOCAL_DEVELOPMENT.md#edit-the-local-business-profile) · [Approved conversational baseline](docs/knowledge-base/ai-evaluation.md#comprehensive-signed-acceptance)

## Verification

- On 2026-12-09, played the Studio owner in the Windows browser on loopback. Opened the editor after admin unlock, changed the business name and haircut price, added a policy reply, reopened the saved profile and checked the restart notice. Locking the dashboard hid the editor.
- Focused offline profile and migration checks passed 16 tests. They covered authorization, rejected invalid edits, conflicting revisions, preservation of active bookings, and blocking booking or reschedule writes from a stale runtime.
- After the final address compatibility repair, the profile, existing catalog and signed WhatsApp checks passed together (24 tests).
- The signed Studio replay passed with mocked Meta and disposable SQLite. Both services picked up the same saved revision after restart. WhatsApp replied with the updated greeting, address, price, duration, staff, hours, FAQ and policy. An older proposal, a reply from another sender, and a bare confirmation each left the database empty. A reply from the original sender bound to the current proposal wrote one appointment with the updated price and duration.
- The final Windows Python 3.14 offline run passed 528 tests with 63 skips. It included `pytest tests --evaluation-suite comprehensive --evaluation-report local-business-profile-v5` with demo mode and dotenv loading disabled. The controlled receipt in `data/evaluation/local-business-profile-v5.json` records 50/50 frozen journeys across 172 turns, zero failures and zero inference requests. All seven fixture hashes matched. JavaScript module syntax and `git diff --check` passed. Hosted spend was $0 and signed delivery used mocked Meta.
- Model observations are recorded separately. [AI evaluation notes](docs/knowledge-base/ai-evaluation.md#local-business-profile-milestone-observations)
