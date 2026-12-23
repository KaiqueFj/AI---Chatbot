# Local observability

The local MVP emits structured JSON events and exposes process-local metrics. Both use the Python standard library. The default loopback startup command uses `--no-access-log` to turn off Uvicorn's raw URL logging while keeping the application's structured events. [Startup command](LOCAL_DEVELOPMENT.md#run-on-windows-powershell)

## Inspect a request

Send a synthetic chat message and print the server-generated request ID. Use that ID to find related API, AI, and booking events on the server. The `X-Request-ID` header identifies an HTTP attempt. The optional `request_id` in the chat body identifies a logical turn for safe retries.

```powershell
$barberPayload = @{
    session_id = [guid]::NewGuid().ToString()
    request_id = [guid]::NewGuid().ToString()
    message = 'Quero cortar o cabelo amanhã'
} | ConvertTo-Json -Compress

$barberResponse = Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/api/chat `
    -Method Post -ContentType 'application/json; charset=utf-8' `
    -Body ([Text.Encoding]::UTF8.GetBytes($barberPayload))
$barberResponse.Headers['X-Request-ID']
$barberResponse.Content
```

Structured application events use the `barber_ai.telemetry` logger. They omit message and reply text, raw URLs, provider credentials, client-supplied IDs, and exception details. Keep the local service on loopback with synthetic data.

## Read metrics

```powershell
(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/metrics).Content
```

If administrative authorization is configured, send the local admin token or an allowlisted Supabase Auth access token in the `Authorization: Bearer <token>` request header from loopback.

The endpoint returns Prometheus text exposition. Scrapes are excluded from the request measurements. Counters and latency histograms belong to the running process and reset on restart. The local MVP has no metrics history, dashboards, or alerts. Inspect the output directly, or configure an existing Prometheus instance to scrape `127.0.0.1:8000` if it runs on the same host. [Prometheus exposition formats](https://prometheus.io/docs/instrumenting/exposition_formats/)

Series appear after the first observation, except for the in-flight request gauge, which starts at zero. Durations are in seconds. Histograms expose `_bucket`, `_count`, and `_sum` series.

| Area | Metrics | What to look for |
| --- | --- | --- |
| HTTP | `barber_api_requests_total`, `barber_api_request_duration_seconds`, `barber_api_requests_in_progress` | Request count by method, route and status. Use the duration histogram for end-to-end HTTP timing and the gauge for current concurrency. |
| AI | `barber_ai_inference_total`, `barber_ai_inference_duration_seconds`, `barber_ai_tokens_total`, `barber_ai_bypassed_total` | Inference outcomes and timing by provider and model. Timing includes client setup, the provider call, and response validation. Token counters appear when the provider returns usage. Deterministic turns and receipt replays increment the bypass counter. |
| Conversation | `barber_conversation_turns_total`, `barber_conversation_turn_duration_seconds`, `barber_conversation_intents_total`, `barber_conversation_events_total`, `barber_conversation_state_transitions_total` | Turn duration includes waiting for the session lock. Events distinguish clarifications, unsupported intents, replays, and recovery. Recovery includes resetting an existing draft and disarming a pending proposal after provider failure. |
| Booking | `barber_booking_operations_total`, `barber_booking_operation_duration_seconds`, `barber_booking_confirmations_total` | Booking and cancellation outcomes and confirmation status. A replay does not count as a new booking operation. |

Routes, methods, status codes, outcomes, and models use bounded labels. Static files are recorded as `static`, and unmatched routes as `other`. Model labels are `qwen2.5:3b`, `gpt-4.1-mini`, and `other`. Request, session, and appointment IDs are excluded from metric labels.

### Example PromQL

Chat HTTP 5xx share over five minutes. A successful HTTP response may still contain a booking rejection. Check the booking outcome counter to assess domain failures.

```promql
(
  sum(rate(barber_api_requests_total{method="POST",route="/api/chat",status=~"5.."}[5m]))
  or vector(0)
)
/
sum(rate(barber_api_requests_total{method="POST",route="/api/chat"}[5m]))
```

Approximate 95th-percentile chat latency in seconds. Allow enough traffic and scrapes for the result to be meaningful. [Prometheus query functions](https://prometheus.io/docs/prometheus/latest/querying/functions/#histogram_quantile)

```promql
histogram_quantile(
  0.95,
  sum by (le) (rate(barber_api_request_duration_seconds_bucket{method="POST",route="/api/chat"}[5m]))
)
```

### Check a provider failure

Find the HTTP attempt's `X-Request-ID` in the JSON log field `correlation_id`. Look for `api.request` and `ai.inference` with that value. The inference outcome distinguishes timeout, connection failure, invalid response, configuration failure, and other provider errors. A local Ollama or OpenAI failure returns HTTP 502, and the app has no automatic provider fallback. The health endpoint checks that the app is running. Send a provider-backed chat request to check inference.

## Repeat the local benchmark

The results below record historical routing and classifier behavior. See the [AI evaluation note](knowledge-base/ai-evaluation.md) for the TurnPlan comparison and its validation scope. Use the recorded revisions and workloads when reproducing routing-sensitive benchmarks.

```powershell
.\.venv\Scripts\python.exe scripts/benchmarks/local.py
.\.venv\Scripts\python.exe scripts/benchmarks/local.py --live-ollama
```

Run from the repository root. The benchmark uses a temporary SQLite database and times 60 Demo chat requests through FastAPI’s TestClient after five warm-up requests. The optional live run requires local Ollama with `qwen2.5:3b` and times only the SDK calls made by the live test. Use the same machine and model for comparisons. Model load and warm state can change the result, so treat these small samples as a local baseline.

| Phase | Path | Samples | Min | Median | Max |
| --- | --- | ---: | ---: | ---: | ---: |
| Before | Demo chat | 60 | 33.19 ms | 39.51 ms | 148.73 ms |
| After | Demo chat | 60 | 14.19 ms | 17.86 ms | 33.22 ms |
| Before | Ollama SDK | 5 | 2,685.05 ms | 4,470.54 ms | 23,001.28 ms |
| After | Ollama SDK | 5 | 2,325.38 ms | 3,494.26 ms | 13,462.87 ms |

The model, prompts and inference settings were unchanged. These sequential runs did not control background load or model warm state, so the difference does not establish a speedup or isolate instrumentation overhead. The final verification passed 55 offline tests and the separate live Ollama test.

### Compare cold and warm Ollama calls

Run from the repository root with `qwen2.5:3b` installed in Ollama at `http://127.0.0.1:11434`. Wait until the chat and any other clients are idle before running this benchmark. It unloads the target model before each measurement pair if the model is already loaded. [Ollama Local FAQ](https://docs.ollama.com/faq#how-do-i-keep-a-model-loaded-in-memory-or-make-it-unload-immediately)

```powershell
.\.venv\Scripts\python.exe scripts/benchmarks/local.py --cold-warm
.\.venv\Scripts\python.exe scripts/benchmarks/local.py --cold-warm --rounds 3
```

The default is one round over three classifier cases. Before each sample, the script checks model residency through `/api/ps`. The cold call starts with the model absent from Ollama's running list. OS caches remain uncontrolled. The warm call repeats the same prompt while the model is resident, so Ollama may reuse the prompt prefix. [Ollama running models API](https://docs.ollama.com/api/ps)

Each sample reports SDK wall-clock time, input and output token counts when available, and its outcome. A response that fails the expected intent or service check is a classification failure. Aggregates include only passing samples, and the command exits with an error if any sample fails. Add `--live-ollama` to run the Demo timing and live conversation test after the cold/warm measurements pass.

### Recorded prompt comparison

The original production prompt and a shorter candidate ran the same three cases. Each case had one cold sample and one identical warm sample. The classifier schema, model and sampling settings stayed fixed.

| Prompt | Cold median | Warm median | Median input tokens | Median output tokens | Classifier checks |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 15.71 s | 3.35 s | 183 | 15 | 6/6 |
| Shorter candidate | 25.76 s | 5.25 s | 138 | 18 | 6/6 |

The shorter prompt also passed the live booking and cancellation flow. It used fewer input tokens and took longer in both timing groups, so the application keeps the original prompt. The sample is small, with uncontrolled system load and OS cache state.

### Measure standalone business questions

```powershell
.\.venv\Scripts\python.exe scripts/benchmarks/local.py --business-info
```

This sends three synthetic questions to the FastAPI chat route in Ollama mode and reports elapsed time, actual SDK call count, and whether the reply matches the business catalog. It uses a temporary SQLite database. Before the bypass, all three questions made one Ollama call and returned a different reply from the expected catalog response. After the bypass, all three returned the catalog response with zero calls.

| Question | Before | After |
| --- | ---: | ---: |
| Saturday opening | 10,187.77 ms | 37.04 ms |
| Opening hours | 5,792.85 ms | 19.87 ms |
| Available services | 6,536.36 ms | 19.65 ms |

This is a single observation per question. The routing rule applies to standalone questions. Booking availability, mixed hours-and-booking requests and indirect service descriptions continue through the provider.

### Compare Portuguese conversation turns

Use the warm conversation benchmark from the repository root with local Ollama and `qwen2.5:3b`.

```powershell
.\.venv\Scripts\python.exe scripts/benchmarks/conversation.py --rounds 2
```

Use `--workspace` to point the same script at an existing baseline checkout. Each round sends the same eight messages through FastAPI's TestClient using temporary SQLite, a fixed São Paulo clock, and synthetic drafts and history. The script preloads the local model when needed, checks residency before each turn, and verifies the provider endpoint and model on every SDK call.

Each turn reports elapsed HTTP time, SDK call count and time, model token usage when available, and a semantic outcome. The checks cover the reply and persisted draft. Appointments must match the seeded data at the end of the run. The command exits with an error if a turn fails its semantic check or appointment records change. The separate live evaluation covers explicit confirmation and saved bookings.

#### Recorded before and after

Both runs used the same eight turns over two rounds. Ollama reported the model resident before every turn, and the seeded appointment records stayed intact.

| Version | Semantic checks | SDK calls | Median HTTP turn | Median SDK call | Input tokens | Output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline (`24bd4a8`) | 14/16 | 10 | 7,988.33 ms | 7,273.56 ms | 1,820 | 116 |
| Updated | 16/16 | 0 | 33.48 ms | — | — | — |

Total HTTP time was 106,954.15 ms for the baseline and 545.62 ms for the update. The baseline spent 70,607.32 ms in SDK calls. Both baseline failures were previous-professional requests. The baseline printed all measurements before a Python 3.14 logging cleanup error. The harness cleanup was then fixed.

The updated workload resolved every measured phrase locally. Its SDK timing and token fields are empty because there were no provider calls. The latency comparison describes the routing change on this fixed set of turns.
