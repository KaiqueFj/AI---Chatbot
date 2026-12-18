# AtendeFlow frontend

Follow the shared project instructions in the repository root. This app owns presentation, local browser state and transport. Keep authorization, persistence and business rules in FastAPI.

- Use App Router and strict TypeScript. Keep the server layout and proxy separate from browser-only dashboard features. Keep API contracts in `src/lib` and add proxy routes explicitly.
- Reuse the shadcn/ui primitives and the dashboard tokens. Preserve Brazilian Portuguese wording, accessible controls, desktop and mobile layouts and both themes.
- Keep dependencies scoped to this app and update the npm lockfile with dependency changes. Run `npm run lint`, `npm run typecheck`, `npm run build` and `npm test`. Check desktop and mobile parity using the disposable fixture.
- Keep credentials in memory and demo identifiers local to the browser. Never put backend secrets in client environment variables or send the dashboard through the WhatsApp tunnel.

<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

<!-- BEGIN:nextjs-agent-upgrade -->

## Next.js upgrade reminders

Upgrade reminders emitted by this project's installed Next.js CLI during `next dev` or `next build` are part of the `experimental.agentUpgrade` workflow. Follow these reminders' instructions while respecting user instructions declining upgrades.

<!-- END:nextjs-agent-upgrade -->
