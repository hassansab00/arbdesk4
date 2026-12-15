-- ===========================================================================
-- ad4_29_retention.sql - keep the database small enough to be free.
--
-- THE NUMBERS. On a 710k-row archive weather_observations is 184 MB of a
-- 500 MB free tier - 98% of everything - at 272 bytes a row. The same data as
-- gzipped CSV is 3.6 MB. Fifty-one times smaller, because a Postgres row
-- carries a 24-byte header, per-column length bytes and index entries, and a
-- CSV of mostly-repeating numbers compresses beautifully.
--
-- So: Postgres holds the working set, and cold history lives as a compressed
-- file somewhere that costs nothing. scripts/archive_observations.py does the
-- moving; this file makes it safe.
--
-- WHAT MAKES IT SAFE. Pruning raw observations is only acceptable because the
-- thing the desk actually models - derived_city_day_features, one row per
-- city-day - survives the prune. That is 15 MB against 184 MB and it is what
-- scripts/weather_model.py, the analytics views and the climb profile all read.
--
-- But refresh_feature_cache() as written DELETES every cached row and rebuilds
-- from the raw table. Run that after a prune and it would silently destroy
-- exactly the history the prune was supposed to preserve. That is the bug this
-- file exists to prevent, and it is why the refresh becomes incremental here
-- rather than in ad4_28.
--
-- Run order: after sql/ad4_28_feature_cache.sql. Re-runnable.
-- ===========================================================================

do $ad4$
begin
  if to_regclass('public.derived_city_day_features') is null then
    raise exception 'ad4_29 needs the ad4_28 caches - run sql/ad4_28_feature_cache.sql first';
  end if;
end
$ad4$;


-- --------------------------------------------------------------------------
-- 1. An INCREMENTAL refresh.
--
--    Rebuilds only the days still covered by raw observations and upserts
--    them, leaving older cached rows alone. The window functions inside
--    v_city_day_features (prev_max_c, pressure_change_24h_hpa) look one day
--    back, so the recomputed window is extended by a margin - otherwise the
--    first day of every refresh would get a null lag and quietly lose its
--    carry-over term.
-- --------------------------------------------------------------------------
-- ONE SIGNATURE, and the drops below make sure of it. Two overloads make a
-- bare `select refresh_feature_cache()` fail with "function is not unique",
-- which is exactly how scripts/capacity.py calls it. The drops clean up
-- databases that ran either earlier version - ad4_28's no-argument one, and
-- the one-argument one this file used to declare.
drop function if exists refresh_feature_cache();
drop function if exists refresh_feature_cache(int);

create or replace function refresh_feature_cache(p_days int default null,
                                                 p_city text default null)
returns jsonb language plpgsql security definer as $ad4$
declare
  t0 timestamptz := clock_timestamp();
  v_from date;
  v_days int := 0; v_hours int := 0; v_kept int; v_n int;
  v_city text;
  v_tz text;
  v_complete_from timestamptz;
  v_first date;
  v_skipped int := 0;
