alter table offers.daily_dispatch_plan
  drop constraint if exists daily_dispatch_plan_selection_bucket_check;

alter table offers.daily_dispatch_plan
  add constraint daily_dispatch_plan_selection_bucket_check
  check (
    selection_bucket in (
      'fixed_daily',
      'weekly_rotation',
      'productcatid_exact',
      'user_defined_rank',
      'natalino_fixed'
    )
  );
