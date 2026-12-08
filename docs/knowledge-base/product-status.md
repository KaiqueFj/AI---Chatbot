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
| TurnPlan | The earlier hosted GPT-6.2 Sol revalidation passed seven plans and preserved the original appointment ID on reschedule. The compact ten-slot web context passes scripted replay, and the disposable PostgreSQL regression passed. Grounded response composition remains gated on hosted revalidation of the revised planner. [Evaluation](ai-evaluation.md#ten-slot-planner-context) |

Use the [roadmap](../../ROADMAP.md) for the feature checklist and the [pilot blockers](pilot-blockers.md) for remaining evidence before real customer use.
