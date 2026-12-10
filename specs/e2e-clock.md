# Spec: A test date and test users, for end-to-end tests

Status: approved 2026-12-09, open questions settled with Jan as recommended. Issue: [#97](https://github.com/jan-mcsparin/goals-to-actions-api/issues/97). Why: [ADR-015](../../docs/adr/0015-scripted-end-to-end-checks.md). The front end's harness that uses it: [`web-frontend/specs/152-e2e-harness.md`](../../web-frontend/specs/152-e2e-harness.md) (front end [#152](https://github.com/jan-mcsparin/goals-to-actions-web-frontend/issues/152)).

## Objective

The Playwright tests run the real app against this API. Many checks depend on the date: Sunday evening, the week turning, a Thursday wrap-up, a task two weeks old. The API reads the moment from `clock` (`app/time_zone.py`), which unit tests replace and a running API can't. This adds a switch, `E2E=1`, under which a request may say what moment it happens at, and a way for a test to make its own user at that moment. Off, the API behaves exactly as now.

## What changes

1. **The switch.** `E2E` in `app/config.py`, read like `LOCAL_SIGN_IN_ORIGIN`: on only for `1`. The API refuses to start with it on while `APP_ORIGIN` is https, so it can't be left on where the app is hosted.
2. **The test moment.** With the switch on, `clock` returns the moment in the `X-E2E-Now` header (ISO 8601 with an offset, e.g. `2026-12-13T18:30:00-07:00`), in UTC; without the header, the real moment. A header that isn't a moment with an offset is a 422, shaped like the time-zone one. With the switch off, the header is ignored, valid or not.
   - `clock` reads it from the `Request`, not a `Header()` parameter, so it doesn't show up on every route in `openapi.json`.
   - Every moment the app uses already comes through `clock`: today, opening and closing weeks, sessions and their 14 days, one-time codes and their ten minutes. `deleted_at = now()` in SQL stays on Postgres's clock; it only marks a row deleted and nothing reads its date.
3. **Test users.** With the switch on, `POST /api/e2e/users` takes `{ "name": "..." }` (the same rule as `add-user`) and returns `{ "code": "..." }`, a one-time code made at the request's moment. The test then signs in through `POST /api/sign-in/local` like a phone (ADR-014), so the sign-in path under test is the real one. A name already taken is a 409. Off, the route is a 404, like the local sign-in route. It needs no session and no origin check beyond the usual write check, and it's left out of `openapi.json` (`include_in_schema=False`).
4. **An e2e database.** `bin/dbmate --e2e <command>` runs against `gta_e2e` in the same Postgres container, as `--test` does for `gta_test`. The tests drop and re-make it at the start of a run.

## Not in this

- Anything in the front end: the harness, `page.clock` and sending the header are in `web-frontend`.
- A way to move time on the server between requests. Each request carries its moment; there is no stored test time, so parallel tests can sit on different dates.
- Seeding routes. Tests add aspirations, goals and items through the real routes.

## Where the code changes

- `app/config.py`: `E2E` and its check against `APP_ORIGIN`.
- `app/time_zone.py`: `clock(request)` reads `X-E2E-Now` when `E2E` is on.
- `app/e2e/routes.py` (new): `POST /api/e2e/users`, using `add_user` from `app/sign_in/command.py`. Included in `app/main.py`.
- `bin/dbmate`: `--e2e`.
- `README.md`: running the API for the end-to-end tests (the command the front end's harness uses). `CLAUDE.md` if the switch needs a line there.

## Testing

- `E2E` refused with an https `APP_ORIGIN`; on only for `1`.
- Off: a request with `X-E2E-Now` (valid or not) sees the real moment; `POST /api/e2e/users` is a 404 and makes no user.
- On: `X-E2E-Now` sets today for the week read (a Sunday-evening moment opens next week as the setting says); without it the real moment is used; a malformed value is a 422.
- On: a user made at a moment, and its code spent through the local route at that moment plus five minutes, signs in; the same code at plus eleven minutes doesn't.
- `openapi.json` is unchanged (the contract test).

## Success criteria

- [ ] With `E2E=1`, a test can make a user, sign in and use every route at a moment it chooses, per request.
- [ ] Without it, nothing the API does or describes changes.
- [ ] Ruff, mypy and pytest pass; `openapi.json` unchanged.

## Decisions

Settled with Jan, 2026-12-09, as recommended.

1. **The header is `X-E2E-Now`,** plain about what it's for.
2. **Tests sign in through `POST /api/sign-in/local`** (ADR-014), with `LOCAL_SIGN_IN_ORIGIN` set to the test app's origin (`http://localhost:5174`), so the sign-in path under test is the real one. The e2e route only makes the user and its code; it never starts a session.
