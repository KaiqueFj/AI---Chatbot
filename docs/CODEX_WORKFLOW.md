# Codex development workflow

Start a session at the root of the checkout that contains the intended work. [AGENTS.md](../AGENTS.md) supplies repository instructions. Codex discovers root and directory-specific instructions and repository skills. The current state, task contract, and knowledge base are Markdown files read as needed. [Instruction discovery](https://developers.openai.com/codex/guides/agents-md) · [Skill discovery](https://developers.openai.com/codex/skills)

## Continue a milestone

Follow the startup sequence in [AGENTS.md](../AGENTS.md). Resume the saved session for related work in the same checkout. Use a separate worktree for explicitly coordinated parallel work. The [knowledge base index](knowledge-base/index.md) routes to evidence and procedures.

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

## Comprehensive signed acceptance

The frozen corpus contains 40 development journeys, including the original three, and 10 reserved journeys. Run `--evaluation-suite development` during diagnosis and repairs. Use `--evaluation-suite comprehensive` for the final gate after development repairs. Keep the holdout out of repair selection. The default `original` suite preserves the previous quick regression workload. `--evaluation-case` selects a diagnostic replay within the requested suite.

The controlled gate is 50/50 and the real loopback Ollama gate is at least 48/50. An unstarted case contributes zero passes. All appointment integrity, privacy, confirmation and business-fact assertions are hard stops in both modes. Report reply omissions, misinterpreted preferences and transcript quality separately. Report simulated state transitions, the number of scripted plans or real inference attempts, provider failures and tokens, and median and maximum turn time. Compare the same suite and model settings before and after repairs.

The [frozen manifest](../tests/whatsapp_acceptance_sha256.json) binds the cases, runner, settings and fixtures. Verify it before every expanded invocation. Preserve the first manifest and receipts if an independently verified evaluator defect requires a correction, record why the evidence was invalid, and establish a fresh baseline before changing application behavior. Keep raw synthetic receipts under ignored `data/evaluation`. Use one agent and at most five repairs. The run stops on a verified integrity violation or an unresolved dependency. Preserve staging and its callback. Use mocked Meta and zero hosted inference.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -s -p no:cacheprovider tests/test_whatsapp_evaluation.py --evaluation-suite development --evaluation-report comprehensive-development-controlled-baseline
```

Use a fresh `--evaluation-report` name on each invocation. For local inference add `--evaluation-mode ollama --evaluation-model qwen2.5:3b`. Run the offline and live Ollama suites sequentially. Record the Ollama request deadline with each profile. On the measured Windows host, use `$env:OLLAMA_TIMEOUT_SECONDS = '100'` in the evaluation process and use the same deadline for baseline and acceptance comparisons. See the [timeout diagnostic](knowledge-base/ai-evaluation.md#comprehensive-signed-acceptance).

## Local conversation improvement Goal

Start a Codex Goal from the repository with this prompt.

> Run the AtendeFlow comprehensive signed acceptance workflow in docs/CODEX_WORKFLOW.md. Use the frozen development suite for diagnosis and reserve the holdout for final acceptance. Require 50/50 controlled and at least 48/50 loopback Ollama passes, with zero appointment integrity, privacy, confirmation or business-fact violations. Use one primary agent, at most five repair iterations, zero hosted spend and mocked Meta. Save baseline and final evidence, update project state, and stop for human review at the documented completion or safety boundary.

1. Read the branch and Git status, [current state](../CURRENT_STATE.md), and [active task](../ACTIVE_TASK.md). Preserve in-progress work. Use a fresh report name for every invocation. Run the development suite in controlled and loopback Ollama modes. The corpus uses the example salon, a fixed São Paulo clock, synthetic senders and disposable SQLite. The runner stops at the first integrity violation or unavailable dependency.
2. Save baseline receipts with the acceptance manifest SHA-256. Add verified regressions in separate test files and retain the frozen acceptance criteria. If the evaluator has a verified defect, record its evidence and establish a fresh baseline after correcting the evaluator.
3. Review structured failures by integrity and impact. Stop on verified integrity violations and record them for explicit follow-up. Reproduce the highest-priority remaining failure with `--evaluation-case <name>` and a fresh report. Review the recorded reply, draft, proposal, mutation and planner result. Reproduce provider behavior using the same model, then use a scripted plan to isolate an application defect. Review naturalness separately using the transcript rubric. Record the turn, observed wording, and assessment for each rubric item. A scripted plan measures application recovery. The existing planner benchmark measures actual-provider action semantics.
4. Each iteration consists of one focused repair, focused regression coverage, and a focused rerun. Revalidate development after repairs, then run comprehensive acceptance and the relevant offline suite. For changes touching confirmation, booking state, isolation or shared orchestration run the full offline suite. Review the diff and compare acceptance files with their baseline hashes. Keep the initial results and log each repair, command, outcome and remaining verified failure. Repeat within the five-iteration ceiling. Stop after two unsuccessful repair attempts for the same failure, an integrity violation, an exhausted limit, an unresolved dependency, or when no verified actionable failure remains.
5. Report the comprehensive score against 50 journeys in each mode. A failed or unstarted scenario contributes zero passes. Record transcript quality separately. Any verified integrity violation stops the run at any score. An interrupted run leaves unexecuted safeguards unverified.
6. Persist compact evidence in the [evaluation notes](knowledge-base/ai-evaluation.md) and refresh the current state and active task. Include case results, corrected behavior, regression checks, provider model and mode, inference attempts, tokens, median/max turn latency, and remaining blockers. Keep raw synthetic artifacts in ignored `data/evaluation`. Use no real Meta delivery, staging data, destructive operations, commits or pushes.

Run the controlled baseline from the repository root.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -s -p no:cacheprovider tests/test_whatsapp_evaluation.py --evaluation-suite development --evaluation-report controlled-baseline
```

For a real local comparison, add `--evaluation-mode ollama --evaluation-model qwen2.5:3b` and use a fresh report name. The runner pins the provider to `127.0.0.1:11434`. If the first request times out and `ollama ps` shows the requested model is now resident, keep the timeout receipt and retry once under a fresh name. Hosted evaluation is separate from the Goal and requires explicit approval of the model, request ceiling, USD ceiling and current rate basis. After verifying the existing `HostedBudget` reservation against those rates, supply `--evaluation-mode hosted`, `--evaluation-model gpt-6.2-sol`, `--evaluation-hosted-usd`, and `--evaluation-hosted-requests` with the approved caps and an injected key. The runner makes no hosted calls in its default mode.
