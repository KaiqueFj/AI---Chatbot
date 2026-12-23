# 00 - Handoff

## Repository cleanup

December 18, 2026 - `refactor/repository-cleanup` - Windows - baseline `a10022a`

The source tree grew from 151 to 156 files and 26 to 28 directories, counting parent directories below the root and excluding generated or private files. The [provider](../../../app/ai/provider.py) consolidates the classifier and planner transport. The shared agent retains routing and confirmation. Moved 11 WhatsApp and six PostgreSQL modules under their respective test directories. Shared fixtures replace cross-test imports. No test or migration was dropped.

The launcher still consumes workstream briefs and handoffs. Benchmarks still exercise the legacy classifier. Retain both. At that checkpoint FastAPI still served the dashboard. The follow-up recovered the [Next.js project](../../../frontend/README.md) from `8940927`. See [migration notes](../../knowledge-base/next-dashboard.md).

- Windows virtual environment, synthetic data and disposable SQLite. Root discovery initially failed on ten private data directories. `python -X utf8 -m pytest -q -p no:cacheprovider` with a fresh temporary base passed 481 tests with 60 skips both with an explicit `tests/` baseline and from root after configuring discovery. Both runs emitted the same Starlette TestClient deprecation warning. The focused planner, MVP, observability and intelligence run passed 90 with one skip.
- `node --test tests/test_calendar.mjs` passed all three before and after. Python compilation, app imports, JavaScript syntax, `pip check`, Compose configuration and local documentation links passed. TestClient served the dashboard, assets, health and appointment list on disposable SQLite. Offline tests exercised signed WhatsApp startup and replay with mocked transport.
- The Docker Desktop Linux engine was unavailable. PostgreSQL integration, live providers, Meta and deployment remain unverified in this pass. Next product gate is [intended-shop approval](../../PILOT_ONBOARDING.md#intended-shop-sign-off).

## Technical stabilization

The December 8 investigation correlated handset symptoms against read-only staging receipts and delivery metadata. The operator accepted stabilization and reported successful handset revalidation. The follow-on pass extracted temporal parsing, narrowed the named-price shortcut and reduced the salon request estimate by 246 units. Intended-shop sign-off is next. [Incident evidence and maintainability results](../../knowledge-base/technical-stabilization.md)

## PC WhatsApp provider

The operator verified the next-appointment lookup on the test handset. Fixed two rescheduling phrases from the handset rehearsal: the explicit appointment number with a destination in one turn and a standalone destination after selecting the booking. The TurnPlan suite passed 46 tests with one skip, including both sequences, confirmation and duplicate replay. Reloaded the PC WhatsApp worker with the existing callback. On December 8, the handset confirmed the move with the same booking ID, showed the rescheduled booking in the cancellation proposal, accepted the Confirmar button, and returned no future confirmed bookings on the final lookup. These results come from the handset transcript. Replay evidence is from the local regression.

The initial next-appointment question received a clarification. The exact standalone query now uses the existing sender-scoped lookup and returns only the earliest future confirmed appointment. Four focused lookup and disclosure regressions passed before the handset verification above.

December 8, 2026. The PC WhatsApp worker now uses local Ollama with `qwen2.5:3b`. The existing callback and staging database were kept. The planner allows 12,000 request bytes for Ollama and retains the 6,000-byte hosted limit. The worker startup and local listener were verified. `tests/conversation/test_turn_plan.py` passed 42 tests with one skip.

A disposable SQLite replay with the salon catalog initially returned morning slots for an afternoon request. The booking parser now applies morning, afternoon and evening bounds to requests without explicit clock times. The focused regression passed and a fresh Ollama replay offered only 12:00, 12:30 and 13:00 for the reported Friday request. Reloaded the PC WhatsApp worker on port 8001. Live delivery of the corrected answer awaits a fresh test message.

## PC-stage queue reliability batch

Full Windows offline regression at `63c17f2` passed 473 tests with 60 skips. The run used `python -X utf8 -m pytest -q -p no:cacheprovider --tb=short`. It emitted one Starlette TestClient deprecation warning. The PC runtime and live integrations were outside this test run.

December 8, 2026 · `feature/conversation-reliability`. Workstream 01 implemented the private outbound backlog summary. Workstream 04 identified the legacy held-reply scope gap and supplied the fix for Workstream 00 to integrate. Both views scope results to the configured WhatsApp number. With no valid configured number, the legacy endpoint returns an empty result. Outbound metrics distinguish submissions awaiting acceptance, accepted replies and held replies. The PC runtime, callback and live data were untouched.

The local regression passed 21 tests with nine opt-in skips across `test_whatsapp_held_review.py`, `test_whatsapp_delivery_lifecycle.py` and `test_whatsapp_runtime.py`. Node syntax and disposable SQLite backlog checks passed. PostgreSQL opt-in coverage and live staging verification remain pending for this batch.

## PC salon catalog rehearsal

December 8, 2026. The operator supplied an intended salon catalog. It validates with 24 services, four professionals and 57 FAQs after expanding the alias and FAQ bounds. Regression fixtures use the fictional catalog. A demo WhatsApp simulator on disposable SQLite verified a configured price and duration, explicit confirmation, one persisted booking, and duplicate-message suppression. The full Windows offline suite passed 473 tests with 60 skips.

The operator confirmed Tuesday through Saturday, 09:00–19:00 São Paulo time. The schedule uses the existing 30-minute start grid and 60-day horizon. Preserve the existing callback and review existing appointments and pending proposals before changing the live set of service IDs and professionals.

Clean salon staging runs on Windows with a shared, ignored SQLite store and deterministic demo mode. The previous Quick Tunnel hostname failed to resolve. A replacement tunnel is running at `https://concentrate-peace-consumers-flooring.trycloudflare.com/webhooks/whatsapp`. After replacing the stale listener on port 8001, the public signed empty probe returned HTTP 200. The operator confirmed the salon reply on the test handset, and SQLite showed two completed inbound messages, two outbox rows and zero appointments. Previous stores were preserved. The next handset check is one explicit booking confirmation and one matching appointment in the private dashboard.

## Intended-shop pilot approval

December 8, 2026 · `feature/conversation-reliability`. The existing policy review now includes a [sign-off checklist](../../PILOT_ONBOARDING.md#intended-shop-sign-off) for customer wording and rules, operator coverage and access, and records and recovery. The [registry](../TASKS.md) records the external dependency. Resume when the user identifies the intended shop and its approver. Record their decisions privately and verify any required changes before live onboarding. PC staging continues with the fictional profile.

2026-12-08 · `feature/conversation-reliability` · `C:/dev/coding/barber-ai-mvp`

## Operator takeover

The private handoff queue can pause a WhatsApp conversation and explicitly resume it. The pause survives restart, invalidates the current proposal and retires pending work for the configured shop and sender. The operator communicates outside the dashboard. The milestone is committed locally as `b50d694`. The checkout also contains uncommitted [voice-note changes](../01/HANDOFF.md#whatsapp-voice-notes).

### Operator takeover verification

- Reproduced the original defect on disposable SQLite using signed fictional messages. Opening a handoff still let the next message queue an automated reply.
- Three focused Windows tests passed. The signed journey covered SQLite and restricted PostgreSQL, admin and origin checks, shop and sender isolation, conflicts during an active send, revocation of an active inbox claim, retirement of queued work, restart, replay deduplication and one fresh booking. The existing PostgreSQL browser handoff also passed.
- The offline suite with disposable PostgreSQL ran 531 cases. It passed 523, skipped 7 opt-in checks and found one lease test that expected concurrent sends after expiry. The updated test passed separately and verifies lease reclamation after the active sender exits and releases the lock. Application code was identical across the two runs.
- `node --check app/static/app.js` and `git diff --check` passed. Handset verification remains pending.

## Pilot readiness

On December 8, 2026, the [fictional shop recovery rehearsal](../../PILOT_ONBOARDING.md#fictional-shop-recovery-results) restored one confirmed booking and the operator pause from disposable SQLite. Signed replay was deduplicated and automation replied once to a fresh price question after resume. The WhatsApp, business-profile and FAQ suite passed 144 tests and skipped 24.

The [test-phone regression passed](../01/HANDOFF.md#live-handset-follow-up), including operator pause and resume. Hosted staging recovery and intended shop approval of policies, access, coverage and retention remain release gates. Use mock shop policy for the staging rehearsal. Use the Windows PC and disposable loopback PostgreSQL. Keep Supabase and the existing Meta callback unchanged. The original callback and its tunnel history are recorded in the [ingress handoff](../04/HANDOFF.md). Any migration to a stable hostname requires separate user authorization and a coordinated Meta update. See the [registry](../TASKS.md).

PC staging preflight passed both operator takeover cases on disposable SQLite and loopback PostgreSQL 17 (2 passed, 16 deselected). The temporary PostgreSQL container was removed. The PostgreSQL transfer and rehearsal suites passed all 8 tests on a separate disposable loopback PostgreSQL 17 instance. The container was removed. The full recovery sequence with public ingress and signed Meta delivery remains blocked by the fixed callback.

Workstream 03 completed the integrated PostgreSQL recovery with mocked Meta and reported 42 passing checks. Workstream 04 completed the ingress and dashboard review. Project Control cross-checked the recovery evidence against acceptance criteria and ran 25 passing tests in test_whatsapp_http.py and test_supabase_admin_auth.py. Live ingress remains blocked by the fixed callback. There is no independent ready task in the registry.

The user authorized one callback replacement. The new Quick Tunnel callback is https://doing-eddie-iowa-gateway.trycloudflare.com/webhooks/whatsapp. Public challenge returned 200, unsigned POST 403, and the private handoff route 404. Leave the tunnel and fictional-shop runtime running. Await the user's Meta save before testing handset delivery.

The user confirmed saving the replacement callback in Meta. A signed empty notification reached the public endpoint and returned HTTP 200. The disposable SQLite database had zero inbox rows, outbox rows and appointments before and after. The Quick Tunnel and runtime remain running. The designated handset then sent one text message. The inbox completed it on the first attempt, and the outbox recorded one reply on the first attempt with no failure. Meta marked that reply read. There were zero appointments. The unchanged public callback still rejected unsigned requests with HTTP 403. The runtime and tunnel remain running.

Live route isolation passed on the current hostname. Root, docs, OpenAPI, metrics, appointments, handoffs, takeover and the trailing-slash webhook returned 404. PUT on the webhook returned 405 and unsigned POST returned 403. The tunnel and runtime stayed running. An ingress switch on a stable hostname is still needed for the close and reopen rehearsal.

The user accepted the PC staging foundation and deferred public ingress close and reopen to future hosting. The milestone is complete for local staging. Keep the running callback. Intended-shop approval remains a real-customer pilot gate.

## Local Ollama follow-up

The [conversation regression](../02/HANDOFF.md#local-ollama-conversation-regression) is complete. The approved PC staging and local reliability assignments are closed in the registry.
