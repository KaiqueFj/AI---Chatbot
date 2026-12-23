# Workstream responsibilities

## 00

**Project Control**

Own milestone selection, dependency coordination, integration evidence and architecture decisions. Maintain task priority and status in the [registry](TASKS.md). Keep the roadmap aligned with product outcomes and link each active task to its execution contract.

[Roadmap](../../ROADMAP.md#current-priorities) · [Task registry](TASKS.md) · [Decision records](../knowledge-base/index.md#architecture-decision-records)

### Execution

1. Check Git status and the current handoff. Select the highest-priority ready task within the approved assignment. Define the outcome, dependencies, acceptance criteria, checkout, file scope and verification in the active contract.
2. Run one implementation workstream by default. An assignment covers one bounded milestone or up to three related approved tasks, executed sequentially. Implementation agents own routine reversible choices within scope and record assumptions that affect acceptance. Launch or poll other agents only when explicitly requested. Give authorized concurrent writers separate worktrees and non-overlapping scopes.
3. Diagnose failures, fix their causes within scope and verify the customer journey and persisted state where applicable. Start locally with fictional data, disposable stores and mocked Meta. Record checks, outcomes, unresolved gaps and architecture decisions in the existing evidence and decision records.
4. Escalate when progress is blocked, requirements are materially ambiguous, external access or credentials are needed, a major architecture decision is required, or the operation involves spend, destructive or irreversible changes, production, Git or deployment authorization. Record the blocker and select an independent approved task when the assignment permits it.
5. Close the task only when its acceptance criteria have evidence. Update the registry, current state and workstream handoff. Stop at the assignment boundary.

## 01

**WhatsApp Integration**

Own Meta adapters, webhook authentication, delivery status, inbox workers, retries, and idempotency. Coordinate confirmation semantics with 02 and trust-boundary changes with 04. Use mocked Meta unless live actions are authorized.

[Architecture](../knowledge-base/architecture.md) · [Pilot onboarding](../PILOT_ONBOARDING.md)

## 02

**Conversation Reliability**

Own intent planning, conversation state, grounded replies, and appointment proposals. Verify confirmation binding and persisted booking outcomes. Coordinate transport changes with 01.

[Architecture](../knowledge-base/architecture.md) · [AI evaluation](../knowledge-base/ai-evaluation.md)

## 03

**Testing and Quality**

Own focused regressions, simulated conversations, and performance and reliability verification. Record test environment and skip reasons. Verify persisted outcomes with disposable data and distinguish application replay from provider evaluation.

[Testing and acceptance](../knowledge-base/testing.md) · [Local development](../LOCAL_DEVELOPMENT.md)

## 04

**Security**

Own defensive review of authentication, authorization, secrets, tenant isolation, and untrusted inputs. Coordinate fixes with the component owner and validate trust boundaries offline.

[Architecture](../knowledge-base/architecture.md) · [Pilot blockers](../knowledge-base/pilot-blockers.md)

## 05

**Deployment Readiness**

Own local infrastructure, configuration, CI/CD readiness, observability, and recovery procedures. Keep cloud deployment preparation within the current pilot scope.

[Configuration](../CONFIGURATION.md) · [Observability](../OBSERVABILITY.md) · [Runbooks](../knowledge-base/runbooks.md)
