# 03 - Handoff

## PostgreSQL pilot recovery rehearsal

December 8, 2026 · `whatsapp-pilot-readiness` · `feature/conversation-reliability` at `441b9f4` with Project Control's existing documentation edits.

- On Windows, the normal WhatsApp runtime and private operator dashboard used the fictional Barbearia Ponto Certo profile, demo interpretation, signed Meta-format webhooks, mocked Graph API, and disposable loopback PostgreSQL 17. Both application services used the restricted PostgreSQL runtime login.
- A signed text confirmation quoting the active proposal saved exactly one R$ 45 haircut with Pedro at 10:00 on June 4, 2030, in the fixed São Paulo test calendar. Operator takeover returned HTTP 204. A fresh price question completed with zero processing attempts and no new reply while paused.
- After shutting down the source runtime, `pg_dump -Fc -n barber` saved the shop schema. `pg_restore --exit-on-error --single-transaction` restored it into a separate empty database in the disposable container. Fresh runtime and dashboard instances against the restored database found the same booking and paused ticket.
- Replaying the signed confirmation with the original message ID left 4 inbox rows, 3 outbox rows, 3 delivery attempts and 1 appointment. A different message sent while still paused added only an inbox row. Resume returned HTTP 204, closed the ticket, and a fresh signed beard-price question produced exactly one mocked Meta reply, `Barba custa R$ 35 e leva 30 min.` The restored database ended with 6 inbox rows, 4 outbox rows, 4 delivery attempts and 1 appointment. The source database's counts stayed unchanged.
- Windows Python 3.14 ran the one-off recovery check alongside `test_whatsapp_runtime.py`, `test_whatsapp_inbox.py`, `test_postgres_runtime.py`, and `test_postgres_transfer.py` with `pytest --postgres`. All 42 checks passed with one Starlette TestClient deprecation warning. The disposable container, dump, and databases were removed. The rehearsal harness was temporary.
- This covers the offline recovery portion. Live ingress recovery is still blocked while the Meta callback is fixed. Intended-shop approval is a separate release gate. [Active milestone](../../../ACTIVE_TASK.md)

2026-12-08 · `whatsapp-business-customization` · `feature/conversation-reliability` · `C:/dev/coding/barber-ai-mvp`

## Local WhatsApp rehearsal

The [runtime regression](../../../tests/whatsapp/test_whatsapp_runtime.py) loads a fictional shop profile through the normal launcher. It posts signed Meta-format callbacks to the local webhook, runs the inbox and outbox workers, and checks the replies sent through a mocked Graph API transport. The test uses demo interpretation, disposable SQLite, and a fixed São Paulo calendar date.

- Verified the customized greeting, two services and their prices and durations, the Janaína and Ravi staff list, Tuesday closure and Wednesday hours of 14:15–16:00.
- For the 45-minute service with Janaína, the requested 14:45–16:00 window yielded exactly 14:45, 15:00 and 15:15. The customer chose the second option. SQLite stayed empty until the signed text confirmation linked to the current proposal.
- SQLite recorded one confirmed `corte_tesoura` with Janaína from 15:00 to 15:45 on 2030-06-05, priced at R$ 67. Replaying the same signed confirmation after restart produced no extra confirmation reply or appointment. The sender's subsequent appointment list returned the same booking.

## Checks

- The focused regression passed on Windows with Python 3.14.5 and pytest 9.2.0. It ran outside the sandbox so Windows asyncio could open its local socket pair.
- The related run passed 100 tests across the WhatsApp runtime, HTTP and conversation quality, catalog, schedule, barbershop profile and FAQ suites. Three Ollama cases and two PostgreSQL cases were skipped because their opt-in flags were omitted. Starlette emitted one TestClient deprecation warning.
- `git diff --check` passed. The rehearsal was added on top of `b50d694` in a checkout that also contains the pre-existing uncommitted voice-note changes.

## Next dependency

The handset regression requires explicit live Meta authorization and access to the test phone and development account. [Task registry](../TASKS.md)
