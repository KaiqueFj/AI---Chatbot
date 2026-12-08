---
name: atendeflow-milestone
description: Resume, implement, and verify one AtendeFlow roadmap milestone.
---

Use the startup sequence in [AGENTS.md](../../../AGENTS.md) and the [workflow guide](../../../docs/CODEX_WORKFLOW.md). Compare the checkpoint with the actual branch and working tree before relying on its evidence.

1. For an empty or completed contract, select the highest-priority actionable roadmap item and replace the contract. Record scope, acceptance criteria, required checks, dependencies, and execution limits. If a dependency prevents useful progress, record the exact blocker and the minimum action that would unblock it. An explicit user task takes precedence.
2. For a defect, capture a focused reproduction before changing behavior. For a complex task, order the plan around affected boundaries and evidence needed to stop. Preserve existing work and avoid overlapping changes.
3. Run focused checks first, then the regression scope required by the contract and [testing guide](../../../docs/knowledge-base/testing.md). Use the AI evaluation skill when planner behavior requires semantic checks. Inspect the final diff and distinguish new results from reused evidence and skipped checks.
4. Update the relevant knowledge base note, [current state](../../../CURRENT_STATE.md), and [active task](../../../ACTIVE_TASK.md). Check off the roadmap only when its own completion criteria are met. Report the verification and stop at the active milestone boundary.
