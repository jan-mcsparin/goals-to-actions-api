-- migrate:up

-- After a wrap-up the old week's remaining days belong to the new current week (spec
-- `plan-next-week`, decision 2a), so a row's day can be in the week before its own.
alter table task_weeks drop constraint task_weeks_day_in_week;
alter table task_weeks add constraint task_weeks_day_in_week
  check (planned_day between week - 7 and week + 6);

-- migrate:down

alter table task_weeks drop constraint task_weeks_day_in_week;
alter table task_weeks add constraint task_weeks_day_in_week
  check (planned_day between week and week + 6);
