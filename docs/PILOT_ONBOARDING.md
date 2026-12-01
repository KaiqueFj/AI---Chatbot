# Hosted pilot onboarding

The first pilot uses an operator-managed web chat for a small group of barbershops and invited customers. Rehearse with two fictional shops on loopback before selecting a hosting environment or collecting customer data.

## Access model

| Access | Pilot rule |
| --- | --- |
| Shop administrator | The operator adds the verified Supabase account UUID to the shop’s existing admin allowlist. The owner checks the calendar and handoff queue in that shop. |
| Customer | The proposed pilot gate requires a verified Supabase email and an explicit membership for the shop. A single account can join multiple shops through separate memberships. |
| Operator | Maintains shop configuration, creates database schemas and restricted runtime logins, and grants or removes access. Migration credentials stay separate from the running app. |

For the first pilot, keep customer membership in the private tenant manifest alongside the existing admin allowlist. Use a separate list of customer UUIDs. An empty list denies customer access in pilot mode. Keep the lists independent so a customer grant carries only customer permissions. Log changes in the operator’s private change record and apply them with a controlled app restart. Revisit database-backed membership when invites and revocations need to happen without an operator or restart.

Today the app verifies the customer’s Supabase account and scopes its data to the selected shop. A verified account can access customer chat in every configured tenant. The membership gate is a code change, and the current protected routes require loopback. Both must be addressed before a hosted rollout.

## Enroll a shop and its first customers

1. **Operator and shop owner** — agree on the shop’s slug, name, hours, services, prices, professionals, and who handles customer handoffs. Use the local tenant setup with a dedicated PostgreSQL schema, TLS connection, and restricted runtime login for each shop. Keep connection strings and private manifests out of Git. [Local tenant setup](CONFIGURATION.md#local-tenant-isolation)
2. **Operator** — enroll the named shop administrator once their Supabase email is verified. Add their account UUID to that shop’s admin allowlist. Have the administrator confirm the displayed catalog, schedule, and agenda before enrolling customers.
3. **Operator and customer** — use the approved account invitation flow so the customer verifies their email and sets their own password. Grant their verified UUID access to the intended shop after the membership gate is in place, then share that shop’s chat URL. Reuse an existing verified account for another shop by granting access there separately. Test both first-time password setup and account recovery before inviting real participants.
4. **Operator and shop owner** — complete the rehearsal below. Use synthetic bookings in a dedicated test environment. Open the pilot to real customers only after the release gates pass and the deployment is approved.

## Rehearsal

| Check | Expected result |
| --- | --- |
| Sign in, book, and sign back in as customer A at shop A | The customer can see the persisted booking in **Meus horários**. |
| Sign in as another admitted customer at shop A | Their history contains only their own records. They cannot change customer A’s booking. |
| Use a valid account at a shop where it has no membership | Sign-in to that shop and direct chat and history requests are denied. Replay a previous token after removing membership and applying the configuration to verify revocation. |
| Admit the same customer to a second shop | The customer can use both shops. Their bookings, drafts, and history remain separate. |
| Sign in as an administrator at the intended shop and try the other shop’s admin routes | Only the shop that allowlisted the account returns dashboard, handoff, or metrics data. |
| Rehearse first-time sign-in and password recovery | The customer can set and recover their password through the approved email flow. The operator never handles the customer’s password. |

The two-account booking history smoke test passed against Supabase dev on the local app. The multi-shop membership and hosted checks are pending.

## Release gates and rollback

- Implement and test per-shop customer membership at sign-in and on each customer API request. Keep access denied when policy or identity verification cannot be completed.
- Design and validate HTTPS ingress, trusted origins and proxy behavior before changing the loopback guard. Verify rate limits and keep administrative and metrics access behind the approved controls.
- Agree on retention, secret storage and rotation, backup and restore, and access auditing before using real records. Assign a named operator and a contact for each shop.
- To revoke an individual grant, remove the UUID from the relevant shop list and restart with the validated manifest. To pause enrollment or take a shop offline, close its public route at ingress and keep its schema intact. Rehearse the pause and restore in staging before launch.
