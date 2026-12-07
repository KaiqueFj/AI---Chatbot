# Local development

Run Barber AI on loopback, try the demo, and run the test suites. See [configuration](CONFIGURATION.md) for the business catalog, database, and sign-in settings.

## Run on Windows (PowerShell)

Requires Python 3.11+, SQLite 3.35+ when using SQLite, and pip. Open the extracted project folder in your terminal.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open http://127.0.0.1:8000 (chat and agenda) or http://127.0.0.1:8000/docs (Swagger). Stop with Ctrl+C. No PowerShell execution policy change needed.

## Modes

- **demo** (default): deterministic Portuguese intent parser; no AI, no credentials, no API charges, works offline after installing dependencies.
- **ollama**: optional local LLM. Install Ollama from https://ollama.com/, run `ollama pull qwen2.5:3b`, then change `.env` to `AI_MODE=ollama`, `AI_MODEL=qwen2.5:3b`, `OLLAMA_BASE_URL=http://localhost:11434/v1`. Ensure Ollama is running, restart the FastAPI server. Model availability and speed depend on your machine; 3B is a modest starting point. No cloud inference in this mode.
- **openai**: optional cloud LLM. Set `AI_MODE=openai`, `AI_MODEL=gpt-4.1-mini` (or a compatible model available to your account), and `OPENAI_API_KEY` in `.env`, then restart. Separate API billing applies; Plus does not include API credits. Messages are sent to the selected provider. Use only fictional customer data for now.

AI modes use validated JSON intent extraction through a Chat Completions endpoint. Ollama receives the current message and a JSON schema for intent and service classification. The application resolves explicit dates, times, professionals and cancellation IDs, keeps booking context, and formats replies from the catalog and booking store. The LLM cannot write the database directly. The domain state machine validates and confirms every booking. The chat is intentionally structured; it is not yet an unrestricted general-purpose AI assistant. The offline suite uses scripted provider replies. The live Ollama check runs separately.

## Demo scenario

1. `Quais são os preços?`
2. `Quero cortar o cabelo amanhã depois das 18h` (if tomorrow is Sunday, choose another day).
3. `19h com Pedro` (choose a free time).
4. `sim` — the booking is written to SQLite and shown on the dashboard.
5. `Meus agendamentos` — see your bookings.
6. `Cancelar 1` (substitute your actual ID), then `sim`.

The sample business opens Monday–Saturday, 09:00–20:00, has two professionals and three services. Booking durations and overlap checks are enforced server-side; the same client cannot double-book themselves. Appointments and structured conversation drafts persist in `data/appointments.db` by default. The chat transcript is kept in the current page by default. The demo uses a browser session ID and has no identity verification.

### My appointments

Open **Meus horários** in the chat to view appointments linked to the signed-in account or to the current browser session in demo mode. The list shows confirmed and canceled appointments in creation order, newest first. Use **Carregar anteriores** to reach older appointments. You can still type `meus agendamentos` in the chat.

The history reads from the configured appointment store. In demo mode, changing browser profiles or clearing site data loses access to the original browser session. Continue to use only fictional customer data.

### Weekly agenda summary

The local agenda shows confirmed and canceled appointments and **Valor agendado** for the selected Monday–Sunday week in São Paulo. The totals use each appointment's scheduled start and current status. Scheduled value adds the stored prices of confirmed appointments in that week. Payment collection is outside this summary.

Navigate between weeks to compare totals. A reschedule moves the appointment to its new week, and a cancellation removes its price from the scheduled value.

### Optional conversation history

Set `CONVERSATION_HISTORY_ENABLED=1` in `.env` and restart to enable **Histórico da conversa** for local tests with fictional messages. The dialog shows the last 30 successful turns for the current browser session or signed-in customer, up to seven days old. Saved replies are capped at 4,000 characters. A replay with the same request ID does not create another turn. The transcript is separate from the messages on the current page and is never sent back to the model.

