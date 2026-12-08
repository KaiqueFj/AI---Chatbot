# Codex development workflow

Start a session at the root of the checkout that contains the intended work. [AGENTS.md](../AGENTS.md) supplies repository instructions. Codex discovers root and directory-specific instructions and repository skills. The current state, task contract, and knowledge base are Markdown files read as needed. [Instruction discovery](https://developers.openai.com/codex/guides/agents-md) · [Skill discovery](https://developers.openai.com/codex/skills)

## Continue a milestone

Use [CURRENT_STATE.md](../CURRENT_STATE.md) for the current checkout, evidence, and next action. Use [ACTIVE_TASK.md](../ACTIVE_TASK.md) for the single execution contract. The [roadmap](../ROADMAP.md) owns backlog priority and the [knowledge base index](knowledge-base/index.md) routes to evidence and procedures.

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

Keep Codex session or subscription usage separate from AtendeFlow provider usage and cost. Cached input, uncached input, accumulated session tokens, and current context occupancy measure different things. A session token counter alone cannot determine subscription allowance. Record application API spend with the model, usage, rate basis, and approved cap in evaluation evidence. [Codex usage and pricing](https://learn.chatgpt.com/docs/pricing)
