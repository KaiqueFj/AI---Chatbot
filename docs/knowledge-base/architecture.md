---
status: current
category: architecture
last_updated: 2026-12-09
---

# System architecture

The Python backend is a modular monolith with browser and WhatsApp entrypoints that share conversation and booking modules. The independent Next.js dashboard has its own loopback listener and forwards a fixed set of API requests to FastAPI. The WhatsApp process has its own listener and background workers. Both Python processes use the same shop configuration and database for a single-shop rehearsal.

```mermaid
flowchart LR
    Browser["Private dashboard browser"] --> Next["Next.js on loopback"]
    Next --> Web["FastAPI browser API and legacy dashboard"]
    Meta["Meta webhook events"] --> Ingress["WhatsApp webhook service"]
    Ingress --> Inbox["Durable inbox"]
    Inbox --> Worker["Inbound worker"]
    Web --> Conversation["Conversation and session state"]
    Worker --> Conversation
    Conversation --> Agent["Agent and provider adapter"]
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
| Dashboard | Render the private operator UI. Keep browser credentials in memory and forward allowlisted requests through the same-origin loopback proxy. [Frontend](../../frontend/README.md) · [Dashboard API](dashboard-api.md) |
| Browser API | Resolve session or authenticated user, enforce access, and expose chat and dashboard APIs. The original dashboard remains at the FastAPI root. [Browser entry point](../../app/main.py) |
| WhatsApp | Validate signed events, scope sender identity to the shop, accept text into the inbox, and apply delivery status callbacks. The launcher uses one shop and one explicitly selected database. [Runtime](../../app/whatsapp_runtime.py) · [Webhook adapter](../../app/whatsapp_webhook.py) |
| Conversation | Serialize same-session turns within the process, check keyed request receipts, and persist drafts and replies. WhatsApp supplies claim, confirmation, and delivery hooks. [Conversation store](../../app/conversation.py) |
| Domain and data | Apply availability, ownership, and booking rules through BookingStore. Tenant-mounted browser rehearsals use separate PostgreSQL schemas and runtime roles. [Booking store](../../app/booking.py) · [Database and access configuration](../CONFIGURATION.md) |
| Telemetry | Emit structured events and process-local metrics for API, inference, conversation, booking, and WhatsApp outcomes. [Observability guide](../OBSERVABILITY.md) |

Agenda and Visão geral share one protected appointment snapshot per unlocked session. The calendar groups bookings by their São Paulo start dates, and the overview uses current statuses and recorded prices for the current week. The booking detail dialog is read-only. Profile and handoff actions continue through their existing validated endpoints. [Operator guide](../LOCAL_DEVELOPMENT.md#browse-the-appointment-calendar)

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

Appointment writes require explicit confirmation, with WhatsApp confirmation tied to the current proposal. Replay and transaction guarantees are described in the [booking integrity ADR](decisions/0001-confirmed-transactional-bookings.md) and the [WhatsApp runtime ADR](decisions/0002-isolated-whatsapp-runtime.md).

The WhatsApp outbox stores a random button ID with each eligible proposal so retries send the same button. The signed button callback is scoped to the configured shop and sender. In the appointment transaction, the inbox checks that the button ID belongs to the reply bound to the current draft. A stale tap leaves the current draft intact. The inbound Meta message ID deduplicates webhook retries. SQLite import and PostgreSQL transfer preserve button IDs from schema version 5 onward.

Operator takeover records a durable pause on the open ticket for that shop and sender. One transaction clears the draft, invalidates inbox claims and retires unsent outbox replies. The outbox and takeover share a send lock through acknowledgement. Takeover returns a conflict during an active send or lease. An appointment committed before the pause remains valid. Webhooks preserve message IDs for deduplication while discarding paused message content. Resumption closes the ticket and allows new messages to start fresh.

The voice-note inbox stores the signed event's media ID, then the worker requests that attachment from Meta for the configured phone number and downloads it from Meta's HTTPS media host. The worker keeps audio bytes in memory and submits the recognized text through the same conversation store. The audio input path cannot authorize an appointment change. A failure to read the note queues a text fallback and clears the inbox payload atomically. The configured conversation provider and history setting apply to recognized text as they do to typed messages. [Local voice-note setup](../LOCAL_DEVELOPMENT.md#whatsapp-voice-notes)

## In-progress AI change

TurnPlan uses a bounded, validated plan for ordinary AI-backed turns. The application grounds facts from the configured catalog and schedule, resolves plan actions through allowlisted operations, and composes responses deterministically. The WhatsApp renderer uses conversational sentences for individual prices, duration, weekday hours, and staff. Exact confirmations and protocol handling use application rules. [TurnPlan ADR](decisions/0003-bounded-turn-planning.md) · [Pilot blockers](pilot-blockers.md)
