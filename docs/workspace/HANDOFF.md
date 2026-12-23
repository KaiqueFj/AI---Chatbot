# Workstream handoffs

These are historical checks. Use the [task registry](TASKS.md) for current assignments and [current state](../../CURRENT_STATE.md) for blockers. Record new evidence under the relevant workstream.

## 00

**Project Control**

### Repository cleanup

December 18, 2026 - `refactor/repository-cleanup` - Windows - baseline `a10022a`

The source tree grew from 151 to 156 files and 26 to 28 directories, counting parent directories below the root and excluding generated or private files. The [provider](../../app/ai/provider.py) consolidates the classifier and planner transport. The shared agent retains routing and confirmation. Moved 11 WhatsApp and six PostgreSQL modules under their respective test directories. Shared fixtures replace cross-test imports. No test or migration was dropped.

The launcher still consumes workstream briefs and handoffs. Benchmarks still exercise the legacy classifier. Retain both. At that checkpoint FastAPI still served the dashboard. The follow-up recovered the [Next.js project](../../frontend/README.md) from `8940927`. See [migration notes](../knowledge-base/next-dashboard.md).

- Windows virtual environment, synthetic data and disposable SQLite. Root discovery initially failed on ten private data directories. `python -X utf8 -m pytest -q -p no:cacheprovider` with a fresh temporary base passed 481 tests with 60 skips both with an explicit `tests/` baseline and from root after configuring discovery. Both runs emitted the same Starlette TestClient deprecation warning. The focused planner, MVP, observability and intelligence run passed 90 with one skip.
- `node --test tests/test_calendar.mjs` passed all three before and after. Python compilation, app imports, JavaScript syntax, `pip check`, Compose configuration and local documentation links passed. TestClient served the dashboard, assets, health and appointment list on disposable SQLite. Offline tests exercised signed WhatsApp startup and replay with mocked transport.
- The Docker Desktop Linux engine was unavailable. PostgreSQL integration, live providers, Meta and deployment remain unverified in this pass. Next product gate is [intended-shop approval](../PILOT_ONBOARDING.md#intended-shop-sign-off).

### Technical stabilization

The December 8 investigation correlated handset symptoms against read-only staging receipts and delivery metadata. The operator accepted stabilization and reported successful handset revalidation. The follow-on pass extracted temporal parsing, narrowed the named-price shortcut and reduced the salon request estimate by 246 units. Intended-shop sign-off is next. [Incident evidence and maintainability results](../knowledge-base/technical-stabilization.md)

### PC WhatsApp provider

The operator verified the next-appointment lookup on the test handset. Fixed two rescheduling phrases from the handset rehearsal: the explicit appointment number with a destination in one turn and a standalone destination after selecting the booking. The TurnPlan suite passed 46 tests with one skip, including both sequences, confirmation and duplicate replay. Reloaded the PC WhatsApp worker with the existing callback. On December 8, the handset confirmed the move with the same booking ID, showed the rescheduled booking in the cancellation proposal, accepted the Confirmar button, and returned no future confirmed bookings on the final lookup. These results come from the handset transcript. Replay evidence is from the local regression.

The initial next-appointment question received a clarification. The exact standalone query now uses the existing sender-scoped lookup and returns only the earliest future confirmed appointment. Four focused lookup and disclosure regressions passed before the handset verification above.

December 8, 2026. The PC WhatsApp worker now uses local Ollama with `qwen2.5:3b`. The existing callback and staging database were kept. The planner allows 12,000 request bytes for Ollama and retains the 6,000-byte hosted limit. The worker startup and local listener were verified. `tests/conversation/test_turn_plan.py` passed 42 tests with one skip.

A disposable SQLite replay with the salon catalog initially returned morning slots for an afternoon request. The booking parser now applies morning, afternoon and evening bounds to requests without explicit clock times. The focused regression passed and a fresh Ollama replay offered only 12:00, 12:30 and 13:00 for the reported Friday request. Reloaded the PC WhatsApp worker on port 8001. Live delivery of the corrected answer awaits a fresh test message.

### PC-stage queue reliability batch

Full Windows offline regression at `63c17f2` passed 473 tests with 60 skips. The run used `python -X utf8 -m pytest -q -p no:cacheprovider --tb=short`. It emitted one Starlette TestClient deprecation warning. The PC runtime and live integrations were outside this test run.

December 8, 2026 · `feature/conversation-reliability`. Workstream 01 implemented the private outbound backlog summary. Workstream 04 identified the legacy held-reply scope gap and supplied the fix for Workstream 00 to integrate. Both views scope results to the configured WhatsApp number. With no valid configured number, the legacy endpoint returns an empty result. Outbound metrics distinguish submissions awaiting acceptance, accepted replies and held replies. The PC runtime, callback and live data were untouched.

The local regression passed 21 tests with nine opt-in skips across `test_whatsapp_held_review.py`, `test_whatsapp_delivery_lifecycle.py` and `test_whatsapp_runtime.py`. Node syntax and disposable SQLite backlog checks passed. PostgreSQL opt-in coverage and live staging verification remain pending for this batch.

### PC salon catalog rehearsal

December 8, 2026. The operator supplied an intended salon catalog. It validates with 24 services, four professionals and 57 FAQs after expanding the alias and FAQ bounds. Regression fixtures use the fictional catalog. A demo WhatsApp simulator on disposable SQLite verified a configured price and duration, explicit confirmation, one persisted booking, and duplicate-message suppression. The full Windows offline suite passed 473 tests with 60 skips.

The operator confirmed Tuesday through Saturday, 09:00–19:00 São Paulo time. The schedule uses the existing 30-minute start grid and 60-day horizon. Preserve the existing callback and review existing appointments and pending proposals before changing the live set of service IDs and professionals.

Clean salon staging runs on Windows with a shared, ignored SQLite store and deterministic demo mode. The previous Quick Tunnel hostname failed to resolve. A replacement tunnel is running at `https://concentrate-peace-consumers-flooring.trycloudflare.com/webhooks/whatsapp`. After replacing the stale listener on port 8001, the public signed empty probe returned HTTP 200. The operator confirmed the salon reply on the test handset, and SQLite showed two completed inbound messages, two outbox rows and zero appointments. Previous stores were preserved. The next handset check is one explicit booking confirmation and one matching appointment in the private dashboard.

### Intended-shop pilot approval

December 8, 2026 · `feature/conversation-reliability`. The existing policy review now includes a [sign-off checklist](../PILOT_ONBOARDING.md#intended-shop-sign-off) for customer wording and rules, operator coverage and access, and records and recovery. The [registry](TASKS.md) records the external dependency. Resume when the user identifies the intended shop and its approver. Record their decisions privately and verify any required changes before live onboarding. PC staging continues with the fictional profile.

2026-12-08 · `feature/conversation-reliability`

### Operator takeover

The private handoff queue can pause a WhatsApp conversation and explicitly resume it. The pause survives restart, invalidates the current proposal and retires pending work for the configured shop and sender. The operator communicates outside the dashboard. The milestone is committed locally as `b50d694`. The checkout also contains uncommitted [voice-note changes](HANDOFF.md#whatsapp-voice-notes).

#### Operator takeover verification

- Reproduced the original defect on disposable SQLite using signed fictional messages. Opening a handoff still let the next message queue an automated reply.
- Three focused Windows tests passed. The signed journey covered SQLite and restricted PostgreSQL, admin and origin checks, shop and sender isolation, conflicts during an active send, revocation of an active inbox claim, retirement of queued work, restart, replay deduplication and one fresh booking. The existing PostgreSQL browser handoff also passed.
- The offline suite with disposable PostgreSQL ran 531 cases. It passed 523, skipped 7 opt-in checks and found one lease test that expected concurrent sends after expiry. The updated test passed separately and verifies lease reclamation after the active sender exits and releases the lock. Application code was identical across the two runs.
- `node --check app/static/app.js` and `git diff --check` passed. Handset verification remains pending.

### Pilot readiness

On December 8, 2026, the [fictional shop recovery rehearsal](../PILOT_ONBOARDING.md#fictional-shop-recovery-results) restored one confirmed booking and the operator pause from disposable SQLite. Signed replay was deduplicated and automation replied once to a fresh price question after resume. The WhatsApp, business-profile and FAQ suite passed 144 tests and skipped 24.

The [test-phone regression passed](HANDOFF.md#live-handset-follow-up), including operator pause and resume. Hosted staging recovery and intended shop approval of policies, access, coverage and retention remain release gates. Use mock shop policy for the staging rehearsal. Use the Windows PC and disposable loopback PostgreSQL. Keep Supabase and the existing Meta callback unchanged. The original callback and its tunnel history are recorded in the [ingress handoff](HANDOFF.md#04). Any migration to a stable hostname requires separate user authorization and a coordinated Meta update. See the [registry](TASKS.md).

PC staging preflight passed both operator takeover cases on disposable SQLite and loopback PostgreSQL 17 (2 passed, 16 deselected). The temporary PostgreSQL container was removed. The PostgreSQL transfer and rehearsal suites passed all 8 tests on a separate disposable loopback PostgreSQL 17 instance. The container was removed. The full recovery sequence with public ingress and signed Meta delivery remains blocked by the fixed callback.

Workstream 03 completed the integrated PostgreSQL recovery with mocked Meta and reported 42 passing checks. Workstream 04 completed the ingress and dashboard review. Project Control cross-checked the recovery evidence against acceptance criteria and ran 25 passing tests in test_whatsapp_http.py and test_supabase_admin_auth.py. Live ingress remains blocked by the fixed callback. There is no independent ready task in the registry.

The user authorized one callback replacement. The new Quick Tunnel callback is https://doing-eddie-iowa-gateway.trycloudflare.com/webhooks/whatsapp. Public challenge returned 200, unsigned POST 403, and the private handoff route 404. Leave the tunnel and fictional-shop runtime running. Await the user's Meta save before testing handset delivery.

The user confirmed saving the replacement callback in Meta. A signed empty notification reached the public endpoint and returned HTTP 200. The disposable SQLite database had zero inbox rows, outbox rows and appointments before and after. The Quick Tunnel and runtime remain running. The designated handset then sent one text message. The inbox completed it on the first attempt, and the outbox recorded one reply on the first attempt with no failure. Meta marked that reply read. There were zero appointments. The unchanged public callback still rejected unsigned requests with HTTP 403. The runtime and tunnel remain running.

Live route isolation passed on the current hostname. Root, docs, OpenAPI, metrics, appointments, handoffs, takeover and the trailing-slash webhook returned 404. PUT on the webhook returned 405 and unsigned POST returned 403. The tunnel and runtime stayed running. An ingress switch on a stable hostname is still needed for the close and reopen rehearsal.

The user accepted the PC staging foundation and deferred public ingress close and reopen to future hosting. The milestone is complete for local staging. Keep the running callback. Intended-shop approval remains a real-customer pilot gate.

### Local Ollama follow-up

The [conversation regression](HANDOFF.md#local-ollama-conversation-regression) is complete. The approved PC staging and local reliability assignments are closed in the registry.

## 01

**WhatsApp Integration**

### PC-stage queue reliability batch for WhatsApp

The outbound count and oldest age are visible in the private operations summary. Accepted and held replies have separate counts. [Combined local verification](HANDOFF.md#pc-stage-queue-reliability-batch)

### PC WhatsApp queue age

Completed December 8, 2026 on `feature/conversation-reliability`. The existing private queue summary shows the elapsed wait of the oldest pending inbound message for the configured number and omits it when the queue drains. The age comes from local acceptance time. No customer identifiers or content are included. The webhook surface and recovery behavior were preserved.

`python -X utf8 -m pytest -q -p no:cacheprovider tests/whatsapp/test_whatsapp_delivery_lifecycle.py tests/whatsapp/test_whatsapp_runtime.py --tb=short` passed 17 tests with eight opt-in skips. The recovery regression checked a known 95-second backlog, admin authorization, redaction, ordered recovery and an empty queue afterward. `node --check app/static/app.js` passed. The running PC staging process and its integrations were untouched.

### Signed WhatsApp with local Ollama

Completed December 8, 2026 on `feature/conversation-reliability`. Signed Meta-format messages entered the normal inbox and outbox workers. The regression used a fictional shop, mocked Graph API and disposable SQLite. Both variants verified catalog and opening hours, offered slots, ordinal selection, confirmation bound to the delivered proposal and one persisted appointment. After restart, the repeated confirmation produced no new reply or booking, and the next message listed the original appointment.

- `python -X utf8 -m pytest -q -p no:cacheprovider --live-ollama tests/whatsapp/test_whatsapp_runtime.py -k configured_business --tb=short` passed both variants. Five calls reached loopback `qwen2.5:3b`. The greeting and explicit confirmation bypassed inference. The service assertion verifies configured service details in both variants and also preserves the Demo staff-list check.
- The scoped offline WhatsApp runtime, HTTP, inbox and outbox suite passed 27 tests with 12 skips before the final catalog assertion adjustment. The final focused run also passed the adjusted Demo case.
- The PC staging callback and live database were untouched. The next pilot gate is intended-shop approval before serving real customers. Ingress shutdown and reopening remain deferred to hosted staging.

### Meta test-phone regression

Started December 8, 2026 on `feature/conversation-reliability`. The rehearsal uses the fictional Barbearia Ponto Certo catalog, demo interpretation, local Whisper base, and fresh SQLite on Windows.

- The fresh temporary HTTPS callback echoed the disposable verification challenge with HTTP 200, rejected unsigned POSTs with HTTP 403, and returned HTTP 404 for the private appointments route. A second unsigned probe confirmed the route remained reachable while waiting for the handset.
- The WhatsApp, business-profile and FAQ suite passed 144 tests with 24 skips. The separate [fictional shop recovery rehearsal](../PILOT_ONBOARDING.md#fictional-shop-recovery-results) verified backup restore, replay, and operator pause and resume with mocked Meta.
- No Meta setup request or handset event reached either temporary callback. SQLite contained zero inbound messages, outbound replies and appointments. Live pricing, availability, audio, confirmation, operator actions and replay of the live click are pending.
- The temporary tunnel and runtime were stopped, port 8001 was closed, and the disposable token was removed. Resume by opening a fresh callback, saving it in the Meta test app with `messages` subscribed, and sending the first price and hours question from the designated phone.

#### Live handset follow-up

On December 8, 2026, a new callback passed the verification challenge, unsigned-request rejection, and private route checks. The designated phone received the configured haircut price and duration (R$ 45, 30 minutes) and Wednesday opening hours (Monday through Saturday, 09:00–20:00). Signed delivery events marked both replies as read. Both incoming text events completed on their first attempt and SQLite contained zero appointments at this point.

The availability reply listed 10:00, 10:30 and 11:00 with Pedro for Wednesday, December 9. The first Portuguese voice note completed on its first attempt, and the phone displayed the **Confirmar** button. SQLite still contained zero appointments. An intervening text cleared the pending proposal, so the booking check continued with a fresh voice note.

The earlier button was rejected without changing the database. Two further voice notes elicited a clarification and availability. A subsequent voice note produced a fresh 10:00 proposal, and tapping its **Confirmar** button saved exactly one confirmed haircut with Pedro for December 9 at 10:00–10:30, priced at R$ 45. Meta marked the confirmation as read. A signed reconstruction using the successful click's original Meta message ID was deduplicated on a SQLite snapshot, with zero new inbound work, replies or appointments.

The handset requested an attendant and received the queue acknowledgment. The private authenticated takeover route returned HTTP 204 and the queue showed the conversation paused. A new text reached the inbox with zero processing attempts and no outbound reply. The private resume route returned HTTP 204 and closed the ticket. A fresh beard-price question received one reply (R$ 35, 30 minutes), marked read by Meta. The final database had 13 inbound events, 12 replies marked read and the same one confirmed appointment.

The test-phone regression passed with demo interpretation and local Whisper. The runtime and tunnel were stopped, port 8001 was closed, and the one-time token was removed. The operator was asked to restore the previous Meta callback. Hosted staging recovery and intended-shop approval are tracked separately under pilot readiness.

### WhatsApp voice notes

`whatsapp-voice-notes` completed locally on 2026-12-08 in `feature/conversation-reliability` at `C:/dev/coding/barber-ai-mvp`.

- Whisper base on Windows transcribed synthetic Brazilian Portuguese Ogg/Opus audio. With mocked Meta and disposable SQLite, the runtime proposed the requested 10:00 slot, saved one appointment after a quoted text confirmation and rejected replay without a duplicate. Invalid Ogg was rejected locally.
- Mocked runtime tests verified that a transcribed “sim” could never confirm a proposal, including after signed delivery evidence. Tests covered duplicate callbacks, media host and size checks, and text fallback.
- The Windows offline suite passed 471 tests with 57 skips using `python -X utf8 -m pytest -xq -p no:cacheprovider --tb=short --basetemp <workspace-test-directory>`. Live voice-note delivery remains pending.

## 02

**Conversation Reliability**

2026-12-08 · `feature/conversation-reliability`

### Local Ollama conversation regression

`local-ollama-conversation-regression` is complete locally. In `app/agent.py`, an explicit date-only availability question retains the requested day when the planner cannot route it, and a standalone greeting uses the configured reply without inference. Both live browser journeys, the configured WhatsApp simulator and its quality and routing checks passed with loopback `qwen2.5:3b` and disposable SQLite. The scoped offline run passed 103 with 7 opt-in skips. [Evidence](../knowledge-base/ai-evaluation.md#local-ollama-conversation-regression)

## 03

**Testing and Quality**

### PostgreSQL pilot recovery rehearsal

December 8, 2026 · `whatsapp-pilot-readiness` · `feature/conversation-reliability` at `441b9f4` with Project Control's existing documentation edits.

- On Windows, the normal WhatsApp runtime and private operator dashboard used the fictional Barbearia Ponto Certo profile, demo interpretation, signed Meta-format webhooks, mocked Graph API, and disposable loopback PostgreSQL 17. Both application services used the restricted PostgreSQL runtime login.
- A signed text confirmation quoting the active proposal saved exactly one R$ 45 haircut with Pedro at 10:00 on June 4, 2030, in the fixed São Paulo test calendar. Operator takeover returned HTTP 204. A fresh price question completed with zero processing attempts and no new reply while paused.
- After shutting down the source runtime, `pg_dump -Fc -n barber` saved the shop schema. `pg_restore --exit-on-error --single-transaction` restored it into a separate empty database in the disposable container. Fresh runtime and dashboard instances against the restored database found the same booking and paused ticket.
- Replaying the signed confirmation with the original message ID left 4 inbox rows, 3 outbox rows, 3 delivery attempts and 1 appointment. A different message sent while still paused added only an inbox row. Resume returned HTTP 204, closed the ticket, and a fresh signed beard-price question produced exactly one mocked Meta reply, `Barba custa R$ 35 e leva 30 min.` The restored database ended with 6 inbox rows, 4 outbox rows, 4 delivery attempts and 1 appointment. The source database's counts stayed unchanged.
- Windows Python 3.14 ran the one-off recovery check alongside `test_whatsapp_runtime.py`, `test_whatsapp_inbox.py`, `test_postgres_runtime.py`, and `test_postgres_transfer.py` with `pytest --postgres`. All 42 checks passed with one Starlette TestClient deprecation warning. The disposable container, dump, and databases were removed. The rehearsal harness was temporary.
- This covers the offline recovery portion. Live ingress recovery is still blocked while the Meta callback is fixed. Intended-shop approval is a separate release gate. [Task registry](TASKS.md)

2026-12-08 · `whatsapp-business-customization` · `feature/conversation-reliability`

### Local WhatsApp rehearsal

The [runtime regression](../../tests/whatsapp/test_whatsapp_runtime.py) loads a fictional shop profile through the normal launcher. It posts signed Meta-format callbacks to the local webhook, runs the inbox and outbox workers, and checks the replies sent through a mocked Graph API transport. The test uses demo interpretation, disposable SQLite, and a fixed São Paulo calendar date.

- Verified the customized greeting, two services and their prices and durations, the Janaína and Ravi staff list, Tuesday closure and Wednesday hours of 14:15–16:00.
- For the 45-minute service with Janaína, the requested 14:45–16:00 window yielded exactly 14:45, 15:00 and 15:15. The customer chose the second option. SQLite stayed empty until the signed text confirmation linked to the current proposal.
- SQLite recorded one confirmed `corte_tesoura` with Janaína from 15:00 to 15:45 on 2030-06-05, priced at R$ 67. Replaying the same signed confirmation after restart produced no extra confirmation reply or appointment. The sender's subsequent appointment list returned the same booking.

### Checks

- The focused regression passed on Windows with Python 3.14.5 and pytest 9.2.0. It ran outside the sandbox so Windows asyncio could open its local socket pair.
- The related run passed 100 tests across the WhatsApp runtime, HTTP and conversation quality, catalog, schedule, barbershop profile and FAQ suites. Three Ollama cases and two PostgreSQL cases were skipped because their opt-in flags were omitted. Starlette emitted one TestClient deprecation warning.
- `git diff --check` passed. The rehearsal was added on top of `b50d694` in a checkout that also contains the pre-existing uncommitted voice-note changes.

## 04

**Security**

### PC-stage queue reliability batch for security

The legacy held-reply route now filters by the configured WhatsApp number and returns an empty result if it is unconfigured. [Combined local verification](HANDOFF.md#pc-stage-queue-reliability-batch)

`whatsapp-pilot-readiness` · December 8, 2026 · `feature/conversation-reliability`

### Findings

- The WhatsApp launcher binds to `127.0.0.1:8001` with forwarded-header parsing and access logging disabled. Its HTTP app registers only exact `GET` and `POST /webhooks/whatsapp`, with generated docs and slash redirects disabled. Both handlers require a loopback peer and request hostname. GET verifies the subscription token and challenge. POST validates HMAC-SHA256 over the original body before accepting a notification. The documented proxy forwards only those two methods on that path, sets the upstream loopback Host, preserves the verification query and signed POST, and omits query strings from access logs. The repository review established the application boundary and documented proxy requirements. Deployment conformance remains unverified for the fixed callback. [Runtime](../../app/whatsapp_runtime.py#L98) · [HTTP routes](../../app/whatsapp/http.py#L128) · [Signature validation](../../app/whatsapp/webhook.py#L143) · [Proxy instructions](../LOCAL_DEVELOPMENT.md#launch-the-whatsapp-service-for-a-meta-test)
- The dashboard runs on a separate loopback listener at `127.0.0.1:8000`. Protected routes enforce loopback peer and hostname, same-origin checks when `Origin` is present, and the configured admin authentication. The browser app also serves its root and static UI, and its local demo mode permits local admin access without a token. Staging requires an authenticated admin mode and keeps the whole dashboard listener outside public routing. [Dashboard setup](../LOCAL_DEVELOPMENT.md#run-on-windows-powershell) · [Route guards](../../app/main.py#L109) · [Token handling](../../app/auth/admin.py#L49)
- Earlier temporary ingress checks recorded a successful verification challenge, unsigned or invalid POST rejection, and HTTP 404 for private paths. The test handset received replies with signed status events. The separate private admin rehearsal recorded allowlisted access, HTTP 401 for missing or invalid tokens, HTTP 403 for non-admins, and a locked dashboard after sign-out. These checks were performed before the stopped-tunnel blocker. This review inspected code, existing test coverage, and recorded results offline. It ran no tests or live probes. [Temporary ingress evidence](../PILOT_ONBOARDING.md#live-meta-test-phone-rehearsal) · [Handset follow-up](HANDOFF.md#live-handset-follow-up) · [Private admin evidence](../PILOT_ONBOARDING.md#private-admin-rehearsal-results)

### Future close and reopen acceptance

1. Use the exact callback in the active contract, the designated Meta test number, and a disposable staging store. Before closing, establish an external baseline on that HTTPS hostname with valid TLS and no redirect. Verify the exact GET challenge returns HTTP 200 and echoes the challenge. Verify an unsigned or invalidly signed POST returns HTTP 403 without adding inbound or outbound work. Record one fictional booking and its operator pause in the private dashboard.
2. Close the public route. From outside the staging host, repeat the webhook GET and unsigned POST. Both must fail at ingress or receive an edge denial, with zero matching origin requests. An application-generated HTTP 403 confirms the origin is still reachable. After the isolated restore and runtime restart, repeat the closed-route check while the local origin is healthy. Before reopening, verify that the booking and pause survived and that confirmation replay leaves exactly one booking and adds no reply.
3. Reopen only exact GET and POST on the same callback. Verify the GET challenge and invalid POST outcomes again. Verify an unsupported method and a trailing-slash variant are denied without redirect. From outside the host, verify the root, documentation and schema, metrics, appointments, handoffs, and admin APIs are denied or absent, with no dashboard response or direct external dashboard listener. From the private loopback dashboard, verify the allowlisted operator can see the restored booking and paused ticket. Verify HTTP 401 without a valid session and HTTP 403 for a signed-in non-admin. Confirm that proxy logs omit the verification query and that evidence contains no secrets.
4. While the operator pause is active, verify a signed event from the designated test phone is acknowledged by the restored runtime and produces zero automated replies. Resume from the private dashboard and send a fresh message. Verify one outbound reply for that turn, signed delivery or read status for that reply, and the original single booking. Record closure and reopening times, external HTTP outcomes, origin evidence, persisted counts, and the recovery owner and backup. Follow the active contract for the order of operations. [Task registry](TASKS.md) · [Recovery runbook](../knowledge-base/runbooks.md#rehearse-single-shop-recovery)

## 05

**Deployment Readiness**

No deployment handoff recorded.
