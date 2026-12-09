# 93 + 140: The fixed-day note names the item's real day

Each task: failing test first, then the change; one commit. API: ruff, ruff format, mypy, pytest. Front end: `nvm use`, then `npm test`, `npm run lint`, `tsc`, `npm run build`. Plan: [`plan.md`](plan.md).

## Phase 1: API (`fixed-schedule`)
- [x] Task 1: The task carries its item's schedule (`Task.fixedSchedule`, queries, tests, `openapi.json`)
- [ ] Checkpoint: four checks pass; PR opened

## Phase 2: Front end (`fixed-day-note`)
- [ ] Task 2: Types and the mock
- [ ] Task 3: The note names the item's days
- [ ] Checkpoint: full checks pass

## Phase 3: Docs (`fixed-day-note-docs`)
- [ ] Task 4: Screens README, REC-14, REC-15; the live check by a Sonnet agent
- [ ] Checkpoint: three PRs open, API first to merge
