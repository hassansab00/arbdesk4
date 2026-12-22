-- ===========================================================================
-- Shrink the job history once (22 Dec; Hassan: "Yes dtart", batch 1 of
-- docs/FREE_PLAN_RETENTION.md).
--
-- cron.job_run_details measured 20.6 MiB of table for 1.0 MiB of rows on
-- 22 Dec. The dated rewrite rounds take only tables the role is a member of,
-- and this one is owned by supabase_admin; postgres holds MAINTAIN on it,
-- which is enough to rewrite it. One job, three minutes after this applies.
-- It deletes no row. The 27 Dec cleanup unschedules it with the other
-- ad4_rewrite_dec_ jobs, so the date does not fire again next year.
-- ===========================================================================
do $ad4$
declare
  v_at timestamptz := date_trunc('minute', now()) + interval '3 minutes';
begin
  if to_regclass('cron.job') is null or to_regclass('cron.job_run_details') is null then
    raise notice 'job_history_rewrite: pg_cron is not installed; nothing scheduled';
    return;
  end if;
  if exists (select 1 from cron.job where jobname = 'ad4_rewrite_dec_cron_history') then
    raise notice 'job_history_rewrite: already scheduled; nothing changed';
    return;
  end if;
  -- never in minutes 30-49, when the hourly clock's jobs write
  while extract(minute from (v_at at time zone 'UTC'))::int between 30 and 49 loop
    v_at := v_at + interval '1 minute';
  end loop;
  if v_at > timestamptz '2026-12-27 23:00:00+00' then
    raise notice 'job_history_rewrite: after the cleanup that would unschedule it; nothing scheduled';
    return;
  end if;
  perform cron.schedule(
    'ad4_rewrite_dec_cron_history',
    format('%s %s %s %s *',
           extract(minute from (v_at at time zone 'UTC'))::int,
           extract(hour   from (v_at at time zone 'UTC'))::int,
           extract(day    from (v_at at time zone 'UTC'))::int,
           extract(month  from (v_at at time zone 'UTC'))::int),
    'VACUUM (FULL, ANALYZE) cron.job_run_details');
end
$ad4$;
