---
status: current
category: architecture
last_updated: 2026-12-18
---

# Private dashboard API

Next.js requests browser-relative paths under `/api/dashboard/`. Its route handler forwards a fixed path and HTTP method to FastAPI under `/api/` at the configured loopback address. For tenants both paths start with the same `/t/<slug>` prefix. The following paths omit those prefixes.

| Method and path | Identity or prerequisite | Data and behavior |
| --- | --- | --- |
| GET `business` | Same origin | Active business catalog, availability display, assistant greeting, and capabilities. |
| GET `admin/access` | Admin bearer when configured | Returns 204 on success. Read the sign-in mode from `business`. |
| POST `admin/sign-in` | Configured email sign-in | Exchanges email and password for the existing admin access token. Token installations authenticate by calling `admin/access` with the bearer. |
| POST `customer/sign-in` | Configured customer sign-in | Returns the customer access token after backend authentication. |
| GET `appointments` | Admin bearer when configured | Stored appointments, including service and professional, local timestamps, status, duration and stored price. Agenda and Overview share this fetch. |
| POST `chat` | Customer bearer or permitted demo session | Sends a message and stable request ID. FastAPI handles the turn, explicit confirmation, and appointment writes. |
| POST `customer/appointments` | Customer bearer or permitted demo session | Paginated appointments for the authorized customer or demo identity. Accepts the prior page cursor. |
| POST `customer/conversation` | Customer bearer or permitted demo session | Turns for the authorized customer or demo identity, when enabled. |
| GET `handoffs` | Admin bearer when configured | Open handoff requests and currently paused senders. |
| POST `handoffs/resolve`, `handoffs/takeover`, `handoffs/resume` | Admin bearer | Operates on the selected request ID. The backend controls permitted transitions and WhatsApp pause scope. |
| GET, PUT `admin/business-profile` | Authenticated single-shop admin | Reads or saves the single-shop profile. The update submits the loaded revision. A conflict requires reloading. The saved revision applies to each runtime after restart. |
| GET `admin/whatsapp`, `admin/whatsapp-held` | Admin bearer and WhatsApp capability | Runtime queue counts and ages, failure counters, and held-reply metadata scoped by the backend. |
| POST `admin/whatsapp/requeue` | Admin bearer and WhatsApp capability | Requests recovery for the selected held row using its version. Current queue state is reloaded after recovery. |

The server's [OpenAPI document](http://127.0.0.1:8000/openapi.json) describes its published endpoints. The private profile routes are excluded from OpenAPI. Check `business_profile_editor` on the business response before offering edits. Stale writes return 409 and invalid profiles return 422. The frontend centralizes these shapes in [contracts.ts](../../frontend/src/lib/contracts.ts) and request handling in [api.ts](../../frontend/src/lib/api.ts).

## Trust boundary

FastAPI validates every credential and authorization decision. The dashboard keeps customer and admin bearer credentials separately in memory and drops admin data when the administrative session locks or expires. Demo mode reuses only a browser session ID. The dashboard forwards authorization and JSON, validates the incoming authority, origin and fetch site, and keeps proxy responses uncached. The upstream receives the validated FastAPI loopback origin so its existing same-origin rules still run. The route has no generic forwarding, cookies, or public webhook access.

The dashboard computes display labels and current-week indicators from stored appointment fields using São Paulo civil dates. The backend still controls business validation, persistence, availability, conflict detection, configuration activation, and WhatsApp delivery. The stored price of confirmed appointments represents scheduled value.
