-- migrate:up

-- Each goal's milestones in timeline order, once (spec `milestone-order`): hit and not-yet ones
-- first, as they are; then the upcoming ones, where the dated ones refill the dated ones' slots in
-- date order and the undated ones keep theirs. The position constraint is checked when the
-- statement ends, so milestones can trade places.
with live as (
  select id, goal_id, position, target_date,
    case when status = 'upcoming' then 1 else 0 end as part,
    status = 'upcoming' and target_date is not null as sorts
  from milestones
  where deleted_at is null
),
slots as (
  select goal_id, position as slot,
    row_number() over (partition by goal_id order by position) as n
  from live where sorts
),
by_date as (
  select id, goal_id,
    row_number() over (partition by goal_id order by target_date, position) as n
  from live where sorts
),
keyed as (
  select live.id, live.goal_id, live.part, coalesce(slots.slot, live.position) as slot
  from live
  left join by_date on by_date.id = live.id
  left join slots on slots.goal_id = by_date.goal_id and slots.n = by_date.n
),
numbered as (
  select id, row_number() over (partition by goal_id order by part, slot) as position
  from keyed
)
update milestones set position = numbered.position
from numbered
where milestones.id = numbered.id and milestones.position <> numbered.position;

-- migrate:down

-- The order before isn't kept: nothing to undo.
select 1;
