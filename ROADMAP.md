# AtendeFlow roadmap

This roadmap tracks what works in the local MVP and what remains before a production pilot. Check an item after the behavior has been implemented and verified. Setup and test commands are in the [local development guide](docs/LOCAL_DEVELOPMENT.md).

See [current state](CURRENT_STATE.md) and the [active task](ACTIVE_TASK.md) to resume the current milestone.

## Current priorities

AtendeFlow is a WhatsApp receptionist running locally on Windows. The private dashboard supports the operator. Focus on one shop. Cloud deployment, enterprise and multi-product work, public web signup, and commercial billing are deferred. The sections below retain implementation history and the deferred backlog.

Studio John Moraes is the simulated business profile. Intended-shop sign-off and pilot onboarding are deferred. Technical stabilization is closed at local checkpoint `a10022a`.

| Order | Local priority | Implemented baseline and remaining work |
| --- | --- | --- |
| Complete | PostgreSQL validation | All 52 PostgreSQL cases skipped during stabilization ran successfully on disposable PostgreSQL 17. [PostgreSQL suite](tests/test_postgres_runtime.py) |
| Accepted | Concurrent customers | Two workers on disposable PostgreSQL verified contested and independent bookings, sender isolation, duplicate suppression and restart recovery. [Concurrency regression](tests/test_whatsapp_inbox.py) |
| Accepted locally | Studio John Moraes service comparisons | Targeted catalog comparisons, paired price and duration, configured packages, and mixed price and payment FAQ replies. [Conversation regressions](tests/test_whatsapp_conversation_quality.py) |
| Complete locally | Contextual clarification | Preserve a distinct informational reference across turns and restart for standalone price and duration follow-ups. Verify ambiguity, corrections and expired ordinal handling. [Conversation regressions](tests/test_whatsapp_conversation_quality.py) |
| Complete locally | Mixed-intent slot continuity | Preserve displayed slot references across price, duration and payment questions. Verify exact-row selection, conflict recovery, corrections and fresh confirmation. [Conversation regressions](tests/test_whatsapp_conversation_quality.py) |
| 2 | Dashboard, audio and takeover | Queue visibility, local transcription and durable pause and resume are implemented and previously verified. Prioritize specific operator friction or a reproducible recovery failure. |

