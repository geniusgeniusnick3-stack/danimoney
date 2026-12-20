# app/ — Next.js excerpt

A trimmed excerpt of the Danimoney web app: the application shell, the sign-in
screen, the three-locale dictionaries and the UX flag helper.

> The part of this repository that actually runs is the read-only dashboard in
> the repository root (`index.html`). This folder exists so a reviewer can read
> the React/Next.js code, not so the product can be deployed from it.

## Build

```bash
cd app
npm install      # Node 20+ ; tested on Node 25
npm run build    # next build  → / (dynamic), /dashboard (dynamic), /signin (static)
npm run typecheck
npm start        # http://localhost:3000
```

Verified state (2026-12-21): `next 16.5.3`, `typescript 7`, `npm run build`
compiles and prerenders `/signin`; `npm run typecheck` exits 0.

`tsconfig.json` exists in this folder and carries the `@/*` → `./src/*` alias.
Next 16 rewrites two of its values on the first build (`jsx: react-jsx`, and it
appends `.next/dev/types` to `include`) — that is expected, commit the result.

## What is deliberately missing

| Missing | Why it is not here | Where it would go |
|---|---|---|
| Auth server (Better Auth + Drizzle/Postgres) | Needs the database schema and a live Postgres; out of scope for a public excerpt | `src/lib/auth.ts` (**excerpt stub** — `getSession()` returns `null` unless `DATABASE_URL` is set, in which case it throws on purpose instead of silently pretending) |
| Exchange API calls, funding engine | Contain account-specific behaviour | not published |
| `/keys`, `/admin`, `/dashboard/grid` routes | The shell links to them, but their pages are not part of the excerpt | they 404 in this build by design |
| `tests/*.test.ts` referenced by `package.json` `test` script | Those node:test files are not published either | run the repository-root `pytest` suite instead |

## Routes in this build

| Route | Type | Behaviour |
|---|---|---|
| `/` | dynamic | redirects to `/signin` (no session in the excerpt) |
| `/signin` | static | sign-in / sign-up form, three locales, copy only |
| `/dashboard` | dynamic | renders `AppShell` with a "preview" state; no data |

## Honest limits

- Sign-in cannot succeed here: the client calls `better-auth` endpoints that are
  not part of this repository, so the form reports a connection error by design.
- The dashboard page is a placeholder that documents the excerpt; it shows no
  balances, because showing invented balances in a UI component would be worse
  than showing none.
