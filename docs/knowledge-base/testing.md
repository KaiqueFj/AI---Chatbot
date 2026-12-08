---
status: current
category: testing
last_updated: 2026-12-07
---

# Testing and acceptance criteria

Run the checks relevant to the changed boundary. Use synthetic data and scratch databases. The [local development guide](../LOCAL_DEVELOPMENT.md) owns the offline, calendar, live Ollama, and WhatsApp commands. The [configuration guide](../CONFIGURATION.md) covers disposable PostgreSQL setup.

| Changed boundary | Acceptance criteria | Focused coverage |
| --- | --- | --- |
| Portuguese interpretation and catalog | Mixed questions use configured facts. Unresolved corrections invalidate the proposal and drop the superseded draft terms. Explicit booking constraints take precedence. A stale plan cannot modify a newer draft. | [TurnPlan](../../tests/test_turn_plan.py) · [Business FAQs](../../tests/test_business_faqs.py) |
| Appointment integrity | Explicitly confirm before writing. Enforce customer ownership and professional and customer overlap checks. Failed rescheduling leaves the original intact. Replaying a keyed confirmation after restart preserves one write and its reply. | [Durable chat](../../tests/test_durable_chat.py) · [Reschedule](../../tests/test_reschedule.py) |
| Browser access | Customers see their own history. Dashboard operations require the applicable admin controls. A tenant cannot read or write another tenant's records. | [Customer auth](../../tests/test_customer_auth.py) · [Admin access](../../tests/test_admin_access.py) · [Tenant isolation](../../tests/test_tenant_isolation.py) |
| WhatsApp processing | Acknowledge only after durable acceptance. A replayed booking confirmation results in a single booking and one queued reply. Preserve conversation ordering and reject stale proposals or recovery actions. | [HTTP rehearsal](../../tests/test_whatsapp_http.py) · [Inbox](../../tests/test_whatsapp_inbox.py) · [Conversation quality](../../tests/test_whatsapp_conversation_quality.py) · [Delivery recovery](../../tests/test_whatsapp_delivery_lifecycle.py) |
| PostgreSQL persistence | Verify equivalent booking integrity, rollback, replay, migration, and restricted runtime access against PostgreSQL when that backend changes. | [PostgreSQL app](../../tests/test_postgres_app.py) · [Runtime roles](../../tests/test_postgres_runtime.py) |
| Live provider or pilot | Check replies and persisted business state without demo fallback for AI changes. For a hosted WhatsApp rehearsal, check delivery on the test phone and verify the dashboard state. | [Live Ollama](../../tests/test_live_ollama.py) · [Pilot gates](pilot-blockers.md) |

Record the command or scope, environment when relevant, result, revision, and remaining checks. Historical passes are scoped to their documented runs. [AI evaluation evidence](ai-evaluation.md) · [Recorded project validation](../../ROADMAP.md)
