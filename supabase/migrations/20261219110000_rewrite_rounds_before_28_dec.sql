-- REWRITE THE TABLES IN THREE DATED ROUNDS BEFORE 28 DEC, SO THE ROWS THE
-- ARCHIVE REMOVES ALSO LEAVE THE DATABASE'S FILES (18 Dec).
-- Hassan, 18 Dec 17:56Z: move all history to the private GitHub archive and
-- get the database under 425 MiB before 28 Dec, "WAT EVER IT TAKES".
--
-- Removal deletes rows only after their verified archive copy; autovacuum
-- then makes the space reusable but does not shrink the files, and the free
-- plan counts the files. 20261215090000 rewrote the emptied tables once, in
-- two rounds (15-16 Dec); the database went from 2,366.8 MiB (15 Dec 02:36
-- UTC) to 1,353.0 MiB (16 Dec 02:36 UTC), both storage_acceptance receipts.
-- It was 1,326.4 MiB on 18 Dec 02:36 UTC. The archive keeps removing history
-- every night, and more tables join it before 28 Dec, so the files have to
-- be rewritten again after the removals: three rounds, each after a nightly
-- 02:36 UTC removal run (which ended by 03:17 UTC on 18 Dec):
--   * round A, 20 Dec from 04:50 UTC
--   * round B, 24 Dec from 04:50 UTC
--   * round C, 27 Dec from 04:50 UTC, after the last run before 28 Dec
-- A round already past or starting within the hour is skipped, so a late
-- apply still schedules the rounds left.
--
-- Which tables: every table in public and arbdesk_private of 1 MiB or more
-- when this applies, biggest first. The same list for every round: a table
-- the archive starts pruning later is in it already, since it is big now.
-- VACUUM (FULL, ANALYZE) writes a table's live rows into a new file and drops
-- the old one. It deletes no row and changes no value. While a table is
-- rewritten its reads and writes wait for it. Materialized views are left
-- out (each refresh writes them anew).
--
-- Routine maintenance is unchanged: request_reclaim stays autovacuum only.
-- These are one-off pg_cron jobs, three minutes apart and never in minutes
-- 30-49 of an hour, when the hourly clock's jobs (at :36) write. Each round
-- ends with a job that logs storage_pressure() to ingest_log as job
-- 'rewrite_rounds'. A cleanup on 27 Dec at 23:50 UTC unschedules every
-- ad4_rewrite_dec_ job, itself included, so no date-only schedule fires again
-- next year.
do $ad4$
declare
  v_starts constant timestamptz[] := array[
    timestamptz '2026-12-20 04:50:00+00',
    timestamptz '2026-12-24 04:50:00+00',
    timestamptz '2026-12-27 04:50:00+00'];
  v_names constant text[] := array['a', 'b', 'c'];
  v_cleanup_at constant timestamptz := timestamptz '2026-12-27 23:50:00+00';
  v_tables text[];
  v_at   timestamptz;
  v_last timestamptz;
  v_i int;
  v_n int;
  v_rounds int := 0;
  t text;
begin
  if to_regclass('cron.job') is null then
    -- a database without pg_cron (the test install) has nothing to rewrite
    raise notice 'rewrite_rounds: pg_cron is not installed; nothing scheduled';
    return;
  end if;
  if exists (select 1 from cron.job where jobname like 'ad4\_rewrite\_dec\_%') then
    raise notice 'rewrite_rounds: already scheduled; nothing changed';
    return;
  end if;
  if now() > v_starts[3] - interval '1 hour' then
    raise exception 'rewrite_rounds: applied too late (%); the last round starts %', now(), v_starts[3];
  end if;

  select array_agg(format('%I.%I', n.nspname, c.relname)
                   order by pg_total_relation_size(c.oid) desc, n.nspname, c.relname)
    into v_tables
    from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
   where c.relkind = 'r'
     and n.nspname in ('public', 'arbdesk_private')
     and pg_total_relation_size(c.oid) >= 1024 * 1024;
  if v_tables is null then
    raise notice 'rewrite_rounds: no table of 1 MiB or more; nothing scheduled';
    return;
  end if;

  for v_i in 1..3 loop
    continue when now() > v_starts[v_i] - interval '1 hour';
    v_at := v_starts[v_i];
    v_n := 0;
    foreach t in array v_tables loop
      while extract(minute from (v_at at time zone 'UTC'))::int between 30 and 49 loop
        v_at := v_at + interval '1 minute';
      end loop;
      v_n := v_n + 1;
      perform cron.schedule(
        format('ad4_rewrite_dec_%s_%s', v_names[v_i], v_n),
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
    if (v_at at time zone 'UTC')::time >= time '23:00' or v_at - v_starts[v_i] > interval '18 hours' then
      raise exception 'rewrite_rounds: round % would end at %, too close to the next removal run', v_names[v_i], v_at;
    end if;
    perform cron.schedule(
      format('ad4_rewrite_dec_%s_size', v_names[v_i]),
      format('%s %s %s %s *',
             extract(minute from (v_at at time zone 'UTC'))::int,
             extract(hour   from (v_at at time zone 'UTC'))::int,
             extract(day    from (v_at at time zone 'UTC'))::int,
             extract(month  from (v_at at time zone 'UTC'))::int),
      format($q$select public.log_ingest('rewrite_rounds', 'ok', %s, jsonb_build_object('round', %L) || public.storage_pressure())$q$,
             v_n, v_names[v_i]));
    v_rounds := v_rounds + 1;
  end loop;

  perform cron.schedule(
    'ad4_rewrite_dec_cleanup',
    format('%s %s %s %s *',
           extract(minute from (v_cleanup_at at time zone 'UTC'))::int,
           extract(hour   from (v_cleanup_at at time zone 'UTC'))::int,
           extract(day    from (v_cleanup_at at time zone 'UTC'))::int,
           extract(month  from (v_cleanup_at at time zone 'UTC'))::int),
    $q$select count(cron.unschedule(jobid)) from cron.job where jobname like 'ad4\_rewrite\_dec\_%'$q$);
  raise notice 'rewrite_rounds: % rounds of % tables scheduled', v_rounds, array_length(v_tables, 1);
end
$ad4$;
