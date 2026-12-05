-- migrate:up

-- A task has one row a week among the rows that aren't deleted. A step sent Later loses its row
-- in play (spec `task-edit` 3) and can come back to the same week.
alter table task_weeks drop constraint task_weeks_one_per_week;
create unique index task_weeks_one_per_week on task_weeks (task_id, week) where deleted_at is null;

-- migrate:down

drop index task_weeks_one_per_week;
alter table task_weeks add constraint task_weeks_one_per_week unique (task_id, week);
