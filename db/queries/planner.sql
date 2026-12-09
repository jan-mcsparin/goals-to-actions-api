-- The recurring tasks the planner is handed that are still in a week's bank, each with what
-- places it: its goal or item, its schedule, its start, and its aspiration if that's active.
-- Tasks added by hand never come back from here, so they are never placed; nor does a task
-- whose goal or item is gone.
-- name: ListPlacementContext :many
select tasks.id as task_id, tasks.goal_id, tasks.recurring_item_id, task_weeks.week, tasks.number,
  items.schedule_kind as item_kind, items.weekdays, items.day_of_month,
  items.aspiration_id as item_aspiration_id,
  coalesce(goals.start_date, items.starts_on)::date as starts_on,
  coalesce(goals.created_at, items.created_at)::timestamptz as made_at,
  aspirations.position as aspiration_position
from tasks
join task_weeks on task_weeks.task_id = tasks.id and task_weeks.deleted_at is null
  and task_weeks.outcome is null and task_weeks.planned_day is null
  and not task_weeks.placed_by_hand
left join goals on goals.id = tasks.goal_id and goals.deleted_at is null
left join recurring_items items on items.id = tasks.recurring_item_id
  and items.deleted_at is null
left join aspirations on aspirations.id = coalesce(goals.aspiration_id, items.aspiration_id)
  and aspirations.status = 'active' and aspirations.deleted_at is null
where tasks.user_id = sqlc.arg(user_id) and tasks.id = any(sqlc.arg(task_ids)::uuid[])
  and tasks.origin in ('weekly_target', 'recurring_item') and tasks.deleted_at is null
  and (goals.id is not null or items.id is not null)
order by task_weeks.week, tasks.number, tasks.id;

-- A week's tasks that are open or done, and where each is: on a day, or in the bank. What
-- the planner counts as a day's load, and the full-day mark.
-- name: ListWeekPlaces :many
select task_weeks.task_id, tasks.goal_id, tasks.recurring_item_id, tasks.origin,
  task_weeks.planned_day
from task_weeks
join tasks on tasks.id = task_weeks.task_id and tasks.deleted_at is null
where task_weeks.user_id = $1 and task_weeks.week = $2 and task_weeks.deleted_at is null
  and (task_weeks.outcome is null or task_weeks.outcome = 'done');

-- Puts a recurring task that's still in a week's bank on a day: the planner's write. It
-- changes nothing for a row placed by hand, one already on a day or settled, or a day before
-- `first_day`: the planner passes today, and only for work the person just asked for (a new
-- or raised goal, a new or changed item, one brought back), so earlier days never change.
-- name: PlaceGeneratedTask :execrows
update task_weeks set planned_day = sqlc.arg(day)::date
where task_id = sqlc.arg(task_id) and user_id = sqlc.arg(user_id)
  and week = sqlc.arg(week)::date and deleted_at is null
  and planned_day is null and not placed_by_hand and outcome is null
  and sqlc.arg(day)::date >= sqlc.arg(first_day)::date;

-- An edited item's task the app placed, or in the bank, moved to its new day. Not a planner
-- write: the person asked for the change.
-- name: MoveItemTask :execrows
update task_weeks set planned_day = sqlc.arg(day)::date
where task_id = sqlc.arg(task_id) and user_id = sqlc.arg(user_id)
  and week = sqlc.arg(week)::date and deleted_at is null
  and not placed_by_hand and outcome is null;

-- What re-planning a week may move (spec `replan`): the app's own open recurring work in the
-- week, not placed by hand, not on a fixed day and never carried over, that is in the bank or
-- on a day from `first_day` on. With what places it, as `ListPlacementContext`, and its day.
-- name: ListReplanCandidates :many
select tasks.id as task_id, tasks.goal_id, tasks.recurring_item_id, task_weeks.week, tasks.number,
  items.schedule_kind as item_kind, items.weekdays, items.day_of_month,
  items.aspiration_id as item_aspiration_id,
  coalesce(goals.start_date, items.starts_on)::date as starts_on,
  coalesce(goals.created_at, items.created_at)::timestamptz as made_at,
  aspirations.position as aspiration_position,
  task_weeks.planned_day
from tasks
join task_weeks on task_weeks.task_id = tasks.id and task_weeks.deleted_at is null
  and task_weeks.outcome is null and not task_weeks.placed_by_hand
left join goals on goals.id = tasks.goal_id and goals.deleted_at is null
left join recurring_items items on items.id = tasks.recurring_item_id
  and items.deleted_at is null
left join aspirations on aspirations.id = coalesce(goals.aspiration_id, items.aspiration_id)
  and aspirations.status = 'active' and aspirations.deleted_at is null
where tasks.user_id = sqlc.arg(user_id) and task_weeks.week = sqlc.arg(week)::date
  and tasks.origin in ('weekly_target', 'recurring_item') and tasks.deleted_at is null
  and (goals.id is not null or items.id is not null)
  and (items.schedule_kind is null or items.schedule_kind not in ('weekly', 'monthly'))
  and not exists (select 1 from task_weeks carried
    where carried.task_id = tasks.id and carried.outcome = 'rolled_over'
      and carried.week < task_weeks.week and carried.deleted_at is null)
  and (task_weeks.planned_day is null or task_weeks.planned_day >= sqlc.arg(first_day)::date)
order by tasks.number, tasks.id;

-- Re-planning's write: an open row the app placed, or in the bank, put on another day. Not
-- for a row placed by hand or settled.
-- name: MoveGeneratedTask :execrows
update task_weeks set planned_day = sqlc.arg(day)::date
where task_id = sqlc.arg(task_id) and user_id = sqlc.arg(user_id)
  and week = sqlc.arg(week)::date and deleted_at is null
  and not placed_by_hand and outcome is null;

-- Undoing a re-plan, every move in one statement: the row at each `task_ids` position goes
-- back to the bank (`to_bank`) or to `from_days`, only if it is still on `to_days`, open, and
-- not placed by hand since. A bank move's `from_days` entry is unused.
-- name: UndoGeneratedMoves :execrows
update task_weeks
set planned_day = case
  when (sqlc.arg(to_bank)::boolean[])[array_position(sqlc.arg(task_ids)::uuid[], task_weeks.task_id)]
  then null
  else (sqlc.arg(from_days)::date[])[array_position(sqlc.arg(task_ids)::uuid[], task_weeks.task_id)]
end
where task_weeks.task_id = any(sqlc.arg(task_ids)::uuid[])
  and task_weeks.user_id = sqlc.arg(user_id)
  and task_weeks.week = sqlc.arg(week)::date and task_weeks.deleted_at is null
  and task_weeks.planned_day
    = (sqlc.arg(to_days)::date[])[array_position(sqlc.arg(task_ids)::uuid[], task_weeks.task_id)]
  and not task_weeks.placed_by_hand and task_weeks.outcome is null;
