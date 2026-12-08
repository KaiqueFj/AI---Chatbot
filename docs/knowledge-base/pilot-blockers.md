---
status: current
category: release-readiness
last_updated: 2026-12-08
---

# Known issues and pilot blockers

## Known issues and limits

| Issue | Impact and status |
| --- | --- |
| The local planner model misses constraints and contextual corrections | The local model remains below the intent and validity thresholds. Hosted GPT-6.2 Sol passed the sampled planner criteria. [AI evaluation](ai-evaluation.md) |
| WhatsApp delivery evidence can arrive late or in the same second as a standalone confirmation | The application asks the customer to quote the current proposal. Pending proposals created before reply binding need a fresh proposal. [Confirmation behavior](../LOCAL_DEVELOPMENT.md) |
| Queue and receipt records lack automatic pruning | Retention approval and replay-safe cleanup remain open. Proposed durations are documented in the local guide. [Retention proposal](../LOCAL_DEVELOPMENT.md) |

## Pilot release gates

- Real test-phone delivery and callback acknowledgment passed with the local Windows WhatsApp service and a temporary tunnel. Hosted deployment is deferred. [Live test evidence](../PILOT_ONBOARDING.md#live-meta-test-phone-rehearsal)
- The private admin rehearsal passed on the Windows loopback dashboard backed by Supabase dev. The rehearsal covered the restricted database login, fictional agenda and handoff records, signed-out requests, two verified non-admin accounts, and admin sign-out. [Rehearsal evidence](../PILOT_ONBOARDING.md#private-admin-rehearsal-results)
- Review the shop's catalog, wording, and policies. Rehearse pause, restore, and operator recovery on the intended host. [Runbooks](runbooks.md)
- Agree on privacy, retention, secrets, auditing, and usage controls. Verify production rate limits, observability, and backup and recovery. [Authoritative release backlog](../../ROADMAP.md)

Live multi-shop isolation is a separate gate before onboarding a second shop. [Second-shop rehearsal](../PILOT_ONBOARDING.md)
