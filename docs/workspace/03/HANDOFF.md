# 03 - Handoff

2026-12-08 · `whatsapp-business-customization` · `feature/conversation-reliability` · `C:/dev/coding/barber-ai-mvp`

## Local WhatsApp rehearsal

The [runtime regression](../../../tests/test_whatsapp_runtime.py) loads a fictional shop profile through the normal launcher. It posts signed Meta-format callbacks to the local webhook, runs the inbox and outbox workers, and checks the replies sent through a mocked Graph API transport. The test uses demo interpretation, disposable SQLite, and a fixed São Paulo calendar date.

- Verified the customized greeting, two services and their prices and durations, the Janaína and Ravi staff list, Tuesday closure and Wednesday hours of 14:15–16:00.
- For the 45-minute service with Janaína, the requested 14:45–16:00 window yielded exactly 14:45, 15:00 and 15:15. The customer chose the second option. SQLite stayed empty until the signed text confirmation linked to the current proposal.
- SQLite recorded one confirmed `corte_tesoura` with Janaína from 15:00 to 15:45 on 2030-06-05, priced at R$ 67. Replaying the same signed confirmation after restart produced no extra confirmation reply or appointment. The sender's subsequent appointment list returned the same booking.

## Checks

- The focused regression passed on Windows with Python 3.14.5 and pytest 9.2.0. It ran outside the sandbox so Windows asyncio could open its local socket pair.
- The related run passed 100 tests across the WhatsApp runtime, HTTP and conversation quality, catalog, schedule, barbershop profile and FAQ suites. Three Ollama cases and two PostgreSQL cases were skipped because their opt-in flags were omitted. Starlette emitted one TestClient deprecation warning.
- `git diff --check` passed. The rehearsal was added on top of `b50d694` in a checkout that also contains the pre-existing uncommitted voice-note changes.

## Next dependency

The handset regression requires explicit live Meta authorization and access to the test phone and development account. [Task registry](../TASKS.md)
