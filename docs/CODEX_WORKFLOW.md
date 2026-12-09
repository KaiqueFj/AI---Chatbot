# Codex development workflow

Start a session at the root of the checkout that contains the intended work. [AGENTS.md](../AGENTS.md) supplies repository instructions. Codex discovers root and directory-specific instructions and repository skills. The current state, task contract, and knowledge base are Markdown files read as needed. [Instruction discovery](https://developers.openai.com/codex/guides/agents-md) · [Skill discovery](https://developers.openai.com/codex/skills)

## Windows Terminal workspace

From a standalone PowerShell prompt at the repository root, run the launcher with the installed Codex CLI and Windows Terminal on PATH.

```powershell
.\scripts\AtendeFlow.ps1 Open -Preview
.\scripts\AtendeFlow.ps1 Open
```

Each open creates a dedicated window with six idle tabs for Project Control, WhatsApp Integration, Conversation Reliability, Testing and Quality, Security, and Deployment Readiness. Select a tab and run one of the commands it prints. These examples target the WhatsApp workstream from the primary checkout.

```powershell
.\scripts\AtendeFlow.ps1 Start -Workstream 01 -Effort low
.\scripts\AtendeFlow.ps1 Resume -Workstream 01 -Session 'YOUR_SESSION_ID' -Effort medium
# Optional model override using an ID supported by your account
.\scripts\AtendeFlow.ps1 Start -Workstream 01 -Model 'YOUR_MODEL_ID' -Effort high
```

Omit model and effort flags to use normal Codex settings. Use a lightweight available model and low effort for routine work. Choose a stronger model and more effort for complex reliability or security work. Add `-Preview` to inspect the arguments for either action without starting Codex.

For a fresh session, adapt the launcher's suggested first message and submit it yourself. It points to the [shared context](workspace/CONTEXT.md), the selected brief, and the handoff when relevant. To continue related work, resume the exact saved session ID or a unique session name containing only letters, digits, dots, underscores or hyphens. Record that ID or name with the task for later use. Select the original workstream and checkout when resuming. Workstream tabs share the checkout by default, so an unqualified most-recent session could belong to another workstream.

At a checkpoint, update the [task registry](workspace/TASKS.md) and your workstream's `HANDOFF.md`. Keep only the task ID, branch and checkout, changes, checks and results, blockers, and next action. Exit Codex before starting another session in that checkout. Closing the terminal window leaves saved conversations available for resume. A per-checkout lock covers launcher-managed sessions in the same Windows logon session. Close any direct CLI or desktop Codex session using that checkout before launching another writer.

### Optional parallel work

Stay on the existing branch for sequential work. For explicitly coordinated parallel work, assign non-overlapping file scopes and create a separate worktree. The following creates a new local branch from committed `HEAD`. If the workspace docs are still local changes, copy them into the new worktree before launching. Review the task's dependencies on other uncommitted files before starting.

```powershell
git worktree add -b work/quality ../atendeflow-quality HEAD
Copy-Item -LiteralPath .\docs\workspace -Destination ..\atendeflow-quality\docs -Recurse
.\scripts\AtendeFlow.ps1 Start -Workstream 03 -Checkout ..\atendeflow-quality
git worktree list
```

Run the copy only if `docs/workspace` is absent in the target worktree. Use the same `-Checkout` with `Resume`, or pass it to `Open` for six tabs rooted in that worktree. Resume and worktree creation are separate actions. The launcher keeps global Codex configuration, Windows Terminal settings, and Git branches as they are.

## Continue a milestone

Use [CURRENT_STATE.md](../CURRENT_STATE.md) for the current checkout and evidence. Use [ACTIVE_TASK.md](../ACTIVE_TASK.md) for the single execution contract. Select the next assignment from the [task registry](workspace/TASKS.md) using the [Project Control execution rules](workspace/00/WORKSTREAM.md#execution). The [roadmap](../ROADMAP.md) tracks product outcomes and the [knowledge base index](knowledge-base/index.md) routes to evidence and procedures.

- `Continue AtendeFlow development.`
- `Run $atendeflow-milestone for the active task.`
- `Use $atendeflow-ai-evaluation for the active task. Run offline replay only.`

The [milestone skill](../.agents/skills/atendeflow-milestone/SKILL.md) covers execution and verification. The [AI evaluation skill](../.agents/skills/atendeflow-ai-evaluation/SKILL.md) covers model semantics, replay, and controlled comparisons. For independent work, use a fresh session in the intended checkout. Uncommitted files must be present there.

On checkpoint or completion, replace stale entries in the current state and refresh the active contract. Keep the contract marked complete until the next continuation selects a new item. Keep detailed results in the relevant topic note. Use a dated [historical handoff](knowledge-base/handoffs/index.md) only when a distinct checkpoint needs to be retained. Preserve scope, checks, and blockers before compaction.

## Local Codex configuration

Client profiles are optional. Current Codex CLI uses `<name>.config.toml` in Codex home and selects it with `codex --profile <name>`. Set `model` and `model_reasoning_effort` locally. A read-only profile can be useful for review. Use the effective client and managed settings to verify permissions and feature behavior. [Profile layering](https://developers.openai.com/codex/config-advanced)

Trusted project configuration belongs in [`.codex/config.toml`](../.codex/config.toml). The documented `agents.max_concurrent_threads_per_session` key limits concurrent child threads. The [project roles](../.codex/agents/) are available for authorized specialist work where the client supports them. The repository instructions prohibit recursive delegation independently of client settings. [Config reference](https://developers.openai.com/codex/config-reference)

Keep sandboxing active. Request scoped escalation for the affected operation when a protected path or network access requires it. If a Git index write fails, locate the lock path with `git rev-parse --git-path index.lock` and investigate before acting. Leave Windows ownership and ACLs intact. For authorized publication, stage only task files, review the staged diff, use Conventional Commits, push to the active feature branch, and verify the remote commit. [Approval and security controls](https://learn.chatgpt.com/docs/agent-approvals-security)

## Usage and spend

Use local Ollama by default when validating AtendeFlow's AI behavior to limit hosted token usage and API cost. The project has working OpenAI API access for provider-specific checks. Use it within an explicitly approved budget.

Keep Codex session or subscription usage separate from AtendeFlow provider usage and cost. Cached input, uncached input, accumulated session tokens, and current context occupancy measure different things. A session token counter alone cannot determine subscription allowance. Record application API spend with the model, usage, rate basis, and approved cap in evaluation evidence. [Codex usage and pricing](https://learn.chatgpt.com/docs/pricing)
