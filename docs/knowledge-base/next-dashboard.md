---
status: current
category: testing
last_updated: 2026-12-09
---

# Local Next.js dashboard migration

2026-12-09 · Reference is the approved FastAPI dashboard in the current checkout.

## Parity checklist

- [x] Verify locked, invalid-token and authenticated states, API rejection and logout.
- [x] Open every navigation section and check Brazilian Portuguese labels and loading, empty, error and success states.
- [x] Compare Agenda week, day and month, today and period navigation, professional filtering, appointment status, duration and details.
- [x] Verify current São Paulo week totals and both charts against stored confirmed and cancelled appointments. Scheduled value covers confirmed appointment prices.
- [x] Verify test chat, appointment and conversation history, and durable human takeover and resumption.
- [x] Verify catalog, team, schedule, FAQ, policy and assistant settings and a profile save and reopen.
- [x] Verify queue delivery state, inbound failure visibility and outbound recovery on disposable storage with delivery disabled.
- [x] Compare legacy and Next.js screenshots at 1440×960 and 390×844 in light and dark themes.
- [x] Verify dependency installation, build, lint, type checking, and browser workflows backed by the real FastAPI API.
- [x] Document local startup, the API boundary and fallback to FastAPI. Keep both entrypoints available for human review.

## Scope

Keep the validated FastAPI application, local WhatsApp service, callback and staging configuration in place. Drive browser acceptance with fictional data, demo chat and no delivery worker. Allow up to five focused repairs after acceptance failures. Use zero hosted inference and no live Meta requests.

## Dependency choices

Use the supported Next.js App Router with React and strict TypeScript. The dashboard retains the approved CSS tokens and uses Tailwind utilities and source-owned shadcn/ui primitives. FullCalendar Standard supplies the calendar grid. The calendar content, status styles and Portuguese labels belong to the application. Recharts renders activity from the same protected appointment snapshot used by Agenda.

| Purpose | Selected dependency and license | Reference |
| --- | --- | --- |
| Framework and rendering | Next.js 16.5.1 and React 19.3.1, MIT | [Next.js and React compatibility](https://nextjs.org/docs/app/getting-started/installation) |
| Styling and primitives | Tailwind CSS 4.3.5, shadcn/ui source and Radix Dialog 1.3.4, MIT. Lucide React 1.89.0, ISC. | [Tailwind for Next.js](https://tailwindcss.com/docs/installation/framework-guides/nextjs) · [shadcn/ui](https://ui.shadcn.com/docs/installation/next) · [Radix Dialog](https://www.radix-ui.com/primitives/docs/components/dialog) · [Lucide](https://lucide.dev/guide/packages/lucide-react) |
| Calendar and charts | FullCalendar Standard 6.1.22 and Recharts 3.11.3, MIT | [FullCalendar React](https://fullcalendar.io/docs/react) · [Standard license](https://fullcalendar.io/license) · [Recharts](https://recharts.github.io/) |
| Server state | TanStack Query 5.108.7, MIT | [Query cancellation](https://tanstack.com/query/latest/docs/framework/react/guides/query-cancellation) |
| Form state and local validation | React Hook Form 7.93.0 and Zod 4.6.7, MIT | [Field arrays](https://react-hook-form.com/docs/usefieldarray) · [Zod](https://zod.dev/) |
| Checks | Playwright 1.65.2 and TypeScript 5.9, Apache-2.0. ESLint 9 and Next's ESLint config, MIT. | [Playwright](https://playwright.dev/docs/intro) · [Next.js ESLint](https://nextjs.org/docs/app/api-reference/config/eslint) |

The exact dependency tree is recorded in [package-lock.json](../../frontend/package-lock.json). See [Windows startup and rollback](../../frontend/README.md) and the [dashboard API contract](dashboard-api.md).

Development and build use Next.js's supported Webpack option. Turbopack's PostCSS subprocess hit a loopback permission error in the Windows verification environment.

## Review captures

Playwright saves pairs named `legacy-<viewport>-<view>.png` and `next-<viewport>-<view>.png`. The `desktop` and `mobile` viewports each capture `agenda-light`, `agenda-dark`, and `overview` against the same stored appointments. Set `ATENDEFLOW_SCREENSHOT_DIR` to choose the output folder. Visual review compared spacing, layout, calendar colors and statuses, and chart contents. The Next.js version uses Lucide icons and Recharts, whose activity bars are narrower on mobile.

## Windows verification

Project-scoped installation and `npm ls --depth=0` passed. npm reported zero vulnerabilities during installation. `npm run lint`, `npm run typecheck` and `npm run build` passed. The production Webpack build emitted the static landing page and dynamic dashboard proxy. `node --test tests/test_calendar.mjs` passed all five legacy calendar tests.

`npm test` passed 10 Chrome cases across 1440×960 and 390×844. Two desktop cases are skipped on mobile because they cover the same HTTP boundary or mutate shared fixture data. Both dashboards showed two confirmed bookings, one cancellation, R$ 130,00 in scheduled value, and two professionals with one confirmed appointment each. The operational case verified stored handoff state, WhatsApp recovery and business profile revisions through FastAPI.

The fixture runs the real FastAPI application in demo mode with dotenv disabled, a fictional local token, and disposable SQLite. Hosted email sign-in and live delivery remain outside the local acceptance run.
