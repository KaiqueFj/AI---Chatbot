---
status: current
category: product
last_updated: 2026-12-07
---

# Product status

AtendeFlow is a Brazilian Portuguese receptionist for appointment-based businesses. A shop supplies its services, professionals, prices, hours, and policies. Customers ask questions, manage appointments, and request a human handoff. Staff review scheduled work in a private dashboard. The product direction is a WhatsApp receptionist, starting with one barbershop. [Product overview](../../README.md)

| Area | Verified scope |
| --- | --- |
| Browser MVP | Local chat and agenda with booking, rescheduling, cancellation, customer history, and a local handoff queue. Weekly scheduled value totals quoted prices for confirmed bookings. |
| Business profiles | Validated JSON config supports the fictional barbershop and a martial arts gym demo. |
| Data and access | SQLite is the demo default. PostgreSQL persistence, migration rehearsals, local tenant isolation, and development Supabase sign-in have recorded evidence. |
| WhatsApp | Local signed webhook and queue rehearsal with mocked Meta delivery. Earlier local Ollama customer journeys are recorded. |
| TurnPlan | The compact ten-slot web flow passed four hosted GPT-6.2 Sol plans under the existing input bound. Scripted replay covered all ten positions, and the disposable PostgreSQL regression passed. The earlier hosted reschedule preserved the original appointment ID. [Evaluation](ai-evaluation.md#hosted-ten-slot-revalidation) |
| Local WhatsApp reception | The renderer uses the validated catalog and schedule to phrase prices, duration, weekday hours, and staff. A scoped Windows Qwen 2.5 journey passed availability clarification, service and slot selection, a bound booking confirmation, and replay. Actual phone delivery remains unverified. [Local evaluation](ai-evaluation.md#local-whatsapp-availability-recovery) |

Use the [roadmap](../../ROADMAP.md) for the feature checklist and the [pilot blockers](pilot-blockers.md) for remaining evidence before real customer use.
