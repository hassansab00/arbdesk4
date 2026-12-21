-- REWRITE THE TABLES EVERY DAY FROM 22 TO 26 DEC TOO, SO EACH NIGHT'S
-- REMOVALS LEAVE THE FILES THE SAME DAY AND EACH DAY HAS A SIZE READING
-- (21 Dec; Hassan, 18 Dec 17:56Z: the database under 425 MiB before 28 Dec,
-- "WAT EVER IT TAKES"; 21 Dec 08:58Z: "we only ve 7 days left").
--
-- 20261219110000 scheduled three rounds of VACUUM (FULL, ANALYZE): 20, 24
-- and 27 Dec from 04:50 UTC, over the tables of 1 MiB or more in public and
-- arbdesk_private when it applied (19 Dec). Round A took the database from
-- 1,360.8 MiB (20 Dec 02:36 UTC) to 994.7 MiB (21 Dec 02:36 UTC), both
-- storage_acceptance receipts. Between rounds the archive's removals free
-- space only for reuse: the free plan counts the files.
--
-- This adds four rounds, on 22, 23, 25 and 26 Dec, after each nightly removal
-- run (02:36 UTC; it ended by 03:17 UTC on 21 Dec). Unlike the dated rounds,
-- each one reads its table list when it starts, not when this applies, so a
-- table that grew or joined the archive since is in it:
--
--   * at 04:40 UTC a one-off job calls arbdesk_private.schedule_rewrite_round,
--     which schedules one VACUUM (FULL, ANALYZE) job per table of 1 MiB or
--     more in public and arbdesk_private, biggest first, from 04:50 UTC,
--     three minutes apart and never in minutes 30-49 of an hour (the hourly
--     clock writes at :36), then a job that logs storage_pressure() to
--     ingest_log as job 'rewrite_rounds';
--   * cron.job_run_details (22.8 MiB on 21 Dec, outside both schemas, pruned
--     to a week by 20261216090000 but never rewritten) joins the list only
--     when the role the jobs run as owns it; otherwise it is left out, since
--     VACUUM would skip it.
--
-- Every job is named ad4_rewrite_dec_..., so the cleanup 20261219110000
-- scheduled for 27 Dec 23:50 UTC unschedules these too. A day already past,
-- or whose 04:40 start is within the hour, is skipped. VACUUM FULL writes a
-- table's live rows into a new file and drops the old one; it deletes no row
-- and changes no value, and while a table is rewritten its reads and writes
-- wait for it. Materialized views are left out (each refresh writes them
-- anew). A database without pg_cron (the test install) schedules nothing.

create or replace function arbdesk_private.schedule_rewrite_round(p_round text, p_start timestamptz)
returns integer language plpgsql
set search_path = pg_catalog, pg_temp
as $fn$
declare
  v_tables text[];
  v_at timestamptz := p_start;
  v_last timestamptz;
  v_n int := 0;
  t text;
begin
  if p_round !~ '^[a-z0-9]+$' then
    raise exception 'schedule_rewrite_round: bad round name %', p_round;
  end if;
  if to_regclass('cron.job') is null then
    raise notice 'schedule_rewrite_round: pg_cron is not installed; nothing scheduled';
    return 0;
  end if;
  -- The round's own planner job (ad4_rewrite_dec_<round>_plan) is what calls
  -- this, so only a rewrite slot or the size receipt means already scheduled.
  if exists (select 1 from cron.job
              where jobname = format('ad4_rewrite_dec_%s_size', p_round)
                 or jobname ~ ('^ad4_rewrite_dec_' || p_round || '_[0-9]+$')) then
    raise notice 'schedule_rewrite_round: round % already scheduled; nothing changed', p_round;
    return 0;
  end if;
  select array_agg(format('%I.%I', n.nspname, c.relname)
                   order by pg_total_relation_size(c.oid) desc, n.nspname, c.relname)
    into v_tables
    from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
   where c.relkind = 'r'
     and pg_total_relation_size(c.oid) >= 1024 * 1024
     and (n.nspname in ('public', 'arbdesk_private')
          or (n.nspname = 'cron' and c.relname = 'job_run_details'
              and pg_has_role(current_user, c.relowner, 'USAGE')));
  if v_tables is null then
    raise notice 'schedule_rewrite_round: no table of 1 MiB or more; nothing scheduled';
    return 0;
  end if;
  foreach t in array v_tables loop
    while extract(minute from (v_at at time zone 'UTC'))::int between 30 and 49 loop
      v_at := v_at + interval '1 minute';
    end loop;
    v_n := v_n + 1;
    perform cron.schedule(
      format('ad4_rewrite_dec_%s_%s', p_round, v_n),
      format('%s %s %s %s *',
             extract(minute from (v_at at time zone 'UTC'))::int,
             extract(hour   from (v_at at time zone 'UTC'))::int,
             extract(day    from (v_at at time zone 'UTC'))::int,
             extract(month  from (v_at at time zone 'UTC'))::int),
      format('VACUUM (FULL, ANALYZE) %s', t));
    v_last := v_at;
    v_at := v_at + interval '3 minutes';
  end loop;
  -- the round's size receipt, ten minutes after its last slot
  v_at := v_last + interval '10 minutes';
  while extract(minute from (v_at at time zone 'UTC'))::int between 30 and 49 loop
    v_at := v_at + interval '1 minute';
  end loop;
  -- every round ends well before the next night's 02:36 UTC removal run
  if (v_at at time zone 'UTC')::time >= time '23:00' or v_at - p_start > interval '18 hours' then
    raise exception 'schedule_rewrite_round: round % would end at %, too close to the next removal run', p_round, v_at;
  end if;
  perform cron.schedule(
    format('ad4_rewrite_dec_%s_size', p_round),
    format('%s %s %s %s *',
           extract(minute from (v_at at time zone 'UTC'))::int,
           extract(hour   from (v_at at time zone 'UTC'))::int,
           extract(day    from (v_at at time zone 'UTC'))::int,
           extract(month  from (v_at at time zone 'UTC'))::int),
    format($q$select public.log_ingest('rewrite_rounds', 'ok', %s, jsonb_build_object('round', %L) || public.storage_pressure())$q$,
           v_n, p_round));
  return v_n;
