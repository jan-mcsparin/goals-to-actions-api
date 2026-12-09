# 77 + 123: Re-plan a week on request, with undo (review part E)

Each task: failing test first, then the change; one commit. API: ruff, ruff format, mypy, pytest. Front end: `nvm use`, then `npm test`, `npm run lint`, `tsc`, `npm run build`.

- [x] 1. API: `ListReplanCandidates`, `MoveGeneratedTask`, `UndoGeneratedMove`; `sqlc generate`; query tests
- [x] 2. API: `planner.replan` (pure); `test_planner_rule`
- [x] 3. API: `replanWeek` (rule, route, models, `openapi.json`); `test_replan`, repeats, lock
- [x] 4. API: `undoReplan` (rule, route, `openapi.json`); tests, repeats, lock
- [x] Checkpoint 1: the API's four checks by a Sonnet agent; contract reviewed
- [x] 5. Front end: types, `realPlan` and mock calls
- [x] 6. Front end: `domain/replan.ts` (`replannable`, `canChooseToday`, toast lines)
- [x] 7. Front end: `useWeek` re-plan, toast, undo, failures
- [x] 8. Front end: `ReplanSheet` and the link on Week
- [x] 9. Docs: ADR-013 amended, flows, screens README, checks 07, brief, maps
- [x] Checkpoint 2: both repos' checks, and a live check on the real API by a Sonnet agent
- [ ] Review, then the PRs (API first)
