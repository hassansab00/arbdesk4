-- ===========================================================================
-- ad4_42_backtest.sql - SAY WHETHER A BACKTEST CAN WORK BEFORE IT IS RUN.
--
-- WHAT WAS WRONG
-- --------------
-- Queueing a backtest was free and told you nothing. You picked a window,
-- pressed Queue, went to GitHub, pressed Run, waited, and got back either
-- "0 trades" or a failure - and neither told you the actual reason, which is
-- almost always the same one: THE WINDOW HAS NO DATA IN IT.
--
-- scripts/backtest/runner.py needs four things to exist for a city-day before
-- it can simulate it, and it skips silently when any is missing:
--
--   a market with bands on that date        (else there is nothing to price)
--   an observation of what the day did      (else the trade cannot be scored)
--   a forecast made before the entry point  (else there is nothing to trade on)
--   a book snapshot at or before that point (else there is no price to pay)
--
-- Book depth history is the binding one and always will be: Polymarket
-- publishes no depth history, so the desk's own book archive starts the day
-- P0.3 was first run. Forecast accuracy can be backtested over years; strategy
-- profitability cannot be backtested earlier than that date, and no amount of
-- picking a longer window changes it.
--
-- WHAT THIS ADDS
-- --------------
-- backtest_readiness(start, end, cities) - counts each of the four, per the
-- exact window about to be queued, and returns the first thing that would
-- make the run empty. The page calls it as the dates change, so the answer
-- arrives before the run rather than twenty minutes after it.
--
-- v_backtest_window - the widest window that could possibly work, so the
-- form can default to something that returns trades instead of to a date
-- somebody typed once.
--
-- RUN ORDER: after ad4_00_preflight.sql. Re-runnable. Creates a function and
-- a view; writes nothing.
-- ===========================================================================

drop view if exists v_backtest_window cascade;

-- --------------------------------------------------------------------------
-- 1. The widest window with any chance of producing trades.
--
--    Bounded by the book archive, because that is the one input with no
--    history before this desk started collecting it.
-- --------------------------------------------------------------------------
create view v_backtest_window as
-- NO FULL COUNTS. This counted every row of book_snapshots (192,000) and
-- weather_observations (146,000) to draw one line of text on the Backtest
-- page: 3.8 s cold on 22 Sep, and nothing on the page needs the exact number.
-- The dates are exact - min() and max() are one index probe each - and
-- emptiness is decided from them, which is exact too, because observed_at,
-- valid_at and resolution_date are all NOT NULL. The counts follow the rule
-- ad4_39 and ad4_51 use everywhere else: exact up to 5,000 rows, the planner's
-- estimate above it, with *_estimated saying which (appended at the end so
-- `create or replace` can extend a live view).
with b as (
  select (select min(observed_at) from book_snapshots)::date as book_from,
         (select max(observed_at) from book_snapshots)::date as book_to,
         (select case when coalesce(c.reltuples, -1) > 5000
                      then greatest(c.reltuples, 0)::bigint
                      else (select count(*) from book_snapshots) end
            from pg_class c where c.oid = 'public.book_snapshots'::regclass)::bigint as n_books,
         (select coalesce(c.reltuples, -1) > 5000
            from pg_class c where c.oid = 'public.book_snapshots'::regclass) as n_books_estimated
),
-- THE STATION'S DAYS PAST THE READINGS' KEEP (plan v2 P1.6 phase 2, step 5).
-- The readings keep about 30 days; derived_station_day_sources (ad4_29) keeps
-- every day they held, with its first reading. Observations begin on the UTC
-- date of the first reading either holds - the date this always gave. The
-- count stays the table's rows.
o as (
  select (least((select min(valid_at) from weather_observations),
                (select min(first_reading_at) from derived_station_day_sources)))::date as obs_from,
         (select max(valid_at) from weather_observations)::date as obs_to,
         (select case when coalesce(c.reltuples, -1) > 5000
                      then greatest(c.reltuples, 0)::bigint
                      else (select count(*) from weather_observations) end
            from pg_class c where c.oid = 'public.weather_observations'::regclass)::bigint as n_obs,
         (select coalesce(c.reltuples, -1) > 5000
            from pg_class c where c.oid = 'public.weather_observations'::regclass) as n_obs_estimated
),
m as (
  select min(resolution_date) as mkt_from, max(resolution_date) as mkt_to,
         count(*)::bigint as n_markets
    from markets
)
select
  b.book_from, b.book_to, b.n_books,
  o.obs_from,  o.obs_to,  o.n_obs,
  m.mkt_from,  m.mkt_to,  m.n_markets,
  greatest(b.book_from, o.obs_from, m.mkt_from)          as usable_from,
  least(coalesce(b.book_to, current_date),
        coalesce(o.obs_to, current_date),
        coalesce(m.mkt_to, current_date))                as usable_to,
  case
    when b.book_from is null
      then 'No book snapshots at all. Strategy profitability cannot be backtested until P0.3 has run - Polymarket publishes no depth history, so the archive starts the day you first collected it.'
    when m.n_markets = 0
      then 'No markets on record, so there is nothing to backtest against. P0.2 fills them.'
    when o.obs_from is null
      then 'No observations on record, so no day can be scored. P1.2 or the Observations action fills them.'
    when greatest(b.book_from, o.obs_from, m.mkt_from)
       > least(b.book_to, o.obs_to, m.mkt_to)
      then 'The market, observation and book archives do not overlap on a single day yet.'
    else null
  end                                                    as blocked_because,
  b.n_books_estimated,
  o.n_obs_estimated
