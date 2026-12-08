# Active task

**Milestone `whatsapp-test-phone-regression` · Completed December 8, 2026**

## Objective and acceptance

On the designated Meta test phone, verify fictional shop pricing and availability, a Brazilian Portuguese voice note, the current **Confirmar** button, exactly one persisted appointment, and operator pause and resume. Replay the confirmation on a disposable local snapshot and check persistence and outbound delivery evidence.

## Scope and limits

Workstream 01 with Workstream 03 as domain contact. Checkout `C:/dev/coding/barber-ai-mvp` on `feature/conversation-reliability`, based on `b50d694` with existing uncommitted local changes. Use the bundled fictional shop profile, demo interpretation, local Whisper, a fresh SQLite database and the authorized Meta test number. Keep the operator routes private and expose the webhook only for the rehearsal. Preserve the existing voice-note changes and stop the temporary services at the end. Pilot deployment and Git commits remain outside this milestone.

## Verification

The designated phone received pricing, Wednesday hours, Pedro's availability and a booking proposal from a Portuguese voice note. The current **Confirmar** button saved one confirmed appointment. A stale button made no booking, and a signed replay of the successful click on disposable SQLite made no changes. Operator takeover suppressed a fresh reply during the pause, and resume restored replies. The Windows WhatsApp, business-profile and FAQ suite passed 144 tests and skipped 24. The runtime and tunnel were stopped and the one-time token was removed.

See the [Workstream 01 handoff](docs/workspace/01/HANDOFF.md#live-handset-follow-up). [Pilot readiness](docs/workspace/TASKS.md) awaits hosted staging recovery and intended-shop approval.
