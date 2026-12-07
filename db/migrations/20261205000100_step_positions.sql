-- migrate:up

-- A one-off goal's steps keep a hand order (spec `task-edit` 4). Empty for every other task. A
-- dropped step leaves the list but keeps its number, which the unique index ignores. Unique among
-- a goal's listed steps; a reorder clears them first, so steps can trade places.
alter table tasks add column step_position integer check (step_position >= 1);

create unique index tasks_step_position_unique on tasks (goal_id, step_position)
  where deleted_at is null and state <> 'dropped';

-- Existing steps, in the order they were added.
update tasks set step_position = numbered.position
from (
  select tasks.id, row_number() over (partition by tasks.goal_id order by tasks.created_at, tasks.id) as position
  from tasks
  join goals on goals.id = tasks.goal_id and goals.type = 'one_off'
  where tasks.origin = 'by_hand' and tasks.state <> 'dropped' and tasks.deleted_at is null
) as numbered
where tasks.id = numbered.id;

-- migrate:down

drop index tasks_step_position_unique;
alter table tasks drop column step_position;
