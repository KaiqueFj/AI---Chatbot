# Current state

**2026-12-08 · `feature/conversation-reliability` · hosted admin rehearsal complete**

- **Completed milestone** [Hosted single-shop admin rehearsal](ACTIVE_TASK.md). The local preflight passed 93 tests. On the private loopback dashboard backed by Supabase dev, Chrome verified the allowlisted admin could see the fictional appointment and handoff, both non-admin accounts were denied, and sign-out returned the dashboard to its locked state.
- **Completed milestone** The planner context-budget optimization passed all four hosted plans on `5721604` at a peak request bound of 5,896 of 6,000. Local confirmation and replay passed. The four-call approval has been used. [Hosted results](docs/knowledge-base/ai-evaluation.md#hosted-ten-slot-revalidation)
- **Dashboard** The Supabase-backed development dashboard responded at `http://127.0.0.1:8002`. No local PostgreSQL data was transferred.
- **Checkpoint** The private admin rehearsal is complete. Separate app hosting and public ingress remain outside the verified scope. [Acceptance and limits](ACTIVE_TASK.md)
