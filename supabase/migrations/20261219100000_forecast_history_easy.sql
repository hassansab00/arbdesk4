-- FOUR FORECAST-HISTORY TABLES KEEP A RECENT WINDOW; THE OLDER ROWS LEAVE
-- THROUGH THE VERIFIED ARCHIVE AND ARE READ FROM THE PRIVATE ARCHIVE
-- (19 Dec; Hassan, 15 Dec: "Supabase keeps recent data only, full history in
-- the private archive, the platform reads history from the archive"; 18 Dec:
-- move all history out of Supabase before 28 Dec).
--
-- Each table gets what s10_shadow_checkpoints got (ad4_s10_shadow_archive.sql):
-- a service-role view carrying every column (what the archive exports and the
-- prune deletes), and a prune with the floor, an explicit dry run, the
-- archive's exact count for a commit, no signed manifest, no row the mirror
-- may not have yet, a lock, and a count check that rolls back. The readers
-- were read one by one (docs/PLAN_PROGRESS.md, 19 Dec); each keep below is
-- the widest window a database reader reads, or more.
--
-- * derived_band_day_volume, 16 days by trade_date. Written only by
--   refresh_derived from trades_observed (kept one day); read by no page.
--   ingest_trades' backfill reaches back 7 days before a market is first
--   seen and carries it up to 7 days after: a band-day up to 14 days old can
--   still gain trades, and refresh_derived would re-create a pruned band-day
--   as a partial row. So 16, and the prune refuses while trades_observed
--   holds a trade dated before the cutoff, or a doomed band-day was
--   recomputed since yesterday's UTC midnight.
-- * weather_resolution_attempts, 15 days by for_date. Append-only. The
--   outcome collector reads the attempts of the last 14 days by default
--   (weather_outcomes.run, days=14). The DELETE goes through the append-only
--   guard's archive exemption (sql/ad4_70_archive_exemption.sql).
-- * derived_forecast_latest, 46 days by for_date. The convergence views read
--   v_forecast_latest from current_date-45; freeze_forecast_latest rewrites
--   only the days weather_forecasts holds (3). backtest_readiness asks
--   whether ANY day before the forecast table's has a frozen forecast: every
--   (city, day) the table held is kept in derived_forecast_latest_days, so
--   its answer does not change. The prune refuses while weather_forecasts
--   holds a day before the cutoff.
-- * derived_forecast_skill, 14 days by computed_at, and the newest row of
--   every city, lead and evidence scope stays whatever its age (as
--   derived_forecast_skill_model, ad4_model_skill_archive.sql). Every reader
--   in the database takes the newest row per city and lead; signal_engine
--   reads 14 days. The backtest reads the row standing at an instant: it
--   reads the older ones from the private archive (scripts/skill_history.py).
--
-- Idempotent and re-runnable; a table that is not installed here leaves its
-- view out and its prune refuses. Nothing is dropped.

-- ---------------------------------------------------------------------------
-- 1. derived_band_day_volume
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.derived_band_day_volume') is null then return; end if;
  execute $view$create or replace view public.v_prunable_band_day_volume
with (security_invoker=true) as
select jsonb_build_array(f.band_id,f.trade_date)::text as band_day_key,
       f.band_id,f.city_key,f.trade_date,f.volume_usd,f.n_trades,f.computed_at
from public.derived_band_day_volume f$view$;
  execute $c$comment on view public.v_prunable_band_day_volume is
  'Band-day traded volume with its two-column key joined into one to page on; the caller cuts on trade_date (16 days at least: the trade backfill can still add to a band-day 14 days old). What the archive exports and prune_band_day_volume deletes. Service role only.'$c$;
  revoke all on public.v_prunable_band_day_volume from public,anon,authenticated;
  grant select on public.v_prunable_band_day_volume to service_role;
end $migration$;

