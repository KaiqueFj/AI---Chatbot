---
status: current
category: operations
last_updated: 2026-12-07
---

# Operational runbooks

Use these entry points for local operations and synthetic rehearsals. The linked guides own commands, configuration values, and detailed procedures.

## Local app or provider unavailable

1. Confirm that the expected app and mode are running. Check `/api/health` for process health and send a provider-backed chat request to check inference.
2. For a provider error, correlate the request and inference events using `X-Request-ID`. Correct the provider or model configuration or restore connectivity, then retry a synthetic request.
3. Verify the expected reply and appointment state. If the failure persists, record the mode, failure category, and validation still blocked.

[Local development and health checks](../LOCAL_DEVELOPMENT.md) · [Provider diagnostics](../OBSERVABILITY.md)

## WhatsApp backlog, failed turn, or held reply

1. Review the private **Mensagens do WhatsApp** panel. Check queue depth, oldest pending age, failure category, and whether a conversation is blocked.
2. Investigate and fix the underlying cause. For an eligible row, confirm **Reenfileirar** and refresh. Use the shop's manual follow-up process for ineligible replies where applicable.
3. Verify the turn progresses and later messages in the conversation can continue. Escalate receipt conflicts, unsupported stored messages, and unresolved failure categories to the operator for private investigation.

[Queue diagnostics, requeue eligibility, and recovery](../LOCAL_DEVELOPMENT.md)

## Rehearse or pause WhatsApp ingress

1. Rehearse with a test number, dedicated database, and a shared shop profile for the dashboard and WhatsApp service. Use the guide's exact webhook path and proxy settings.
2. Verify callback acknowledgment, test-phone delivery, booking persistence, and duplicate handling.
3. To pause the channel, disable ingress and stop the WhatsApp process. Preserve the database and identity key. Rehearse restoration before opening ingress to real customers.

[Meta test procedure](../LOCAL_DEVELOPMENT.md) · [Hosted release gates and rollback](../PILOT_ONBOARDING.md)

## Rehearse database transfer

Follow the SQLite-to-PostgreSQL import or PostgreSQL transfer instructions for the selected backend. Use an isolated rehearsal target and compare row contents. Keep the source backup until parity and application behavior are verified. [Import and transfer instructions](../CONFIGURATION.md)
