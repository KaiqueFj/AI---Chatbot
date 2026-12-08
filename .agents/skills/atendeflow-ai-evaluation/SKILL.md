---
name: atendeflow-ai-evaluation
description: Evaluate AtendeFlow planner semantics and benchmark providers with controlled application replay.
---

1. Use the [evaluation evidence](../../../docs/knowledge-base/ai-evaluation.md), [local commands](../../../docs/LOCAL_DEVELOPMENT.md), and [existing benchmark runner](../../../scripts/benchmark_turn_plan.py). Inspect the relevant corpus or mode before running it. Keep cases, model settings, fixed São Paulo clock, history, catalog, and persistence setup comparable. Use fictional customers and scratch databases.
2. Reproduce application defects with fixed plans or sanitized recorded action shapes, including preflight rejection where relevant. Check deterministic replies, proposal binding, ownership, draft retention, and persisted state. Attribute failures to input guards, provider transport or plan semantics, or application handling based on the observed boundary.
3. Use the actual provider for semantic claims. Choose the smallest justified live slice and reuse matching baseline evidence. Before a paid run, verify current rates and authorization for the model, maximum requests, total reservation, token caps, retries, and stop conditions. Use the runner's preflight where applicable. Keep credentials and raw customer content out of outputs. Use zero hosted calls without budget authorization.
4. Record mode, scope, model, revision, environment, actual runs and skips, semantic results, application results, and provider usage and spend separately. Compare cold and warm measurements separately. State the limits of the evidence and do not substitute demo fallback for provider validation.
