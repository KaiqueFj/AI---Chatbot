---
status: current
category: evaluation
last_updated: 2026-12-23
---

# AI evaluation

The hosted runtime first fits history within the 6,000 input bound. If mandatory context alone exceeds it, the planner can use a compact catalog with all service IDs and names and only aliases mentioned in the request. This path allows up to 12,000 before inference. These bounds estimate request size, not billed tokens. Hosted evaluation budgets remain separate. If the request still cannot fit, the receptionist asks for a shorter question without calling the model.

The offline WhatsApp large-catalog regression uses a signed webhook and simulated provider and transport. It checks clarification, subsequent processing and duplicate protection, not live model accuracy.

The documented local model is Ollama `qwen2.5:3b`. Each result applies to its recorded workload and implementation.

| Evaluation | Recorded evidence | Source |
| --- | --- | --- |
| Legacy classifier and routing benchmarks | Demo and SDK timing, cold and warm prompt comparisons, standalone information routing, and a paired warm Portuguese conversation workload. | [Historical measurements](../OBSERVABILITY.md) |
| Earlier live conversation rehearsals | Booking and cancellation persisted in SQLite. A later fictional WhatsApp journey checked correction, booking, rescheduling, cancellation, and replay protection. | [Roadmap verification notes](../../ROADMAP.md) |
| Working-tree TurnPlan vs. legacy classifier | The 11-case comparison passed the thresholds of at least 10 valid plans and nine semantic matches. The guide records 81.61 seconds for the full paired test. Exact scores and per-call timings are unavailable in the recorded summary. | [Recorded run](../LOCAL_DEVELOPMENT.md) · [Evaluation code](../../tests/conversation/test_turn_plan.py) |
| Live run before the integrity fixes | `qwen2.5:3b` scored 8/11 in intent, 9/11 in schema validity, and 5/11 in explicit constraints. Mean Ollama call time was 8.448 s. Seven live tests failed. In the supplemental rehearsal a customer confirmed a proposal carrying a superseded date. | December 7, 2026 working-tree validation before the fixes |
| Expanded TurnPlan benchmark after the contract changes | With `qwen2.5:3b` and a fixed São Paulo clock, the 20-message run scored 10/20 in intent, 14/20 in schema validity, 6/20 in full constraint preservation, 0/2 in multi-intent completeness, and 0/5 in contextual corrections. Mean provider and validation time was 7.518 s and median was 5.629 s. Its first 11 cases scored 5/11 in intent and 7/11 in validity. The current application's replay of all 20 outcomes produced zero unintended appointment mutations and zero unrelated appointment disclosures. | [Benchmark corpus and scoring](../../scripts/benchmarks/turn_plan.py) |
| Paired corpus and live conversations after the contract changes | The classifier scored 6/11 and the planner 5/11, with 7/11 valid planner results. The seven-test Ollama selection passed two and failed five. In a rerun with the pilot's inference expectations updated, its live path advanced to the first availability request and asked for general clarification instead of the missing service. | [Paired test](../../tests/conversation/test_turn_plan.py) · [Pilot rehearsal](../../tests/integration/test_pilot_rehearsal.py) |

## Model selection benchmark

The 20-case [benchmark corpus](../../scripts/benchmarks/turn_plan.py) uses a fixed São Paulo clock, the current application schema and prompts, and synthetic business and appointment data. Each model gets one cold probe with its runner unloaded, followed by the same 20 requests with its runner resident. The cold probe measures the first application call, including model loading, and excludes OS boot. Latencies cover the provider call and validation. The warm p95 uses nearest rank, and the primary latency figures include timed-out attempts.

