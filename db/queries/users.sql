-- name: GetUser :one
select id, intensity, time_zone, planned_through_week, closed_through_week, plan_next_week,
  next_week_opened_on, wrapped_up_on, created_at, updated_at
from users
where id = $1 and deleted_at is null;

-- name: SetIntensity :one
update users set intensity = $2
where id = $1 and deleted_at is null
returning id, intensity, time_zone, planned_through_week, closed_through_week, plan_next_week,
  next_week_opened_on, wrapped_up_on, created_at, updated_at;

-- name: SetTimeZone :one
update users set time_zone = $2
where id = $1 and deleted_at is null
returning id, intensity, time_zone, planned_through_week, closed_through_week, plan_next_week,
  next_week_opened_on, wrapped_up_on, created_at, updated_at;

-- name: SetPlannedThroughWeek :one
update users set planned_through_week = $2
where id = $1 and deleted_at is null
returning id, intensity, time_zone, planned_through_week, closed_through_week, plan_next_week,
  next_week_opened_on, wrapped_up_on, created_at, updated_at;

-- Taken before any write that renumbers the user's rows, so two such writes arriving
-- together run one after the other.
-- name: LockUser :exec
select id from users
where id = $1 and deleted_at is null
for update;

-- name: SetClosedThroughWeek :one
update users set closed_through_week = $2
where id = $1 and deleted_at is null
returning id, intensity, time_zone, planned_through_week, closed_through_week, plan_next_week,
  next_week_opened_on, wrapped_up_on, created_at, updated_at;

-- name: SetPlanNextWeek :one
update users set plan_next_week = $2
where id = $1 and deleted_at is null
returning id, intensity, time_zone, planned_through_week, closed_through_week, plan_next_week,
  next_week_opened_on, wrapped_up_on, created_at, updated_at;

-- name: SetNextWeekOpenedOn :exec
update users set next_week_opened_on = $2
where id = $1 and deleted_at is null;

-- name: SetWrappedUpOn :exec
update users set wrapped_up_on = $2
where id = $1 and deleted_at is null;

-- An invited tester, added by the command (ADR-012). Every other field starts at its default.
-- name: AddUser :exec
insert into users (id, name) values ($1, $2);

-- The command finds a user by name as well as by id.
-- name: GetUserByName :one
select id, name from users
where name = $1 and deleted_at is null;

-- name: ListUsers :many
select id, name, created_at from users
where deleted_at is null
order by created_at, id;
