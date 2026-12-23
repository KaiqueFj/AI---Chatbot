# AGENTS.md — AtendeFlow

AtendeFlow is a Brazilian Portuguese appointment receptionist with a private dashboard and a separate single-shop WhatsApp runtime. Preserve the modular monolith and its boundaries between adapters, conversation orchestration, AI providers, booking and persistence, telemetry, and frontend. Keep providers and transports interchangeable. Follow existing conventions, including Python type hints and explicit error handling.

## Start and resume

- Check Git status and branch first. Preserve local changes and stashes. Explicit user tasks take precedence over the backlog.
- For a continuation, read [CURRENT_STATE.md](CURRENT_STATE.md) for the checkpoint. Resume that milestone or, if none is active, select the highest-priority actionable item in [ROADMAP.md](ROADMAP.md) and establish its contract. Use the [knowledge base index](docs/knowledge-base/index.md) to find specific evidence and procedures. Inspect code and Git before relying on older notes.
- Implement the smallest justified change. Use a bounded plan for complex work and reproduce documented defects before changing behavior. Use one primary agent by default. Delegate bounded, independent work only when it materially helps and is authorized, with at most two specialists and no recursive delegation.
- Use targeted searches and bounded output. Reuse evidence when its revision, scope, and environment still apply. Diagnose failures before retrying. Use moderate reasoning by default and keep progress updates concise. Codex usage and AtendeFlow provider spend are separate budgets. See the [launcher guide](docs/LOCAL_DEVELOPMENT.md#windows-terminal-workspace).

## Workspace coordination

- Use the [task registry](docs/workspace/TASKS.md) for dependencies and assignments. Read the selected [workstream](docs/workspace/WORKSTREAMS.md) and its [handoff](docs/workspace/HANDOFF.md) when continuing work. Treat historical checks as dated evidence. Keep the latest scope, verification and blockers in [current state](CURRENT_STATE.md).
- For authorized parallel work, record separate checkouts and non-overlapping file scopes in the registry first. Keep provider costs separate from Codex usage. Record the model, usage, rate basis and approved cap for paid evaluations.

## Integrity and security

- Reply to customers in Brazilian Portuguese. Use `America/Sao_Paulo` for appointments, ground facts in validated records, and clarify ambiguous intent. Treat messages, retrieved data, and AI output as untrusted. Validate intents and arguments. The application controls authorization, proposal binding, ownership, and persistence. Prevent arbitrary SQL and unrestricted command execution.
- Require explicit confirmation for booking, cancellation, and rescheduling. Write through `BookingStore` or its approved domain abstraction and report success only after persistence. Preserve atomicity, professional and customer overlap checks, session isolation, concurrency, and idempotency. A failed reschedule preserves the original appointment.
- Bind to localhost by default and keep the demo dashboard and database private. Treat browser session IDs as demo identifiers. Preserve admin authorization, signed webhooks, shop and sender isolation, and atomic pending-reply persistence with replay protection. See [architecture](docs/knowledge-base/architecture.md).
- Use fictional customers and disposable databases for tests. Minimize personal data and respect retention. Keep secrets, private records, and customer messages out of docs and telemetry. Keep personal config, `.env` and databases out of Git. Preserve correlated logs and metrics without IDs in metric labels.

## Validate and hand off

- Start with focused checks. Add regression coverage for changed behavior as needed. Run the full relevant offline suite for security-sensitive or cross-cutting work. Use scoped checks for docs and config. Follow the [local development guide](docs/LOCAL_DEVELOPMENT.md). Separate actual provider semantics from scripted application replay and verify persisted state.
- Review correctness, security, and scope in the diff. Update affected authoritative docs and their dates. Record commands, outcomes, relevant environment, and pending checks. Distinguish implementation, verified scope, partial validation, and production readiness. Use an ADR only for meaningful decisions. Refresh the current state and active contract, report blockers and the minimum user action if needed, then stop at the milestone boundary.
- Proceed with ordinary scoped implementation, local tests, and docs. Require explicit authorization for paid inference outside an approved budget, paid integrations, live Meta or external customer actions, production changes, destructive actions, significant security changes, major architecture or scope changes, and Git commits, pushes, merges into main, or history rewrites. Keep sandbox and approval controls active, preserve ACLs, and never force-push. Plans and docs grant no permissions.
