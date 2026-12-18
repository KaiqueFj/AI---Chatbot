# AtendeFlow workspace context

AtendeFlow is a Brazilian Portuguese appointment receptionist with a private dashboard and a separate, single-shop WhatsApp runtime. Follow the repository's [AGENTS.md](../../AGENTS.md) for engineering constraints and permissions.

Read your workstream brief and the assigned task's contract. Resume the same conversation for related work in the same checkout. For a fresh session continuing prior work, read that workstream's handoff. Open linked topic notes only when the task needs them.

| Need | Source |
| --- | --- |
| Product outcomes and deferred scope | [Roadmap](../../ROADMAP.md#current-priorities) |
| Engineering priority, assignments, dependencies and status | [Task registry](TASKS.md) |
| Execution and escalation rules | [Project Control brief](00/WORKSTREAM.md#execution) |
| Current milestone contract and evidence | [Active task](../../ACTIVE_TASK.md) · [Current state](../../CURRENT_STATE.md) |
| System boundaries and rationale | [Architecture](../knowledge-base/architecture.md) · [Decision records](../knowledge-base/index.md#architecture-decision-records) |
| Topic-specific procedures and evidence | [Knowledge base](../knowledge-base/index.md) |

Use one active engineering agent by default and coordinate across workstreams through the registry and handoffs. Before concurrent work, Project Control records each task's checkout and file scope. Give each writer a separate Git worktree and resolve overlapping scope before starting. Keep commits, merges, deployments, and external actions subject to repository authorization.
