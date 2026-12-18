---
status: accepted
category: architecture-decision
last_updated: 2026-12-07
---

# ADR 0002 — Isolated WhatsApp runtime

## Context

The WhatsApp callback needs a narrow ingress surface and timely acknowledgment, while inference and reply delivery can take longer or fail.

## Decision

Run the single-shop webhook and workers in a separate loopback process. Keep the dashboard private. Acknowledge inbound text after durable inbox acceptance, then process it in order per conversation. Commit inbox completion and the pending reply alongside the conversation and booking changes. Dispatch replies from the outbox.

## Consequences

The private dashboard and WhatsApp service must share the intended shop configuration and database. Retry and recovery depend on persisted queue state. Live use requires a separately verified HTTPS ingress and operator rehearsal.

## Evidence

[WhatsApp launcher](../../../app/whatsapp_runtime.py) · [HTTP service and workers](../../../app/whatsapp_http.py) · [Signed ingress and delivery tests](../../../tests/whatsapp/test_whatsapp_http.py) · [Operations](../runbooks.md)