begin
  -- null means "everything raw observations still cover", which is the right
  -- default both before and after a prune.
  if p_days is null then
    select min((valid_at at time zone 'UTC')::date) into v_from from weather_observations
     where p_city is null or city_key = p_city;
  else
    v_from := current_date - p_days;
  end if;
  -- two days of margin so the lag terms on the boundary day are real
  v_from := coalesce(v_from, current_date) - 2;

  -- A LOCAL DAY THE PRUNE HAS CUT INTO IS NEVER RECOMPUTED (28 Sep).
  -- prune_observations cuts every city at one instant, which falls part-way
  -- through most cities' local day. This used to recompute that day from the
  -- readings the cut left - a US day from its last few evening hours - and
  -- overwrite the value it had cached while the day was whole; the next prune
  -- took the rest, so the wrong value stayed. Measured 28 Sep against the raw
  -- readings in data/archive/observations, on the nine cut dates since 18 Jun:
  -- of 470 cached city-days, 415 held fewer readings than the raw data and 152
  -- a daily maximum too low, by 3.49 C on average and 12.0 C at worst (never
  -- too high); nyc 28 Jul cached 23.89 C from 2 readings against 26.67 C from
  -- 24. This is what the weekly fit trains on. Every city's day that began
  -- before the oldest reading still held is left as it was cached - whole,
  -- since it was refreshed every night before the cut reached it.
  select min(valid_at) into v_complete_from from weather_observations;
  v_complete_from := coalesce(v_complete_from, '-infinity'::timestamptz);

  -- p_city IS THE WHOLE POINT, and it exists because of how statement_timeout
  -- actually works.
  --
  -- The timer starts when the TOP-LEVEL statement starts and is never reset by
  -- the statements a function runs inside itself. So a plpgsql loop cannot
  -- rescue a call that is too slow: `select refresh_feature_cache()` is one
  -- statement whether it runs one query or a thousand, and on a 710k-row
  -- archive it took ~6.3 s and Supabase cancelled it - which reaches the caller
  -- over PostgREST as a bare HTTP 500 with no message. Archive Observations
  -- then refused to prune (correctly - the cache is what survives a prune) and
  -- Derived Recompute swallowed the same failure as a note, so the cache
  -- quietly stopped being refreshed at all while every job reported success.
  --
  -- Splitting has to happen where each slice is its own statement, so the
  -- CALLER loops: scripts/capacity.py and scripts/archive_observations.py call
  -- this once per city. Each call is ~100 ms and gets its own fresh timeout, on
  -- any box, at any archive size. Called with no city it still does everything,
  -- which is fine by hand and on a small database.
  for v_city in
    select city_key from cities
     where p_city is null or city_key = p_city
     order by city_key
  loop
    -- A day is whole when its local midnight is no earlier than the oldest
    -- reading held: the local date that reading falls on, unless it fell
    -- exactly at midnight, is the last day the cut reached.
    select coalesce(timezone, 'UTC') into v_tz from cities where city_key = v_city;
    v_first := (v_complete_from at time zone v_tz)::date;
    if (v_first::timestamp at time zone v_tz) < v_complete_from then
      v_first := v_first + 1;
    end if;
    if exists (select 1 from weather_observations
                where city_key = v_city and valid_at < (v_first::timestamp at time zone v_tz)) then
      v_skipped := v_skipped + 1;
    end if;

    -- A cut day is still INSERTED when it was never cached (a new database's
    -- first day), so the prune's guard can pass; it is never UPDATED.
    insert into derived_city_day_features (
      city_key, obs_date, max_c, min_c, diurnal_range_c, n_obs, prev_max_c,
      delta_max_c, morning_temp_c, morning_dewpoint_c, dewpoint_depression_c,
      morning_humidity, morning_pressure_hpa, morning_to_max_c, cloud_mean,
      cloud_max, wind_mean, wind_max, precip_total, pressure_change_24h_hpa,
      wind_u_mean, wind_v_mean, computed_at)
    select
      city_key, obs_date, max_c, min_c, diurnal_range_c, n_obs, prev_max_c,
      delta_max_c, morning_temp_c, morning_dewpoint_c, dewpoint_depression_c,
      morning_humidity, morning_pressure_hpa, morning_to_max_c, cloud_mean,
      cloud_max, wind_mean, wind_max, precip_total, pressure_change_24h_hpa,
      wind_u_mean, wind_v_mean, now()
    from v_city_day_features
    where city_key = v_city and obs_date >= v_from
    on conflict (city_key, obs_date) do update set
      max_c = excluded.max_c, min_c = excluded.min_c,
      diurnal_range_c = excluded.diurnal_range_c, n_obs = excluded.n_obs,
      prev_max_c = excluded.prev_max_c, delta_max_c = excluded.delta_max_c,
      morning_temp_c = excluded.morning_temp_c,
      morning_dewpoint_c = excluded.morning_dewpoint_c,
      dewpoint_depression_c = excluded.dewpoint_depression_c,
      morning_humidity = excluded.morning_humidity,
      morning_pressure_hpa = excluded.morning_pressure_hpa,
      morning_to_max_c = excluded.morning_to_max_c,
      cloud_mean = excluded.cloud_mean, cloud_max = excluded.cloud_max,
      wind_mean = excluded.wind_mean, wind_max = excluded.wind_max,
      precip_total = excluded.precip_total,
      pressure_change_24h_hpa = excluded.pressure_change_24h_hpa,
      -- COALESCE, NOT OVERWRITE. refresh_feature_cache can only see
      -- what weather_observations still holds - about 90 days - while
      -- the cache goes back 14 months. A plain assignment would blank
      -- every backfilled wind vector outside the retention window the
      -- first time this ran, which is the whole history the fit needs.
      wind_u_mean = coalesce(excluded.wind_u_mean, derived_city_day_features.wind_u_mean),
      wind_v_mean = coalesce(excluded.wind_v_mean, derived_city_day_features.wind_v_mean),
      computed_at = now()
    where excluded.obs_date >= v_first;
    get diagnostics v_n = row_count;
    v_days := v_days + v_n;

    -- ...and the first whole day's day-over-day terms come from the cached
    -- day before it, not from the part of it the raw table still holds (the
    -- view's lag() sees only that part). Every later day's lag is the same
    -- either way, because the cache and the raw table hold the same days.
    update derived_city_day_features f
       set prev_max_c = p.max_c,
           delta_max_c = f.max_c - p.max_c,
           pressure_change_24h_hpa = round(f.morning_pressure_hpa - p.morning_pressure_hpa, 2)
      from derived_city_day_features p
     where f.city_key = v_city and f.obs_date = v_first
       and p.city_key = v_city
       and p.obs_date = (select max(q.obs_date) from derived_city_day_features q
                          where q.city_key = v_city and q.obs_date < v_first);

    -- The climb profile is a whole-history aggregate, so it is still rebuilt
    -- whole - but from the CACHE, not from raw observations, so it keeps
    -- working after a prune. That is the reason it is redefined here. The
    -- delete sits inside the loop so a city is never left with its old rows
    -- gone and its new ones not yet written.
    delete from derived_climb_profile where city_key = v_city;
    insert into derived_climb_profile (
      city_key, local_hour, n_days, typical_climb_left_c, climb_left_sd_c,
      climb_left_p10_c, climb_left_p90_c, pct_already_peaked)
    select city_key, local_hour, n_days, typical_climb_left_c, climb_left_sd_c,
           climb_left_p10_c, climb_left_p90_c, pct_already_peaked
    from v_city_climb_profile_live
    where city_key = v_city;
    get diagnostics v_n = row_count;
    v_hours := v_hours + v_n;
  end loop;

  select count(*) into v_kept from derived_city_day_features;

  return jsonb_build_object(
    'ok', true, 'refreshed_from', v_from, 'city', p_city,
    'city_days_touched', v_days, 'city_days_total', v_kept,
    'cut_days_left_as_cached', v_skipped, 'whole_days_from', v_complete_from,
    'city_hours', v_hours,
    'ms', round(extract(epoch from (clock_timestamp() - t0)) * 1000));
end;
$ad4$;


-- --------------------------------------------------------------------------
-- 2. What the database is actually spending its free tier on.
-- --------------------------------------------------------------------------
create or replace view v_storage_report as
select
  c.relname                                            as table_name,
  pg_size_pretty(pg_total_relation_size(c.oid))        as total,
  pg_total_relation_size(c.oid)                        as total_bytes,
  coalesce(s.n_live_tup, 0)                            as approx_rows,
  case when coalesce(s.n_live_tup, 0) > 0
       then round(pg_total_relation_size(c.oid)::numeric / s.n_live_tup)
  end                                                  as bytes_per_row,
  coalesce(s.n_dead_tup, 0)                            as dead_rows,
  greatest(s.last_autovacuum, s.last_vacuum)           as last_vacuum
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
left join pg_stat_user_tables s on s.relid = c.oid
where n.nspname = 'public' and c.relkind = 'r'
order by pg_total_relation_size(c.oid) desc;

comment on view v_storage_report is
  'Where the free tier is going. weather_observations is normally 90%+ of it and compresses about 50x as CSV - see scripts/archive_observations.py.';


-- --------------------------------------------------------------------------
-- 2b. Each station's day, kept past the readings (plan v2 P1.6 phase 2,
--     step 5). v_station_day_max (sql/ad4_82) is the station's daily maximum
--     per city-day, and three records read it over every day it has: the
--     settlement agreement that sets each city's observation trust, the
--     settlement-gap report, and databank's late proofs. Once the readings
--     keep about 30 days it would read about 30.
--
--     One row per city, local day and SOURCE, so v_station_day_max still
--     applies obs_primary_source() when it is read: if P2.1 moves the primary
--     source, the days before the readings' keep follow it like the rest.
--     refresh_city_day_hours (sql/ad4_97) writes it every night while the day
--     is whole and never rewrites a day the prune has cut into; the prune
--     below refuses to delete a day it has not kept. Created here, not in
--     ad4_82, because v_backtest_window (ad4_42) reads it first.
-- --------------------------------------------------------------------------
create table if not exists derived_station_day_sources (
  city_key        text        not null,
  obs_date        date        not null,   -- the city's local date
  source          text        not null,   -- weather_observations.source, '' where it is null
  max_c           numeric,
  max_f           numeric,
  n_readings      bigint      not null,   -- readings with a temperature
  last_reading_at timestamptz not null,
  station         text,                   -- min(station), as v_station_day_max takes it
  computed_at     timestamptz not null default now(),
  first_reading_at timestamptz,           -- where v_backtest_window says observations begin
  primary key (city_key, obs_date, source)
);