History is off by default. Disabling it stops new transcript writes and hides saved turns. Expired transcript rows are removed at startup or on the next successful history write. While the server is idle, expired rows may still exist on disk and are excluded from reads. This rule applies to transcript rows only. Appointment records, booking drafts, and request receipts retain their existing lifecycles.

### Follow up on availability

After the assistant lists availability, reply `a primeira opção`, `a segunda opção`, or `a terceira opção` to select that option's time and professional. If several professionals are offered at the same time, the order shown determines the ordinal. The assistant checks current availability before presenting the proposal. Send `sim` only after checking the proposed details.

- `esse horário não vai dar` asks for alternatives to the pending proposal.
- `tem algo mais cedo?` looks for times before the pending proposal or, if there is no proposal, before the first time on the current availability list. The assistant asks for a reference when it has neither.
- `qualquer barbeiro serve` lets the assistant select an available professional for a time you already gave. If you have given the service and day, it can also list available choices across professionals.
- `hj` means `hoje`. In AI modes, descriptions such as `aparar as pontas` and `aparar os pelos faciais` can match a haircut or beard trim when the model identifies the corresponding service.

These follow-ups apply to the active draft. Use the appointment number to cancel or reschedule an existing booking.

### Correct a draft or reuse a professional

These standalone phrases are handled locally.

- `tem horário hj?` asks about today in São Paulo. If the service is missing, the assistant asks which one you want.
- `queria dar um trato no cabelo` selects a haircut.
- `na verdade prefiro sexta` changes the day of the draft. `esquece, quero só a barba` changes its service. Both phrases clear the old time and any pending confirmation. Review the fresh availability and confirm only after the assistant presents a new proposal.

`com o mesmo da última vez` looks up the professional from the current session's most recent confirmed appointment whose scheduled end has passed. The elapsed appointment indicates its scheduled time only. The application keeps any service, date, and time already specified in the draft. It checks availability again and asks for confirmation if it can offer a new proposal. When no usable prior professional is available, the assistant asks you to choose a professional or time. The assistant asks for clarification if you say `o mesmo da última vez` without specifying what to repeat, or `com o mesmo barbeiro?` without saying whether you mean the current draft or the previous appointment.

The application reads appointment history for the current browser session or verified account from the configured store.

## Simulate WhatsApp messages locally

The simulator runs the same conversation engine as the web chat. The default catalog is a fictional barbershop. It uses a temporary SQLite database per run and uses demo mode by default. Each fictional sender has a separate conversation and appointment scope.

Run this from the repository root in PowerShell.

```powershell
@'
{"sender":"cliente-a","message_id":"msg-1","text":"Quais sao os precos?"}
{"sender":"cliente-a","message_id":"msg-1","text":"Quais sao os precos?"}
{"sender":"cliente-b","message_id":"msg-2","text":"Voces abrem no sabado?"}
'@ | .\.venv\Scripts\python.exe -m app.whatsapp_simulator
```

Expect two JSON replies. The duplicate second line produces no reply. A reused ID with different text from the same sender stops the run with an error. Use `--input path.jsonl` to read a UTF-8 fixture. To exercise local AI, start Ollama and add `--mode ollama`. A provider error fails the run.

