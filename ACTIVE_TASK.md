# Active task

**Milestone `whatsapp-pilot-readiness` · Blocked as of December 8, 2026**

## Objective and acceptance

Rehearse single-shop recovery on the intended staging host. Confirm one fictional booking, pause automation, close public ingress, and restore the database to an isolated target. Verify the booking and paused ticket after restart. Replay the confirmation and verify there is still one booking and no new reply. Reopen ingress, verify signed delivery and private dashboard access, then resume automation and verify exactly one reply to a fresh test message.

## Scope and limits

Workstream 00 owns the milestone, with Workstream 04 as the security contact. Use the designated Meta test number and disposable staging data. Keep operator routes private and use local Ollama if a provider-backed check is needed. Confirm the staging target and authorization for deployment, ingress changes and restoration before executing the hosted rehearsal. Record the intended shop’s decisions on wording, policy, access, queue coverage, retention and recovery ownership before using real customer records.

## Verification

The fictional local recovery and live Meta test-phone regression passed. The hosted ingress shutdown and isolated restore remain pending. Follow the [single-shop recovery runbook](docs/knowledge-base/runbooks.md#rehearse-single-shop-recovery) and record the result in the [pilot onboarding guide](docs/PILOT_ONBOARDING.md#fictional-shop-recovery-results).

## Blockers

- Identify the intended staging host and approve the recovery rehearsal there. Confirm access to its ingress controls and a disposable restore target.
- Have the intended shop approve the [pilot policy review](docs/PILOT_ONBOARDING.md#pilot-policy-review), name the primary queue operator and backup, and agree on access, retention and recovery ownership. The fictional rehearsal provides no shop approval.

[Task registry](docs/workspace/TASKS.md) · [Completed handset evidence](docs/workspace/01/HANDOFF.md#live-handset-follow-up)
