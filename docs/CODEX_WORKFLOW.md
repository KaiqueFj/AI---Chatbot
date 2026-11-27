# Codex development workflow

Open Codex from the repository root. This workflow uses Codex CLI 0.172.0 and requires a trusted checkout for Codex to load the project settings and agents. Read [AGENTS.md](../AGENTS.md) for engineering rules, [README.md](../README.md) for the app and test commands, and [ROADMAP.md](../ROADMAP.md) for priorities.

## Launch profiles

Run `codex` for the normal GPT-6.2 Sol / High session. In your Codex home directory (`$env:USERPROFILE\.codex` by default on Windows), keep the main session defaults under the top-level keys in `config.toml`, before the first table header.

```toml
model = "gpt-6.2-sol"
model_reasoning_effort = "high"
sandbox_mode = "workspace-write"
approval_policy = "on-request"
```

To set up a profile on another machine, create the corresponding `<name>.config.toml` beside `config.toml`. Set the top-level `model` and `model_reasoning_effort` keys to the values below. For `reviewer`, also set `sandbox_mode = "read-only"`. Other profiles inherit the workspace-write default. Start a new session after editing the configuration.

| Command | `model` | `model_reasoning_effort` | Use |
| --- | --- | --- | --- |
| `codex --profile fast` | `gpt-6.2-sol` | `low` | Quick inspection and small tasks |
| `codex --profile dev` | `gpt-6.2-sol` | `high` | Implementation and verification |
| `codex --profile architect` | `gpt-6.2-astra` | `xhigh` | Design and architectural trade-offs |
| `codex --profile reviewer` | `gpt-6.2-astra` | `high` | Read-only review |
| `codex --profile docs` | `gpt-6-luna` | `medium` | Documentation work |

Profiles configure the primary session. Named project agents use the model and effort in their own TOML files. All spawned agents inherit the parent session's permissions. Keep personal configuration, project trust entries, and credentials in Codex home. For OpenAI product or API questions, use the official Docs MCP server when available. Run `codex mcp list` to check its registration. [Official Docs MCP setup](https://developers.openai.com/learn/docs-mcp)

## Project agents

The repository's [Codex configuration](../.codex/config.toml) allows up to four open subagent threads per session in addition to the primary. General-purpose subagents default to GPT-6.2 Sol / Medium. Ask Codex to delegate using the names in the first column.

| Agent | Model / effort | Typical assignment |
| --- | --- | --- |
| `architect` | GPT-6.2 Astra / Extra High | Trace data flow and recommend a design with acceptance checks |
| `developer` | GPT-6.2 Sol / High | Implement in explicitly assigned production files and run focused checks |
| `ai_engineer` | GPT-6.2 Sol / High | Improve validated intent extraction and evaluate Portuguese conversations |
| `qa_engineer` | GPT-6.2 Sol / Medium | Cover edge cases and report reproducible failures, including persisted state |
| `security_reviewer` | GPT-6.2 Astra / High | Review authorization, data integrity, and privacy with severity and file references |
| `observability_engineer` | GPT-6.2 Sol / High | Review telemetry or measure comparable cold and warm runs |
| `documentation_agent` | GPT-6 Luna / Medium | Update assigned documentation from verified behavior |

For substantial work, give each agent a deliverable, acceptance checks, and a clear file boundary. Explore and review independent areas in parallel. Assign one editing owner per file. The primary integrates changes, verifies the test results and diff, and handles all staging, commits, and pushes.

Example prompt for a design increment

> For atomic rescheduling, have `architect` map the transaction boundaries and `qa_engineer` draft acceptance cases in parallel. Keep both assignments read-only. Bring their recommendations back before implementation.

Example prompt for an implementation increment

> Have `developer` implement the approved change in the assigned application files and `qa_engineer` work in the assigned test files. Ask `security_reviewer` to review the resulting diff. Verify the offline suite and review the staged diff in the primary thread before committing or pushing.

## Configuration and Git checks

From the repository root, run the installed CLI's strict startup check. Suppress its output if your Codex settings include personal details.

```powershell
codex --version
codex app-server --strict-config --print-startup-config | Out-Null
```

When Git reports an error for `.git/index.lock`, use `git rev-parse --git-path index.lock` to locate the lock. If the file exists, check whether another Git process owns it and investigate before taking action. If the lock is absent and the workspace-write sandbox denied the write, ask for scoped approval for the specific Git command. Use the same approach when an authorized edit under `.codex` is sandbox-protected. Keep sandboxing active and leave Windows ownership and ACLs intact. [Protected paths in workspace-write](https://learn.chatgpt.com/docs/agent-approvals-security#protected-paths-in-writable-roots)

[Codex configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference) · [CLI profiles](https://learn.chatgpt.com/docs/config-file/config-advanced#profiles) · [Custom agents](https://learn.chatgpt.com/docs/agent-configuration/subagents#custom-agents)
