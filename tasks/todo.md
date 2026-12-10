# 97 + 152: End-to-end tests

Each task: failing test first, then the change; one commit. API: ruff, ruff format, mypy, pytest. Front end: `nvm use`, then `npm test`, `npm run lint`, `npm run build`, `npm run e2e`. Plan: [`plan.md`](plan.md).

## Phase 1: API (`e2e-clock`)
- [x] Task 1: The `E2E` switch
- [x] Task 2: The test moment (`X-E2E-Now`)
- [ ] Task 3: Test users (`POST /api/e2e/users`)
- [ ] Task 4: `bin/dbmate --e2e`, README, CLAUDE.md
- [ ] Checkpoint 1: four checks pass; PR opened

## Phase 2: Front end harness (`e2e-harness`)
- [ ] Task 5: Playwright, the servers and TODAY-01
- [ ] Task 6: `at` and `seed`; TIME-14, TODAY-05
- [ ] Task 7: Offline; OFF-02, OFF-05
- [ ] Checkpoint 2: harness proven; Jan reviews

## Phase 3: First batch (`e2e-first-checks`)
- [ ] Task 8: Today
- [ ] Task 9: Week and later weeks
- [ ] Task 10: Offline and time
- [ ] Task 11: Passkey sign-in on Chromium
- [ ] Task 12: Docs
- [ ] Checkpoint 3: all marked, under 5 minutes, green three times