-- Added the same evening (20260929190000): the table was first created without it.
alter table derived_station_day_sources add column if not exists first_reading_at timestamptz;

comment on table derived_station_day_sources is
  'Per city, local day and source: the maximum in both units, the readings, the last reading and the station, cached from weather_observations while the day is whole and never rewritten once the prune has cut into it. What v_station_day_max reads for the days the readings no longer hold (plan v2 P1.6 phase 2).';

alter table derived_station_day_sources enable row level security;
revoke all on derived_station_day_sources from public, anon, authenticated;
grant select, insert, update, delete on derived_station_day_sources to service_role;


-- --------------------------------------------------------------------------
-- 3. Prune, with the safety the whole design rests on.
--
--    REFUSES unless the cache already covers the rows about to be deleted.
--    A prune that runs before the refresh destroys history permanently, and
--    the only warning would be a model that quietly has less to learn from.
-- --------------------------------------------------------------------------
-- p_before EXISTS BECAUSE THE TWO CUTOFFS WERE NOT THE SAME CUTOFF.
--
-- The archive script computed `now() - keep_days` in Python, exported
-- everything older, uploaded it, verified it - and only then called this,
-- which computed `current_date - p_keep_days` again, minutes later. On a date
-- boundary that second cutoff is a day LATER, so a whole day of observations
-- was deleted having never been exported. Even inside one day the window only
-- ever moves forward, so the sliver between the two is deleted unarchived,
-- silently, every run.
--
-- The caller now passes the exact instant it exported to, and this deletes
-- strictly less than or equal to what was archived. p_keep_days stays, both
-- for a hand-run and to keep the 30-day floor honest.
drop function if exists prune_observations(int, boolean);
drop function if exists prune_observations(int, boolean, timestamptz);
drop function if exists prune_observations(int, boolean, timestamptz, bigint);

