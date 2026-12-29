-- ONE MORE REWRITE ROUND, ON 28 DEC FROM 04:50 UTC, AFTER THAT NIGHT'S
-- REMOVAL RUN (27 Dec; Hassan, 27 Dec 11:28Z: "we need to finish the
-- migration by tomorrow").
--
-- The rounds already scheduled are 27 Dec (20261219110000) and 29 and 31 Dec
-- (20261228090000). The archive's removals make space reusable but do not
-- shrink the files, and the plan counts the files; they shrink only when a
-- table is rewritten. Without a round on 28 Dec, what the 28 Dec 02:36 UTC
-- removal run (and any rerun after the 27 Dec 04:50 round) takes out stays in
-- the files until 29 Dec.
--
-- Same rules and the same table choice as 20261228090000: every table of
-- 256 KiB or more in public, arbdesk_private, cron and net that the applying
-- role owns, biggest first, read when this applies; one-off pg_cron jobs
-- three minutes apart, never in minutes 30-49 of an hour (the hourly clock
-- writes at :36); a size receipt to ingest_log (job 'rewrite_rounds') after
-- the round. Jobs are named ad4_rewrite_fin_c_..., so the cleanup that
-- 20261228090000 scheduled for 31 Dec 23:50 UTC removes them too. VACUUM
-- (FULL, ANALYZE) writes a table's live rows and indexes into new files and
-- drops the old ones; it deletes no row and changes no value. While a table
-- is rewritten its reads and writes wait for it.
do $ad4$
declare
  v_starts constant timestamptz[] := array[
    timestamptz '2026-12-28 04:50:00+00'];
  v_names constant text[] := array['c'];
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
    raise notice 'rewrite_round_28_dec: pg_cron is not installed; nothing scheduled';
    return;
  end if;
  if exists (select 1 from cron.job where jobname like 'ad4\_rewrite\_fin\_c\_%') then
    raise notice 'rewrite_round_28_dec: already scheduled; nothing changed';
    return;
  end if;
  if now() > v_starts[1] - interval '1 hour' then
    raise exception 'rewrite_round_28_dec: applied too late (%); the round starts %', now(), v_starts[1];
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
    raise notice 'rewrite_round_28_dec: no table of 256 KiB or more; nothing scheduled';
    return;
  end if;

  for v_i in 1..1 loop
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
      raise exception 'rewrite_round_28_dec: round % would end at %, too close to the next removal run', v_names[v_i], v_at;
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

  raise notice 'rewrite_round_28_dec: % rounds of % tables scheduled', v_rounds, array_length(v_tables, 1);
end
$ad4$;
