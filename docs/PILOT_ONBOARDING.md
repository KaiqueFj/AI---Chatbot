# Hosted pilot onboarding

The first pilot targets one barbershop on WhatsApp. Customers message the shop, and the assistant replies in the same conversation. Use the single-business web chat and the local WhatsApp adapter with fictional data for rehearsal.

## Access model

| Access | Pilot rule |
| --- | --- |
| Shop administrator | The operator adds the verified Supabase account UUID to the single-business admin allowlist. The owner checks the calendar and handoff queue in that shop. |
| Customer | The WhatsApp adapter derives a shop-scoped customer identity from the sender of a verified inbound webhook. Supabase customer sign-in applies to the browser rehearsal. |
| Operator | Maintains shop settings, database access, and the admin allowlist. Migration credentials stay separate from the running app. |

For the single-business browser rehearsal, enable Supabase customer sign-in and keep `BARBER_TENANTS_PATH` unset. Current protected routes require loopback, so hosted ingress remains a separate release gate. [Customer sign-in setup](CONFIGURATION.md#customer-sign-in-with-supabase-auth)

## Enroll a shop and its first customers

1. **Operator and shop owner** — agree on the shop’s name, hours, services, prices, professionals, and who handles customer handoffs. Use the single-business PostgreSQL configuration with TLS and a restricted runtime login for the hosted rehearsal. Keep connection strings out of Git. [PostgreSQL setup](CONFIGURATION.md#optional-postgresql-backend)
2. **Operator** — enroll the named shop administrator once their Supabase email is verified. Add their account UUID to that shop’s admin allowlist. Have the administrator confirm the displayed catalog, schedule, and agenda before enrolling customers.
3. **Operator** — use the [local message simulator](LOCAL_DEVELOPMENT.md#simulate-whatsapp-messages-locally) to rehearse how an inbound message maps to the shop and sender, reaches the conversation engine, and produces a reply to the same conversation. Keep booking confirmation and ownership checks in the shared backend.
4. **Operator and shop owner** — review the greeting, service descriptions, prices, hours, and rescheduling and cancellation policies. Run the [full local conversation rehearsal](LOCAL_DEVELOPMENT.md#rehearse-a-complete-customer-conversation) with synthetic bookings. For any policy with a cutoff, fee, or exception, verify that the backend applies it before promising it in a reply. Open the pilot to real customers only after the release gates pass and the deployment is approved.

## Pilot policy review

The rehearsal uses Barbearia Ponto Certo as the fictional baseline. The catalog contains five services with prices and durations, and lists Pedro and Lucas. The schedule uses Monday through Saturday, 09:00–20:00 in São Paulo, with a 30-minute start grid and a 60-day booking horizon. Confirm the settings below with the intended shop before using them with customers. [Example catalog](../examples/barbershop_profile/catalog.json) · [Example schedule](../examples/barbershop_profile/schedule.json)

| Area | Rehearsal behavior | Shop decision |
| --- | --- | --- |
| Catalog and calendar | Customers can choose a listed professional subject to availability. The 15-minute eyebrow service occupies 15 minutes and starts on the same 30-minute grid as other services. | Confirm prices, durations, who offers each service, individual shifts and breaks, holiday hours, and whether to offer eyebrow appointments on the half-hour grid. |
| Cancellation and rescheduling | The assistant asks for the booking number and explicit confirmation. For rescheduling, it checks the requested new slot. The example leaves notice periods and fees unspecified. | Confirm notice periods, fees, exceptions, and who handles late requests and no-shows. Check enforcement before enabling wording that promises a rule. |
| Human handoff | An explicit request opens a ticket. An authorized operator can take over the conversation, respond through the authorized shop channel, and explicitly resume automation. | Name the queue owner and backup, agree on coverage hours, and approve what customers are told when nobody is available. |
| Other customer information | The example uses fallback replies for unconfirmed address, payments, deposits, walk-ins, holidays, lateness, and children's haircuts. | Approve the public address and which answers to publish. Confirm the applicable policies before activating the draft FAQ replies. |
| Access and records | The rehearsal uses fictional records and the private dashboard. | Approve the admin roster, retention and cleanup, backup and restore ownership, and access auditing before handling real records. |

Review the proposed handoff acknowledgment, “Registrei seu pedido de atendimento para a equipe.” Add a response window only after the shop confirms coverage. Record decisions in the shop's approved configuration. The [example policy checklist](../examples/barbershop_profile/policies_to_review.json) contains the remaining items and draft FAQ answers.

### Intended-shop sign-off

**Status as of December 8, 2026** — The fictional profile is approved for PC staging. Intended-shop approval is pending.

Review the table above with the shop owner. For each row, record the approved values, an explicit decision to defer that item, or the change needed before launch. Record the approver, approval date, and reviewed configuration version in the private onboarding record. Keep administrator identities and access details there.

- **Customer-facing profile and rules.** Approve the greeting, catalog, schedule, FAQ answers and cancellation or rescheduling terms. For each promised rule, record the enforcement check or the operator procedure used to handle it. Leave deferred FAQ answers unpublished.
- **Coverage and access.** Assign a primary queue operator and a backup, agree on coverage and after-hours wording, and approve the dashboard roles. Verify access for the approved administrator and denial for a non-admin during authorized onboarding.
- **Records and recovery.** Agree on retention by record type, cleanup and backup ownership, restore responsibility, and access review. The proposed WhatsApp receipt and replay periods have implementation dependencies. Keep replay protection intact when evaluating cleanup. [Retention proposal](LOCAL_DEVELOPMENT.md#proposed-inbox-retention-before-a-pilot)

Shop sign-off clears the policy gate. Record verification of any required changes and obtain separate authorization before taking live onboarding steps.

## Rehearsal

| Check | Expected result |
| --- | --- |
| Sign in, book, and sign back in as customer A | The customer can see the persisted booking in **Meus horários**. |
| Sign in as a second verified customer | Their history contains only their own records. They cannot change customer A’s booking. |
| Sign in as an administrator and try the same dashboard routes as a customer | The administrator can use the calendar and handoff queue. The customer receives an authorization error. |
| Simulate a duplicate WhatsApp delivery | A repeated message event does not create a second booking or send a duplicate reply. |

The two-account booking history smoke test passed on the local browser app with Supabase dev. The WhatsApp rehearsal verified real test-phone delivery from the Windows service through a temporary HTTPS callback. [Recorded validation](../ROADMAP.md)

### Private admin rehearsal results

On December 8, 2026, the Windows loopback dashboard ran against Supabase dev through the session pooler with hostname-verified TLS and the restricted runtime role. Supabase MCP confirmed schema version 4 and verified that the confirmed fictional appointment and open handoff persisted.

The allowlisted admin saw both records in Chrome. Both non-admin accounts could sign in as customers and received HTTP 403 from protected dashboard endpoints. Signed-out requests and an invalid token received HTTP 401. Sign-out locked the dashboard and cleared both views. The local preflight passed 93 tests with disposable SQLite and mocked Auth. Separate app hosting and public ingress were outside the rehearsal. The full checkpoint was recorded in `b9aae72`.

### Local WhatsApp preflight

On December 8, 2026, the Windows preflight on `b9aae72` passed 31 webhook, HTTP, runtime, and delivery lifecycle tests with disposable SQLite and mocked Meta. Seven additional delivery lifecycle cases passed against disposable PostgreSQL 17. These runs exercised signed ingress, booking and delivery state, replay, and recovery. [Local test procedure](LOCAL_DEVELOPMENT.md#launch-the-whatsapp-service-for-a-meta-test)

### Fictional shop recovery results

On December 8, 2026, Barbearia Ponto Certo ran locally on Windows with the example catalog and schedule, demo interpretation, signed WhatsApp callbacks, mocked Meta delivery and disposable SQLite. An appointment for a R$ 45 haircut with Pedro at 10:00 persisted after explicit confirmation. The queue operator took over the conversation. A SQLite backup passed its integrity check, and a new runtime opened it with the original appointment and the operator pause intact. Replaying the confirmation added no work or booking. A fresh message received during the pause produced no automated reply. After the operator resumed automation, a new price question generated one reply and the original booking was unchanged.

The WhatsApp, business-profile and FAQ pytest suite passed 144 tests and skipped 24. The local recovery exercised conversation takeover and database restore. Hosted ingress shutdown and restore still require a staging rehearsal. Before using real records, assign the queue operator and backup, approve the customer wording and admin roster, and agree on retention and recovery ownership with the intended shop. [Proposed inbox retention](LOCAL_DEVELOPMENT.md#proposed-inbox-retention-before-a-pilot)

### Live Meta test-phone rehearsal

On December 8, 2026, the Windows loopback WhatsApp service used demo mode, a fictional shop, a scratch SQLite database, and a temporary HTTPS callback. The callback echoed the verification challenge, rejected an invalid signature, and acknowledged one signed empty event in 72 ms end to end. The root, dashboard, metrics, and documentation paths returned HTTP 404 through the tunnel.

The designated test phone received the pricing reply, the proposal, and the booking confirmation. Meta recorded all three as read. A standalone confirmation matched the current proposal using earlier signed delivery evidence and saved one fictional appointment. The application measured acknowledgment durations of 13.4, 12.6, and 20.4 ms for the three accepted inbound callbacks.

A signed reconstruction of the confirmation using its original Meta message ID was deduplicated on a snapshot of the live test database. The appointment and outbound reply counts stayed unchanged. The live transport run used zero AI calls. The [separate local Ollama rehearsal](knowledge-base/ai-evaluation.md#local-whatsapp-availability-recovery) verified the model-backed Windows booking flow.

## Release gates and rollback

- Design and validate HTTPS ingress, trusted origins and proxy behavior before changing the loopback guard. Verify rate limits and keep administrative and metrics access behind the approved controls.
- Agree on retention, secret storage and rotation, backup and restore, and access auditing before using real records. Assign a named operator and a contact for each shop.
- To take the hosted shop offline, close its public route at ingress and keep its database intact. Rehearse the pause and restore in staging before launch.

## When a second shop joins

Use separate tenant URLs, PostgreSQL schemas, restricted runtime logins, and admin allowlists. Rehearse with two fictional shops and verified Supabase dev accounts. Check that each shop can see only its own records and admin data, even when the same customer books with both.

Use `customer_user_ids` if a shop needs invite-only access. Keep the field present on that shop and use an empty array to deny all customer access. To revoke one grant, remove its UUID and restart with the validated manifest. Verify a previously valid token can no longer reach that shop’s customer APIs. [Tenant setup](CONFIGURATION.md#local-tenant-isolation)
