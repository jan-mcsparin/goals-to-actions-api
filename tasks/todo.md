# 77 + 123: Re-plan a week on request, with undo (review part E)

Each task: failing test first, then the change; one commit. API: ruff, ruff format, mypy, pytest. Front end: `nvm use`, then `npm test`, `npm run lint`, `tsc`, `npm run build`.

- [ ] 1. API: `ListReplanCandidates`, `MoveGeneratedTask`, `UndoGeneratedMove`; `sqlc generate`; query tests
- [ ] 2. API: `planner.replan` (pure); `test_planner_rule`
- [ ] 3. API: `replanWeek` (rule, route, models, `openapi.json`); `test_replan`, repeats, lock
- [ ] 4. API: `undoReplan` (rule, route, `openapi.json`); tests, repeats, lock
- [ ] Checkpoint 1: the API's four checks by a Sonnet agent; contract reviewed
- [ ] 5. Front end: types, `realPlan` and mock calls
- [ ] 6. Front end: `domain/replan.ts` (`replannable`, `canChooseToday`, toast lines)
- [ ] 7. Front end: `useWeek` re-plan, toast, undo, failures
- [ ] 8. Front end: `ReplanSheet` and the link on Week
- [ ] 9. Docs: ADR-013 amended, flows, screens README, checks 07, brief, maps
- [ ] Checkpoint 2: both repos' checks, and a live check on the real API by a Sonnet agent
- [ ] Review, then the PRs (API first)
