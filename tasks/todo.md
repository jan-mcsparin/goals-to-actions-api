# 75 + 121: Fixed-day items on several weekdays, or any day of the month (review M10)

Each task: failing test first, then the change; one commit. API: ruff, ruff format, mypy, pytest. Front end: `npm test`, `npm run lint`, `tsc`, `npm run build`.

- [x] 1. API: migration (`weekdays smallint[]`, `day_of_month` to 31), queries, `sqlc generate`; table tests
- [x] 2. API: the contract (`weekdays`, day 1–31), `openapi.json`; tests move to `weekdays`
- [x] 3. API: `due.fixed_days`, one slot per due day, month-end fallback; `test_due`
- [x] 4. API: planner a day per task; later weeks and Coming up one occurrence per day
- [x] 5. API: an edit matches tasks by day (`rework`)
- [x] Checkpoint 1: the API's four checks and dbmate up/down by a Sonnet agent
- [x] 6. Front end: types, mock, readback (and a kept old `weekday`)
- [x] 7. Front end: the form and edit sheet (Every week · Every month, day toggles, 1st–31st)
- [x] 8. Docs: data model, flow 3, screens README, checks 04, the brief's Built line
- [x] Checkpoint 2: both repos' checks, and a live check on the real API by a Sonnet agent
- [ ] Review, then the PRs (merged together)
