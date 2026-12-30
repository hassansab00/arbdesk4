-- FREED SPACE GOES BACK THREE TIMES A DAY (Hassan, 29 Dec: "keep cutting until its under 477").
--
-- plan_daily_compaction() ran once, at 05:20 UTC, after both the archive
-- (02:36) and the daily pipeline (04:36). So the space the archive freed was
-- still held while the pipeline added its own: the database read 526 MB at
-- 05:20 and 508.6 MiB at noon on 30 Dec. It now also runs at
--   03:10  after the archive and before the daily pipeline, which lowers the peak
--   15:50  after the 14:36 intraday run, which replaces the city accuracy reports
-- The function, its limits (1 MiB and a tenth of the table, three minutes
-- apart, never in minutes 30-49) and its receipt are unchanged. Each plan
-- replaces the jobs of the one before it. Changes no row. Idempotent; a
-- database without pg_cron skips it.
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
  perform cron.schedule('ad4_compaction_plan_after_archive','10 3 * * *',v_command);
  perform cron.schedule('ad4_compaction_plan_afternoon','50 15 * * *',v_command);
end $ad4$;
