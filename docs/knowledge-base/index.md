---
status: current
category: index
last_updated: 2026-12-09
---

# AtendeFlow engineering knowledge base

Open the repository as an Obsidian vault or browse these notes in GitHub. Use the topic links to retrieve only the material needed for a task.

| Topic | Start here |
| --- | --- |
| Product overview and delivery status | [Product status](product-status.md) |
| Runtime components, data flow, and trust boundaries | [System architecture](architecture.md) |
| Independent local dashboard and acceptance | [Dashboard migration](next-dashboard.md) · [Dashboard API](dashboard-api.md) |
| Design rationale and consequences | [Architecture decision records](decisions/index.md) |
| Model benchmarks, semantic evaluation, and evidence limits | [AI evaluation](ai-evaluation.md) |
| Known issues and production gates | [Known issues and pilot blockers](pilot-blockers.md) |
| December WhatsApp incidents and repository health | [Technical stabilization](technical-stabilization.md) |
| Test selection and acceptance criteria | [Testing and acceptance](testing.md) |
| Local operations, incident recovery, and pilot rehearsal | [Operational runbooks](runbooks.md) |
| Priorities and feature checklist | [Product roadmap and backlog](../../ROADMAP.md) |
| Current engineering checkpoint and execution contract | [Current state](../../CURRENT_STATE.md) · [Active task](../../ACTIVE_TASK.md) |
| Historical checkpoints | [Session handoffs](handoffs/index.md) |

The [README](../../README.md) covers product orientation and quick start. The [local development guide](../LOCAL_DEVELOPMENT.md) owns commands and API examples, the [configuration guide](../CONFIGURATION.md) owns settings, and the [observability guide](../OBSERVABILITY.md) owns telemetry and historical measurements.

## Maintenance

- Give each new note one topic and YAML properties `status`, `category`, and `last_updated` in YYYY-MM-DD format. Use relative Markdown links to the authoritative source.
- Use `current` for maintained reference notes, `accepted` for established decisions, `in-progress` for decisions under implementation or validation, `proposed` for unaccepted decisions, `superseded` for replaced decisions, and `historical` for dated handoffs. State the scope of implementation and validation in the note.
- Update only affected sources. Record evidence with its scope and any pending checks. Keep architectural rationale in ADRs and actionable continuation details in the current state and active task. [Agent maintenance instructions](../../AGENTS.md)