from b, o, m;

comment on view v_backtest_window is
  'The widest date range that could produce trades, and the first reason it could not. Bounded by the book archive: Polymarket publishes no depth history, so strategy profitability cannot be tested earlier than the day P0.3 first ran.';


-- --------------------------------------------------------------------------
-- 2. Readiness for THE window about to be queued.
--
--    A function rather than a view because the window is an argument, and a
--    view would mean the browser fetching every city-day to count them.
--
--    Every count below is the same condition runner.py uses to decide whether
--    to skip a city-day, so a green answer here means the run will do work -
--    not that it will be profitable, which is what the run is for.
-- --------------------------------------------------------------------------
create or replace function backtest_readiness(
  p_start date,
  p_end   date,
  p_cities text[] default null
) returns jsonb
language plpgsql stable security definer
-- Pinned as it is live (29 Sep); a plain CREATE OR REPLACE would drop it.
set search_path = public, pg_temp as $ad4$
declare
  v_markets     int;
  v_with_bands  int;
  v_with_obs    int;
  v_with_fc     int;
  v_with_book   int;
  v_days        int := greatest(1, (p_end - p_start) + 1);
  v_blocked     text;
  -- The first days the weather tables hold whole (plan v2 P1.6 phase 2,
  -- step 5): a day from them on is counted from the tables, as it always
  -- was; a day before them also from what the caches kept of it. The
  -- readings are cut at an instant, so the UTC day it falls in is part-held:
  -- Panama City's one reading on 30 Aug is at 00:00Z, and a cut at 14:00Z
  -- would have lost the day.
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
      -- The readings for the days they hold; the station's cached day
      -- (ad4_29) and the frozen forecasts (ad4_31) for the days before
      -- (plan v2 P1.6 phase 2, step 5).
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
           and exists (select 1 from derived_forecast_latest l
                        where l.city_key = mk.city_key
                          and l.for_date = mk.resolution_date)))               as has_fc,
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

  -- THE FIRST THING THAT WOULD MAKE IT EMPTY, in the order runner.py hits it.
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

comment on function backtest_readiness(date, date, text[]) is
  'Counts, for the exact window about to be queued, how many market-days have buckets, an observation, a forecast and a book snapshot - and returns the first thing that would make the run come back empty. Called as the dates change so the answer arrives before the run, not after it.';


-- --------------------------------------------------------------------------
-- 3. Grants. The readiness check is read-only and the form needs it on every
--    keystroke, so anon may call it.
-- --------------------------------------------------------------------------
do $ad4$
declare r text;
begin
  foreach r in array array['anon', 'authenticated', 'service_role'] loop
    if exists (select 1 from pg_roles where rolname = r) then
      execute format('grant select on v_backtest_window to %I', r);
      execute format('grant execute on function backtest_readiness(date, date, text[]) to %I', r);
    end if;
  end loop;
end
$ad4$;

do $ad4$
declare v record;
begin
  select * into v from v_backtest_window;
  if v.blocked_because is not null then
    raise notice 'ad4_42: backtesting is not possible yet - %', v.blocked_because;
  else
    raise notice 'ad4_42: usable backtest window is % to % (% book snapshot(s), % market(s))',
      v.usable_from, v.usable_to, v.n_books, v.n_markets;
  end if;
end
$ad4$;