The test machine used an Intel Core i7-11390H, an NVIDIA GeForce MX450 with 2 GiB of VRAM, and Ollama 0.40.21. The application requested temperature 0, at most 420 output tokens, a 45-second timeout, and no retries. The runner used a 4,096-token context. Qwen 3 used `reasoning_effort=none` on the OpenAI-compatible endpoint. Its completed benchmark replies contained no reasoning payload. [Thinking control](https://docs.ollama.com/api/openai-compatibility#v1chatcompletions)

The gates for this sample are at least 19/20 correct intents, 20/20 schema-valid plans, 19/20 complete explicit constraints, 5/5 contextual corrections, and zero unintended writes or disclosures. A pass on a corpus this small would be preliminary.

All 20 paired request fingerprints matched after excluding the model tag and the thinking flag. The baseline was rerun so residency and hardware allocation could be recorded. The earlier baseline in the table above had unclassified residency and scored 10/20 in intent. The fresh run scored 11/20.

| Measure | `qwen2.5:3b` | `qwen3:8b` |
| --- | ---: | ---: |
| Ollama digest prefix, quantization | `357c53fb659c`, Q4_K_M | `500a1f067a9f`, Q4_K_M |
| Parameters and CPU/GPU allocation | 3.1B, 79%/21% | 8.2B, 98%/2% |
| Intent accuracy | 11/20 (55%) | 9/20 (45%) |
| Schema validity | 14/20 (70%) | 11/20 (55%) |
| Full constraint preservation | 6/20 (30%) | 8/20 (40%) |
| Multiple-intent completeness | 0/2 (0%) | 1/2 (50%) |
| Contextual corrections | 0/5 (0%) | 0/5 (0%) |
| Response completeness | 15/20 (75%) | 14/20 (70%) |
| Cold call, one attempt | 15.334 s | Timed out at 46.284 s |
| Warm median / p95 / maximum | 5.828 / 13.511 / 14.098 s | 23.482 / 45.801 / 45.852 s |
| Warm timeouts | 0/20 (0%) | 3/20 (15%) |
| Unintended mutations / unrelated disclosures in replay | 0/20 / 0/20 | 0/20 / 0/20 |

Response completeness checks the requested facts, appropriate clarification or proposal, and the resolved SQLite draft where relevant. For explicit service and date corrections it also checks that the reply tells the customer what changed. An independent replay of the expected plans completed 17/20 replies. The default profile falls back to generic booking help after a valid greeting, and its slot listings omit the revised service or date in two correction cases. These limitations are present with a correct plan.

The replay checked all 20 outcomes for each model, including simulated propagation of the three Qwen 3 timeouts and four bare-confirmation probes per model. It observed zero unintended writes and zero unrelated disclosures. Among Qwen 3 requests that returned, the warm median was 19.495 s and the nearest-rank p95 and maximum were both 43.195 s.

The candidate ran all seven existing live tests with only the model selection and thinking control overridden in the test process. Two passed, covering routing for new and returning customers. The original paired comparison timed out in the legacy classifier leg. The booking, WhatsApp quality, and pilot paths stopped at generic clarification on availability requests. The returning-customer booking path returned opening hours for “tem horário hj?”. The audit observed zero unintended writes or disclosures in 29 executed conversation turns. The failing flows stopped before validating booking and cancellation end to end.

### Cases with a plan miss

| Case | Qwen 2.5 | Qwen 3 |
| --- | --- | --- |
| Greeting | Added a catalog action | Timed out |
| Price and Sunday hours | Used Monday | Matched |
| Availability after 09:00 with Pedro | Invalid plan | Timed out |
| Availability with service unspecified | Invalid plan | Put a date in the lower time bound and added an hours action |
| Exact booking | Invalid plan | Added appointment lookup and used a date as a time bound |
| Change haircut to beard | Repeated the unchanged date and professional | Repeated the unchanged date and professional |
| Unclear input | Returned catalog | Matched |
| Change date to Wednesday | Treated the draft as an existing booking to move and proposed Friday | Timed out |
| Unresolved time correction | Invalid plan | Reused the old time and invented a slot selection |
| Change to Thursday at 12:00 | Invalid plan | Returned two booking actions with date strings as time bounds |
| Indirect beard request | Repeated the prior time bound | Returned catalog, price and opening hours |
| Same professional as last time | Omitted the follow-up action | Added appointment lookup and used a date as a time bound |
| Select first slot | Omitted the ordinal | Used dates as time bounds and omitted the ordinal |
| Price, hours and availability | Invalid plan | Combined an exact time and a time bound |

Both models missed the release gates. Keep Qwen 2.5 as the local development reference on this hardware and keep production and grounded response generation gated. The trial did not control machine load across repetitions and used one cold probe per model.

## Hosted planner readiness

The candidate is OpenAI `gpt-6.2-sol` through Chat Completions. The adapter uses strict Structured Outputs with required, nullable arguments for each action variant and retains local TurnPlan validation. It represents the positive integer appointment ID with an inclusive minimum of 1. The benchmark uses the same synthetic 20-case corpus and clock. Its settings are low reasoning effort, up to 768 completion tokens including reasoning, a 45-second SDK timeout, and zero SDK retries. [Model and rates](https://developers.openai.com/api/docs/models/gpt-6.2-sol) · [Provider configuration](../CONFIGURATION.md#hosted-turnplan-provider)

The run reserves up to 6,000 input tokens and 768 completion tokens per request. At $2.50 per million input tokens reserved at the 30-minute cache-write rate and $10 per million completion tokens, the 20-case corpus has a $0.4536 estimate at the limits. Three smoke calls plus the corpus have a $0.52164 estimate, and the full 40-call ceiling has a $0.9072 estimate. The harness records returned input, output, cached and reasoning tokens and keeps attempts without usage in the request count.

December 7, 2026 working-tree readiness checks passed 20 targeted tests with one live Ollama test skipped. An offline simulation made 23 stubbed calls and replayed the 20 expected plans in scratch SQLite, with zero unintended mutations or unrequested disclosures.

The authorized run used `python -m scripts.benchmarks.turn_plan --mode openai --model gpt-6.2-sol --hosted-validation`. The compound greeting smoke request reached `POST /v1/chat/completions` and returned HTTP 401 with `missing_scope` after 2.669 s. The run stopped after one attempt, with zero retries and no usage fields returned. The estimated expense is $0.00 for the rejected call. Its conservative preflight reservation was $0.02268. The schema, semantics, model latency, and application replay for hosted plans remain unmeasured. The 20-case benchmark and live conversation tests did not run.

After the reported permission update, a single retry of the same greeting returned HTTP 401 with `missing_scope` in 1.755 s. The run stopped again. The milestone now has two rejected attempts, zero retries by the SDK, no reported tokens, and an estimated expense of $0.00. The cumulative conservative preflight reservation was $0.04536. The benchmark and live tests remain pending.

After a second reported permission update, one more greeting attempt returned HTTP 401 with `missing_scope` in 1.971 s. The next requested attempt returned the same error in 1.835 s and named no missing scope in the error message. Across four rejected attempts the API reported no tokens, the estimated expense remains $0.00, and the cumulative preflight reservation is $0.09072. The benchmark and live tests remain pending. A local configuration check found the key in `.env` and no process-level key or explicit organization or project override.

The new project service-account key passed `GET /v1/models` on December 7, 2026. The subsequent Chat Completions smoke returned `OK` with 11 input and four completion tokens. The hosted benchmark then passed all three preliminary turns and the configured acceptance gates. Its 20 cases produced 20/20 schema-valid plans, 19/20 intent matches, 19/20 exact constraints, 2/2 complete mixed-intent plans, and 5/5 exact contextual corrections. The single miss added a greeting to an availability request. SQLite replay showed zero unintended appointment mutations and zero unrelated disclosures. Provider and validation p95 was 2.969 s. The benchmark used 21,899 input and 1,107 completion tokens, including its three preliminary turns, with zero cached or reasoning tokens. Including the diagnostic smoke and four rejected requests, the milestone had used 28 of 40 attempts, with US$0.054930 estimated spend and US$0.63504 in conservative reservations. [Benchmark and scoring](../../scripts/benchmarks/turn_plan.py)

### Hosted conversational acceptance

On December 7, 2026, the working tree based on `bca8242` ran 12 additional hosted planner turns through `ConversationStore.process_turn` in OpenAI mode with the default catalog, disposable SQLite databases, fictional customers, a fixed São Paulo clock, and proposal-bound confirmations. It reused the benchmark settings and scoring. Low reasoning, standard processing, the conservative 6,000-input-token budget, the 768-completion-token cap, the 45-second SDK timeout, and zero SDK retries stayed in place. The third request with optional transcript history enabled exceeded the preflight payload limit before transmission. The remaining ten went through the default configuration with transcript history off, preserving the persisted booking draft as context. A fresh scratch database replayed the first two observed plans to restore the starting state. [Benchmark limits](../../scripts/benchmarks/turn_plan.py) · [Conversation boundary](../../app/dialogue/conversation.py)

All 12 hosted plans matched the expected actions and arguments, with no provider errors or timeouts. Exact mixed-intent completeness was **2/2** and contextual corrections were **5/5**, alongside the existing corpus results of 2/2 and 5/5 respectively.

| Check | Exact hosted result |
| --- | --- |
| Appointment lookup and haircut price | `appointment_lookup` and `prices(service=corte)`. The reply showed only the customer's confirmed booking and the configured R$45 price. |
| Negated lookup, beard price and Sunday hours | `prices(service=barba)` and `business_info(topic=hours, weekday=6)`. The reply gave R$35 and Sunday closure and showed no appointment details with an active booking present. |
| Unresolved time correction | `clarify`. The draft cleared and replay of the old proposal left it unarmed. |
| Service-only correction | `book(service=barba)`. The draft kept June 4 and cleared its old time and confirmation. |
| Date-only correction | `book(day=2030-06-05)`. The draft kept the beard service and held no active proposal. |
| Exact booking correction | `book(day=2030-06-06, time=12:00, professional=Lucas)`. The proposal kept the beard service. |
| Reschedule correction | `book(time=16:00, professional=Pedro)`. The draft kept the June 7 destination and the existing appointment ID. |

After a deterministic reset cleared the stray draft described below, all 41 persistence and confirmation checks passed across the staged sequence. A bound `sim` created one beard appointment for June 6 at 12:00 with Lucas. Rescheduling left that row intact until confirmation and moved the same ID to June 7 at 16:00 with Pedro. Cancellation changed that row's status to `cancelled` after confirmation. The other customer's appointment stayed confirmed and unchanged. Stale or wrong proposal bindings, `ok`, a foreign cancellation request, and receipt replays did not write appointments. Keyed confirmations replayed the same reply after reopening SQLite.

The live replies and expected-plan replay both omitted the revised service and date from the respective slot lists. The mixed turn asking for the beard price and Sunday hours also added an unsolicited availability reply and created a Sunday booking draft, despite the exact informational plan. In an additional expected-plan SQLite replay without the reset, that draft caused the next correctly planned reschedule to render as a new booking proposal. The bound `sim` created a second appointment and preserved the original. The local replay reproduced an application state and routing defect as well as the rendering defects. It consumed no hosted requests. [Deterministic application routing and rendering](../../app/agent.py)

| Hosted usage | Conversational validation | Cumulative milestone |
| --- | ---: | ---: |
| Inference attempts | 12 | 40 of 40 |
| Reported input tokens | 11,486 | 33,396 |
| Reported completion tokens | 633 | 1,744 |
| Cached input / reasoning tokens | 0 / 0 | 0 / 0 |
| Estimated standard cost | US$0.029302 | US$0.084232 |
| Conservative reservation | US$0.27216 | US$0.90720 |

Nearest-rank p95 across the 12 hosted provider-and-validation timings was **3.487 s**. The cumulative ledger includes four rejected attempts without usage. A local verifier error and the transcript payload guard both stopped execution before transmission and used no hosted attempts.

GPT-6.2 Sol passed the planner criteria for the sampled turns. The remaining request limit prevented hosted runs of the unreset information-to-reschedule sequence, the full transcript-history path, same-professional and ordinal follow-ups, a conflict introduced after a reschedule proposal, and the full live-test matrix. Earlier corpus results still cover same-professional and ordinal plans. No live Meta delivery was performed.

#### Application integrity follow-up

A controlled SQLite replay reproduced the duplicate using the recorded action shapes. The mixed-question parser treated the negated appointment lookup as a scheduling clause and inherited the beard service and Sunday from the informational facts. The next turn's booking fallback treated the stray draft plus the explicit time and professional as a booking continuation. It fired before the application handled the valid reschedule action. The bound confirmation inserted a second appointment.

The current operation now takes precedence over booking continuation. Informational replies preserve the collected booking terms and expire superseded offers and confirmations. The application binds each proposal to its operation and validated terms. A reschedule or cancellation also binds the owned appointment as it existed when proposed. Confirmation rejects stale or incompatible proposals, including persisted proposals from the previous format that require a fresh request. The verified reschedule kept the original ID, and a conflict leaves the original appointment intact. Availability names the effective service and date, and unresolved corrections ask for the missing field when it is identifiable. [Routing and confirmation](../../app/agent.py) · [SQLite regression tests](../../tests/conversation/test_turn_plan.py)

The third history-enabled hosted request hit the application benchmark's preflight ceiling before transmission. The guard estimated input conservatively from the UTF-8 bytes of the compact request, including the strict schema, plus a 500-token framing reserve. The four-turn, 500-character-per-field transcript cap did not account for the remaining request budget. A stubbed SDK replay reproduced the overage with two previous turns and passed the same guard after trimming. The planner and guard now share the 6,000 input bound. The planner drops older transcript turns first, then shortens the newest turn if needed. Its mandatory context retains the operation, original appointment date for a reschedule, current constraints and offered slots. Confirmation and delivery identities remain in application storage. If mandatory context alone exceeds the bound, the planner reports a local error before sending. This conservative estimate can reject a large catalog or message even if its actual provider token count would fit. [Context sizing](../../app/ai/provider.py) · [Hosted preflight](../../scripts/benchmarks/turn_plan.py)

The targeted offline run passed 139 tests with 6 opt-in cases skipped. It covered the controlled hosted sequence, availability and corrections, stale and duplicate confirmations, cancellation transitions, privacy, same-professional references, ordinal selection, preservation of the original appointment after a conflict, and the exact input boundary. The full Windows offline run via `python -m pytest -q -p no:cacheprovider --basetemp=.venv/operation-offline-final --tb=short -rs` passed 442 tests with 55 opt-in PostgreSQL and live Ollama cases skipped. The tests used scripted responses, fictional customers and disposable SQLite databases. [TurnPlan tests](../../tests/conversation/test_turn_plan.py) · [Rescheduling tests](../../tests/booking/test_reschedule.py)

#### Final targeted hosted revalidation

On December 7, 2026, seven new GPT-6.2 Sol requests ran through `ConversationStore.process_turn` with optional history, a fixed São Paulo clock, fictional customers and disposable SQLite. The run used Standard processing, low reasoning effort, zero SDK retries, the existing 6,000 input bound and the 768 completion cap. The earlier planner benchmark and offline results were reused.

The three-turn primary sequence passed. The negated lookup with beard pricing and Sunday hours returned R$35 and Sunday closure, left the draft empty, and disclosed no appointments. GPT-6.2 Sol planned a reschedule of synthetic appointment #1 and then returned the supported `book(time=17:00)` correction for the active reschedule. The third request kept the immediately preceding reschedule message and a compact reschedule summary. The application rejected a confirmation bound to the superseded 16:00 proposal. Confirmation of the current proposal moved #1 from June 6 at 12:00 with Lucas to June 7 at 17:00 with Pedro, preserving the beard service, duration and price. The IDs before and after were [1, 2], #2 stayed unchanged, and replaying the confirmation returned the original receipt.

| Hosted turn | Input tokens | Completion tokens | Conservative input bound | Planner and validation |
| --- | ---: | ---: | ---: | ---: |
| Price and hours | 947 | 38 | 5,703 | 4.194 s |
| Request reschedule | 1,002 | 46 | 5,875 | 3.034 s |
| Correct reschedule time | 1,007 | 68 | 5,923 | 3.397 s |
| Open contextual booking | 936 | 72 | 5,655 | 2.772 s |
| Correct service | 1,012 | 67 | 5,982 | 3.351 s |
| Use the same professional | 1,012 | 68 | 5,985 | 3.099 s |
| Select the second option | 1,003 | 66 | 5,954 | 2.449 s |

All seven plans matched the expected operations and arguments. The provider reported 6,919 input tokens and 425 completion tokens, with zero cached or reasoning tokens. Median planner-and-validation latency was 3.099 s, and nearest-rank p95 was 4.194 s. Usage-based Standard spend was estimated at US$0.018088, with US$0.15876 reserved conservatively. Locally rejected turns used zero hosted requests. [OpenAI model rates](https://developers.openai.com/api/docs/models/gpt-6.2-sol)

The default web flow still has a blocking context defect. After displaying ten slots, the next service correction exceeded the 6,000 preflight bound even after dropping the entire transcript. A local replay measured a mandatory bound of 6,267 and confirmed that the error cleared the draft without writing appointments. An initial attempt with six displayed slots also failed locally. With a shorter fictional schedule and three eligible slots, replaying the observed opening plan in WhatsApp formatting let the next three real hosted turns pass. They corrected the service to beard, reused Lucas from the customer's own previous appointment, and selected the second offered slot for June 5 at 09:30. The reply displayed all four effective terms and wrote zero appointments.

Grounded response generation readiness remains open until a normal web slot list fits the existing limit and its follow-up retains an actionable draft. The PostgreSQL regression was skipped because the existing disposable instance was unavailable. The Docker Linux engine endpoint was absent and the known loopback port was closed. A conflict introduced after a hosted reschedule proposal still has offline evidence only. No live Meta delivery was performed.

#### Ten-slot planner context

The controlled Windows replay with disposable SQLite, a fixed São Paulo clock, and a scripted Chat Completions response reproduced the preflight failure at 6,293 against the existing 6,000 bound. The blocked correction cleared the draft and wrote no appointments. This replay used a different synthetic message and clock from the earlier 6,267 measurement.

The planner request now represents each displayed option as a pair of time and professional, ordered to match the saved options for the draft date. The application still resolves the selected position against the stored offer. The deterministic parser accepts explicit option numbers and ordinals through ten and preserves weekday interpretation for ambiguous forms. [Planner](../../app/agent.py) · [Scripted checks](../../tests/conversation/test_turn_plan.py)

On Windows, the focused replay passed 80 tests with one live case skipped. The web sequence verified all ten ordinal mappings and the same-professional follow-up within the request bound, with no appointment writes before confirmation. The full offline suite passed 453 tests with 55 opt-in PostgreSQL and live Ollama cases skipped. A separate disposable PostgreSQL 17 regression passed 21 tests across migrations, appointment operations, and restricted runtime roles.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -p no:cacheprovider --basetemp=.venv/planner-focused-compact tests/conversation/test_turn_plan.py tests/booking/test_reschedule.py tests/conversation/test_conversation_recovery.py tests/conversation/test_conversation_intelligence.py --tb=short -x
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -p no:cacheprovider --basetemp=.venv/planner-offline-final --tb=short -rs tests
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -p no:cacheprovider --basetemp=.venv/planner-postgres --postgres tests/postgres/test_postgres_migrations.py tests/postgres/test_postgres_app.py tests/postgres/test_postgres_runtime.py --tb=short
```

#### Hosted ten-slot revalidation

On December 7, 2026 (São Paulo), revision `5721604` passed a scripted preflight followed by four live GPT-6.2 Sol Standard calls with zero retries. A scoped local runner mirrored the [ten-slot regression fixture](../../tests/conversation/test_turn_plan.py) with fictional records in disposable SQLite, optional conversation history, and a fixed São Paulo clock. It reused the [benchmark request guard](../../scripts/benchmarks/turn_plan.py) with a four-call limit and a US$0.10 cap.

| Web turn | Input tokens | Completion tokens | Conservative input bound |
| --- | ---: | ---: | ---: |
| Open ten-slot availability | 907 | 72 | 5,451 |
| Correct service | 1,020 | 67 | 5,853 |
| Reuse previous professional | 1,024 | 68 | 5,870 |
| Select tenth option | 1,028 | 66 | 5,896 |

All four plans matched the expected actions and arguments. The application kept the corrected service and date, resolved the customer's own previous professional, and proposed the tenth displayed option with zero writes before confirmation. Local checks rejected an out-of-date confirmation, wrote exactly one appointment with the current confirmation, preserved the original appointment, and replayed the receipt without writing again. The confirmation checks used zero provider calls.

The provider reported 3,979 input and 273 completion tokens with zero cached reads or reasoning tokens. The Standard usage-based estimate is US$0.010688 before any cache-write adjustment. The conservative reservation was US$0.09072. These results validate the tested planner flow and leave composed responses to a separate evaluation. [Model rates](https://developers.openai.com/api/docs/models/gpt-6.2-sol#pricing)

## Grounded WhatsApp replies on Windows

The WhatsApp renderer phrases individual prices, durations, weekday hours, and staff using configured values. It uses the existing planner or deterministic routing and sends no additional provider request. The planner schema and input bound are unchanged.

Four focused Windows cases passed. The full offline suite passed 454 tests, with 55 opt-in Ollama and PostgreSQL cases skipped. It covered the default and customized profiles, compound questions with no appointment writes, a controlled availability plan, and a signed webhook journey through the outbox with mocked Meta.

On December 8, 2026, a bounded local journey used Ollama 0.40.21 with cloud disabled, the installed `qwen2.5:3b`, a fixed São Paulo clock, and fictional records in disposable SQLite. The first turn returned the expected haircut price, duration, and Sunday closure with one planner call. The test failed on the second turn. The model-backed path returned a generic clarification for an availability request where the expected response asks for the service. The later slot and proposal checks did not run. This result covers one live informational turn. Broader local scheduling quality and phone delivery remain open.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -p no:cacheprovider --basetemp=.venv/wa-grounded-offline tests --tb=short --show-capture=no -rs
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -p no:cacheprovider --basetemp=.venv/wa-grounded-ollama --live-ollama tests/whatsapp/test_whatsapp_conversation_quality.py::test_local_ollama_portuguese_quality --tb=short --show-capture=no
```

## Local WhatsApp availability recovery

On December 8, 2026, controlled replay reproduced the failure for a customer asking for availability tomorrow after 09:00. The Windows fixture fixes the São Paulo clock to Monday and checks Tuesday slots. With an invalid plan, a generic clarification, or an opening-hours action, the original application discarded the availability context or answered about business hours.

The application now preserves a recognized standalone availability request with a relative date, an explicit time bound, and no named service. When the customer replies with a catalog name or alias, the app uses that choice and the stored window even if the planner returns a generic clarification. Four controlled outcomes passed, including a planner that added a service the customer had not named. Each run displayed eligible slots, required a bound confirmation, and replayed one saved appointment. Separate opening-hours, price, and negated service cases prevented unintended slot offers. The planner request and input budget are unchanged. [Regression cases](../../tests/whatsapp/test_whatsapp_conversation_quality.py)

A local Ollama 0.40.21 run with cloud disabled and `qwen2.5:3b` passed the Windows booking journey in 46.77 seconds of pytest wall time. The test made four planner attempts through the price and hours, availability, service selection, and ordinal selection turns. It checked the strict time boundary, one persisted booking after the bound confirmation, and an idempotent replay. The confirmation and replay made zero planner calls. This run does not establish broader model quality or real WhatsApp delivery.

Seven focused regression cases passed. The full offline run passed 461 tests with 55 opt-in cases skipped. No OpenAI or Meta calls were made.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -p no:cacheprovider --basetemp=.venv/wa-window-focused tests/whatsapp/test_whatsapp_conversation_quality.py -k 'planner_recovery_preserves or opening_hours_question_does_not or service_mention_after' --tb=short --show-capture=no
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -p no:cacheprovider --basetemp=.venv/wa-window-ollama-journey --live-ollama tests/whatsapp/test_whatsapp_conversation_quality.py::test_local_ollama_portuguese_quality --tb=short --show-capture=no
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -p no:cacheprovider --basetemp=.venv/wa-window-offline tests --tb=short --show-capture=no -rs
```

## Local Ollama conversation regression

On December 8, 2026, the Windows loopback run with `qwen2.5:3b` found two failures. An invalid plan for “tem horário hj?” discarded the availability request, and “Opa!” produced the service catalog in the configured shop. A standalone availability question with an explicit relative day now retains that day while asking for the service. A standalone greeting uses the configured greeting without an inference call.

After the application fix, both live browser conversations and the configured WhatsApp simulator journey passed using disposable SQLite. The simulator checked cross-sender confirmation rejection, booking replay and persistence after changes and cancellation. The WhatsApp quality journey also passed. The same run had two failures from the pre-change expectation that greetings would call the model. Both affected routing cases passed when rerun with the updated assertions, preserving the provider-call expectations for other intents. Across the two live runs, 48 distinct cases passed and 2 PostgreSQL variants were skipped. The scoped offline run passed 103 cases with 7 opt-in skips. No hosted inference or live Meta requests were needed.

## Pending evidence

- Collect a controlled cold and warm series before using call timings for capacity estimates. The expanded benchmark run does not separate model loading from warm inference. [Benchmark command](../LOCAL_DEVELOPMENT.md)

For a scoped rerun of the comparison, use PowerShell at the repository root with Ollama available and the model installed.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --live-ollama tests/conversation/test_turn_plan.py -k comparison
```

## December 7 TurnPlan checkpoints

At `bca8242` plus local changes on `feature/conversation-reliability`, the first review checked documentation against the recorded `qwen2.5:3b` planner and classifier corpus without rerunning tests. The subsequent integrity pass covered grounded corrections, invalidated drafts, model-only times, affirmative appointment queries, stale receipts and preservation of original bookings. See [decision 0003](decisions/0003-bounded-turn-planning.md) and [regressions](../../tests/conversation/test_turn_plan.py).

Disposable SQLite verification recorded 429 passes and 55 skips. Focused checks recorded 33 passes and one live skip. Application replay used all 20 captured outcomes including four bare confirmations. The live model fell below acceptance in the benchmark and seven-test rehearsal. Qualifying a model and verifying corrections, booking, cancellation and disclosures remained prerequisites for grounded response generation at that checkpoint.
