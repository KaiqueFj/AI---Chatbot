# Codex development workflow

Start Codex from the repository root in a trusted checkout. [AGENTS.md](../AGENTS.md) defines when to delegate and which checks to run. The [project roles](../.codex/agents/) define specialist scope and deliverables.

## Launch profiles

With Codex CLI 0.172.0, use a separate `<name>.config.toml` per profile in Codex home (`$env:USERPROFILE\.codex` by default on Windows). Set `model` and `model_reasoning_effort` at the top level. Start a new session after changing these settings.

| Command | Model ID | Effort | Use |
| --- | --- | --- | --- |
| `codex --profile economy` | `gpt-6-luna` | `medium` | Simple edits, repetitive tasks, and documentation |
| `codex --profile fast` | `gpt-6.2-sol` | `low` | Small fixes and straightforward implementation |
| `codex` or `codex --profile dev` | `gpt-6.2-sol` | `medium` | Everyday development, with one primary by default |
| `codex --profile complex` | `gpt-6.2-sol` | `high` | Difficult implementation or debugging, with up to two specialists when justified |
| `codex --profile architect` | `gpt-6.2-astra` | `high` | Significant architecture decisions, read-only by default |
| `codex --profile reviewer` | `gpt-6.2-sol` | `medium` | Targeted code or security review, read-only |
| `codex --profile docs` | `gpt-6-luna` | `low` | Technical documentation |

In `economy`, `fast`, and `docs`, set `enabled = false` under `[agents]` to disable delegation on this installation. In `architect` and `reviewer`, set top-level `sandbox_mode = "read-only"`. Other profiles inherit the global `workspace-write` and `on-request` settings. Project settings leave these profile controls available. [Profile layering](https://learn.chatgpt.com/docs/config-file/config-advanced#profiles)

## Delegation

The global fallback for general-purpose subagents is GPT-6 Luna / Medium. Named project roles use their TOML assignments and inherit the parent session's permissions. The [project settings](../.codex/config.toml) cap concurrent subagents at two. On the V1 backend used here, `max_depth = 1` limits delegation to direct children. V2 ignores that depth setting, so the project instructions also prohibit nested delegation. [Codex 0.172.0 schema](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/core/config.schema.json)

For example, during a scheduling change, ask `security_reviewer` to review the affected ownership check and transaction after implementation. Give the reviewer the diff and ask for severity, evidence, and remediation. Keep unrelated files outside the assignment. The primary verifies findings and handles the commit and push.

## Verify configuration

```powershell
codex --version
codex app-server --strict-config --print-startup-config | Out-Null
codex --profile dev mcp list
```

If Git cannot write `.git/index.lock`, locate it with `git rev-parse --git-path index.lock`. Investigate an existing lock first. If the lock is absent and the sandbox denied the write, request scoped approval for the affected Git command. [Protected paths](https://learn.chatgpt.com/docs/agent-approvals-security#protected-paths-in-writable-roots)
