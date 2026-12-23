---
status: accepted
category: architecture-decision
last_updated: 2026-12-23
---

# ADR 0001 — Confirmed transactional bookings

## Context

Chat turns can be ambiguous, retried, or concurrent. Availability may change after an offer.

## Decision

Require explicit confirmation before booking, rescheduling, or cancellation. Apply writes with BookingStore after checking ownership and current availability. Persist the appointment change, draft update, and keyed request receipt in the same transaction.

## Consequences

A failed reschedule preserves the original appointment. Retrying the same keyed request can replay the original reply after restart. Professional and customer conflicts are checked again at commit, so a proposed slot may become unavailable.

## Evidence

[BookingStore](../../../app/booking/store.py) · [Conversation transaction](../../../app/dialogue/conversation.py) · [Durable chat tests](../../../tests/conversation/test_durable_chat.py) · [Reschedule tests](../../../tests/booking/test_reschedule.py)
