-- migrate:up

-- A weekly item on one to seven weekdays (ISO: Monday is 1), each due day its own task; a
-- monthly item on the 1st to the 31st, on the month's last day in a month too short for it.
alter table recurring_items add column weekdays smallint[];

update recurring_items set weekdays = array[weekday] where weekday is not null;

alter table recurring_items drop constraint recurring_items_schedule_fits_kind;
alter table recurring_items drop column weekday;

alter table recurring_items drop constraint recurring_items_day_of_month_check;
alter table recurring_items add constraint recurring_items_day_of_month_check
  check (day_of_month between 1 and 31);

alter table recurring_items add constraint recurring_items_weekdays_check check (
  cardinality(weekdays) between 1 and 7 and weekdays <@ array[1, 2, 3, 4, 5, 6, 7]::smallint[]
);

-- Each kind fills its own schedule columns and leaves the rest empty.
alter table recurring_items add constraint recurring_items_schedule_fits_kind check (
  case schedule_kind
    when 'weekly' then weekdays is not null and day_of_month is null
      and times is null and period is null
    when 'monthly' then day_of_month is not null and weekdays is null
      and times is null and period is null
    when 'flexible' then times is not null and period is not null
      and weekdays is null and day_of_month is null
  end
);

-- migrate:down

alter table recurring_items drop constraint recurring_items_schedule_fits_kind;
alter table recurring_items drop constraint recurring_items_weekdays_check;

alter table recurring_items add column weekday smallint check (weekday between 1 and 7);
update recurring_items set weekday = weekdays[1] where weekdays is not null;
alter table recurring_items drop column weekdays;

update recurring_items set day_of_month = 28 where day_of_month > 28;
alter table recurring_items drop constraint recurring_items_day_of_month_check;
alter table recurring_items add constraint recurring_items_day_of_month_check
  check (day_of_month between 1 and 28);

alter table recurring_items add constraint recurring_items_schedule_fits_kind check (
  case schedule_kind
    when 'weekly' then weekday is not null and day_of_month is null
      and times is null and period is null
    when 'monthly' then day_of_month is not null and weekday is null
      and times is null and period is null
    when 'flexible' then times is not null and period is not null
      and weekday is null and day_of_month is null
  end
);
