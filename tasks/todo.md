# 74: Count recurring items under an aspiration as goal work (review M8)

Each task: failing test first, then the fix; one commit. API: ruff, ruff format, mypy, pytest. Front end: `npm test`, `npm run lint`, `tsc`, `npm run build`.

- [ ] 1. API: actual and day counts put an item under an aspiration in `goalSessions` (`fullness.actual`, `by_day`)
- [ ] 2. API: expected counts do the same (`expected_counts`); expected and actual agree once opened
- [ ] 3. API: `WeekCounts`/`DayCounts` descriptions, `openapi.json`
- [ ] Checkpoint 1: the API's four checks by a Sonnet agent
- [ ] 4. Front end: replay's bucket and the mock's `countsOf` follow the same rule; `npm run api:types`
- [ ] 5. Front end: counts line reads "N for goals" when `goals` is 0 (if approved)
- [ ] 6. Docs: product rule 11, screens README (Fullness), flows (Any week), the brief's Built line
- [ ] Checkpoint 2: both repos' checks, and a live check on Week (this week and an unopened one) by a Sonnet agent on the real API
- [ ] Review, then the PRs
