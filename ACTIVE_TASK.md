# Active task

**Milestone `planner-context-budget` · Implemented and partially validated**

## Objective and scope

Fit the default ten-slot web flow and contextual follow-ups within the existing conservative planner input bound. Preserve the full ordered mapping of displayed options and appointment integrity. The [roadmap gate](ROADMAP.md#2-conversation-reliability) remains open. Grounded response composition, provider changes, and production rollout are outside this milestone.

## Context and progress

- [CURRENT_STATE.md](CURRENT_STATE.md) records the Git checkpoint. The planner now receives ordered time/professional pairs, while the application continues resolving options against the stored offer. Explicit ordinals and option numbers through ten retain deterministic selection.
- The scripted ten-slot reproduction failed at 6,293 before the change. The focused suite passed 80 tests with one live case skipped, the full offline suite passed 453 with 55 opt-in cases skipped, and the disposable PostgreSQL 17 regression passed all 21 tests. Hosted revalidation is the remaining completion check. [Evidence](docs/knowledge-base/ai-evaluation.md#ten-slot-planner-context)
- Start with [planner request assembly](app/agent.py), [plan schema](app/turn_plan.py), [conversation state](app/conversation.py), the [hosted preflight script](scripts/benchmark_turn_plan.py), and [TurnPlan tests](tests/test_turn_plan.py). Read only the relevant sections. [Failure and passing hosted baseline](docs/knowledge-base/ai-evaluation.md#final-targeted-hosted-revalidation)

## Acceptance and validation

1. Reproduce the ten-slot service correction locally with a controlled provider, a fixed São Paulo clock, fictional data, and a disposable SQLite database. Measure the same full-request bound used by preflight, including mandatory context, history, framing reserve, and schema.
2. Keep the request at or below 6,000 without lowering the ten-slot display limit. Verify that every displayed ordinal resolves to its original date, time, and professional, including the last option. Verify service correction and same-professional follow-ups retain a usable draft. Superseded options and confirmations must expire according to existing rules.
3. Verify that informational turns avoid stray drafts, a current confirmed reschedule keeps the original appointment ID, replay is idempotent, and a conflict leaves the original intact. Check persisted state and zero writes before confirmation. Run focused TurnPlan and reschedule checks first, then the relevant offline suite because shared planning and appointment flows are affected. [Commands](docs/LOCAL_DEVELOPMENT.md) · [Acceptance guide](docs/knowledge-base/testing.md)
4. Finish the outstanding [disposable PostgreSQL regression](docs/CONFIGURATION.md#optional-postgresql-backend). Revalidate changed planner semantics on the normal ten-slot web sequence with an authorized hosted provider run. Verify returned actions, the correction outcome, option resolution, and persisted state separately.

## Limits and completion

- One primary agent. Use local scripted replay first. Hosted spend authorized for this contract is US$0. The historical run's reservation applies only to that run. Before any new paid run, establish an approved model, call and spend cap, and stop conditions. No live Meta, production work, or Git publication is authorized by this contract.
- Hosted validation needs explicit approval for the normal web sequence using an agreed model, maximum call count, and spend cap. The focused SQLite and PostgreSQL results support application behavior. Provider semantics for the revised request remain pending.
- Complete when the criteria and required validation above pass, the diff has been reviewed, and verified evidence and state are updated. Stop at this boundary. Enabling grounded response composition is a separate task.
