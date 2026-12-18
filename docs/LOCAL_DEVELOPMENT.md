# Local development

Run Barber AI on loopback, try the demo, and run the test suites. See [configuration](CONFIGURATION.md) for the business catalog, database, and sign-in settings.

## Run on Windows (PowerShell)

Both online commands read `AI_MODE` from the root `.env` on startup. Set it to `demo`, `ollama` or `openai`. Set `AI_MODEL` for either LLM and `OPENAI_API_KEY` for OpenAI. Ollama accepts optional `OLLAMA_BASE_URL` and `OLLAMA_TIMEOUT_SECONDS`. Restart after edits and check the printed mode. Missing required settings stop startup. OpenAI can bill for processing messages, including pending WhatsApp replies.

Run from the **repository root**. One command owns the processes in the current terminal. Stop with Ctrl+C before switching modes. A busy port cancels startup without stopping other processes.

| Command | What starts |
| --- | --- |
| `npm run dev` | FastAPI on 8000 and [Next.js on 3000](http://127.0.0.1:3000). Both online commands require `BARBER_POSTGRES_DEV_DSN` in the root `.env`. The launcher ignores inherited database and login settings. Use literal values without variable expansion. |
| `npm run dev -- --offline` | Same UI and API, fresh local SQLite, fictional Studio John Moraes, deterministic demo mode. The local demo has no admin login. Use fictional data only. |
| `npm run dev:whatsapp` | Same Supabase development agenda and admin login as `npm run dev` with the development profile. Adds the WhatsApp listener and workers on 8001 and a temporary public tunnel to 8001 only. The API and worker use the same root `.env` AI settings. Real test replies require typing `SIM`. |

Install once with Python 3.11+, SQLite 3.35+, pip, Node.js 24 and npm 11. The root scripts use the existing virtual environment and frontend dependencies.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm ci --prefix frontend
npm run dev
```

For isolated PostgreSQL, expect `Perfil: PostgreSQL de desenvolvimento`. The launcher stops if the profile exists but the effective `BARBER_POSTGRES_DEV_DSN` is empty. Use `npm run dev -- --check` to check profile selection and ports without connecting to the database.

Open http://127.0.0.1:8000 for the original chat and agenda or http://127.0.0.1:8000/docs for Swagger. Stop with Ctrl+C.

## WhatsApp test channel

Use a dedicated authorized Meta test number and verified recipient. Install `cloudflared` on PATH or at `.venv\cloudflared.exe`. First confirm `npm run dev` shows `Perfil: PostgreSQL de desenvolvimento` and the [isolated development database](CONFIGURATION.md#isolated-supabase-development-database) has the saved Studio profile. Stop it with Ctrl+C. Keep the restricted DSN and Supabase Auth settings together in the root `.env`.

In private `.env.whatsapp-test`, set `BARBER_WHATSAPP_ENABLED=1` and the six required WhatsApp settings from `.env.example` (phone number ID, API version, app secret, access token, verify token and identity key). Keep the identity key stable across restarts. The launcher ignores old `DB_PATH` and `BARBER_ADMIN_TOKEN` entries. No SQLite records are imported. Keep credentials out of the terminal, Git and screen shares.

1. Optionally run `npm run dev:whatsapp -- --check` for local configuration and free ports. It does not call Meta or start services.
2. Run `npm run dev:whatsapp`. Type `SIM` only when ready for real replies, including retries for this test number that may resume before the tunnel starts. Sign in at http://127.0.0.1:3000 with your development Supabase account. Both Python processes use the restricted development schema. Appointments, inbound events, delivery records and pending replies persist across restarts. Use fictional bookings only.
3. Paste the printed callback URL into Meta. Set the verify token to `BARBER_WHATSAPP_VERIFY_TOKEN`, verify and save, then check the `messages` subscription. Each Quick Tunnel can change the URL. If you already have HTTPS forwarding exclusively to 8001, use `npm run dev:whatsapp -- --no-tunnel`.
4. Talk from the authorized phone. Use the confirmation button or reply directly to the latest proposal with `sim`. Refresh Agenda for the booked date. The browser chat has its own session. After Ctrl+C, `npm run dev` with the same development profile shows the same appointment. If the tunnel fails or hits HTTP 429, the local UI stays available. Never tunnel 3000 or 8000.

## Run the independent dashboard

For separate logs, start FastAPI with `.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log`. In a second PowerShell terminal at the repository root, run:

```powershell
Set-Location frontend
npm run dev
```

Open http://127.0.0.1:3000 and sign in with the same admin configuration. The local production preview, Chrome acceptance suite and rollback steps are in the [frontend guide](../frontend/README.md). Keep the existing WhatsApp callback and tunnel on the WhatsApp listener. The two dashboard listeners stay private.

## Modes

- **demo** (default): deterministic Portuguese intent parser; no AI, no credentials, no API charges, works offline after installing dependencies.
- **ollama**: optional local LLM. Install Ollama from https://ollama.com/, run `ollama pull qwen2.5:3b`, then change `.env` to `AI_MODE=ollama`, `AI_MODEL=qwen2.5:3b`, `OLLAMA_BASE_URL=http://localhost:11434/v1`. Ensure Ollama is running, restart the FastAPI server. Model availability and speed depend on your machine; 3B is a modest starting point. No cloud inference in this mode.
- **openai**: optional cloud LLM. Set `AI_MODE=openai`, `AI_MODEL=gpt-4.1-mini` (or a compatible model available to your account), and `OPENAI_API_KEY` in `.env`, then restart. Separate API billing applies; Plus does not include API credits. Messages are sent to the selected provider. Use only fictional customer data for now.

AI modes request a validated TurnPlan through a Chat Completions endpoint. Each action exposes its applicable arguments. A booking adjustment carries only the changed fields. The application recognizes explicit booking terms from the current turn and uses the catalog and booking store to render the reply. An unresolved correction invalidates the affected draft and its confirmation. The domain state machine validates and confirms every booking. The offline suite uses scripted provider replies. The live Ollama check runs separately.

`OLLAMA_TIMEOUT_SECONDS` sets the Ollama client deadline. It defaults to 45 seconds and accepts whole seconds from 1 through 120. Requests make a single attempt. Record the deadline when comparing live runs on the same machine.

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

### Weekly overview

**Visão geral** shows the current Monday–Sunday week in São Paulo. It counts appointments by their scheduled start and current status. **Valor agendado** adds the stored prices of confirmed appointments in that week. The charts show confirmed and cancelled appointments per day and confirmed appointments by professional. Payment collection is outside this overview.

A reschedule moves the appointment to its new week, and a cancellation removes its price from the scheduled value. Use **Abrir agenda** to browse other dates or refresh the data.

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

## Edit the local business profile

Open the dashboard on loopback and sign in with the existing admin credentials under **Acesso administrativo**. With a single-shop SQLite database, **Gestão do negócio** opens the editors for shop details and shared hours, services and prices, and professionals. **Personalização da IA** opens the FAQ, policy replies and assistant messages. Add customer wording and approved replies for topics such as deposits, late arrivals or cancellation. Use dynamic answers when a reply should follow the configured hours or service duration. Edit greetings, confirmations and success messages under **Assistente e mensagens**.

Save the profile, then restart the dashboard and the local WhatsApp service with the same SQLite file. SQLite schema version 7 adds the profile snapshot. The configured JSON files supply the starting profile and should remain available at startup. After the first saved change, the SQLite profile takes precedence. Reopening the editor before restart shows the saved draft and the restart message. Keep the SQLite file in the regular local backup so the profile and appointments can be recovered together.

The schedule applies to the shop as a whole. FAQ policies are customer-facing replies. Existing bookings retain their terms, and a service or professional with active bookings cannot be removed. When a profile change is saved, booking and rescheduling wait for the new runtime configuration and customers must review a fresh proposal if they had one open. Reopen the editor if another owner session saved a newer revision.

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

The adapter verifies the raw request bytes and accepts text and supported delivery statuses for one configured business phone-number ID. It commits the validated batch before returning HTTP 200. A persistence failure returns HTTP 503 so Meta can retry. The first accepted copy of a Meta inbound message ID for that business wins, and redeliveries return HTTP 200. The webhook can acknowledge while inference is running.

The adapter identifies the conversation by the sender's business-scoped ID when Meta supplies one and by phone when the ID is absent. It uses the phone for delivery when present and falls back to the business-scoped ID. Keep the identity key stable across restarts. A phone identity and a business-scoped ID are separate until an explicit linking flow exists. [Meta webhook verification](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/) · [Meta text payloads](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/text)

Two inbound lanes in the WhatsApp service process messages in acceptance order within each conversation. The lanes can run inference for different conversations at the same time. An older pending, processing, or failed message blocks later messages in that conversation. Order follows local acceptance, so separate requests that arrive out of order at the service are processed in the order seen.

Inference runs outside the write transaction. The conversation state, appointment changes, receipt, outbox reply, and inbox completion commit together. Completion clears the inbox payload and routing recipient and keeps the IDs for duplicate suppression. The outbox sends the reply separately. A worker that stops mid-send leaves a 60-second claim, and the attempt already counts toward the retry limit. The oldest queued reply blocks newer queued replies for that conversation. A held reply allows later replies to proceed.

**Delivery states.** A reply starts queued. A valid Messages API acknowledgment records acceptance. Signed status webhooks can advance the reply to sent, delivered, read, or failed. Acceptance records submission to Meta. A read receipt implies delivery, and a delivered reply can remain delivered indefinitely. Duplicate and stale statuses cannot undo delivery or read evidence. [Meta status webhook reference](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/status)

Each send attempt records a random callback token before making the API call. Meta returns it with status webhooks, which lets the service associate a status that arrives before the API response is recorded. A known Meta message ID also supports lookup without the callback token. A status with neither a matching token nor an already bound Meta message ID is ignored. Replies already accepted before schema version 4 have no delivery history to backfill. An ambiguous timeout may still cause another send before provider evidence arrives. Both attempts can reach Meta, while appointment changes and outbox creation stay protected by the inbound receipt.

**Retries.** Temporary API errors, timeouts and rate limits have up to four attempts. The delay uses jitter within 15–30, 30–60, and 60–120 seconds. An API `Retry-After` header can extend the wait. Permanent API failures, expired replies and exhausted attempts are held. A failed status after Meta submission is visible for review. It does not trigger automatic resend. [Meta error codes](https://developers.facebook.com/documentation/business-messaging/whatsapp/support/error-codes)

The local deadline for free-form replies is 24 hours from the triggering message, using its signed timestamp when available and its durable receipt time otherwise. This conservative deadline stays fixed across retries. An upgraded queued reply can use a matching inbox timestamp. A legacy reply without that evidence and a reply with a Meta window-expired error both require manual review. [Meta service messages and customer service windows](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages)

### Test the webhook and background worker together

Run the loopback HTTP rehearsal with a mocked Meta sender.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_whatsapp_http.py tests/test_whatsapp_runtime.py
```

These tests exercise the service factory with a mock Graph API transport and scratch SQLite. They verify acknowledgment while inference is blocked, a failed inbox write, outbound retry and holds, a booking visible in the private panel, and replay after restart. The webhook and worker use the same settings and lifecycle as the [WhatsApp launcher](#launch-the-whatsapp-service-for-a-meta-test).

Run `tests/test_whatsapp_inbox.py` for concurrent deduplication, ordering, interrupted transactions, and retry recovery. With the [disposable loopback PostgreSQL test setup](CONFIGURATION.md#optional-postgresql-backend), run the PostgreSQL variants under the restricted runtime role. The lock-loss test terminates only the advisory-lock session in its own disposable schema.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --postgres tests/test_whatsapp_inbox.py tests/test_whatsapp_outbox.py tests/test_whatsapp_delivery_lifecycle.py tests/test_postgres_migrations.py tests/test_postgres_runtime.py tests/test_postgres_import.py tests/test_postgres_transfer.py
```

These checks exercise real database transactions and mocked WhatsApp delivery. Use the separate test-phone procedure for live Meta ingress and device delivery.

### Review and recover WhatsApp messages

Sign in to the private dashboard and open **Administração** → **Mensagens do WhatsApp**. Use **Atualizar** to see pending inbound messages, blocked conversations, held outbound replies, and the bounded lists of inbound failures and outbound states. Held replies appear first. The panel shows internal queue IDs, timestamps in São Paulo time, failure categories, and attempt counts. It does not show recipients, text or Meta message IDs.

After fixing a recoverable cause, choose **Reenfileirar** and confirm. The action keeps the original message and position and starts a fresh attempt budget. The running service picks it up without a pause. An action from a stale view returns a conflict. Refresh to see the current state.

- Inbound processing errors and interrupted attempts can be requeued. Receipt conflicts and unsupported stored message types require private investigation.
- Outbound provider rejections or exhausted retries can be requeued while the original window remains open and no newer reply for that conversation has started sending. An expired reply, a reply with an unknown window or conflicting correlation, and a reply with Meta delivery evidence remain available for review. Use the shop's manual follow-up process for those cases.

### Launch the WhatsApp service for a Meta test

Use a test number, a dedicated rehearsal database, and one WhatsApp service process. Configure the dashboard and service with the same `BUSINESS_CATALOG_PATH`, `BUSINESS_SCHEDULE_PATH`, `AI_MODE`, `BARBER_WHATSAPP_PHONE_NUMBER_ID`, and database. Set exactly one of `DB_PATH` or `BARBER_POSTGRES_DSN` explicitly. Use a stable absolute path or start both processes from the repository root. SQLite applies schema version 7 on startup. Keep SQLite on a local filesystem with write access to the database directory, and leave its `-inbox-*.lock` and `-wa-send-*.lock` files in place while the service runs. For PostgreSQL, apply schema version 6, refresh the restricted runtime grants, and use a direct or session-pooled connection for the worker's advisory locks. The WhatsApp launcher requires single-shop configuration. It loads the workspace `.env` and accepts environment variables injected by the process manager.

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

For an individual service, WhatsApp replies state the configured price and duration in a sentence. Opening-hours answers name the requested weekday, and staff answers use the configured names. A combined question keeps the distinct answers. The application renders these facts directly from the shop records using the existing plan or deterministic routing. Reply wording adds no inference call.

Each WhatsApp booking, reschedule, or cancellation proposal is bound to its outgoing reply. Customers can tap **Confirmar** on the current proposal or use WhatsApp's **Responder** action on it and send `sim`. The service checks the button ID against the current proposal for the shop and sender. When a proposal exceeds Meta's interactive body limit, the service sends it as text.

A standalone `sim` requires a signed delivery or read timestamp strictly earlier than the incoming message timestamp. If delivery evidence is delayed or both timestamps are in the same second, the assistant asks for a reply to the proposal. A superseded proposal cannot authorize the current one. Existing pending proposals without a reply binding need a fresh proposal.

### WhatsApp voice notes

To enable local Brazilian Portuguese transcription, install the optional dependencies and download a multilingual CTranslate2 Whisper model once. Start the WhatsApp service from the same PowerShell session so it can read the model setting. [Faster Whisper setup](https://github.com/SYSTRAN/faster-whisper) · [Multilingual model files](https://huggingface.co/Systran/faster-whisper-base)

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-whatsapp-audio.txt
.\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-base', local_dir='data/whisper-base', token=False)"
$env:BARBER_WHATSAPP_WHISPER_MODEL_PATH = (Resolve-Path 'data/whisper-base').Path
```

The worker fetches Ogg/Opus notes from Meta after webhook acknowledgment. It accepts up to 1 MiB and 60 seconds of audio, then gives the text to the configured conversation provider. Audio stays in memory. If local transcription is disabled or the note cannot be read, the reply asks the customer to type. Customers confirm proposals with **Confirmar** or a text reply. [Meta media retrieval](https://www.postman.com/meta/whatsapp-business-platform/request/ptjyi84/retrieve-media-url)

Availability filters compare slot start times. `Depois das 9h` and `antes das 15h` exclude the named boundary. `A partir das 9h`, `até as 15h`, and both ends of `entre 10h e 12h` include it. The date and time preference survive a request to specify the service. Short availability lists still accept an ordinal choice or an exact time within the requested window.

At the HTTPS proxy, forward exact `GET` and `POST` requests for `/webhooks/whatsapp` to `http://127.0.0.1:8001/webhooks/whatsapp`. Set the upstream `Host` to `127.0.0.1:8001`. Preserve the query for the verification challenge, and preserve the POST body and signature header byte-for-byte. Configure the proxy to omit the query string from logs and keep the dashboard and database on private listeners. In the Meta app, set the publicly reachable HTTPS callback and verification token, then subscribe to `messages`. [Meta webhook setup](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint)

### Verify and operate the test

1. Send a pricing question and a synthetic booking request from the test recipient. Verify the reply on the phone and the confirmed booking in the private panel. Replay the same inbound event in the simulator and check that it creates no second booking.
2. Use the POST `api.request` duration for `/webhooks/whatsapp` to measure acknowledgment latency on the intended host. Watch `whatsapp.inbound.received` for duplicates and `whatsapp.inbound.processing` for latency, retries, failures, and lost claims. Every 15 seconds, `whatsapp.inbound.health` reports all uncompleted jobs, pending depth and oldest pending age, failed depth, blocked conversations, and seconds since the slowest lane last returned from a poll. Pending counts include scheduled retries and messages queued behind an earlier turn. A blocked conversation has an unresolved terminal failure, even if no later message has arrived. These metrics also live in the service's process-local telemetry registry.
3. Watch `whatsapp.delivery` for API acceptance, status transitions, retry and held outcomes. `whatsapp.outbound.health` reports queue depth and oldest pending age every 15 seconds. The dashboard records `whatsapp.recovery` outcomes in its protected metrics and logs. Check the test phone and match its delivery to the dashboard state during a hosted rehearsal.
4. To pause the channel, disable ingress and stop the WhatsApp process. Preserve the database and identity key for recovery.

### Recover inbound processing

An interrupted attempt is recovered when its lane lock is released by the filesystem or PostgreSQL session. Ordinary processing errors receive up to four total attempts with 15, 30, and 60 seconds between attempts. An interrupted attempt uses the same attempt budget. Receipt conflicts and unsupported stored message types go directly to `failed`. During a prolonged provider stall, restart the WhatsApp process after investigating. With PostgreSQL, a lost lock connection can let a restarted lane repeat inference while an old call finishes. The database claim check protects conversation and booking writes from the stale attempt.

Failed inbound messages retain their payload and recipient while they block their conversation. Use the [private dashboard recovery controls](#review-and-recover-whatsapp-messages). The recovery transaction checks the row version and claim eligibility using the same database write lock as the worker. Later inbound messages wait until the failed turn completes. A stale operator action cannot repeat the turn or create another appointment.

### Proposed inbox retention before a pilot

The following periods are proposed operational defaults for the shop to approve. The service clears completed inbox payloads and recipients in the completion transaction. The outbox clears reply text and recipient when Meta submission is established and retains the internal reply reference, business phone-number ID, state, failure category, attempt counts, and times. Each delivery attempt retains its callback token, Meta message ID when known, state, and timestamps. Treat these IDs as private correlation data. There is no automatic pruning. Cover these records and their backups in the retention policy and preserve active status correlation and ordering when introducing pruning. [LGPD, articles 6, 15 and 16](https://planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709compilado.htm)

- **Pending and failed messages.** Keep the text and recipient while needed for processing or recovery. Investigate pending messages older than 24 hours. Review terminal failures by the next business day and escalate unresolved cases within 7 days. At 30 days, require an explicit decision to retain a still-unresolved payload or resolve it through an approved operator process. A timer must never discard an accepted message or unblock its conversation.
- **Completed entries and receipts.** Keep reply-bearing WhatsApp receipts for a proposed 30 days after completion, or longer while delivery or review is unresolved. Afterward, remove reply content only once a durable minimal deduplication marker protects the operation. Keep the marker using a keyed digest of the business and Meta message ID, plus a completion timestamp. Other channels' receipts and appointment records have their own retention needs.
- **Replay protection.** Write the marker atomically with completion or before removing the original inbox record and receipt. Check it in the same durable acceptance transaction as the inbox insert. Preserve markers and their key through backups, restores and transfers. A proposed 90-day marker window requires a verified upstream redelivery window and a policy that rejects events older than that window using the validated, signed event timestamp. Retain markers while the service can still accept events older than the marker window. Today the webhook has no event-age cutoff, so removing both the inbox record and its receipt could let an old delivery run again.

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

The live tests use `http://127.0.0.1:11434/v1` and a fixed São Paulo calendar date. They trace provider calls and verify conversation replies and SQLite state after booking, cancellation, corrections, and follow-up requests. `tests/test_turn_plan.py` also compares structured planner actions with the legacy single-intent classifier using actual model inference. When explicitly enabled, a provider or model failure fails the test. Ordinary natural-language turns use one planning call; exact confirmations and protocol handling remain deterministic.

Run the provider benchmark from the repository root. It uses fictional messages, a fixed São Paulo clock and disposable SQLite databases.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.benchmark_turn_plan --mode ollama --model qwen2.5:3b
```

Use `--corpus-only` for the original 11 requests. To evaluate a configured OpenAI model, supply `--mode openai` and its model ID. The command emits one JSON line per request and a final summary. Model scores come from the raw validated actions. The application then replays those actions against seeded appointments, checks mutations and disclosures, and records the reply. Offline regression tests exercise confirmation and persistence with controlled provider outputs.

## API / architecture

- `POST /api/chat` — `{ "session_id": "UUID", "message": "...", "request_id": "UUID" }`. The request ID is optional. In customer auth mode send `Authorization: Bearer <access_token>` and omit `session_id`.
- `POST /api/customer/sign-in` — exchange email and password for an access token when customer auth is enabled
- `POST /api/customer/appointments` and `POST /api/customer/conversation` — customer history. In customer auth mode send the bearer token and use an empty JSON object or include the optional `before_id` cursor for appointments.
- `GET /api/business` — catalog, active mode and customer sign-in requirement
- `GET /api/appointments` — local demo dashboard data
- `GET /api/handoffs` — pending local handoff requests
- `POST /api/handoffs/resolve` — close an unclaimed request by `ticket_id`
- `POST /api/handoffs/takeover` — pause automation for the configured shop's WhatsApp ticket
- `POST /api/handoffs/resume` — close the claimed ticket and resume automation for new messages
- `GET /api/health` — health check
- `GET /metrics` — process-local Prometheus metrics

FastAPI resolves the customer identity before passing each browser message to the conversation layer. The conversation layer calls the agent and commits draft and appointment changes through the configured SQLite or PostgreSQL store. The WhatsApp service maps the sender from a verified webhook to a shop-scoped identity and uses that same conversation layer.

## Reschedule an appointment

Send `reagendar #1` with the appointment number from `meus agendamentos`. A request such as `preciso mudar meu horário de amanhã` starts the change when that date has exactly one future confirmed appointment in the current session. If there are several, the assistant asks which number to use.

Choose a new day and time. You can also name a different professional. Review the original and proposed slots, then reply `sim`. The update preserves the appointment number, service, price, and duration. The booking store checks ownership and both professional and customer overlaps when committing. The original slot remains booked if the proposed change fails. Reuse the same request ID when retrying a confirmation with an uncertain outcome.

## Browse the appointment calendar

**Agenda** opens on the current week in São Paulo. Switch between **Dia**, **Semana** and **Mês**. The arrows move by the selected period, **Hoje** returns to the current date, and **Profissional** filters the calendar and its selected-day list. Open an appointment to see its service, professional, times, recorded price and status. Use **Atualizar agenda** for changes made in another session or by WhatsApp. Changes made through the test chat refresh the calendar without moving the selected date. On a narrow screen, use **Menu** to open navigation. The theme control remembers your choice in the current browser.

## Request human assistance

Send `quero falar com um atendente` or use **Falar com atendente**. The chat returns a ticket number once it has saved the request. The same session gets one open ticket at a time. A new ticket can be opened after the previous one is closed.

In the private dashboard, open **Conversas** → **Fila de atendimento**. With admin authentication and the same WhatsApp phone number ID as the runtime, use **Assumir atendimento** to pause the ticket's conversation. If a send is in progress, wait for it to finish and retry. Communicate with the customer outside the dashboard. Choose **Retomar automação** when the operator finishes. Messages received during takeover are deduplicated and their content is discarded. A subsequent booking requires a fresh proposal and confirmation. Use **Encerrar** to dismiss an unclaimed request. Keep the queue on loopback with synthetic data.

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

With Ollama running, `Invoke-RestMethod http://localhost:11434/api/tags` lists local models. Verify `qwen2.5:3b` and check `GET /api/health` for the configured mode. Health only checks the application process. Submit an availability question such as `Tem horário amanhã depois das 18h?` to exercise the provider path. Ordinary natural-language questions, including prices, catalog, and opening hours, use one structured planning call; validated catalog, schedule, and FAQ data ground the deterministic response. If Ollama is unreachable, the provider error returns HTTP 502. A malformed, unsupported, or ambiguous plan receives a clarification. Confirmations are handled locally by the booking state machine.

The optional JSON catalog replaces the built-in demo services and professionals. Availability, customer-scoped bookings and cancellation status are read from SQLite. Availability excludes overlaps for the selected professional and the current customer. The final insert checks for overlaps with an atomic SQLite transaction. A new message invalidates a pending confirmation unless it explicitly confirms the proposal. Successful confirmations consume their proposal. When the original request ID is reused, the server replays its reply.

For a weekday such as **sexta**, the assistant selects the next matching calendar day, including today if it matches. It asks for clarification when multiple date references conflict or a spoken time such as **sete e meia** lacks a day period. Time parsing covers common phrases such as **sete e meia da noite**, and cancellation by date or time requires the customer to supply an appointment number.

The assistant uses heuristics for ambiguous language. Reminders and external handoff routing are planned in the [roadmap](../ROADMAP.md).

The initial traced Ollama run used the former classifier flow and is retained as historical data, not a latency baseline for the planner. The bounded planner comparison was later exercised against local `qwen2.5:3b`; planner and legacy calls together took 81.61 seconds for the 11-case test corpus. This is total test duration, not per-call inference latency. Collect fresh per-call latency samples before using them for capacity planning.
