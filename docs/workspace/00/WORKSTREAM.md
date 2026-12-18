# 00 - Project Control

Own milestone selection, dependency coordination, integration evidence and architecture decisions. Maintain task priority and status in the [registry](../TASKS.md). Keep the roadmap aligned with product outcomes and link each active task to its execution contract.

[Roadmap](../../../ROADMAP.md#current-priorities) · [Active task](../../../ACTIVE_TASK.md) · [Decision records](../../knowledge-base/index.md#architecture-decision-records)

## Execution

1. Check Git status and the current handoff. Select the highest-priority ready task within the approved assignment. Define the outcome, dependencies, acceptance criteria, checkout, file scope and verification in the active contract.
2. Run one implementation workstream by default. An assignment covers one bounded milestone or up to three related approved tasks, executed sequentially. Implementation agents own routine reversible choices within scope and record assumptions that affect acceptance. Launch or poll other agents only when explicitly requested. Give authorized concurrent writers separate worktrees and non-overlapping scopes.
3. Diagnose failures, fix their causes within scope and verify the customer journey and persisted state where applicable. Start locally with fictional data, disposable stores and mocked Meta. Record checks, outcomes, unresolved gaps and architecture decisions in the existing evidence and decision records.
4. Escalate when progress is blocked, requirements are materially ambiguous, external access or credentials are needed, a major architecture decision is required, or the operation involves spend, destructive or irreversible changes, production, Git or deployment authorization. Record the blocker and select an independent approved task when the assignment permits it.
5. Close the task only when its acceptance criteria have evidence. Update the registry, current state and workstream handoff. Stop at the assignment boundary.
