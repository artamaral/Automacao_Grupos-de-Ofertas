alter table offers.daily_dispatch_plan
  drop constraint if exists daily_dispatch_plan_slot_sequence_check,
  drop constraint if exists daily_dispatch_plan_daily_sequence_check;

alter table offers.daily_dispatch_plan
  add constraint daily_dispatch_plan_slot_sequence_check
    check (slot_sequence between 1 and 17),
  add constraint daily_dispatch_plan_daily_sequence_check
    check (daily_sequence between 1 and 238);