Booking and confirmation work across lines of the same run. The CLI removes its scratch database when it exits. The simulator reads fictional events and prints replies locally. To exercise signed HTTP ingress and delivery, run the [webhook rehearsal](#test-the-webhook-and-background-worker-together).

### Try a fictional martial arts gym

Use the same simulator with the gym’s catalog and opening hours. This demo runs offline.

```powershell
$gym = 'examples/martial_arts_gym'
.\.venv\Scripts\python.exe -m app.whatsapp_simulator --catalog "$gym/catalog.json" --schedule "$gym/schedule.json" --input "$gym/messages.jsonl" | ForEach-Object {
    ($_ | ConvertFrom-Json).reply
}
```

Expect four replies covering opening hours, the membership price, disciplines, and class times. The opening hours come from the schedule JSON. The other answers come from the catalog’s FAQs. The group timetable is informational. The sample catalog also contains a separate bookable individual lesson.

### Try the configured barbershop voice

The example uses short Brazilian Portuguese replies, a shop-specific greeting, and focused answers for prices and opening hours. Run it in PowerShell from the repository root.

```powershell
$profile = 'examples/barbershop_voice'
.\.venv\Scripts\python.exe -m app.whatsapp_simulator --catalog "$profile/catalog.json" --input "$profile/messages.jsonl" | ForEach-Object {
    ($_ | ConvertFrom-Json).reply
}
```

You should see the shop greeting, only the requested haircut price, a direct answer about Sunday, one question at each booking step, and a short fallback. Append `--mode ollama` to the simulator arguments to exercise local interpretation when Ollama is running.

### Rehearse a complete customer conversation

Run the configured voice through booking, a day correction, rescheduling, and cancellation. The transcript uses fictional customers, a fixed São Paulo date, and a temporary database. The test checks the saved record before and after each confirmation.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -s -p no:cacheprovider tests/test_pilot_rehearsal.py -k demo
```

With Ollama running and `qwen2.5:3b` available, replace `-k demo` with `--live-ollama -k ollama` to repeat the flow through local inference. The test traces the provider calls.

Before a real pilot, edit a private copy of the [voice catalog](../examples/barbershop_voice/catalog.json) and set the real opening hours. Review how the reply presents the service, time, quoted price, and confirmation. Rehearse any special shop policies using the [configuration guide](CONFIGURATION.md#receptionist-voice).

### Rehearse signed WhatsApp webhooks

Run the local inbound adapter with fictional Meta-format data and a scratch database.

```powershell
.\.venv\Scripts\python.exe -m app.whatsapp_webhook_rehearsal
```

Expect the subscription challenge and a booking proposal, then a mocked Meta rate limit with one saved appointment. The duplicate inbound confirmation produces zero new replies. After recreating the worker, the mock accepts the queued confirmation and the queue is empty. The rehearsal uses scratch SQLite, demo mode, and an in-process HTTP mock.

The adapter verifies the raw request bytes, accepts text for one configured business phone-number ID, and ignores message statuses and media. It identifies the conversation by the sender's business-scoped ID when Meta supplies one and by phone when the ID is absent. For reply delivery, the adapter uses the phone number from the signed message when available and uses the business-scoped ID otherwise. The pending queue keeps the recipient and reply needed for delivery. Keep the identity key stable when deploying the adapter. A legacy phone identity and a business-scoped ID are separate until an explicit linking flow exists. [Meta webhook verification](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/) · [Meta text payloads](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/text)

The booking, receipt, and pending reply commit in one transaction. Dispatch through the outbox. The delivery callback runs outside the database transaction and must raise on a failed send. A failed send becomes eligible after 30 seconds. A worker that stops mid-send leaves a 60-second claim that another worker can recover. The oldest unsent reply blocks newer replies for that sender.

The queue deletes the recipient and reply row after a successful send. It protects the booking from being applied again. A provider that accepts a send before the worker records success can still receive a repeat, so hosted delivery is at-least-once. The sender uses the Cloud Messages API text format for phone numbers and business-scoped recipient IDs. It acknowledges an outbox item only when the API returns a valid message ID. API acceptance and delivery to the customer are separate events. The worker waits 30 seconds for retryable failures. Timeouts, server errors, rate limits, and Meta errors marked transient retry. Permanent failures such as an expired service window or invalid recipient are held for operator review. Held rows survive restart and allow later replies to the same sender to proceed. [Meta error codes](https://developers.facebook.com/documentation/business-messaging/whatsapp/support/error-codes) [Meta text messages](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/text-messages)

### Test the webhook and background worker together

Run the loopback HTTP rehearsal with a mocked Meta sender.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_whatsapp_http.py tests/test_whatsapp_runtime.py
```

These tests exercise the service factory with a mock Graph API transport and scratch SQLite. They verify signed input, retry on rate limits, a held reply after an expired service window, a booking visible in the private panel, and replay after restart. The webhook and worker use the same settings and lifecycle as the [WhatsApp launcher](#launch-the-whatsapp-service-for-a-meta-test).

### Review held replies

With local admin authentication configured, sign in and open **Respostas retidas**. Use **Atualizar** to fetch the total and the oldest 25 held replies. The panel shows the queue ID and the time the reply entered the queue, in São Paulo time. It shows only metadata and supports read access.

To exercise held and pending entries with synthetic data, run `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_whatsapp_held_review.py`. The standalone webhook rehearsal uses a separate temporary database.

### Launch the WhatsApp service for a Meta test

Use a test number, a dedicated rehearsal database, and one worker process. Configure the dashboard and service with the same `BUSINESS_CATALOG_PATH`, `BUSINESS_SCHEDULE_PATH`, `AI_MODE`, and database. Set exactly one of `DB_PATH` or `BARBER_POSTGRES_DSN` explicitly. Use a stable absolute path or start both processes from the repository root. For PostgreSQL, migrate first and use the restricted app role. The WhatsApp launcher requires single-shop configuration. It loads the workspace `.env` and accepts environment variables injected by the process manager.

| Setting | Value |
| --- | --- |
| `BARBER_WHATSAPP_ENABLED` | `1` to start the service explicitly |
| `BARBER_WHATSAPP_PHONE_NUMBER_ID` | The test sender’s Phone Number ID in Meta |
| `BARBER_WHATSAPP_API_VERSION` | The Graph API version selected for the test |
| `BARBER_WHATSAPP_APP_SECRET` | The Meta app secret for verifying signed POST bodies |
| `BARBER_WHATSAPP_ACCESS_TOKEN` | The Meta messaging token used to send replies |
| `BARBER_WHATSAPP_VERIFY_TOKEN` | A 32–128 character URL-safe secret. Enter the same value in Meta’s webhook configuration. |
| `BARBER_WHATSAPP_IDENTITY_KEY` | A 32-byte secret encoded as 64 hex characters. Retain it across restarts and backups so sender identity and replay protection stay consistent. |

Generate the last two values separately with `secrets.token_urlsafe(32)` and `secrets.token_hex(32)`, and store them with the Meta credentials in private environment settings. Keep the identity key paired with the database backup.

```powershell
.\.venv\Scripts\python.exe -m app.whatsapp_runtime
```

The launcher binds to `127.0.0.1:8001` with access logging and forwarded-header parsing disabled. It serves only `/webhooks/whatsapp`. Run the dashboard on its separate local port with administrative authentication.

The first reply to a new WhatsApp conversation includes the catalog greeting and answers the customer's request in the same message. Appointment replies use São Paulo time with a weekday and a short date such as `terça-feira, 08/12 às 14:00`. Service, professional, and availability lists use WhatsApp bold headings and bullets. [WhatsApp formatting](https://faq.whatsapp.com/539178204879377/)

At the HTTPS proxy, forward exact `GET` and `POST` requests for `/webhooks/whatsapp` to `http://127.0.0.1:8001/webhooks/whatsapp`. Set the upstream `Host` to `127.0.0.1:8001`. Preserve the query for the verification challenge, and preserve the POST body and signature header byte-for-byte. Configure the proxy to omit the query string from logs and keep the dashboard and database on private listeners. In the Meta app, set the publicly reachable HTTPS callback and verification token, then subscribe to `messages`. [Meta webhook setup](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint)

### Verify and operate the test

1. Send a pricing question and a synthetic booking request from the test recipient. Verify the reply on the phone and the confirmed booking in the private panel. Replay the same inbound event in the simulator and check that it creates no second booking.
2. Measure webhook response time with cold and warm inference on the intended host. This handler acknowledges after processing and persistence. If it cannot reliably meet Meta’s acknowledgment requirements, queue inbound events durably before acknowledging them.
3. Watch the `whatsapp.delivery` log events for `retry`, `held`, and `storage_error`. Graph API acceptance does not establish device delivery. Verify delivery on the test phone and validate Meta’s status events before customer rollout.
4. To pause the channel, disable ingress and stop the WhatsApp worker. Preserve the database and credentials for recovery. Review held rows from the private panel and use the shop's agreed manual follow-up process. The panel is read-only. Verify database restore, data retention, and the operator’s recovery procedure before using customer data.

## Tests

Use PowerShell to run the offline suite.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

The suite uses synthetic customers and temporary SQLite databases, including the database initialized when FastAPI is imported. The Portuguese conversation tests exercise the HTTP API and provider-response validation with scripted model replies. They check the replies and persisted rows after corrections, ambiguous requests, malformed responses, and repeated confirmations.

Use Node.js to run the standalone calendar checks.

```powershell
node --test tests/test_calendar.mjs
```

To run the live conversation evaluation, start Ollama locally and make sure `qwen2.5:3b` is installed.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --live-ollama tests/test_live_ollama.py
```

The live test uses `http://127.0.0.1:11434/v1` and a fixed São Paulo calendar date. It checks where each model response comes from, confirms that an indirectly described service reaches the booking, and reads SQLite after booking and cancellation. When explicitly enabled, a provider or model failure fails the test.

## API / architecture

- `POST /api/chat` — `{ "session_id": "UUID", "message": "...", "request_id": "UUID" }`. The request ID is optional. In customer auth mode send `Authorization: Bearer <access_token>` and omit `session_id`.
- `POST /api/customer/sign-in` — exchange email and password for an access token when customer auth is enabled
- `POST /api/customer/appointments` and `POST /api/customer/conversation` — customer history. In customer auth mode send the bearer token and use an empty JSON object or include the optional `before_id` cursor for appointments.
- `GET /api/business` — catalog, active mode and customer sign-in requirement
- `GET /api/appointments` — local demo dashboard data
- `GET /api/handoffs` — pending local handoff requests
- `POST /api/handoffs/resolve` — close a request by `ticket_id`
- `GET /api/health` — health check
- `GET /metrics` — process-local Prometheus metrics

FastAPI resolves the customer identity before passing each browser message to the conversation layer. The conversation layer calls the agent and commits draft and appointment changes through the configured SQLite or PostgreSQL store. The WhatsApp service maps the sender from a verified webhook to a shop-scoped identity and uses that same conversation layer.

## Reschedule an appointment

Send `reagendar #1` with the appointment number from `meus agendamentos`. A request such as `preciso mudar meu horário de amanhã` starts the change when that date has exactly one future confirmed appointment in the current session. If there are several, the assistant asks which number to use.

Choose a new day and time. You can also name a different professional. Review the original and proposed slots, then reply `sim`. The update preserves the appointment number, service, price, and duration. The booking store checks ownership and both professional and customer overlaps when committing. The original slot remains booked if the proposed change fails. Reuse the same request ID when retrying a confirmation with an uncertain outcome.

## Browse the appointment calendar

**Agenda** opens on today in São Paulo. Use the arrows to move a week, select a day to see its confirmed and cancelled appointments, and use **Hoje** to return to the current date. The totals above the calendar still cover all confirmed appointments. Booking, rescheduling, and cancellation refresh the calendar without changing the selected day.

## Request human assistance

Send `quero falar com um atendente` or use **Falar com atendente**. The chat returns a ticket number once it has saved the request. The same session gets one open ticket at a time. A new ticket can be opened after the previous one is closed.

In the local dashboard, **Fila de atendimento** shows the ticket number and creation time. An operator can use **Encerrar** to remove the ticket from the pending queue. This demo registers and tracks requests locally. Operator notifications and replies are future work. The queue keeps a session ID internally for deduplication and shows only ticket number and time on the dashboard. Registering a handoff clears any active booking draft. Keep the queue on loopback with synthetic data.

## Conversation state and retries

The configured store persists the booking draft, pending proposal, and up to ten options from the most recent availability list under the customer identity. These structured details can survive an app restart when the same browser session and database are used. A new turn clears the saved list or replaces it with fresh options. A reset or provider failure clears the old options. If the list or proposal is no longer visible, ask for availability again or send `recomeçar` to clear the draft and start again. Transcript storage is off by default and can be enabled separately.

For each new chat message, generate a new `request_id`. To retry a request with an uncertain outcome, reuse its session ID, request ID, and message. The server compares the message after trimming leading and trailing whitespace.

- A matching retry returns the original `reply` without running inference or applying another appointment change. The response reports the currently configured `mode`.
- Reusing a request ID in the same session with different text returns HTTP 409.
- Clients may omit the request ID. Unkeyed requests do not get replay protection.
- The web chat sends a request ID and retries the same request once if the network request fails. An HTTP error is shown in the chat.

A successful appointment change, draft update, and receipt for a keyed request commit in the same database transaction. Receipts retain the SHA-256 digest of the trimmed message and the reply. Receipt records store the message digest only. Receipts stay in the database until explicitly removed, and there is no automatic pruning.

Use one application worker for the local MVP. Requests in the same session run one at a time, and requests from other sessions can proceed while inference runs. Use the dashboard on loopback with synthetic data. Configure the local admin token or Supabase Auth to require administrative authorization.

## Local observability

The local start command disables Uvicorn access logs so the structured application events provide request diagnostics without logging raw URLs. [Log correlation, metrics, and benchmark commands](OBSERVABILITY.md)

## Local validation

The audited Windows workspace is `C:\dev\coding\barber-ai-mvp`. The installed virtual environment used Python 3.14.5. `pip check` reported no broken requirements.

With the SQLite backend selected, use a separate database file for manual conversations. The FastAPI module initializes the configured SQLite database at import time.

```powershell
$barberPriorDb = $env:DB_PATH
$env:DB_PATH = Join-Path ([System.IO.Path]::GetTempPath()) ("barber-audit-" + [guid]::NewGuid() + ".db")
try {
    .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
} finally {
    $env:DB_PATH = $barberPriorDb
}
```

With Ollama running, `Invoke-RestMethod http://localhost:11434/api/tags` lists local models. Verify `qwen2.5:3b` and check `GET /api/health` for the configured mode. Health only checks the application process. Submit an availability question such as `Tem horário amanhã depois das 18h?` to exercise the provider path. Explicit price questions and standalone catalog or opening-hours questions, such as `vocês abrem no sábado?`, use the local catalog directly. If Ollama is unreachable or its response fails validation, the chat returns HTTP 502. Confirmations are handled locally by the booking state machine.

The optional JSON catalog replaces the built-in demo services and professionals. Availability, customer-scoped bookings and cancellation status are read from SQLite. Availability excludes overlaps for the selected professional and the current customer. The final insert checks for overlaps with an atomic SQLite transaction. A new message invalidates a pending confirmation unless it explicitly confirms the proposal. Successful confirmations consume their proposal. When the original request ID is reused, the server replays its reply.

For a weekday such as **sexta**, the assistant selects the next matching calendar day, including today if it matches. It asks for clarification when multiple date references conflict or a spoken time such as **sete e meia** lacks a day period. Time parsing covers common phrases such as **sete e meia da noite**, and cancellation by date or time requires the customer to supply an appointment number.

The assistant uses heuristics for ambiguous language. Reminders and external handoff routing are planned in the [roadmap](../ROADMAP.md).

The initial traced Ollama run used `qwen2.5:3b` over its local Chat Completions endpoint. A multi-turn booking, competing-slot rejection, appointment listing and cancellation all reached the expected SQLite state. Six provider calls took 4.9–10.4 seconds each in the final run. The price lookup and confirmations each completed in under 70 ms through the test client. The offline suite passed 19 tests with one Starlette TestClient deprecation warning. Ollama reported about 2.29 GiB of loaded model size and 0.49 GiB in VRAM. These are local observations with a small sample.
