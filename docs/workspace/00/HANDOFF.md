# 00 - Handoff

## PC-stage queue reliability batch

December 8, 2026 · `feature/conversation-reliability`. Workstream 01 implemented the private outbound backlog summary. Workstream 04 identified the legacy held-reply scope gap and supplied the fix for Workstream 00 to integrate. Both views scope results to the configured WhatsApp number. With no valid configured number, the legacy endpoint returns an empty result. Outbound metrics distinguish submissions awaiting acceptance, accepted replies and held replies. The PC runtime, callback and live data were untouched.

The local regression passed 21 tests with nine opt-in skips across `test_whatsapp_held_review.py`, `test_whatsapp_delivery_lifecycle.py` and `test_whatsapp_runtime.py`. Node syntax and disposable SQLite backlog checks passed. PostgreSQL opt-in coverage and live staging verification remain pending for this batch.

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

The [test-phone regression passed](../01/HANDOFF.md#live-handset-follow-up), including operator pause and resume. Hosted staging recovery and intended shop approval of policies, access, coverage and retention remain release gates. Use mock shop policy for the staging rehearsal. Use the Windows PC and disposable loopback PostgreSQL. Keep Supabase and the existing Meta callback unchanged. Keep the exact callback recorded in the active contract. Its Cloudflare Quick Tunnel was stopped. Any migration to a stable hostname requires separate user authorization and a coordinated Meta update. See the [registry](../TASKS.md).

PC staging preflight passed both operator takeover cases on disposable SQLite and loopback PostgreSQL 17 (2 passed, 16 deselected). The temporary PostgreSQL container was removed. The PostgreSQL transfer and rehearsal suites passed all 8 tests on a separate disposable loopback PostgreSQL 17 instance. The container was removed. The full recovery sequence with public ingress and signed Meta delivery remains blocked by the fixed callback.

Workstream 03 completed the integrated PostgreSQL recovery with mocked Meta and reported 42 passing checks. Workstream 04 completed the ingress and dashboard review. Project Control cross-checked the recovery evidence against acceptance criteria and ran 25 passing tests in test_whatsapp_http.py and test_supabase_admin_auth.py. Live ingress remains blocked by the fixed callback. There is no independent ready task in the registry.

The user authorized one callback replacement. The new Quick Tunnel callback is https://doing-eddie-iowa-gateway.trycloudflare.com/webhooks/whatsapp. Public challenge returned 200, unsigned POST 403, and the private handoff route 404. Leave the tunnel and fictional-shop runtime running. Await the user's Meta save before testing handset delivery.

The user confirmed saving the replacement callback in Meta. A signed empty notification reached the public endpoint and returned HTTP 200. The disposable SQLite database had zero inbox rows, outbox rows and appointments before and after. The Quick Tunnel and runtime remain running. The designated handset then sent one text message. The inbox completed it on the first attempt, and the outbox recorded one reply on the first attempt with no failure. Meta marked that reply read. There were zero appointments. The unchanged public callback still rejected unsigned requests with HTTP 403. The runtime and tunnel remain running.

Live route isolation passed on the current hostname. Root, docs, OpenAPI, metrics, appointments, handoffs, takeover and the trailing-slash webhook returned 404. PUT on the webhook returned 405 and unsigned POST returned 403. The tunnel and runtime stayed running. An ingress switch on a stable hostname is still needed for the close and reopen rehearsal.

The user accepted the PC staging foundation and deferred public ingress close and reopen to future hosting. The milestone is complete for local staging. Keep the running callback. Intended-shop approval remains a real-customer pilot gate.

## Local Ollama follow-up

The [conversation regression](../02/HANDOFF.md#local-ollama-conversation-regression) is complete. The approved PC staging and local reliability assignments are closed in the registry.
