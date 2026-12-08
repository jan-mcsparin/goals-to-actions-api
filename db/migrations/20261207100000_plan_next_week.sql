-- migrate:up

-- Spec `plan-next-week`: when next week opens if the person hasn't planned it, the day it was
-- opened ahead of its start, and the day of a wrap-up before the week's end.
alter table users
  add column plan_next_week text not null default 'when_week_starts'
    constraint users_plan_next_week_check check (
      plan_next_week in ('when_week_starts', 'sunday_evening', 'saturday_morning', 'friday_evening')
    ),
  add column next_week_opened_on date,
  add column wrapped_up_on date;

-- migrate:down

alter table users
  drop column wrapped_up_on,
  drop column next_week_opened_on,
  drop column plan_next_week;
