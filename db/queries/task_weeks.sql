-- name: ListTaskWeeks :many
select * from task_weeks
where task_id = $1 and user_id = $2 and deleted_at is null
order by week;

-- name: DeleteTaskWeeks :exec
update task_weeks set deleted_at = now()
where task_id = $1 and user_id = $2 and deleted_at is null;

-- name: AddTaskWeek :exec
insert into task_weeks (id, user_id, task_id, week, planned_day, placed_by_hand, outcome)
values ($1, $2, $3, $4, $5, $6, $7);

-- name: SetTaskWeek :exec
update task_weeks set planned_day = $3, placed_by_hand = $4, outcome = $5
where id = $1 and user_id = $2 and deleted_at is null;

-- Every row of a goal's open tasks, each with its task's origin, oldest week first.
-- name: ListGoalTaskWeeks :many
select task_weeks.*, tasks.origin from task_weeks
join tasks on tasks.id = task_weeks.task_id and tasks.state = 'open' and tasks.deleted_at is null
where tasks.goal_id = $1 and task_weeks.user_id = $2 and task_weeks.deleted_at is null
order by task_weeks.task_id, task_weeks.week;

-- Every row of a recurring item's open tasks, each with its task's origin, oldest week first.
-- name: ListItemTaskWeeks :many
select task_weeks.*, tasks.origin from task_weeks
join tasks on tasks.id = task_weeks.task_id and tasks.state = 'open' and tasks.deleted_at is null
where tasks.recurring_item_id = $1 and task_weeks.user_id = $2 and task_weeks.deleted_at is null
order by task_weeks.task_id, task_weeks.week;

-- The week records of a deleted item's open tasks.
-- name: DeleteItemOpenTaskWeeks :exec
update task_weeks set deleted_at = now()
where task_weeks.user_id = $2 and task_weeks.deleted_at is null and task_weeks.task_id in (
  select tasks.id from tasks
  where tasks.recurring_item_id = $1 and tasks.user_id = $2 and tasks.state = 'open'
    and tasks.deleted_at is null
);

-- The week records of a deleted goal's tasks.
-- name: DeleteGoalTaskWeeks :exec
update task_weeks set deleted_at = now()
where task_weeks.user_id = $2 and task_weeks.deleted_at is null and task_weeks.task_id in (
  select tasks.id from tasks
  where tasks.goal_id = $1 and tasks.user_id = $2 and tasks.deleted_at is null
);

-- A task added by hand moved to a day in another week: the same row, in play, placed by hand
-- (spec `on-a-day`). The audit log keeps the week it left.
-- name: MoveTaskWeek :exec
update task_weeks set week = $3, planned_day = $4, placed_by_hand = true
where id = $1 and user_id = $2 and deleted_at is null and outcome is null;

-- A step sent Later: its row in play goes, as if the week never had it (spec `task-edit` 3).
-- name: DeleteTaskWeek :exec
update task_weeks set deleted_at = now()
where id = $1 and user_id = $2 and deleted_at is null;
