# 00 - Handoff

2026-12-08 · `feature/conversation-reliability` · `C:/dev/coding/barber-ai-mvp`

## Operator takeover

The private handoff queue can pause a WhatsApp conversation and explicitly resume it. The pause survives restart, invalidates the current proposal and retires pending work for the configured shop and sender. The operator communicates outside the dashboard. The milestone is committed locally as `b50d694`. The checkout also contains uncommitted [voice-note changes](../01/HANDOFF.md#whatsapp-voice-notes).

### Operator takeover verification

- Reproduced the original defect on disposable SQLite using signed fictional messages. Opening a handoff still let the next message queue an automated reply.
- Three focused Windows tests passed. The signed journey covered SQLite and restricted PostgreSQL, admin and origin checks, shop and sender isolation, conflicts during an active send, revocation of an active inbox claim, retirement of queued work, restart, replay deduplication and one fresh booking. The existing PostgreSQL browser handoff also passed.
- The offline suite with disposable PostgreSQL ran 531 cases. It passed 523, skipped 7 opt-in checks and found one lease test that expected concurrent sends after expiry. The updated test passed separately and verifies lease reclamation after the active sender exits and releases the lock. Application code was identical across the two runs.
- `node --check app/static/app.js` and `git diff --check` passed. Handset verification remains pending.

## Pilot readiness

On December 8, 2026, the [fictional shop recovery rehearsal](../../PILOT_ONBOARDING.md#fictional-shop-recovery-results) restored one confirmed booking and the operator pause from disposable SQLite. Signed replay was deduplicated and automation replied once to a fresh price question after resume. The WhatsApp, business-profile and FAQ suite passed 144 tests and skipped 24.

The [test-phone regression passed](../01/HANDOFF.md#live-handset-follow-up), including operator pause and resume. Hosted staging recovery and intended shop approval of policies, access, coverage and retention remain release gates. See the [registry](../TASKS.md).
