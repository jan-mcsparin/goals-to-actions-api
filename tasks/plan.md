# Plan: end-to-end tests (API #97 + front end #152)

Specs: [`specs/e2e-clock.md`](../specs/e2e-clock.md) and [`../web-frontend/specs/152-e2e-harness.md`](../../web-frontend/specs/152-e2e-harness.md), both approved 2026-12-09 with every decision as recommended. Why: [ADR-015](../../docs/adr/0015-scripted-end-to-end-checks.md). One plan for both repos, as for #93 and #140.

## Overview

The API gets an `E2E=1` switch: with it on, a request names its moment in `X-E2E-Now`, and `POST /api/e2e/users` makes a user and a one-time code at that moment. The front end gets Playwright: `npm run e2e` builds the app, starts its own API and preview on their own ports and database, and runs tests in WebKit at iPhone size, each with a fresh user signed in through the real local route. Three tests prove the harness before checks are ported in batches.

## Architecture decisions

- **The moment is per request, not stored,** so parallel tests sit on different dates and nothing on the server has to be reset.
- **`clock` reads the `Request`,** not a `Header()` parameter, and `/api/e2e/users` is `include_in_schema=False`: `openapi.json` doesn't change, and the generated types don't either.
- **The e2e router sits beside the sign-in router** (no session), under the usual origin check. Off, it's a 404 like local sign-in.
- **`gta_e2e` lives in the existing Postgres container,** re-made at the start of every run. Nothing touches `gta_dev` or `gta_test`.
- **The tests run the built app under `vite preview`** (5174), which proxies `/api` like `dev` (`preview.proxy` defaults to `server.proxy`), to an API on 8001 started with `E2E=1`, `DATABASE_URL` on `gta_e2e`, `APP_ORIGIN` and `LOCAL_SIGN_IN_ORIGIN` both `http://localhost:5174`. Playwright's `webServer` starts and stops both, with `reuseExistingServer: false`.
- **`at(moment)` sets `page.clock` and the header to the same fixed moment.** Time doesn't run between steps on its own, so the phone and the server never disagree.

## Task list

### Phase 1: API (branch `e2e-clock`, PR closes #97)

#### Task 1: The `E2E` switch

- `app/config.py`: `e2e(given, app_origin) -> bool`, on only for `"1"`, a `ValueError` with an https `APP_ORIGIN`; `E2E = e2e(...)`. Same shape as `local_sign_in_origin`.

**Acceptance:** on for `1`; off for unset, `0`, `true`, empty; refused with `https://…`.
**Verify:** `uv run pytest tests/test_e2e_switch.py`.

#### Task 2: The test moment

- `app/time_zone.py`: `clock(request: Request)` returns the `X-E2E-Now` moment in UTC when `config.E2E` is on and the header is there; the real moment otherwise. An unparsable value, or one without an offset, is a 422 shaped like the time-zone one (`loc: ("header", "x-e2e-now")`).
- Tests that override `clock` keep working (the override replaces the function whatever its parameters).

**Acceptance:**
- [ ] On: a Sunday 18:30 moment in the header makes the week read open next week for a user whose setting is Sunday evening; a Wednesday moment reads that Wednesday as today
- [ ] On, no header: the real moment
- [ ] On, `X-E2E-Now: tomorrow` or a moment without an offset: 422
- [ ] Off: the same header, valid or not, changes nothing
- [ ] `openapi.json` unchanged (`uv run python -m app.openapi` gives no diff)

**Verify:** `uv run pytest tests/test_e2e_clock.py tests/test_contract.py`.
**Note:** these tests need the real `clock`, not the conftest's pinned one, so they build their own client without the override.

#### Task 3: Test users

- `app/e2e/routes.py` (new): `POST /e2e/users`, body `{ name }` with `add-user`'s rule (`NAME`, not id-shaped, longest length, `NoNul`); answers `{ code }` (201). 404 with the switch off, before anything else; 409 for a name taken. Uses `add_user(database, name, moment)` with `moment` from `clock`. `include_in_schema=False`.
- `app/main.py`: `api.include_router(e2e_router)` beside the sign-in router.

**Acceptance:**
- [ ] On: makes the user; its code, spent at `POST /api/sign-in/local` with the same moment plus 5 minutes, signs in and `GET /api/settings` answers 200
- [ ] The same code at plus 11 minutes doesn't sign in
- [ ] A taken name: 409; a bad name: 422
- [ ] Off: 404, and no user is made
- [ ] A write from another origin: 403 (the usual check)
- [ ] Not in `openapi.json`; `tests/test_signed_out.py` still passes

**Verify:** `uv run pytest tests/test_e2e_users.py tests/test_signed_out.py tests/test_contract.py`.

#### Task 4: The e2e database and how to run it

- `bin/dbmate`: `--e2e` runs against `gta_e2e`, as `--test` does for `gta_test`.
- `README.md`: a short "For the end-to-end tests" section: the database, the env the front end's harness starts the API with, and that `E2E` is never set hosted. `CLAUDE.md`: `E2E` in `config.py`'s line, `e2e/` in the structure, `--e2e` on `bin/dbmate`.