create or replace function public.prune_band_day_volume(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_gone bigint;
  v_ts text; v_old_trades boolean := false;
begin
  if p_keep_days is null or p_keep_days<16 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 16: the trade backfill can still add to a band-day 14 days old');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('band_day_volume','derived_band_day_volume')) then
    return jsonb_build_object('ok',false,'error','a signed band-day volume dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_band_day_volume') is null then
    return jsonb_build_object('ok',false,'error','derived_band_day_volume is not installed here');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.derived_band_day_volume in share row exclusive mode;
  end if;
  -- refresh_derived re-creates any band-day trades_observed still holds a
  -- trade for, from those trades alone: a pruned day would come back short.
  if to_regclass('public.trades_observed') is not null then
    if to_regprocedure('public.ad4_trades_ts_expr(text)') is null then
      return jsonb_build_object('ok',false,'error','trades_observed has no recognised timestamp column');
    end if;
    v_ts := public.ad4_trades_ts_expr('t');
    if v_ts is null then
      return jsonb_build_object('ok',false,'error','trades_observed has no recognised timestamp column');
    end if;
    execute format('select exists(select 1 from public.trades_observed t where (%s)::date < $1)',v_ts)
      into v_old_trades using v_before;
  end if;
  select count(*),count(*) filter(where computed_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_band_day_volume where trade_date<v_before;
  if v_old_trades then
    return jsonb_build_object('ok',false,'error','trades_observed still holds trades dated before the cutoff; refresh_derived would re-create those band-days short',
                              'would_delete',v_doomed);
  end if;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  delete from public.derived_band_day_volume f where f.trade_date<v_before;
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed then
    raise exception 'prune_band_day_volume: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed band-day');
end $fn$;
revoke all on function public.prune_band_day_volume(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_band_day_volume(integer,boolean,date,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 2. weather_resolution_attempts
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.weather_resolution_attempts') is null then return; end if;
  execute $view$create or replace view public.v_prunable_resolution_attempts
with (security_invoker=true) as
select a.attempt_id,a.market_id,a.city_key,a.for_date,a.source_authority,a.station_id,a.source_url,
       a.outcome_status,a.observed_max_c,a.payload_sha256,a.parser_version,a.detail,a.captured_at
from public.weather_resolution_attempts a$view$;
  execute $c$comment on view public.v_prunable_resolution_attempts is
  'Outcome-collection attempts; the caller cuts on for_date (15 days at least: the outcome collector reads the last 14 days of attempts). What the archive exports and prune_resolution_attempts deletes. Service role only.'$c$;
  revoke all on public.v_prunable_resolution_attempts from public,anon,authenticated;
  grant select on public.v_prunable_resolution_attempts to service_role;
end $migration$;

create or replace function public.prune_resolution_attempts(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days<15 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 15: the outcome collector reads 14 days of attempts');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('resolution_attempts','weather_resolution_attempts')) then
    return jsonb_build_object('ok',false,'error','a signed resolution attempts dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_resolution_attempts') is null then
    return jsonb_build_object('ok',false,'error','weather_resolution_attempts is not installed here');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.weather_resolution_attempts in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where captured_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_resolution_attempts where for_date<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  perform set_config('arbdesk.archiving','weather_resolution_attempts',true);
  delete from public.weather_resolution_attempts a where a.for_date<v_before;
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving','',true);
  if v_gone<>v_doomed then
    raise exception 'prune_resolution_attempts: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed attempt');
end $fn$;
revoke all on function public.prune_resolution_attempts(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_resolution_attempts(integer,boolean,date,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 3. derived_forecast_latest, and the days it ever held
-- ---------------------------------------------------------------------------
-- backtest_readiness counts a day before the forecast table's as forecast
-- when derived_forecast_latest holds any row for its city and day. That
-- answer is kept here for every day, so the rows can leave.
create table if not exists public.derived_forecast_latest_days (
  city_key text not null,
  for_date date not null,
  primary key (city_key, for_date)
);
comment on table public.derived_forecast_latest_days is
  'Every (city, day) derived_forecast_latest has held a frozen forecast for; never pruned. backtest_readiness reads it for the days the archive moved out of derived_forecast_latest (sql/ad4_forecast_history_easy.sql).';
alter table public.derived_forecast_latest_days enable row level security;
revoke all on public.derived_forecast_latest_days from public, anon, authenticated;
grant select on public.derived_forecast_latest_days to service_role;

do $migration$
begin
  if to_regclass('public.derived_forecast_latest') is null then return; end if;
  execute $fill$insert into public.derived_forecast_latest_days (city_key, for_date)
select distinct l.city_key, l.for_date from public.derived_forecast_latest l
on conflict (city_key, for_date) do nothing$fill$;
  execute $view$create or replace view public.v_prunable_forecast_latest
with (security_invoker=true) as
select jsonb_build_array(f.city_key,f.for_date,f.model,f.lead_days)::text as forecast_latest_key,
       f.city_key,f.for_date,f.model,f.lead_days,f.forecast_max_c,f.run_at,f.frozen_at
from public.derived_forecast_latest f$view$;
  execute $c$comment on view public.v_prunable_forecast_latest is
  'Frozen forecasts standing at each lead, with the four-column key joined into one to page on; the caller cuts on for_date (46 days at least: the convergence views read 45). What the archive exports and prune_forecast_latest deletes. Service role only.'$c$;
  revoke all on public.v_prunable_forecast_latest from public,anon,authenticated;
  grant select on public.v_prunable_forecast_latest to service_role;
end $migration$;

create or replace function public.prune_forecast_latest(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_gone bigint;
  v_fc_from date;
begin
  if p_keep_days is null or p_keep_days<46 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 46: the convergence views read 45 days');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('forecast_latest','derived_forecast_latest')) then
    return jsonb_build_object('ok',false,'error','a signed frozen forecast dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_forecast_latest') is null then
    return jsonb_build_object('ok',false,'error','derived_forecast_latest is not installed here');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.derived_forecast_latest in share row exclusive mode;
  end if;
  -- freeze_forecast_latest rewrites every day from the forecast table's
  -- oldest: a pruned day it still holds would come back.
  if to_regclass('public.weather_forecasts') is not null then
    execute 'select min(for_date) from public.weather_forecasts' into v_fc_from;
  end if;
  select count(*),count(*) filter(where frozen_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_forecast_latest where for_date<v_before;
  if v_fc_from is not null and v_fc_from<v_before then
    return jsonb_build_object('ok',false,'error','weather_forecasts still holds days before the cutoff; freeze_forecast_latest would write them back',
                              'would_delete',v_doomed);
  end if;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  insert into public.derived_forecast_latest_days (city_key, for_date)
  select distinct l.city_key, l.for_date from public.derived_forecast_latest l where l.for_date<v_before
  on conflict (city_key, for_date) do nothing;
  delete from public.derived_forecast_latest f where f.for_date<v_before;
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed then
    raise exception 'prune_forecast_latest: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed frozen forecast; derived_forecast_latest_days keeps its days');
end $fn$;
revoke all on function public.prune_forecast_latest(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_forecast_latest(integer,boolean,date,bigint) to service_role;

-- backtest_readiness, as 20260929200000 left it, with one more place a day
-- before the forecast table's is found: the days derived_forecast_latest
-- held. Its answer is the same before and after a prune.
create or replace function public.backtest_readiness(
  p_start date,
  p_end   date,
  p_cities text[] default null
) returns jsonb
language plpgsql stable security definer
set search_path = public, pg_temp as $ad4$
declare
  v_markets     int;
  v_with_bands  int;
  v_with_obs    int;
  v_with_fc     int;
  v_with_book   int;
  v_days        int := greatest(1, (p_end - p_start) + 1);
  v_blocked     text;
  v_obs_held    date := coalesce((select case when min(valid_at) = date_trunc('day', min(valid_at))
                                              then min(valid_at)::date else min(valid_at)::date + 1 end
                                    from weather_observations), 'infinity'::date);
  v_fc_held     date := coalesce((select min(for_date) from weather_forecasts), 'infinity'::date);
begin
  if p_start is null or p_end is null or p_end < p_start then
    return jsonb_build_object('ok', false,
      'blocked_because', 'The end date is before the start date.');
  end if;

  with mk as (
    select m.market_id, m.city_key, m.resolution_date
      from markets m
     where m.resolution_date between p_start and p_end
       and (p_cities is null or cardinality(p_cities) = 0 or m.city_key = any(p_cities))
  ),
  scored as (
    select
      mk.*,
      exists (select 1 from bands b where b.market_id = mk.market_id)          as has_bands,
      (exists (select 1 from weather_observations o
                where o.city_key = mk.city_key
                  and o.valid_at::date = mk.resolution_date)
       or (mk.resolution_date < v_obs_held
           and exists (select 1 from derived_station_day_sources s
                        where s.city_key = mk.city_key
                          and s.obs_date = mk.resolution_date)))               as has_obs,
      (exists (select 1 from weather_forecasts f
                where f.city_key = mk.city_key
                  and f.for_date = mk.resolution_date)
       or (mk.resolution_date < v_fc_held
           and (exists (select 1 from derived_forecast_latest l
                         where l.city_key = mk.city_key
                           and l.for_date = mk.resolution_date)
                or exists (select 1 from derived_forecast_latest_days d
                            where d.city_key = mk.city_key
                              and d.for_date = mk.resolution_date))))         as has_fc,
      exists (select 1 from book_snapshots s
                join bands b2 on b2.band_id = s.band_id
               where b2.market_id = mk.market_id
                 and s.observed_at::date <= mk.resolution_date)                as has_book
    from mk
  )
  select count(*),
         count(*) filter (where has_bands),
         count(*) filter (where has_bands and has_obs),
         count(*) filter (where has_bands and has_obs and has_fc),
         count(*) filter (where has_bands and has_obs and has_fc and has_book)
    into v_markets, v_with_bands, v_with_obs, v_with_fc, v_with_book
    from scored;

  v_blocked := case
    when v_markets = 0
      then format('No market resolves between %s and %s%s. Pick a window the desk actually has markets for.',
                  p_start, p_end,
                  case when p_cities is null or cardinality(p_cities) = 0 then ''
                       else format(' in %s', array_to_string(p_cities, ', ')) end)
    when v_with_bands = 0
      then format('%s market(s) in the window and none of them has buckets. P0.2 writes markets and bands together, so this is a partial discovery run.', v_markets)
    when v_with_obs = 0
      then format('%s market-day(s) with buckets, none with an observation of what the day actually did. Without that a trade cannot be scored.', v_with_bands)
    when v_with_fc = 0
      then format('%s scoreable day(s), none with a forecast on record. There is nothing for a strategy to have acted on.', v_with_obs)
    when v_with_book = 0
      then format('%s day(s) have a forecast and an outcome, none has a book snapshot. Every entry price the simulation pays comes from that book, so it would take no trades. The book archive starts the day P0.3 first ran.', v_with_fc)
    else null
  end;

  return jsonb_build_object(
    'ok',              v_blocked is null,
    'days',            v_days,
    'markets',         v_markets,
    'with_bands',      v_with_bands,
    'with_observation', v_with_obs,
    'with_forecast',   v_with_fc,
    'simulatable',     v_with_book,
    'blocked_because', v_blocked,
    'summary',
      case when v_blocked is not null then v_blocked
           else format('%s of %s market-day(s) in this window have everything the simulation needs. That is what it will evaluate.',
                       v_with_book, v_markets) end
  );
end;
$ad4$;

comment on function public.backtest_readiness(date, date, text[]) is
  'Counts, for the exact window about to be queued, how many market-days have buckets, an observation, a forecast and a book snapshot - and returns the first thing that would make the run come back empty. Called as the dates change so the answer arrives before the run, not after it.';

grant execute on function public.backtest_readiness(date, date, text[]) to anon, authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 4. derived_forecast_skill
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.derived_forecast_skill') is null then return; end if;
  execute $view$create or replace view public.v_prunable_forecast_skill
with (security_invoker=true) as
select jsonb_build_array(f.city_key,
         to_char(f.computed_at at time zone 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US'),f.lead_days)::text as forecast_skill_key,
       f.city_key,f.computed_at,f.lead_days,f.n_days,f.mae_c,f.bias_c,f.p90_abs_err_c,
       f.mae_bands,f.pct_within_one_band,f.band_width_c,f.evidence_scope
from public.derived_forecast_skill f
where exists(select 1 from public.derived_forecast_skill n
  where n.city_key=f.city_key and n.lead_days=f.lead_days
    and n.evidence_scope is not distinct from f.evidence_scope
    and n.computed_at>f.computed_at)$view$;
  execute $c$comment on view public.v_prunable_forecast_skill is
  'Superseded forecast skill measurements only; the newest per city, lead and evidence scope always stays. The caller cuts on computed_at (14 days at least: signal_engine reads 14). What the archive exports and prune_forecast_skill deletes; the backtest reads the older rows from the private archive (scripts/skill_history.py). Service role only.'$c$;
  revoke all on public.v_prunable_forecast_skill from public,anon,authenticated;
  grant select on public.v_prunable_forecast_skill to service_role;
end $migration$;

create or replace function public.prune_forecast_skill(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_gone bigint;
  v_latest jsonb; v_after jsonb;
begin
  if p_keep_days is null or p_keep_days<14 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 14: signal_engine reads 14 days');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('forecast_skill','derived_forecast_skill')) then
    return jsonb_build_object('ok',false,'error','a signed forecast skill dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_forecast_skill') is null then
    return jsonb_build_object('ok',false,'error','derived_forecast_skill is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),
                    now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.derived_forecast_skill in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where computed_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_forecast_skill where computed_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  select jsonb_agg(to_jsonb(s) order by city_key,lead_days,evidence_scope nulls first)
    into v_latest from (
      select distinct on(city_key,lead_days,evidence_scope) *
      from public.derived_forecast_skill
      order by city_key,lead_days,evidence_scope,computed_at desc
    ) s;
  delete from public.derived_forecast_skill f
  using public.v_prunable_forecast_skill p
  where f.city_key=p.city_key and f.lead_days=p.lead_days
    and f.computed_at=p.computed_at and p.computed_at<v_before;
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed then
    raise exception 'prune_forecast_skill: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  select jsonb_agg(to_jsonb(s) order by city_key,lead_days,evidence_scope nulls first)
    into v_after from (
      select distinct on(city_key,lead_days,evidence_scope) *
      from public.derived_forecast_skill
      order by city_key,lead_days,evidence_scope,computed_at desc
    ) s;
  if v_latest is distinct from v_after then
    raise exception 'prune_forecast_skill: the newest rows changed; rollback';
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed measurement');
end $fn$;
revoke all on function public.prune_forecast_skill(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_forecast_skill(integer,boolean,timestamptz,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 5. Routine autovacuum, a reclaim receipt and an SLA for each, no rewrite
-- ---------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array['derived_band_day_volume','weather_resolution_attempts',
                           'derived_forecast_latest','derived_forecast_skill'] loop
    if to_regclass('public.'||t) is not null then
      execute format('alter table public.%I set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, autovacuum_analyze_threshold=500)',t);
    end if;
  end loop;
end $$;

create or replace function public.request_reclaim(p_table text)
returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $$
declare
  v_allowed constant text[] := array[
    'research_captures','paper_resolution_evidence','book_snapshots','edges',
    'weather_observations','weather_forecasts','trades_observed','decisions',
    'paper_book_evidence','weather_forecast_features','signals',
    'weather_forecast_models','band_probabilities','derived_city_correlation',
    'derived_model_forecast','live_capture','derived_forecast_skill_model',
    'ingest_log','variant_shadow_checkpoints','prediction_checkpoints',
    's10_shadow_checkpoints','derived_band_day_volume','weather_resolution_attempts',
    'derived_forecast_latest','derived_forecast_skill'];
begin
  if p_table is null or not(p_table=any(v_allowed)) then
    raise exception 'request_reclaim: % is not a table the archive prunes',p_table using errcode='22023';
  end if;
  perform public.log_ingest('request_reclaim','ok',0,
    jsonb_build_object('table',p_table,'mode','autovacuum','completed',false));
  return jsonb_build_object('ok',true,'table',p_table,'mode','autovacuum','completed',false);
end $$;
comment on function public.request_reclaim(text) is
  'Acknowledges ordinary autovacuum maintenance after archive pruning. Does not schedule a full rewrite or claim completed space reclamation.';
revoke all on function public.request_reclaim(text) from public, anon, authenticated;
grant execute on function public.request_reclaim(text) to service_role;

insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
  ('archive_band_day_volume', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
  ('archive_resolution_attempts', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
  ('archive_forecast_latest', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock'),
  ('archive_forecast_skill', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;
