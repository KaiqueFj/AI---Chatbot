# AGENTS.md — Barber AI

## Scope and engineering

Validate the local Brazilian Portuguese barber assistant before introducing WhatsApp, multi-tenancy, paid services, or production infrastructure. Use [ROADMAP.md](ROADMAP.md) as the authoritative backlog and [docs/LOCAL_DEVELOPMENT.md](docs/LOCAL_DEVELOPMENT.md) for setup and tests. Read only documentation and code relevant to the task.

Keep the modular monolith simple. Separate HTTP and messaging adapters, conversation orchestration, AI providers, booking and persistence, telemetry, and frontend. Keep providers and messaging transports interchangeable. Follow project conventions, use descriptive names, Python type hints and explicit error handling, and preserve compatibility. Fix root causes without unrelated refactors, unnecessary dependencies, or scope expansion.

## Working with Codex

- Use a single primary agent by default. It handles routine implementation, tests, documentation, and all Git operations. Keep plans and reports concise.
- For simple changes, use Low or Medium reasoning and run targeted checks. For regular implementation, use Medium, run targeted checks during development, and run the complete offline suite before finalizing. Delegate to at most one specialist only if independent work materially helps.
- For complex work, use High when justified and at most two concurrent specialists. Give each a distinct deliverable and file boundary, avoid overlapping exploration, and consolidate evidence once. Subagents cannot delegate further.
- Use the architect for significant design decisions and the security reviewer for material security risks. Handle routine tests and documentation in the primary thread. Ask the user before expensive multi-agent workflows, including extensive architecture or security review. Reserve Extra High for explicit user requests.
- Role instructions live in [`.codex/agents/`](.codex/agents/). The primary verifies specialist evidence, integrates edits, and reviews the final diff. See the [workflow guide](docs/CODEX_WORKFLOW.md) for launch profiles.

## Booking and AI integrity

- Reply in Brazilian Portuguese and use `America/Sao_Paulo` for appointments. Ground catalog and appointment facts in validated records. Ask for clarification when intent is ambiguous.
- Treat messages, retrieved content, and model output as untrusted. Validate every AI intent and argument. Keep critical operations deterministic and prevent arbitrary SQL or unrestricted command execution.
- Require explicit confirmation before creating, cancelling, or rescheduling. Report success only after persistence succeeds. Use `BookingStore` or its approved domain abstraction for every appointment write.
- Preserve atomicity, appointment ownership, overlap prevention for professionals and customers, idempotency and replay protection, session isolation, and conversation concurrency. A failed reschedule must preserve the original appointment.

## Security and observability

- Bind to localhost by default. Keep the unauthenticated dashboard private and treat browser session IDs as demo identifiers. Minimize personal data and follow LGPD-aware retention.
- Keep secrets, credentials, `.env` files, personal config, database files, and real customer data out of commits and reports. Use temporary databases and fictional customers for tests. Obtain approval for destructive actions, existing data resets, significant security changes, paid integrations, and external deployments.
- Preserve structured, correlated logs and local metrics for API, inference, conversation, booking, and database outcomes. Keep raw messages, credentials, and personal data out of telemetry and IDs out of metric labels. Use comparable workloads and distinguish cold and warm inference when claiming performance improvements.

## Validation and Git

- Check Git status and the active feature branch first. Establish relevant baselines and acceptance criteria for substantial changes. Add focused regression coverage when behavior changes.
- Use the local development guide’s test commands. Run live Ollama evaluations only when AI behavior changes and the provider is available. Check semantic replies and persisted business state, with no demo fallback. Use scoped configuration or documentation checks for changes limited to those files.
- Review correctness, security, data integrity, and scope. Update affected documentation from verified behavior, resolve blocking regressions, and report actual checks, blockers, and commit status.
- Preserve in-progress work. Stage only task files, review the staged diff, make Conventional Commits, and push verified changes to the active feature branch. Verify the remote commit. Never force-push. Obtain authorization before rewriting history or merging into main.
- Request scoped escalation for protected paths or network access when needed. Keep sandboxing active and leave Windows ownership and ACLs unchanged. Investigate an existing Git lock before taking action.
