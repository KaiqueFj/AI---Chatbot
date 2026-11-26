# Project instructions

- Keep messaging transport separate from the conversation and booking logic. WhatsApp is a later adapter, not a core dependency.
- All appointment writes must use BookingStore; use atomic overlap validation and explicit customer confirmation. Never allow an LLM to execute arbitrary SQL or invent appointment results.
- Use Brazilian Portuguese for customer-facing text and America/Sao_Paulo for appointment times.
- Use fictitious data; do not expose the local unauthenticated dashboard publicly. Never commit .env or database files.
- Architecture: app/booking.py (domain and persistence), app/agent.py (conversation and optional AI interpretation), app/main.py (HTTP adapter), app/static/ (browser UI).
- Development workflow: implement a small feature, add tests, run pytest, update README, review security and scope before committing. Commit each verified addition and push it to the configured origin.
- Future priorities: durable conversation state, authentication, tenant isolation, customer identity, idempotency, webhook signature verification, WhatsApp adapter and deployment.
