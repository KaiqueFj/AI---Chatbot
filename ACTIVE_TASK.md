# Active task

**Milestone `whatsapp-interactive-confirmation` · Complete locally on December 8, 2026**

## Objective and acceptance

- Offer a **Confirmar** button on current WhatsApp booking, rescheduling, and cancellation proposals. Preserve quoted and standalone text confirmation with their existing evidence checks.
- Bind the signed button response to the shop, sender, and current proposal before applying an appointment change. Verify that stale, unknown, and cross-sender buttons cannot write and that webhook replay creates neither a second appointment change nor a second reply.
- Verify outbound payloads with mocked Meta and persisted results with disposable SQLite and PostgreSQL databases. Run the offline regression suite and record the results.

## Verification

- A signed webhook and mocked Meta journey passed on SQLite and PostgreSQL. A current button confirmed booking, rescheduling, and cancellation. A superseded, unknown, or cross-sender button left the appointment state intact. Replaying the same webhook created no additional reply. A second tap with a new message ID left the confirmed appointment intact.
- Schema version 5 stores the button ID with the queued reply. SQLite import and PostgreSQL transfer preserved the ID, and the PostgreSQL version 4 upgrade preserved earlier text replies.
- The Windows offline suite with disposable PostgreSQL 17 passed 512 tests with 7 skips using `python -X utf8 -m pytest -xq -p no:cacheprovider --tb=short --basetemp <workspace-test-directory> --postgres`.
- The local `python -X utf8 -m app.whatsapp_webhook_rehearsal` run confirmed one appointment with a quoted `sim`. A simulated rate limit retained the confirmation reply for retry, and replay accepted zero new events.

## Scope and limits

Single-shop WhatsApp on Windows. Use controlled local tests. Live Meta rehearsal requires separate authorization. The [prior text-confirmation rehearsal](docs/PILOT_ONBOARDING.md#live-meta-test-phone-rehearsal) remains the handset baseline.
