# Active task

**Milestone `operator-takeover` · Complete locally on December 8, 2026**

## Objective and acceptance

- Extend the private operator queue with explicit takeover and resumption of a WhatsApp conversation. Scope controls to the configured shop and preserve the browser chat handoff flow.
- Invalidate the draft and retire pending automated work at takeover. Deduplicate and clear messages received during takeover, with no automated responses or appointment mutations. An outbound send already in flight must finish before takeover can succeed.
- Prove restart durability, authorization and sender isolation, queued and in-flight work, stale confirmations and replay. Verify a fresh booking after resumption on SQLite and disposable PostgreSQL with signed local replay and mocked Meta.

## Verification

- Reproduced on disposable SQLite with signed fictional messages. The open handoff still allowed the next message to enqueue an automated reply.
- The focused run passed three tests on Windows, covering the signed takeover journey on SQLite and restricted PostgreSQL and the existing PostgreSQL browser handoff. The takeover journey verified admin and origin checks, shop and sender isolation, a conflict during an active send, revocation of an active inbox claim, retirement of queued work, restart, replay deduplication and a fresh persisted booking.
- The Windows offline suite with disposable PostgreSQL ran 531 cases. It passed 523, skipped 7 opt-in checks and found one lease test that expected concurrent sends after lease expiry. The updated regression passed separately. It proves the lease can be reclaimed after the active sender exits and releases the lock. Application code was identical across the two runs.
- `node --check app/static/app.js` and `git diff --check` passed. Handset verification remains pending.

## Scope and limits

Workstream 00 on `feature/conversation-reliability` at `C:/dev/coding/barber-ai-mvp`. Scope covers the private handoff queue, WhatsApp inbox and outbox, shared persistence and migrations, regression tests and evidence. The operator communicates outside the dashboard. Use mocked Meta, disposable databases and offline tests. Live Meta, deployment and hosted inference are outside the assignment.
