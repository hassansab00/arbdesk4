-- THE NIGHT CLEAN-UP WAITS FOR THE NIGHT'S DELETIONS (1 Jan; Hassan, 30 Dec:
-- "keep cutting until its under 477").
--
-- On 1 Jan the archive removed the day's rows at 03:10:29-03:10:52 (Actions log
-- of private_retirement); the plan had measured the empty space at 03:10:00, so
-- it found 4 tables and the rest waited for 05:20: live_capture 9.7 MiB,
-- paper_resolution_evidence 6.1, prediction_checkpoints 4.6, under 496.1 MiB in
-- all (ingest_log, job rewrite_rounds). The same plan now runs at 03:14. The
-- other five times, the function, its limits and its receipt are unchanged.
-- Changes no row. Idempotent; a database without pg_cron skips it.
do $ad4$
declare
  v_command constant text := $q$with p as materialized (select arbdesk_private.plan_daily_compaction() as d)
       select public.log_ingest('rewrite_rounds','ok',coalesce((d->>'planned')::int,0),d||public.storage_pressure()) from p$q$;
begin
  if to_regclass('cron.job') is null
     or to_regprocedure('arbdesk_private.plan_daily_compaction(timestamptz)') is null then
    raise notice 'compaction: no pg_cron or no plan here';
    return;
  end if;
  perform cron.schedule('ad4_compaction_plan_after_archive','14 3 * * *',v_command);
end $ad4$;
