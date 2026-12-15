-- REWRITE THE TABLES THE ARCHIVE HAS EMPTIED, ONCE, IN TWO ROUNDS (15 Dec).
-- Hassan, 15 Dec 08:56Z, to "Should the build rewrite the emptied tables?":
-- "YES KEEP ON ARCIVIN".
--
-- Removal deletes rows only after their verified archive copy; autovacuum
-- then makes the space reusable but does not shrink the files, and the free
-- plan counts the files. The database was 2,366.8 MiB at 15 Dec 02:36 UTC
-- (storage_acceptance) with trades_observed 454.1 MiB for about 78,656 live
-- rows. VACUUM (FULL, ANALYZE) writes each table's live rows into a new file
-- and drops the old one. It deletes no row and changes no value. While a
-- table is rewritten its reads and writes wait for it.
--
-- Routine maintenance is unchanged: request_reclaim stays autovacuum only
-- (20261112234255) and schedules nothing. These are one-off pg_cron jobs:
--   * round 1, starting a few minutes after this applies: the tables the
--     14 and 15 Dec removal runs pruned;
--   * round 2, 16 Dec from 04:50 UTC, after the 02:36 removal run (it took
--     6-15 minutes on 14 and 15 Dec): the same tables plus the three whose
--     first removal is that night (ingest_log, variant_shadow_checkpoints,
--     prediction_checkpoints);
--   * each round ends with a job that logs storage_pressure() to ingest_log
--     as job 'rewrite_once';
--   * a cleanup at 16 Dec 07:40 UTC unschedules every ad4_rewrite_once_ job,
--     itself included, so no date-only schedule fires again next year.
-- Slots are four minutes apart, biggest table first, and never in minutes
-- 30-49 of an hour, when the hourly clock's jobs (at :36) write.
do $ad4$
declare
  v_round1 constant text[] := array[
    'trades_observed', 'live_capture', 'book_snapshots', 'paper_resolution_evidence',
    'edges', 'band_probabilities', 'weather_forecasts', 'research_captures',
    'derived_model_forecast', 'decisions', 'weather_forecast_models',
    'weather_forecast_features', 'weather_observations', 'signals',
    'paper_book_evidence', 'derived_city_correlation', 'derived_forecast_skill_model'];
  v_round2 constant text[] := v_round1 || array[
    'ingest_log', 'variant_shadow_checkpoints', 'prediction_checkpoints'];
  v_round2_start constant timestamptz := timestamptz '2026-12-16 04:50:00+00';
  v_cleanup_at   constant timestamptz := timestamptz '2026-12-16 07:40:00+00';
  v_at   timestamptz;
  v_last timestamptz;
  v_round int;
  v_list text[];
  t text;
  v_n int;

begin
  if to_regclass('cron.job') is null then
    -- a database without pg_cron (the test install) has nothing to rewrite
    raise notice 'rewrite_once: pg_cron is not installed; nothing scheduled';
    return;
  end if;
  if now() > v_round2_start - interval '1 hour' then
    raise exception 'rewrite_once: applied too late (%); round 2 must start at least an hour later', now();
  end if;
  if exists (select 1 from cron.job where jobname like 'ad4\_rewrite\_once\_%') then
    raise exception 'rewrite_once: already scheduled; nothing changed';
  end if;

  for v_round in 1..2 loop
    if v_round = 1 then
      v_list := v_round1;
      v_at := date_trunc('minute', now()) + interval '4 minutes';
    else
      v_list := v_round2;
      v_at := v_round2_start;
    end if;
    v_n := 0;
    foreach t in array v_list loop
      continue when to_regclass('public.' || t) is null;
      while extract(minute from (v_at at time zone 'UTC'))::int between 30 and 49 loop
        v_at := v_at + interval '1 minute';
      end loop;
      v_n := v_n + 1;
      perform cron.schedule(
        format('ad4_rewrite_once_r%s_%s', v_round, t),
        format('%s %s %s %s *',
               extract(minute from (v_at at time zone 'UTC'))::int,
               extract(hour   from (v_at at time zone 'UTC'))::int,
               extract(day    from (v_at at time zone 'UTC'))::int,
               extract(month  from (v_at at time zone 'UTC'))::int),
        format('VACUUM (FULL, ANALYZE) public.%I', t));
      v_last := v_at;
      v_at := v_at + interval '4 minutes';
    end loop;
    -- the round's size receipt, ten minutes after its last slot
    v_at := v_last + interval '10 minutes';
    while extract(minute from (v_at at time zone 'UTC'))::int between 30 and 49 loop
      v_at := v_at + interval '1 minute';
    end loop;
    perform cron.schedule(
      format('ad4_rewrite_once_r%s_size', v_round),
      format('%s %s %s %s *',
             extract(minute from (v_at at time zone 'UTC'))::int,
             extract(hour   from (v_at at time zone 'UTC'))::int,
             extract(day    from (v_at at time zone 'UTC'))::int,
             extract(month  from (v_at at time zone 'UTC'))::int),
      format($q$select public.log_ingest('rewrite_once', 'ok', %s, jsonb_build_object('round', %s) || public.storage_pressure())$q$,
             v_n, v_round));
    if v_round = 1 and v_at >= v_round2_start - interval '30 minutes' then
      raise exception 'rewrite_once: round 1 would end at %, too close to round 2', v_at;
    end if;
    if v_round = 2 and v_at >= v_cleanup_at then
      raise exception 'rewrite_once: round 2 would end at %, after the cleanup', v_at;
    end if;
  end loop;

  perform cron.schedule(
    'ad4_rewrite_once_cleanup',
    format('%s %s %s %s *',
           extract(minute from (v_cleanup_at at time zone 'UTC'))::int,
           extract(hour   from (v_cleanup_at at time zone 'UTC'))::int,
           extract(day    from (v_cleanup_at at time zone 'UTC'))::int,
           extract(month  from (v_cleanup_at at time zone 'UTC'))::int),
    $q$select count(cron.unschedule(jobid)) from cron.job where jobname like 'ad4\_rewrite\_once\_%'$q$);
end
$ad4$;
