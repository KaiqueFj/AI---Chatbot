---
status: historical
category: stabilization
last_updated: 2026-12-09
---

# WhatsApp technical stabilization

December 8, 2026 · Windows PC · Base revision `5755aa7`

## Incident evidence

Correlation joined the local staging inbox, receipt, outbox and delivery attempt using their existing keys in a read-only connection. The review compared receipt hashes against the supplied phrases. Diagnostic output used categories, local row numbers, timestamps and attempt counts, with customer and Meta identifiers, raw messages, credentials and customer state omitted. The store retained receipts but no transcript rows or raw planner outputs for these turns.

| Symptom | Verified cause or limit |
| --- | --- |
| Repeated afternoon request returned morning slots | Two exact receipt matches at 22:34 and 22:41 contained morning offers. The historical parser did not translate a named period into a time constraint, as reproduced in the earlier disposable replay. Current code parses `à tarde` into 12:00 inclusive through 18:00 exclusive and applies it before rendering offers. New replay coverage repeats a fresh request with an omitted or invented model time. Historical model output and the precise revision loaded by each worker at those times could not be recovered. |
| Named-service price appeared to return an empty appointment list | The exact supplied price phrase did not match a retained receipt. The empty-list reply at 23:15 matched the explicit next-appointment query. A valid injected appointment-lookup action did not reproduce the wrong reply on the current checkout. The application already prioritized the grounded price, but unnecessarily called inference first. The change returns a grounded single-service price directly, including during a booking draft. |
| Reply at 23:15 appeared to be for the 22:46 request | The two 22:46 events entered the inbox at 22:46:21 and 22:46:33 and their own replies were marked read at 22:46:25 and 22:46:51. The 23:15 event entered at 23:15:31 and its own lookup reply was marked read at 23:15:36. All three took one inbound and one outbound attempt. The retained staging evidence rules out a 29-minute retry or backlog for those turns. Handset presentation and any message outside the retained records remain unverified. |