- [x] Compose natural WhatsApp replies from validated prices, durations, opening hours, and staff. Preserve the planner budget and booking safeguards. [Verification](docs/knowledge-base/ai-evaluation.md#grounded-whatsapp-replies-on-windows)
- [x] Resolve the availability clarification miss and verify a full Windows WhatsApp booking journey with local Qwen 2.5. [Verification](docs/knowledge-base/ai-evaluation.md#local-whatsapp-availability-recovery)
- [x] Rehearse with a real Meta test phone and the local Windows service. Verified delivery, acknowledgment latency, a confirmed booking, and replay protection. [Rehearsal evidence](docs/PILOT_ONBOARDING.md#live-meta-test-phone-rehearsal)
- [x] Add interactive confirmations bound to the current proposal. [Local verification](https://github.com/KaiqueFj/AI---Chatbot/blob/82957facc3bbef368c24adfc1b20bac63e728b7f/ACTIVE_TASK.md#verification)
- [x] Add audio transcription through the same guarded conversation flow. [Audio regression](tests/test_whatsapp_audio.py)
- [x] Extend the handoff queue into operator takeover and safe resumption. [Takeover regression](tests/test_whatsapp_inbox.py)
- [x] Verify business customization across a complete local WhatsApp journey. [Rehearsal suite](tests/test_whatsapp_runtime.py)
- [x] Implement and validate the accepted local business profile editor. The private SQLite dashboard supports Studio John Moraes profile changes and applies the saved profile to WhatsApp after restart. [Milestone verification](ACTIVE_TASK.md#verification) · [Owner workflow](docs/LOCAL_DEVELOPMENT.md#edit-the-local-business-profile)
- [x] Redesign the private dashboard around the agenda, a stored-data overview and dedicated operator views. Local desktop and mobile verification passed. Human review is pending. [Dashboard verification](ACTIVE_TASK.md#dashboard-verification)
- [ ] Review the locally verified Next.js dashboard alongside the original before approving retirement. Keep both local entrypoints available through review. [Migration and parity evidence](docs/knowledge-base/next-dashboard.md)
- [x] Rehearse the current single-shop WhatsApp flow on the authorized Meta test phone after local acceptance. [Historical handoffs](docs/knowledge-base/handoffs/index.md#retired-workspace-handoffs)
- [x] Verify single-shop operator recovery and live delivery for PC staging. [Historical handoffs](docs/knowledge-base/handoffs/index.md#retired-workspace-handoffs)
- [x] Verify the signed WhatsApp booking journey with real local Ollama and mocked Meta. [Signed journey checks](tests/test_whatsapp_runtime.py)
- [x] Show the oldest pending WhatsApp message age in the private PC dashboard. [Runtime regression](tests/test_whatsapp_runtime.py)
- [x] Show outbound backlog count and age in the private dashboard and scope held-reply review to the configured phone. [Delivery lifecycle regression](tests/test_whatsapp_delivery_lifecycle.py)
- [ ] Deferred until pilot work resumes. Approve intended-shop policies before a real-customer pilot. Keep hosted ingress rehearsal in the hosting backlog. [Fictional shop recovery evidence](docs/PILOT_ONBOARDING.md#fictional-shop-recovery-results)

## 1. Local MVP and validation

- [x] Serve a Brazilian Portuguese web chat and local appointment dashboard through FastAPI.
- [x] Provide services, prices, opening hours, and professionals from the fictional business catalog. Calculate availability from the booking rules and SQLite appointments.
- [x] Create, list, and cancel SQLite appointments. Require explicit confirmation for writes and prevent overlapping appointments.
- [x] Verify the real Ollama flow with `qwen2.5:3b`, including booking, cancellation, SQLite persistence, and provider failures without demo fallback.
- [x] Add offline Brazilian Portuguese conversation evaluations and an opt-in live Ollama test. Cover date corrections, spoken times, ambiguous cancellations, repeated confirmations, and malformed model replies. The verified baseline was 39 passing tests, including live Ollama.

## 2. Conversation reliability

- [x] Persist booking and cancellation drafts across restarts. Save a request receipt in the same SQLite transaction as each appointment change so a repeated request can replay its original reply.
- [x] Serialize turns for the same session while allowing separate sessions to proceed independently. Have the web chat send a request ID per turn and verify retry, rollback, restart, and compatibility with existing SQLite appointments. The combined offline and live suite passed 48 tests.
- [x] Measure API, inference, conversation and booking outcomes with local metrics and correlated JSON logs. The baseline and verification runs are in the [observability guide](docs/OBSERVABILITY.md).
- [x] Benchmark cold and warm inference, compare prompt sizes, and bypass inference for standalone hours and catalog questions. The [measurement results](docs/OBSERVABILITY.md#compare-cold-and-warm-ollama-calls) include 62 passing tests across the offline and live suites.
- [x] Expand Portuguese evaluations for indirect service requests, ambiguous references, and conversation recovery. Retain the latest structured options for ordinal selection and recheck each selection against SQLite before confirmation.
- [x] Improve colloquial Portuguese corrections and reuse the professional from the session’s latest ended, confirmed appointment. Verified with 92 offline tests and a paired [warm Ollama benchmark](docs/OBSERVABILITY.md). The [live local Ollama regression](docs/knowledge-base/ai-evaluation.md#local-ollama-conversation-regression) subsequently passed the returning-customer flow and configured WhatsApp simulator.
- [x] Add atomic appointment rescheduling with ownership, availability checks, explicit confirmation, and idempotent retries.
- [x] Add a local handoff queue for explicit requests, with duplicate protection and dashboard closure.
- [x] Replace ordinary single-intent classification with a bounded, validated multi-action TurnPlan and allowlisted business tools. Keep deterministic response composition, current-turn authorization, and confirmation controls.
- [x] Fix TurnPlan draft recovery and appointment lookup authorization. Benchmark model output and replay it independently against synthetic SQLite state. [Evaluation evidence](docs/knowledge-base/ai-evaluation.md)
- [x] Fix conversation operation integrity and deterministic replies. Offline replay verified that mixed informational turns leave no stray draft and a subsequent confirmed reschedule preserves the original appointment ID. Fit optional history within the existing planner input bound. [Application follow-up](docs/knowledge-base/ai-evaluation.md#application-integrity-follow-up)
- [x] Verify planner readiness for a separate grounded response composition evaluation. The compact ten-slot web flow passed all four hosted plans within the existing input limit. Scripted replay covered all ten options, and the disposable PostgreSQL regression passed. [Planner evidence](docs/knowledge-base/ai-evaluation.md#hosted-ten-slot-revalidation)

## 3. Product experience

- [x] Improve the responsive chat and add a weekly appointment calendar with São Paulo dates and a daily list.
- [x] Configure opening hours and booking rules through a validated local JSON file.
- [x] Configure services and professionals through local JSON. Preserve quoted prices and durations across confirmation and restart.
- [x] Show session-scoped customer appointment history with confirmed and canceled appointments.
- [x] Add opt-in local conversation history with session isolation and limits of seven days and 30 successful turns.
- [x] Show weekly administrative totals for confirmed appointments, cancellations, and scheduled value.
- [x] Reuse the local simulator for a fictional martial arts gym. Verified its opening hours, membership price, disciplines, and class times from its own configuration.

## 4. SaaS foundation

- [x] Add optional token-protected local administrative access for the dashboard and metrics.
- [x] Implement individual admin sign-in with Supabase Auth and verify behavior offline with provider mocks.
- [x] Verify live individual admin sign-in with an allowlisted Supabase development account.
- [x] Add local tenant mounts with separate PostgreSQL schemas, restricted logins, and per-tenant Supabase admin allowlists.
- [x] Add optional Supabase customer sign-in and isolate bookings and conversation history by verified account.
- [x] Smoke-test customer sign-in against the Supabase dev project. Verified that one test customer could not see another customer’s booking and that the booking persisted after the owner signed back in.
- [x] Define the [hosted pilot onboarding flow](docs/PILOT_ONBOARDING.md). Start with one barbershop, its administrator, and verified customers.
- [x] Enforce invite-only customer access per shop. Verified tenant isolation and revocation after restart against local PostgreSQL with mocked Supabase Auth.
- [x] Rehearse admin access and controls for the first barbershop on the private loopback dashboard backed by hosted Supabase dev. [Rehearsal evidence](docs/PILOT_ONBOARDING.md#private-admin-rehearsal-results)
- [ ] Revisit web customer signup and recovery if the browser chat becomes a public customer channel.
- [ ] Rehearse multi-shop isolation and optional invite-only access with live Supabase dev accounts before adding a second shop.
- [x] Establish an atomic, versioned SQLite schema baseline that preserves existing MVP data.
- [x] Verify the versioned PostgreSQL schema locally, including concurrent initialization and rollback.
- [x] Add opt-in PostgreSQL persistence and verify booking, rescheduling, overlap checks, transaction rollback, and idempotent retries against PostgreSQL.
- [x] Provide an atomic SQLite-to-PostgreSQL importer and verify the cutover flow with synthetic data.
- [x] Verify cutover row contents with a read-only comparison and an isolated synthetic rehearsal.
- [x] Rehearse the intended SQLite backup import into persistent local PostgreSQL and verify all application tables.
- [x] Switch the local app to PostgreSQL after verifying data parity, with the SQLite backup retained.
- [x] Verify TLS, apply the schema, and complete the synthetic booking rehearsal in a Supabase development project.
- [x] Separate PostgreSQL schema migration from app startup and verify restricted runtime access locally.
- [x] Provision and verify the restricted runtime role in Supabase dev with encrypted login, permission checks, and a synthetic booking flow.
- [x] Verify synthetic PostgreSQL-to-Supabase transfer, including row parity, request replay, and pending quote confirmation.
- [ ] Define data retention, secrets management, usage limits, and audit requirements.
- [ ] Validate pricing and subscription requirements with pilot customers before implementing billing.

## 5. WhatsApp and production pilot

- [x] Add a configurable Brazilian Portuguese receptionist voice and a barbershop sample. Verified focused replies, booking and change confirmations, and a local Ollama booking with receipt replay.
- [x] Rehearse the full fictional barbershop conversation in demo mode and live Ollama. Verified a customer correction, one booking, rescheduling, cancellation, and duplicate and cross-sender protection.
- [x] Validate a realistic fictional barbershop profile with sourced hours and durations, ambiguous-service protection, and separate policy review notes.
- [ ] Review the intended shop’s actual wording and policies before connecting to Meta.

- [x] Simulate inbound WhatsApp messages locally for one barbershop. Verified sender-scoped booking and duplicate delivery in demo tests and traced two real Ollama calls with no extra provider call or reply for the duplicate.
- [x] Verify the Meta-format inbound adapter locally. Tested signed events, sender isolation, and suppression of duplicate booking confirmations after restart.
- [x] Save pending WhatsApp replies with the booking and receipt in SQLite and PostgreSQL. Verified rollback, retry after restart, duplicate suppression, and transfer of pending replies.
- [x] Verify the WhatsApp text sender with mocked Meta responses. Covered phone and business-scoped IDs, acknowledgment validation, and retry without duplicate booking.
- [x] Verify signed local webhook ingress and automatic dispatch with mocked Meta responses. Transient replies retry, permanently rejected replies stay held, and later replies continue.
- [x] Add a protected metadata-only view of held WhatsApp replies. Verified admin authorization, customer-data redaction, and restricted PostgreSQL access.
- [x] Add a separate, environment-configured WhatsApp service that shares the dashboard’s shop settings and database. Verify a signed booking, replay after restart, and held-reply visibility with mocked Meta responses.
- [x] Commit signed inbound WhatsApp text events before acknowledgment. Process queued conversations in order with bounded retries and atomic inbox completion alongside the booking, receipt, and outbound reply.
- [x] Track Meta acceptance, sent, delivered, read, and failed states from signed webhooks. Bound outbound retries and add authenticated online recovery for eligible inbound failures and held replies.
- [x] Improve WhatsApp intent handling for combined questions and temporal constraints; bind confirmations to the current delivered proposal. Validate local Brazilian Portuguese journeys with qwen2.5:3b.
- [ ] Verify hosted HTTPS ingress and deployment after cloud work resumes.
- [ ] Rehearse pause, restore, and operator recovery on the intended host before using real customer data.
- [ ] Add message templates, reminders, and onboarding.
- [ ] Establish automated delivery, backup and recovery, rate limits, and production observability.
- [ ] Review privacy and security requirements before deploying a pilot with real customer data.
