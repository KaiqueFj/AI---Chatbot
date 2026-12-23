---
status: in-progress
category: architecture-decision
last_updated: 2026-12-07
---

# ADR 0003 — Bounded turn planning

## Context

A single-intent classifier can miss part of a mixed request, such as a price question followed by an opening-hours question.

## Decision

Interpret ordinary AI-backed turns as a validated TurnPlan with up to four actions and at most one stateful action. Resolve actions through an application allowlist. Keep identity, authorization, confirmation, writes, and response composition in application code. Recheck the draft before applying a plan prepared during inference.

Expose only each action's allowable arguments in the provider schema. A correction is a partial update whose omitted fields preserve the current draft. Dates and time preferences that affect a booking come from the current customer's explicit terms or from an existing validated draft. When the application cannot resolve a correction, it clears the affected draft and its confirmation before asking again. Appointment lookup requires an affirmative request in the current turn.

## Consequences

Ordinary catalog and opening-hours questions in Ollama mode now exercise the planner. Earlier bypass timing samples describe the former routing. Invalid or ambiguous plans can request clarification. Evaluation of grounded response composition is a future roadmap item.

## Evidence and status

Implemented and verified through scripted replay and the scoped hosted ten-slot sequence. The application continues to compose responses deterministically. Grounded response composition and pilot release have separate acceptance criteria. [Plan schema](../../../app/ai/turn_plan.py) · [Business tool resolver](../../../app/business/tools.py) · [Evaluation evidence](../ai-evaluation.md#hosted-ten-slot-revalidation)