create or replace function prune_observations(p_keep_days int,
                                              p_dry_run boolean default true,
                                              p_before timestamptz default null,
                                              p_expected_rows bigint default null)
returns jsonb language plpgsql security definer as $ad4$
declare
  -- p_before wins when the caller gives one: it is the instant actually
  -- exported. Falling back to the date keeps a hand-run working.
  v_before timestamptz := coalesce(p_before,
                                   (current_date - p_keep_days)::timestamptz);
  v_cut date := (v_before at time zone 'UTC')::date;
  v_doomed bigint; v_cached_before bigint; v_uncovered bigint; v_freed text;
  v_unkept bigint; v_unkept_station bigint; v_oldest timestamptz; v_unkept_peak bigint;
begin
  if p_keep_days < 3 then
    -- THREE DAYS (Fresh Supabase, part 2b, 9 Oct; 32 before). Every reader of
    -- more than the last two days reads the caches below for the days the
    -- readings no longer hold whole, or the repository
    -- (scripts/weather_history.py).
    return jsonb_build_object('ok', false,
      'error', 'keep_days must be at least 3 - live readers take the readings of the last 48 hours; older days are read from the caches and the archive');
  end if;

  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok', false,
      'error', 'p_expected_rows is required for a committed prune');
  end if;

  -- Keep the count and delete in one protected critical section. A late
  -- arriving historical row must make the count mismatch, not slip into the
  -- delete after the archive was verified.
  if not p_dry_run then
    lock table weather_observations in share row exclusive mode;
  end if;

  select count(*) into v_doomed
    from weather_observations where valid_at < v_before;

  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object('ok', false,
      'error', format('archive row count mismatch: verified %s rows but prune would delete %s',
                      p_expected_rows, v_doomed),
      'expected_rows', p_expected_rows, 'would_delete', v_doomed);
  end if;

  if v_doomed = 0 then
    return jsonb_build_object('ok', true, 'deleted', 0,
      'note', format('nothing older than %s', v_before));
  end if;

  -- Every city-day about to lose its raw rows must already be in the cache.
  -- v_city_day_features groups observations by the city's LOCAL date, so this
  -- guard must use that exact date basis too. Using UTC here falsely reports
  -- uncovered days for sparse evening observations in east-of-UTC cities.
  select count(*) into v_uncovered from (
    select distinct
           o.city_key,
           (o.valid_at at time zone coalesce(c.timezone, 'UTC'))::date as d
      from weather_observations o
      join cities c on c.city_key = o.city_key
     where o.valid_at < v_before
  ) x
  where not exists (
    select 1 from derived_city_day_features f
     where f.city_key = x.city_key and f.obs_date = x.d
  );

  if v_uncovered > 0 then
    return jsonb_build_object('ok', false,
      'error', format('%s city-day(s) older than %s are not in derived_city_day_features. Run select refresh_feature_cache(); first - pruning now would destroy them.',
                      v_uncovered, v_cut),
      'uncovered_city_days', v_uncovered);
  end if;

  -- ...and in derived_city_day_hours, which v_trajectory_evidence reads for
  -- every day the readings no longer hold (plan v2 P1.6 phase 2). A day with
  -- no temperature has no hours to keep.
  select count(*) into v_unkept from (
    select distinct
           o.city_key,
           (o.valid_at at time zone coalesce(c.timezone, 'UTC'))::date as d
      from weather_observations o
      join cities c on c.city_key = o.city_key
     where o.valid_at < v_before and o.temp_c is not null
  ) x
  where not exists (
    select 1 from derived_city_day_hours h
     where h.city_key = x.city_key and h.obs_date = x.d
  );

  if v_unkept > 0 then
    return jsonb_build_object('ok', false,
      'error', format('%s city-day(s) older than %s are not in derived_city_day_hours. Run common.refresh_feature_cache first (it refreshes the hours) - the trajectory evidence reads them after the prune.',
                      v_unkept, v_cut),
      'unkept_city_days', v_unkept);
  end if;

  -- ...and in derived_station_day_sources, which v_station_day_max reads for
  -- those days (plan v2 P1.6 phase 2, step 5): every source of every day.
  select count(*) into v_unkept_station from (
    select distinct
           o.city_key,
           (o.valid_at at time zone coalesce(c.timezone, 'UTC'))::date as d,
           coalesce(o.source, '') as s
      from weather_observations o
      join cities c on c.city_key = o.city_key
     where o.valid_at < v_before and o.temp_c is not null
  ) x
  where not exists (
    select 1 from derived_station_day_sources k
     where k.city_key = x.city_key and k.obs_date = x.d and k.source = x.s
  );

  if v_unkept_station > 0 then
    return jsonb_build_object('ok', false,
      'error', format('%s city-day source(s) older than %s are not in derived_station_day_sources. Run common.refresh_feature_cache first (it refreshes them) - the settlement agreement reads them after the prune.',
                      v_unkept_station, v_cut),
      'unkept_station_days', v_unkept_station);
  end if;

  -- ...and in derived_city_day_peak (sql/ad4_97), which
  -- refresh_weather_peak_city reads for those days (Fresh Supabase, part 2b):
  -- every day with a temperature the readings hold whole, by
  -- refresh_city_day_hours' rule - from the local day of the oldest reading,
  -- or the next one if that day began before it. The day the last prune cut
  -- into was never whole, so nothing kept its peak.
  select min(valid_at) into v_oldest from weather_observations;
  select count(*) into v_unkept_peak from (
    select distinct
           o.city_key,
           (o.valid_at at time zone coalesce(c.timezone, 'UTC'))::date as d,
           (v_oldest at time zone coalesce(c.timezone, 'UTC'))::date
             + case when ((v_oldest at time zone coalesce(c.timezone, 'UTC'))::date::timestamp
                          at time zone coalesce(c.timezone, 'UTC')) < v_oldest
                    then 1 else 0 end as first_whole
      from weather_observations o
      join cities c on c.city_key = o.city_key
     where o.valid_at < v_before and o.temp_c is not null
  ) x
  where x.d >= x.first_whole
    and not exists (
      select 1 from derived_city_day_peak k
       where k.city_key = x.city_key and k.obs_date = x.d
    );

  if v_unkept_peak > 0 then
    return jsonb_build_object('ok', false,
      'error', format('%s whole city-day(s) older than %s are not in derived_city_day_peak. Run common.refresh_feature_cache first (it keeps them) - the peak hour reads them after the prune.',
                      v_unkept_peak, v_cut),
      'unkept_peak_days', v_unkept_peak);
  end if;

  select count(*) into v_cached_before from derived_city_day_features;

  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_delete', v_doomed,
      'older_than', v_before, 'cached_city_days', v_cached_before,
      'note', 'call again with p_dry_run => false to actually delete');
  end if;

  delete from weather_observations where valid_at < v_before;
  v_freed := pg_size_pretty(pg_total_relation_size('weather_observations'));

  return jsonb_build_object('ok', true, 'deleted', v_doomed, 'older_than', v_before,
    'cached_city_days', v_cached_before, 'table_now', v_freed,
    'note', 'run VACUUM FULL weather_observations to return the space to the OS');
