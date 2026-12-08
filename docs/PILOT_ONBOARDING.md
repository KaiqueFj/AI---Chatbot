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

## Rehearsal

| Check | Expected result |
| --- | --- |
| Sign in, book, and sign back in as customer A | The customer can see the persisted booking in **Meus horários**. |
| Sign in as a second verified customer | Their history contains only their own records. They cannot change customer A’s booking. |
| Sign in as an administrator and try the same dashboard routes as a customer | The administrator can use the calendar and handoff queue. The customer receives an authorization error. |
| Simulate a duplicate WhatsApp delivery | A repeated message event does not create a second booking or send a duplicate reply. |

The two-account booking history smoke test passed on the local browser app with Supabase dev. The private admin rehearsal also passed on that setup. The admin saw a fictional booking and handoff, two verified non-admin accounts were denied, and the dashboard locked after sign-out. The local WhatsApp rehearsal used signed events and mocked Meta delivery. Live Meta test-phone delivery and public ingress remain pending. [Recorded validation](../ROADMAP.md)

## Release gates and rollback

- Design and validate HTTPS ingress, trusted origins and proxy behavior before changing the loopback guard. Verify rate limits and keep administrative and metrics access behind the approved controls.
- Agree on retention, secret storage and rotation, backup and restore, and access auditing before using real records. Assign a named operator and a contact for each shop.
- To take the hosted shop offline, close its public route at ingress and keep its database intact. Rehearse the pause and restore in staging before launch.

## When a second shop joins

Use separate tenant URLs, PostgreSQL schemas, restricted runtime logins, and admin allowlists. Rehearse with two fictional shops and verified Supabase dev accounts. Check that each shop can see only its own records and admin data, even when the same customer books with both.

Use `customer_user_ids` if a shop needs invite-only access. Keep the field present on that shop and use an empty array to deny all customer access. To revoke one grant, remove its UUID and restart with the validated manifest. Verify a previously valid token can no longer reach that shop’s customer APIs. [Tenant setup](CONFIGURATION.md#local-tenant-isolation)