The bootstrap has a demo default and a local Ollama override for `qwen2.5:3b`. The latest reload handoff records the Ollama configuration. Neither expected local listener (8001 or 11434) was reachable during this review, so no currently serving provider could be verified and no incident could be attributed to model output. The runtime and callback were left untouched. [Prior runtime evidence](handoffs/index.md#retired-workspace-handoffs)

## Repository health

Largest tracked application and test files by bytes include `app/agent.py` (84,319 bytes, 1,585 lines), `tests/test_turn_plan.py` (33,871 bytes, 662 lines), `app/static/app.js` (28,110 bytes, 697 lines) and `tests/test_whatsapp_inbox.py` (25,316 bytes, 532 lines). The local development guide is 40,346 bytes and the AI evaluation record 33,037 bytes. The 31,282-byte salon catalog is active configuration. Source figures use the baseline Git blobs and count blank lines.

| Candidate | Evidence, benefit and risk |
| --- | --- |
| Split temporal parsing and planner transport out of `app/agent.py` | The module contains normalization, temporal parsing, SDK transport, interpretation, draft and confirmation handling, and rendering. Extract pure parsing first behind existing entry points. Booking and rescheduling share these functions, so use the time, continuity and confirmation tests before moving code. |
| Review `parse_ai` and the legacy filter after `Agent.interpret` | Supported Ollama/OpenAI modes branch into TurnPlan and demo has its own return. The trailing classifier route is still reachable for unsupported direct modes, and the local comparison test explicitly calls `parse_ai`. Removal requires validating supported callers and replacing or preserving the benchmark comparator. |
| Consolidate deterministic recognition after parity tests | Demo and planner paths each recognize FAQs, service and time constraints, and confirmation. Their precedence differs. Share proven rules incrementally with tests for mixed intent, negation and pending proposals. |
| Review overlapping benchmark runners and move test dependencies only after CI audit | `benchmark_local.py`, `benchmark_conversation.py` and `benchmark_turn_plan.py` serve documented timing, conversation and semantic checks. Removing them would break documented workflows. Core and optional dependencies have identifiable app, test, timezone, PostgreSQL or audio roles. No dependency removal is supported by this pass. |
| Archive old ignored logs after runtime ownership and retention review | Legacy `runtime.err` (251,888 bytes) and `tunnel.err` (123,724 bytes) are local ignored files. The tracked file scan found no logs, staging databases or `data/` output. Preserve current logs, lock files, models, databases and migrations. |

## Context and cleanup

**Codex development context.** Root `AGENTS.md` measured 4,437 bytes, the prior active contract 535, the checkpoint 5,950, and the two repository skill files 1,657 and 1,484. The workflow documents skill discovery and on-demand reading of task files. Project metadata and workspace docs totaled 48,992 bytes on disk across 24 files at baseline. Those disk sizes are not loaded-token measurements. The exact client prompt and host-level overhead were unavailable. The workflow now delegates task selection to the repository instructions instead of repeating startup rules. The README and handoff were corrected to reflect the completed handset verification.

**Application inference context.** The simulated actual salon availability payload measured 10,670 on the byte-based bound, including the 500-unit framing reserve. System and user messages measured 856 and 5,957 UTF-8 bytes. This was a stubbed SDK capture without history or a draft. The configured limits are 12,000 for Ollama and 6,000 for hosted planning. The guard trims optional history before rejecting mandatory context. A named-service price now submits zero inference requests. The system prompt repeats some schema guidance, and the draft is summarized at caller and transport boundaries. Measure a smaller context against the controlled corpus before removing any instructions, aliases or schema fields. No live inference token usage was measured.

## Verification

- Focused controlled replay passed 6 tests with 43 deselected. It exercised the real catalog price, draft preservation, repeated afternoon requests with faulty planner outputs, and confirmation safeguards.
- Full offline Windows suite passed 479 tests with 60 skips in 165 seconds using `python -m pytest -q --basetemp=.venv/stabilization-final -o faulthandler_timeout=45`. The sandboxed run hung in Windows loopback setup for Starlette TestClient. The completed run used local loopback and reported two warnings for the Starlette client deprecation and pytest cache permissions.

## Next milestone

The operator accepted stabilization and reported successful manual handset revalidation. That closed the staging validation cycle. No automated handset check was run during the follow-on milestone.

## Maintainability and runtime context

Pure temporal rules moved to `app/temporal.py`. The agent retains the São Paulo clock boundary through `now()` and passes the date to the parser. Legacy classification remains available to its application fallback and local benchmark consumers. Named price shortcuts require a complete price question for an exact catalog label or alias. Contextual prices and compound requests continue through the planner and existing safety checks. The SDK boundary still allowlists draft fields once before serialization.

The before and after captures used the configured salon catalog and schedule, December 8 in São Paulo, `qwen2.5:3b` request options, the same afternoon request, empty history and draft, and a stubbed SDK. The figures below are additive serialized UTF-8 budget units. Escaping explains the difference from the standalone message byte counts.

| Component | Before | After |
| --- | ---: | ---: |
| User message, including catalog, schedule, professionals, draft, history and current request | 6,620 | 6,457 |
| System instructions | 886 | 803 |
| Response schema | 2,517 | 2,517 |
| Request envelope and options | 147 | 147 |
| Framing reserve | 500 | 500 |
| **Total of 12,000** | **10,670** | **10,424** |

Removed catalog aliases that exactly duplicated an ID, display name, or another alias, plus redundant ISO and clock format guidance and one single-action example. The catalog list fell from 5,692 to 5,553 raw bytes. The rest of the raw user message included 35 bytes for professionals, 31 for opening hours, 11 for weekdays, 2 each for draft and history, and 50 for the current request, plus labels and JSON structure. The system message fell from 856 to 783 raw bytes. Service records, distinct aliases, schedules, professional names, schema, history limits and draft allowlist were preserved. The one-pass draft summary saves local work with no measured payload change. This capture did not measure real-model token counts, latency or semantic accuracy.

The prior Starlette warning comes from its TestClient HTTP backend compatibility path. The prior pytest warning came from writing `.pytest_cache` in the restricted workspace. Disabling pytest's cache provider for this run avoids the cache warning without changing permissions or dependencies.

The first broad run caught a regression where general price questions could let a faulty planner rearm an expired offer. General price questions retain the existing grounded recovery path. A standalone contextual price request accepts only grounded price actions from the planner. The focused recovery and planner suites passed 68 tests with one opt-in skip. The final offline run, `python -m pytest -q -rs -p no:cacheprovider --basetemp=.venv/maint-final -o faulthandler_timeout=45`, passed 481 tests in 114 seconds. The 60 opt-in skips covered 52 local PostgreSQL tests and eight real Ollama tests. Only the Starlette warning remained.

The operator accepted the maintainability pass. Local checkpoint `a10022a` closes technical stabilization. Development continues with Studio John Moraes as the simulated business. Pilot sign-off and onboarding are deferred. [Current priorities](../../ROADMAP.md#current-priorities)
