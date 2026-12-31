-- FREED SPACE GOES BACK SIX TIMES A DAY (Hassan, 30 Dec: "keep cutting until its under 477").
--
-- Receipts of the night of 30-31 Dec (ingest_log, job rewrite_rounds, MiB):
-- 513.5 at 15:50, 509.7 at 03:10, 465.6 at 05:20, and 447.6 at 08:20 after the
-- last rewrites. The 03:10 plan found 53 MiB of empty space in 16 tables: it had
-- collected since the afternoon. Each intraday run (02, 08, 14 and 20:36) replaces
-- rows, so the plan now also runs at
--   09:50 and 21:50  after the intraday runs of 08:36 and 20:36
--   00:50            before the archive and the intraday run of 02:36
-- beside 03:10, 05:20 and 15:50. The function, its limits (1 MiB and a tenth of
-- the table, three minutes apart, never in minutes 30-49) and its receipt are
-- unchanged. Changes no row. Idempotent; a database without pg_cron skips it.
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
  perform cron.schedule('ad4_compaction_plan_morning','50 9 * * *',v_command);
  perform cron.schedule('ad4_compaction_plan_evening','50 21 * * *',v_command);
  perform cron.schedule('ad4_compaction_plan_before_archive','50 0 * * *',v_command);
end $ad4$;
