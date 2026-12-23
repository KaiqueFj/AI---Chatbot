---
status: current
category: index
last_updated: 2026-12-23
---

# AtendeFlow engineering knowledge base

Open the repository as an Obsidian vault or browse these notes in GitHub. Use the topic links to retrieve only the material needed for a task.

| Topic | Start here |
| --- | --- |
| Product overview and delivery status | [Overview](../../README.md) and [milestones](../../ROADMAP.md) |
| Runtime components, data flow, and trust boundaries | [System architecture](architecture.md) |
| Design rationale and consequences | [Architecture decision records](#architecture-decision-records) |
| Model benchmarks, semantic evaluation, and evidence limits | [AI evaluation](ai-evaluation.md) |
| Known issues and production gates | [Known issues and pilot blockers](pilot-blockers.md) |
| December WhatsApp incidents and repository health | [Technical stabilization](technical-stabilization.md) |
| Test selection and acceptance criteria | [Testing and acceptance](testing.md) |
| Local operations, incident recovery, and pilot rehearsal | [Operational runbooks](runbooks.md) |
| Priorities and feature checklist | [Product roadmap and backlog](../../ROADMAP.md) |
| Current engineering checkpoint and execution contract | [Current state](../../CURRENT_STATE.md) · [Task registry](../workspace/TASKS.md) |
| Web client and API | [Next.js migration](next-dashboard.md) and [API contract](dashboard-api.md) |

The [README](../../README.md) covers product orientation and quick start. The [local development guide](../LOCAL_DEVELOPMENT.md) owns commands and API examples, the [configuration guide](../CONFIGURATION.md) owns settings, and the [observability guide](../OBSERVABILITY.md) owns telemetry and historical measurements.

## Maintenance

- Give each new note one topic and YAML properties `status`, `category`, and `last_updated` in YYYY-MM-DD format. Use relative Markdown links to the authoritative source.
- Use `current` for maintained reference notes, `accepted` for established decisions, `in-progress` for decisions under implementation or validation, `proposed` for unaccepted decisions, `superseded` for replaced decisions, and `historical` for dated handoffs. State the scope of implementation and validation in the note.
- Update only affected sources. Record evidence with its scope and any pending checks. Keep architectural rationale in ADRs and actionable continuation details in the current state and active task. [Agent maintenance instructions](../../AGENTS.md)

## Architecture decision records

| ADR | Status | Decision |
| --- | --- | --- |
| [0001](decisions/0001-confirmed-transactional-bookings.md) | Accepted | Confirm and persist appointment changes through the booking domain. |
| [0002](decisions/0002-isolated-whatsapp-runtime.md) | Accepted | Run WhatsApp ingress and workers separately from the private dashboard. |
| [0003](decisions/0003-bounded-turn-planning.md) | In progress | Use bounded turn planning with application-owned execution. |

Use the next numeric ID for a new decision. Record the context, decision, consequences, and verification. The first two records describe existing design choices retrospectively. Link the replacement when a decision is superseded.