end
$fn$;
comment on function arbdesk_private.schedule_rewrite_round(text, timestamptz) is
  'Schedules one dated round of VACUUM (FULL, ANALYZE) jobs from p_start, over the tables of 1 MiB or more in public and arbdesk_private when it runs (and cron.job_run_details when the caller owns it), three minutes apart and never in minutes 30-49, then a storage_pressure() receipt in ingest_log (job rewrite_rounds). Every job is named ad4_rewrite_dec_<round>_..., which the 27 Dec 23:50 UTC cleanup unschedules (supabase/migrations/20261227115000_daily_rewrite_rounds.sql).';
revoke all on function arbdesk_private.schedule_rewrite_round(text, timestamptz) from public;

do $ad4$
declare
  v_starts constant timestamptz[] := array[
    timestamptz '2026-12-22 04:50:00+00',
    timestamptz '2026-12-23 04:50:00+00',
    timestamptz '2026-12-25 04:50:00+00',
    timestamptz '2026-12-26 04:50:00+00'];
  v_names constant text[] := array['d22', 'd23', 'd25', 'd26'];
  v_planner timestamptz;
  v_i int;
  v_rounds int := 0;
begin
  if to_regclass('cron.job') is null then
    -- a database without pg_cron (the test install) has nothing to rewrite
    raise notice 'daily_rewrite_rounds: pg_cron is not installed; nothing scheduled';
    return;
  end if;
  for v_i in 1..4 loop
    v_planner := v_starts[v_i] - interval '10 minutes';
    continue when now() > v_planner - interval '1 hour';
    continue when exists (select 1 from cron.job
                           where jobname = format('ad4_rewrite_dec_%s_plan', v_names[v_i]));
    perform cron.schedule(
      format('ad4_rewrite_dec_%s_plan', v_names[v_i]),
      format('%s %s %s %s *',
             extract(minute from (v_planner at time zone 'UTC'))::int,
             extract(hour   from (v_planner at time zone 'UTC'))::int,
             extract(day    from (v_planner at time zone 'UTC'))::int,
             extract(month  from (v_planner at time zone 'UTC'))::int),
      format($q$select arbdesk_private.schedule_rewrite_round(%L, %L::timestamptz)$q$,
             v_names[v_i], v_starts[v_i]));
    v_rounds := v_rounds + 1;
  end loop;
  if not exists (select 1 from cron.job where jobname = 'ad4_rewrite_dec_cleanup') then
    raise exception 'daily_rewrite_rounds: the 27 Dec cleanup job (20261219110000) is missing';
  end if;
  raise notice 'daily_rewrite_rounds: % rounds planned', v_rounds;
end
$ad4$;

-- Where the index space is. The storage receipt names the largest tables with
-- their indexes included; it cannot say how much of a table is index, or
-- which indexes no query has used since the statistics were last reset. This
-- view lists every index in public and arbdesk_private with its size, its
-- scan count, and whether it is unique, backs a constraint or is valid, for
-- the service role only. Nothing is dropped or changed.
create or replace view public.v_storage_indexes as
select
  n.nspname                                            as schema_name,
  t.relname                                            as table_name,
  c.relname                                            as index_name,
  pg_relation_size(i.indexrelid)                       as index_bytes,
  coalesce(s.idx_scan, 0)                              as scans,
  i.indisunique                                        as is_unique,
  exists (select 1 from pg_constraint k where k.conindid = i.indexrelid) as backs_constraint,
  i.indisvalid                                         as is_valid
from pg_index i
join pg_class c on c.oid = i.indexrelid
join pg_class t on t.oid = i.indrelid
join pg_namespace n on n.oid = t.relnamespace
left join pg_stat_all_indexes s on s.indexrelid = i.indexrelid
where n.nspname in ('public', 'arbdesk_private')
order by pg_relation_size(i.indexrelid) desc;
comment on view public.v_storage_indexes is
  'Every index in public and arbdesk_private with its size, how many scans used it since the statistics were last reset, and whether it is unique, backs a constraint or is valid: where the storage receipt''s index space is. Service role only (supabase/migrations/20261227115000_daily_rewrite_rounds.sql).';
revoke all on public.v_storage_indexes from public, anon, authenticated;
grant select on public.v_storage_indexes to service_role;
notify pgrst, 'reload schema';
