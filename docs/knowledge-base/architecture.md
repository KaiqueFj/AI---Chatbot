---
status: current
category: architecture
last_updated: 2026-12-23
---

# System architecture

## Python packages

Start the dashboard API with `uvicorn app.main:app` and the WhatsApp service with `python -m app.whatsapp_runtime` from the repository root. Follow the [local launch instructions](../LOCAL_DEVELOPMENT.md) for ports and configuration.

| Package | Responsibility |
| --- | --- |
| `app.api`, `app.auth` | HTTP routes, schemas, authentication and tenant selection |
| `app.whatsapp` | Signed webhooks, media, inbox, delivery and recovery |
| `app.dialogue`, `app.ai` | Conversation state, interpretation, replies, provider calls and turn plans coordinated by `app.agent` |
| `app.business`, `app.booking` | Profiles, catalog, schedules, time parsing and appointment rules |
| `app.persistence` | Database connections and migrations |
| `app.observability` | Metrics, structured logging, application events and HTTP middleware |

Run utilities as modules from the repository root. [Simulations](../../scripts/simulations/) use `scripts.simulations`. [Database tools](../../scripts/database/) use `scripts.database`. The PostgreSQL migration command is `python -m app.persistence.postgres_migrations`. See [database configuration](../CONFIGURATION.md) before running it.

## Runtime boundaries