end;
$ad4$;

comment on function prune_observations(int, boolean, timestamptz, bigint) is
  'Delete raw observations older than p_before (or p_keep_days if not given). A committed prune requires p_expected_rows to equal the verified archive count, and refuses unless every affected city-local day is cached - in derived_city_day_features, derived_city_day_hours and, per source, derived_station_day_sources, and every whole day''s peak in derived_city_day_peak. Refuses under 3 days. Dry run by default.';


-- --------------------------------------------------------------------------
-- 4. Grants. Pruning is service_role only - it is the one destructive thing
--    on the desk, and the anon key lives in the browser.
-- --------------------------------------------------------------------------
do $ad4$
declare r text;
begin
  foreach r in array array['anon', 'authenticated'] loop
    if exists (select 1 from pg_roles where rolname = r) then
      execute format('grant select on v_storage_report to %I', r);
    end if;
  end loop;
  if exists (select 1 from pg_roles where rolname = 'service_role') then
    execute 'grant select on v_storage_report to service_role';
    execute 'grant execute on function prune_observations(int, boolean, timestamptz, bigint) to service_role';
  end if;
  foreach r in array array['anon', 'authenticated', 'service_role'] loop
    if exists (select 1 from pg_roles where rolname = r) then
      execute format('grant execute on function refresh_feature_cache(int, text) to %I', r);
    end if;
  end loop;
end
$ad4$;


do $ad4$
declare v_total bigint; v_obs bigint;
begin
  select coalesce(sum(total_bytes), 0) into v_total from v_storage_report;
  select coalesce(total_bytes, 0) into v_obs from v_storage_report where table_name = 'weather_observations';
  raise notice 'ad4_29: % of % is weather_observations',
    pg_size_pretty(v_obs), pg_size_pretty(v_total);
  raise notice 'ad4_29: archive and prune with scripts/archive_observations.py. Never prune without refreshing the cache first - prune_observations() refuses, but the Action does both in order.';
end
$ad4$;
