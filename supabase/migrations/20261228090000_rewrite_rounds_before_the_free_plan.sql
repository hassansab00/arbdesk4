-- TWO MORE REWRITE ROUNDS, ON 29 AND 31 DEC, SO THE FILES ARE SMALL WHEN THE
-- PROJECT MOVES TO THE FREE PLAN (21 Dec).
-- Hassan, 21 Dec: "I WANT TO MAKE SUPABASE FREE AFTER DEC 31 ... MOVE TO
-- SEPARATE CONNECTED REPOS AND CALL THEM BACK TO THE MAIN ARBDESK4".
--
-- The archive removes rows every night (02:36 UTC), and more datasets join it
-- after 27 Dec, the last round of 20261219110000. Autovacuum makes the freed
-- space reusable but does not shrink the files, and the plan counts the
-- files; they shrink only when a table is rewritten. Measured on 21 Dec
-- (notebook "Free tier: live bytes across every table v2", pgstattuple_approx):
-- 981.3 MiB in the 120 relations of 256 KiB or more, 723.6 MiB of it live
-- rows and their share of the indexes. Tables made since 19 Dec are not in
-- the earlier rounds' fixed list.
--
-- Two rounds, each after a nightly removal run:
--   * round D, 29 Dec from 04:50 UTC
--   * round E, 31 Dec from 04:50 UTC, after the last run of the year
-- A round already past or starting within the hour is skipped.
--
-- Which tables: every table of 256 KiB or more in public, arbdesk_private,
-- cron and net that the applying role owns (VACUUM FULL needs the owner; a
-- table it does not own would only fail its job). The cron and net tables
-- belong to supabase_admin on 21 Dec (cron.job_run_details: 22.84 MiB for
-- 1.05 MiB of live rows), so they are left out unless that changes. Biggest
-- first, read when
-- this applies. VACUUM (FULL, ANALYZE) writes a table's live rows and indexes
-- into new files and drops the old ones. It deletes no row and changes no
-- value. While a table is rewritten its reads and writes wait for it.
-- Materialized views are left out (each refresh writes them anew).
--
-- The same rules as 20261219110000: one-off pg_cron jobs three minutes apart,
-- never in minutes 30-49 of an hour (the hourly clock writes at :36), a size
-- receipt to ingest_log (job 'rewrite_rounds') after each round, and a cleanup
-- on 31 Dec at 23:50 UTC that unschedules every ad4_rewrite_fin_ job, itself
-- included, so no date-only schedule fires again next year.
do $ad4$
declare
  v_starts constant timestamptz[] := array[
    timestamptz '2026-12-29 04:50:00+00',
    timestamptz '2026-12-31 04:50:00+00'];
  v_names constant text[] := array['d', 'e'];
  v_cleanup_at constant timestamptz := timestamptz '2026-12-31 23:50:00+00';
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
    raise notice 'rewrite_rounds_fin: pg_cron is not installed; nothing scheduled';
    return;
  end if;
  if exists (select 1 from cron.job where jobname like 'ad4\_rewrite\_fin\_%') then
    raise notice 'rewrite_rounds_fin: already scheduled; nothing changed';
    return;
  end if;
  if now() > v_starts[2] - interval '1 hour' then
    raise exception 'rewrite_rounds_fin: applied too late (%); the last round starts %', now(), v_starts[2];
  end if;

  select array_agg(format('%I.%I', n.nspname, c.relname)
                   order by pg_total_relation_size(c.oid) desc, n.nspname, c.relname)
    into v_tables
    from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
   where c.relkind = 'r'
     and n.nspname in ('public', 'arbdesk_private', 'cron', 'net')
     and pg_has_role(c.relowner, 'MEMBER')
     and pg_total_relation_size(c.oid) >= 256 * 1024;
  if v_tables is null then
    raise notice 'rewrite_rounds_fin: no table of 256 KiB or more; nothing scheduled';
    return;
  end if;

  for v_i in 1..2 loop
    continue when now() > v_starts[v_i] - interval '1 hour';
    v_at := v_starts[v_i];
    v_n := 0;
    foreach t in array v_tables loop
      while extract(minute from (v_at at time zone 'UTC'))::int between 30 and 49 loop
        v_at := v_at + interval '1 minute';
      end loop;
      v_n := v_n + 1;
      perform cron.schedule(
        format('ad4_rewrite_fin_%s_%s', v_names[v_i], v_n),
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
      raise exception 'rewrite_rounds_fin: round % would end at %, too close to the next removal run', v_names[v_i], v_at;
    end if;
    perform cron.schedule(
      format('ad4_rewrite_fin_%s_size', v_names[v_i]),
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
    'ad4_rewrite_fin_cleanup',
    format('%s %s %s %s *',
           extract(minute from (v_cleanup_at at time zone 'UTC'))::int,
           extract(hour   from (v_cleanup_at at time zone 'UTC'))::int,
           extract(day    from (v_cleanup_at at time zone 'UTC'))::int,
           extract(month  from (v_cleanup_at at time zone 'UTC'))::int),
    $q$select count(cron.unschedule(jobid)) from cron.job where jobname like 'ad4\_rewrite\_fin\_%'$q$);
  raise notice 'rewrite_rounds_fin: % rounds of % tables scheduled', v_rounds, array_length(v_tables, 1);
end
$ad4$;