Single-shop dashboard and WhatsApp processes share the optional [saved PostgreSQL profile selection](../CONFIGURATION.md#single-shop-saved-profile-2026-12-21). Selection happens at startup and scopes the entire store. Manifest tenants retain their own DSNs and schemas.

The local system is a modular monolith with two Python entry points and one Next.js web client. [Next.js](../../frontend/README.md) owns presentation and calls a same-origin [allowlisted proxy](dashboard-api.md). FastAPI owns authentication, AI orchestration, booking rules and PostgreSQL access. The [migration checklist](next-dashboard.md) describes the tenant routes and rollout checks. The browser API and single-shop WhatsApp service share the conversation and booking modules. The WhatsApp process has its own loopback listener and background workers. Both processes use the same shop configuration and database for a single-shop rehearsal.

```mermaid
flowchart LR
    Browser["Chat and private dashboard"] --> Next["Next.js and TypeScript"] --> Web["FastAPI"]
    Meta["Meta webhook events"] --> Ingress["WhatsApp webhook service"]
    Ingress --> Inbox["Durable inbox"]
    Inbox --> Worker["Inbound worker"]
    Web --> Conversation["Conversation and session state"]
    Worker --> Conversation
    Conversation --> Agent["Conversation agent"]
    Agent --> Replies["Business replies and confirmation prompts (app/dialogue/replies.py)"]
    Agent --> Provider["Demo or configured AI provider"]
    Agent --> Facts["Validated catalog and schedule"]
    Conversation --> Booking["BookingStore"]
    Conversation --> Data[("SQLite or PostgreSQL")]
    Booking --> Data
    Inbox --> Data
    Conversation --> Outbox["Durable outbox"]
    Outbox --> Data
    Outbox --> Sender["Outbound worker"]
    Sender --> MetaApi["Meta text API"]
    Ingress --> Outbox
```

| Boundary | Responsibility and implementation |
| --- | --- |
| Browser | The [application factory](../../app/main.py) wires services and mounts tenants. [Routes](../../app/api/routes.py) enforce access and resolve sessions or authenticated users. [Request models](../../app/api/schemas.py) validate input. [Local API guide](../LOCAL_DEVELOPMENT.md) |
| WhatsApp | Validate signed events, scope sender identity to the shop, accept text into the inbox, and apply delivery status callbacks. The launcher uses one shop and one explicitly selected database. [Runtime](../../app/whatsapp_runtime.py) · [Webhook adapter](../../app/whatsapp/webhook.py) |
| Conversation | Serialize same-session turns within the process, check keyed request receipts, and persist drafts and replies. WhatsApp supplies claim, confirmation, and delivery hooks. [Conversation store](../../app/dialogue/conversation.py) |
| Interpretation | The [agent](../../app/agent.py) supplies the [interpreter](../../app/dialogue/intents.py) with catalog, schedule, date and provider callbacks. [Message parsing](../../app/dialogue/parsing.py) uses [temporal parsing](../../app/booking/temporal.py) for dates and times. The [provider](../../app/ai/provider.py) bounds history, calls the SDK and validates responses. [TurnPlan](../../app/ai/turn_plan.py) defines the schema and [business tools](../../app/business/tools.py) resolve allowed actions. |
| Appointment decisions | The agent manages draft state and proposal binding. [Appointment handlers](../../app/dialogue/appointments.py) prepare bookings, rescheduling and cancellations and apply explicit confirmations within the caller's transaction. [Slot helpers](../../app/dialogue/slots.py) validate earlier choices and capture appointment snapshots. |
| Domain and data | Apply availability, ownership, and booking rules through BookingStore. Tenant-mounted browser rehearsals use separate PostgreSQL schemas and runtime roles. [Booking store](../../app/booking/store.py) · [Database and access configuration](../CONFIGURATION.md) |
| Telemetry | Emit structured events and process-local metrics for API, inference, conversation, booking, and WhatsApp outcomes. [Observability guide](../OBSERVABILITY.md) |

## Durable WhatsApp turn

```mermaid
sequenceDiagram
    participant Meta
    participant Webhook
    participant Store
    participant Inbound as Inbound worker
    participant Outbound as Outbound worker
    Meta->>Webhook: Signed text event
    Webhook->>Store: Validate and durably accept inbox row
    Webhook-->>Meta: Acknowledge after commit
    Inbound->>Store: Claim next eligible turn
    Note over Store,Inbound: Interpret message and validate the proposal or confirmation
    Inbound->>Store: Commit turn, receipt, inbox completion, and outbox reply
    Outbound->>Store: Claim outbound reply
    Outbound->>Meta: Send text
    Meta->>Webhook: Signed delivery status
    Webhook->>Store: Correlate and update delivery state
```

Appointment writes require explicit confirmation, with WhatsApp confirmation tied to the current proposal. Replay and transaction guarantees are described in the [booking integrity ADR](architecture.md#adr-0001) and the [WhatsApp runtime ADR](architecture.md#adr-0002).

The WhatsApp outbox stores a random button ID with each eligible proposal so retries send the same button. The signed button callback is scoped to the configured shop and sender. In the appointment transaction, the inbox checks that the button ID belongs to the reply bound to the current draft. A stale tap leaves the current draft intact. The inbound Meta message ID deduplicates webhook retries. SQLite import and PostgreSQL transfer preserve button IDs from schema version 5 onward.

Operator takeover records a durable pause on the open ticket for that shop and sender. One transaction clears the draft, invalidates inbox claims and retires unsent outbox replies. The outbox and takeover share a send lock through acknowledgement. Takeover returns a conflict during an active send or lease. An appointment committed before the pause remains valid. Webhooks preserve message IDs for deduplication while discarding paused message content. Resumption closes the ticket and allows new messages to start fresh.

The voice-note inbox stores the signed event's media ID, then the worker requests that attachment from Meta for the configured phone number and downloads it from Meta's HTTPS media host. The worker keeps audio bytes in memory and submits the recognized text through the same conversation store. The audio input path cannot authorize an appointment change. A failure to read the note queues a text fallback and clears the inbox payload atomically. The configured conversation provider and history setting apply to recognized text as they do to typed messages. [Local voice-note setup](../LOCAL_DEVELOPMENT.md#whatsapp-voice-notes)

## Turn planning

TurnPlan uses a bounded, validated plan for ordinary AI-backed turns. The application grounds facts from the configured catalog and schedule, resolves plan actions through allowlisted operations, and composes responses deterministically. The WhatsApp renderer uses conversational sentences for individual prices, duration, weekday hours, and staff. Exact confirmations and protocol handling use application rules. [TurnPlan ADR](architecture.md#adr-0003) · [Pilot blockers](pilot-blockers.md)

## Architecture decision records

### ADR 0001

**Confirmed transactional bookings** (accepted, 2026-12-23)

**Context**

Chat turns can be ambiguous, retried, or concurrent. Availability may change after an offer.

**Decision**

Require explicit confirmation before booking, rescheduling, or cancellation. Apply writes with BookingStore after checking ownership and current availability. Persist the appointment change, draft update, and keyed request receipt in the same transaction.

**Consequences**

A failed reschedule preserves the original appointment. Retrying the same keyed request can replay the original reply after restart. Professional and customer conflicts are checked again at commit, so a proposed slot may become unavailable.

**Evidence**

[BookingStore](../../app/booking/store.py) · [Conversation transaction](../../app/dialogue/conversation.py) · [Durable chat tests](../../tests/conversation/test_durable_chat.py) · [Reschedule tests](../../tests/booking/test_reschedule.py)

### ADR 0002

**Isolated WhatsApp runtime** (accepted, 2026-12-07)

**Context**

The WhatsApp callback needs a narrow ingress surface and timely acknowledgment, while inference and reply delivery can take longer or fail.

**Decision**

Run the single-shop webhook and workers in a separate loopback process. Keep the dashboard private. Acknowledge inbound text after durable inbox acceptance, then process it in order per conversation. Commit inbox completion and the pending reply alongside the conversation and booking changes. Dispatch replies from the outbox.

**Consequences**

The private dashboard and WhatsApp service must share the intended shop configuration and database. Retry and recovery depend on persisted queue state. Live use requires a separately verified HTTPS ingress and operator rehearsal.

**Evidence**

[WhatsApp launcher](../../app/whatsapp_runtime.py) · [HTTP service and workers](../../app/whatsapp/http.py) · [Signed ingress and delivery tests](../../tests/whatsapp/test_whatsapp_http.py) · [Operations](runbooks.md)

### ADR 0003

**Bounded turn planning** (in-progress, 2026-12-07)

**Context**

A single-intent classifier can miss part of a mixed request, such as a price question followed by an opening-hours question.

**Decision**

Interpret ordinary AI-backed turns as a validated TurnPlan with up to four actions and at most one stateful action. Resolve actions through an application allowlist. Keep identity, authorization, confirmation, writes, and response composition in application code. Recheck the draft before applying a plan prepared during inference.

Expose only each action's allowable arguments in the provider schema. A correction is a partial update whose omitted fields preserve the current draft. Dates and time preferences that affect a booking come from the current customer's explicit terms or from an existing validated draft. When the application cannot resolve a correction, it clears the affected draft and its confirmation before asking again. Appointment lookup requires an affirmative request in the current turn.

**Consequences**

Ordinary catalog and opening-hours questions in Ollama mode now exercise the planner. Earlier bypass timing samples describe the former routing. Invalid or ambiguous plans can request clarification. Evaluation of grounded response composition is a future roadmap item.

**Evidence and status**

Implemented and verified through scripted replay and the scoped hosted ten-slot sequence. The application continues to compose responses deterministically. Grounded response composition and pilot release have separate acceptance criteria. [Plan schema](../../app/ai/turn_plan.py) · [Business tool resolver](../../app/business/tools.py) · [Evaluation evidence](ai-evaluation.md#hosted-ten-slot-revalidation)
