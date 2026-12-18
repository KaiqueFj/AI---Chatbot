# AtendeFlow dashboard

The Next.js App Router application is the private dashboard. FastAPI runs as a separate process and owns authentication, data and booking operations. The FastAPI root still serves the original dashboard for side-by-side review and fallback.

## Start locally on Windows

Use Node.js 24 and npm 11 (verified with 24.13.1 and 11.10.1), and prepare the Python environment with the [local development guide](../docs/LOCAL_DEVELOPMENT.md). Run these commands in separate PowerShell terminals.

From the repository root, start the private FastAPI process with the shop's existing local dashboard configuration.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

From the repository root, start Next.js.

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open [Next.js](http://127.0.0.1:3000/) and sign in with the backend's existing admin method. Both processes bind to loopback. The Next.js proxy targets `http://127.0.0.1:8000` by default. For another local port, copy `.env.example` to `.env.local` and set `ATENDEFLOW_BACKEND_URL` before starting Next.js. This variable is server-side. Keep backend credentials out of the frontend's environment. Keep the WhatsApp webhook and any public tunnel on their existing callback route and port.

### Use Supabase development data

Follow the [isolated Supabase development setup](../docs/CONFIGURATION.md#isolated-supabase-development-database) for the migration, seed and root `.env` setup. Run `npm run dev` from the repository root to start both services and sign in with your allowlisted development account. Next.js needs only its backend URL.

### Preview with fictional data

If the configured PostgreSQL database is unavailable or reports `SchemaNotReady`, you can preview both dashboards against disposable SQLite. From the repository root, start the offline FastAPI fixture in one PowerShell terminal.

```powershell
.\.venv\Scripts\python.exe -u .\frontend\tests\fixture.py
```

In a second PowerShell terminal, run the following from the repository root.

```powershell
Set-Location frontend
$env:ATENDEFLOW_BACKEND_URL = 'http://127.0.0.1:8765'
npm ci
npm run dev
```

Open [Next.js](http://127.0.0.1:3000/) or [the original dashboard](http://127.0.0.1:8765/) and sign in with `dashboard_acceptance_fictional_token_2026`. The fixture ignores the workspace `.env` and seeds fictional records. Stop both processes with Ctrl+C. In the Next.js terminal, run `Remove-Item Env:ATENDEFLOW_BACKEND_URL` before starting Next.js against the regular backend again.

To start FastAPI with the configured PostgreSQL database, follow the [PostgreSQL migration procedure](../docs/CONFIGURATION.md#optional-postgresql-backend) for the intended database and schema.

## Validate locally

From `frontend/`, run the following after `npm ci`.

```powershell
npm run lint
npm run typecheck
npm run build
npm test
```

The acceptance suite uses installed Chrome, the repository's Python virtual environment, and separate loopback ports 3100 and 8765. It starts a production Next.js build and FastAPI in demo mode with disposable SQLite and fictional records. Set `ATENDEFLOW_SCREENSHOT_DIR` to an absolute writable directory to save comparison screenshots. For legacy-only capture, set `ATENDEFLOW_BASELINE_ONLY=1` and run `npm test -- baseline.spec.ts`.

Run `npm run start` from `frontend/` after a successful build for a local production-mode preview. Exit the development server first to release port 3000.

## Switch to the legacy dashboard

Open [the FastAPI dashboard](http://127.0.0.1:8000/) and sign in there. The two origins keep separate browser preferences and in-memory credentials. Both read and write through the same FastAPI process and configured database. You can stop Next.js with Ctrl+C and switch back by starting it again and opening [the Next.js dashboard](http://127.0.0.1:3000/). Legacy retirement requires human approval after visual and functional review.

See the [API contract](../docs/knowledge-base/dashboard-api.md) and the [parity checklist](../docs/knowledge-base/next-dashboard.md).