**Acceptance:** `bin/dbmate --e2e drop && bin/dbmate --e2e up` makes a migrated `gta_e2e`; the API starts against it with the env above and `curl` to `/api/health` answers.
**Verify:** run those by hand; the four checks.

#### Checkpoint 1

- [ ] Ruff, ruff format, mypy, pytest pass; `openapi.json` unchanged; PR opened (closes #97). Jan merges before Phase 2 needs it running; Phase 2 can start on the branch.

### Phase 2: Front end harness (branch `e2e-harness`, PR part of #152)

#### Task 5: Playwright, the servers and a first test

- Add `@playwright/test` (newest) as a dev dependency; `npx playwright install webkit chromium`.
- `e2e/playwright.config.ts`: `testDir: 'e2e'`; projects `webkit-iphone` (`devices['iPhone 15']`, `timezoneId: 'America/Denver'`) and `chromium` (only `sign-in.spec.ts`); `webServer` for the API (`cd ../api && E2E=1 … uv run uvicorn app.main:app --port 8001`) and the app (`vite build && vite preview --port 5174 --strictPort`, `API_URL=http://localhost:8001`); `reuseExistingServer: false`; `retries: 0`; `trace: 'retain-on-failure'`; `fullyParallel: true`.
- `e2e/setup/global.ts`: `bin/dbmate --e2e drop`, `up`.
- `e2e/fixtures.ts`: `user` (`POST /api/e2e/users`, name `e2e-<worker>-<n>`) and `signedIn` (`page.request.post('/api/sign-in/local')`, cookies shared with the page).
- `package.json`: `"e2e": "playwright test -c e2e/playwright.config.ts"`. A `tsconfig` project for `e2e/`; oxlint covers it; Vitest's `include` already leaves it out.
- `e2e/today.spec.ts`: TODAY-01, an empty Today for a fresh user.

**Acceptance:** `npm run e2e` is green, starts and stops both servers, leaves 5173 and 8000 alone, and fails clearly if Postgres is down or a port is taken.
**Verify:** `npm run e2e`; `npm test`, `npm run lint`, `npm run build`.
**Dependencies:** Tasks 1–4 (on the API branch is enough).

#### Task 6: `at` and `seed`

- `at(moment)`: `page.clock.setFixedTime` (or `install` before the first `goto`) and `context.setExtraHTTPHeaders({ 'X-E2E-Now': … })`, the moment taken as local to `America/Denver`.
- `e2e/seed.ts`: `aspiration`, `goal`, `item`, `task`, through `page.request` with ids made in the test and the types from `src/api/openapi.ts`.
- Tests: TIME-14 (Today follows the date: Monday, then Tuesday) and TODAY-05 (check off and undo, on a seeded task).

**Acceptance:** both pass on any real day; the seeded data shows without a reload trick.
**Verify:** `npm run e2e`, twice in a row and with `--repeat-each 5`.

#### Task 7: Offline

- OFF-02 and OFF-05: check off with `context.setOffline(true)`, the row shows done; back online, the change reaches the API (read it back through `page.request`).
- Settles decision 4: if WebKit's service worker misbehaves offline, the offline tests run on Chromium and the spec says so.

**Acceptance:** green on `--repeat-each 5`.

#### Checkpoint 2: the harness is proven

- [ ] The three kinds of test (plain, dated, offline) are green and stable; a run takes well under a minute.
- [ ] Unit tests, lint, build pass. PR opened ("Part of #152"); Jan reviews before porting starts.

### Phase 3: Port the first batch (branch `e2e-first-checks`, PR closes #152)

Each task: write the tests from the checks' Do and Expect, mark each check **Scripted:** `e2e/<file>` › "<test name>" in `../docs/checks/` (a docs PR alongside), run with `--repeat-each 3`.

- **Task 8: Today:** TODAY-02, 10, 11, 12, 13a, 13b, 15.
- **Task 9: Week and later weeks:** WEEK-03, 05, 07; LATER-18, 20, 23, 24, 25.
- **Task 10: Offline and time:** OFF-01, 06; TIME-05, 07.
- **Task 11: Passkey sign-in on Chromium:** SIGN-03, 05 with a CDP virtual authenticator.
- **Task 12: Docs:** `docs/checks/README.md` (what **Scripted:** means, `npm run e2e`), this repo's README (Test section), `CLAUDE.md` (`e2e/` in the structure).

#### Checkpoint 3

- [ ] Every listed check scripted and marked; the whole run under 5 minutes; green three times in a row.
- [ ] Unit tests, lint, build pass; front-end and docs PRs opened.

## Risks

| Risk | Mitigation |
| --- | --- |
| A moment's zone confusion (header in UTC, page in Denver) | `at` takes one local time and derives both; a test pins Sunday 23:30 and Monday 00:30 |
| WebKit offline or service-worker quirks | Found in Task 7, before porting; fall back to Chromium for those tests only |
| Building on every run is slow | `vite build` is seconds; if not, skip it when `dist/` is newer than `src/` |
| A test relies on another's data | Fresh user per test, `fullyParallel`, `--repeat-each` in each task |
| The `E2E` switch left on somewhere | Refused with an https origin; never in any hosted config; tested both ways |
