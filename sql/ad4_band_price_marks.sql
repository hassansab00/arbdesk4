-- A BANKED BAND'S PRICES LEAVE THROUGH THE VERIFIED ARCHIVE; THE MARKS THE
-- WHOLE-HISTORY READERS USE STAY, FROZEN IN TWO COMPACT TABLES (26 Dec;
-- Hassan, 15 Dec: "Supabase keeps recent data only, full history in the
-- private archive, the platform reads history from the archive"; 18 Dec: all
-- history out of Supabase before 28 Dec, no shorter keep that loses history).
--
-- band_probabilities was 46.7 MiB on the 21 Dec storage receipt. Its archive
-- dataset (scripts/archive_observations.py:1024-1064, 'probabilities', keep 3
-- days) takes only what v_prunable_band_probabilities offers
-- (20260929140000:29-67, restated in sql/ad4_96:69-107), and that view never
-- offers, for any band, ever:
--   * the band's newest row;
--   * the newest row computed before the city's local day began;
--   * the newest row computed by 18:00 local on the eve;
--   * the row fact_band_outcome.priced_at names;
--   * every row at the city-day's newest "published" instant (sigma_c > 0,
--     forecast_sigma_c > 0, forecast_max_c set), a whole ladder;
--   * a row an edge cites (edges.prob_id, a foreign key with no ON DELETE).
-- So every band ever priced keeps several rows in Postgres for ever
-- (20261221100000:53-56 left the table alone for this reason).
--
-- THE READERS, read one by one (grep of sql/, supabase/migrations, scripts/,
-- tools/, web/ and n8n/ for band_probabilities and for every view that reads
-- it; the pg_depend list of tools/p16_band_probabilities_proof.py:31-41):
--
--   the newest row of a band
--     v_latest_prob (20260913090000:12-18: bp.*, every column) -> signal_engine
--       (scripts/signal_engine.py:197), edge_engine (scripts/edge_engine.py:439),
--       calc_recommendation's legs and build_morning_brief's regimes over every
--       band ever priced (sql/ad4_rpc.sql:377, 428, 747);
--     v_prediction_ladder_bands (20260927170000:69-127, markets of the last 45
--       days), v_city_day_readiness, v_city_day_execution_readiness
--       (20260923010000:24, 224); scripts/databank.py:406-411 (the newest row
--       of a band not banked yet, late proofs too: _late_proof_markets,
--       scripts/databank.py:246-268), which is also what fact_band_outcome.
--       priced_at names.
--     NOT SERVED FROM A MARK: v_latest_prob is every column of the row, so a
--     compact copy would be the row itself. The newest row of every band
--     STAYS in band_probabilities, as before. Nothing below changes that.
--   the newest before the local day (pre-day mark)
--     v_calibration_evidence (20260926100000:30-52: raw_prob, computed_at)
--       -> scripts/calibration.py:360;
--     v_city_hit_history_live (20260930004500:41-213: coalesce(calibrated,
--       raw), forecast_max_c, sigma_c, confidence, regime_label, computed_at,
--       centre_c) -> mv_city_hit_history (refresh_page_cache,
--       20261016174555:18) -> v_city_hit_history, v_prediction_hindsight.
--   the newest by 18:00 local on the eve (eve mark)
--     v_hit_ladders (20260929220000:124-155 = sql/ad4_88:39-70:
--       coalesce(calibrated, raw)) -> scripts/hit_tournament.py:422, and
--       v_hit_forecasts_live (which reads only its city-days and cutoffs).
--   the row fact_band_outcome.priced_at names (priced mark)
--     v_probability_reliability (sql/ad4_75:60-144: raw_prob of EVERY row at
--       priced_at - a join, so two rows of one band at one instant count
--       twice) -> web/app/opportunities/page.tsx:125 (the anon key).
--   the city-day's newest published instant (city-day mark)
--     v_trajectory_evidence (20260929160000:61-210 = sql/ad4_86:100-249:
--       forecast_max_c - coalesce(bias_applied_c, 0) and forecast_sigma_c of
--       ANY row at that instant - distinct on with no tie-break)
--       -> scripts/trajectory.py:308.
--   other readers, unchanged: the analytics page (web/app/analytics/page.tsx:
--     552, open markets), variant_shadow.py:238, capture_day_max_day_ahead
--     (20261030170828:51-76) and temperature_references (sql/
--     ad4_temperature_forward.sql:135-171): the pricing being made now;
--     record_model_versions (20261004210000:211-214): the last 36 hours;
--     station_width_score.py:312 reads the database and, below the prune's
--     cut, the archive's committed files (archived_prices, :245-275), which
--     hold every row this lets go; data_integrity.py, the web's proprietary
--     export and v_data_freshness read whatever Postgres holds, as before.
--
-- WHAT CHANGES
-- 1. derived_band_price_marks: one row per banked band (fact_band_outcome
--    holds it; append-only, so late banking just freezes later), written once
--    its local day began more than six hours ago, then never rewritten: the
--    pre-day row (prob_id, computed_at, raw and calibrated prob,
--    forecast_max_c, sigma_c, confidence, regime_label, centre_c), the eve row
--    (prob_id, computed_at, raw and calibrated prob), and every row at
--    priced_at (their raw_prob, in prob_id order, as an array: the reliability
--    view counts each one). Each cutoff is stored with it (day_starts_at,
--    eve_at), computed from the fact's own city and date as the readers do.
--    ONCE A BAND HAS A MARK, EVERY READER TAKES IT BY band_id, at the cutoff
--    that held when it was frozen, not only when today's cutoff equals the
--    stored one. A cutoff comes from cities.timezone, which can be set or
--    corrected later (sql/ad4_55_city_coordinates.sql once set Hong Kong's
--    after it was NULL); a reader that matched on the cutoff would then fall
--    back to rows the prune took, and the band would drop out of the history.
--    While a city's timezone is unchanged the stored cutoff is the reader's,
--    so the answer is the same. A band is due only where its city's timezone
--    is set: v_hit_ladders reads a NULL timezone as a NULL cutoff (no price),
--    the others as UTC, so a mark frozen at UTC would answer for a cutoff no
--    reader took; such a band keeps its rows until the timezone is set.
-- 2. derived_city_day_price: per (city, market date), the newest published
--    instant, and the centre and forecast width the trajectory reads there.
--    Frozen once the date is two days past, and only when every published
--    row at that instant agrees on both numbers: where they differ the old
--    view returns any one of them, so there is nothing exact to freeze, and
--    that city-day keeps its rows.
-- 3. freeze_band_price_marks() writes both from the rows as they stand. It is
--    called by prune_band_probabilities inside its own transaction, after the
--    lock and the count and before the delete, so no mark is ever written
--    from rows the prune has already taken; the archive also calls it once
--    before its export (scripts/archive_observations.py, freeze_rpc), which
--    changes nothing the view offers and leaves the prune less to copy.
-- 4. v_prunable_band_probabilities: the same rules, except that a band whose
--    marks are frozen or due to be frozen (v_band_price_marks_due) no longer
--    holds its pre-day, eve and priced rows, and a city-day whose mark is
--    frozen or due (v_city_day_price_due) no longer holds its published
--    ladder. The newest row of every band and a row an edge cites still stay.
--    "Due" does not depend on the marks tables, so the export (which reads
--    the view before the prune freezes anything) and the prune count the same
--    rows. The mirror copies band_probabilities by computed_at
--    (scripts/mirror_to_repo.py:100), so every row is already in the
--    repository, and the prune still refuses a row computed since yesterday's
--    UTC midnight.
-- 5. prune_band_probabilities: unchanged guards (the three-day floor, the
--    verified count, the mirror, the lock, the rollback on a different
--    delete); a committed prune freezes the marks first and refuses, rolling
--    the freeze back, if any due band or city-day is left without its mark.
-- 6. The five readers read the mark first (a band's by band_id, whatever its
--    city's timezone is now) and band_probabilities for the rest (a band or
--    city-day not frozen yet), returning the same rows as before.
--    Each replaced view keeps its columns and its options (reloptions are read
--    and set again: create or replace view drops them).
--
-- PROVEN in PGlite (tests/database/band-price-marks.cjs): on a fixture with
-- banked and unbanked bands, six city-days, two cities and one without a
-- timezone, ties in computed_at at the eve, the pre-day instant, priced_at
-- and the published instant, a city-day whose published rows disagree, an
-- edge-cited row and a late-banked band, each replaced view returns exactly
-- the old view's rows (EXCEPT ALL both ways) before the freeze, after it, and
-- after the prune against the old view's rows taken before it. On the
-- disagreeing city-day v_trajectory_evidence's answer was and is any one of
-- the rows at the instant; nothing of it is frozen or offered. After the
-- prune a city's timezone is changed: the readers still return the frozen
-- history (only the cutoff columns they compute from today's timezone move).
-- The city without a timezone is not frozen until one is set, and is then
-- frozen at it, by the service role through the freeze alone: the service
-- role may read the marks and not write them.
-- tools/band_price_marks_proof.py writes the same proof for the live
-- database (REPEATABLE READ, temp copies, nothing written); NOT run there.
-- NOT measured: how many rows or bytes this frees on the live database.
--
-- Idempotent and re-runnable. A database without band_probabilities, bands,
-- markets, cities, edges or fact_band_outcome leaves everything but the two
-- tables out; each reader is replaced only where it exists.

-- ---------------------------------------------------------------------------
-- 1. The marks
-- ---------------------------------------------------------------------------
create table if not exists public.derived_band_price_marks (
  band_id             uuid        primary key,
  city_key            text        not null,
  for_date            date        not null,
  day_starts_at       timestamptz not null,
  eve_at              timestamptz not null,
  pre_prob_id         bigint,
  pre_computed_at     timestamptz,
  pre_raw_prob        numeric,
  pre_calibrated_prob numeric,
  pre_forecast_max_c  numeric,
  pre_sigma_c         numeric,
  pre_confidence      numeric,
  pre_regime_label    text,
  pre_centre_c        numeric,
  eve_prob_id         bigint,
  eve_computed_at     timestamptz,
  eve_raw_prob        numeric,
  eve_calibrated_prob numeric,
  priced_at           timestamptz,
  priced_rows         integer     not null,
  priced_raw_probs    numeric[]   not null,
  frozen_at           timestamptz not null default now()
);
comment on table public.derived_band_price_marks is
  'Per banked band (fact_band_outcome): the band_probabilities rows its whole-history readers take, frozen by freeze_band_price_marks once the local day began: the newest before the local day (pre_*, v_calibration_evidence and v_city_hit_history_live), the newest by 18:00 local on the eve (eve_*, v_hit_ladders) and the raw_prob of every row at fact_band_outcome.priced_at (v_probability_reliability), with the cutoffs they were taken at. The readers take a band''s mark by band_id, so a later change to its city''s timezone does not lose it. A null pre_prob_id or eve_prob_id means no row existed. Append-only, never pruned (sql/ad4_band_price_marks.sql).';

create table if not exists public.derived_city_day_price (
  city_key         text        not null,
  for_date         date        not null,
  published_at     timestamptz not null,
  centre_c         numeric     not null,
  forecast_sigma_c numeric     not null,
  n_rows           integer     not null,
  frozen_at        timestamptz not null default now(),
  primary key (city_key, for_date)
);
comment on table public.derived_city_day_price is
  'Per city and market date: the newest instant a published price was made (sigma_c > 0, forecast_sigma_c > 0, forecast_max_c set), with forecast_max_c - coalesce(bias_applied_c, 0) and forecast_sigma_c, on which every row at that instant agreed (n_rows of them). What v_trajectory_evidence reads once frozen by freeze_band_price_marks. Append-only, never pruned (sql/ad4_band_price_marks.sql).';

do $guard$
begin
  if to_regprocedure('arbdesk_private.immutable_record()') is null then
    return;
  end if;
  drop trigger if exists derived_band_price_marks_immutable on public.derived_band_price_marks;
  create trigger derived_band_price_marks_immutable before update or delete on public.derived_band_price_marks
    for each row execute function arbdesk_private.immutable_record();
  drop trigger if exists derived_band_price_marks_no_truncate on public.derived_band_price_marks;
  create trigger derived_band_price_marks_no_truncate before truncate on public.derived_band_price_marks
    for each statement execute function arbdesk_private.immutable_record();
  drop trigger if exists derived_city_day_price_immutable on public.derived_city_day_price;
  create trigger derived_city_day_price_immutable before update or delete on public.derived_city_day_price
    for each row execute function arbdesk_private.immutable_record();
  drop trigger if exists derived_city_day_price_no_truncate on public.derived_city_day_price;
  create trigger derived_city_day_price_no_truncate before truncate on public.derived_city_day_price
    for each statement execute function arbdesk_private.immutable_record();
end $guard$;

-- Read as band_probabilities is (sql/ad4_rls.sql:29-48: an anon read policy):
-- v_probability_reliability is read by the browser with the anon key, and a
-- reader that becomes security_invoker must not return nothing. Written only
-- by freeze_band_price_marks (SECURITY DEFINER, owned by the migration's
-- role): Supabase's default privileges give service_role (and anon and
-- authenticated) every privilege on a new table, and the immutable triggers
-- stop only an update, a delete or a truncate, so every write privilege is
-- taken back here, service_role's included; an insert by any of them is
-- refused, and only the freeze writes.
alter table public.derived_band_price_marks enable row level security;
alter table public.derived_city_day_price enable row level security;
drop policy if exists anon_read on public.derived_band_price_marks;
create policy anon_read on public.derived_band_price_marks for select to anon, authenticated using (true);
drop policy if exists anon_read on public.derived_city_day_price;
create policy anon_read on public.derived_city_day_price for select to anon, authenticated using (true);
revoke all on public.derived_band_price_marks, public.derived_city_day_price from public, anon, authenticated, service_role;
grant select on public.derived_band_price_marks, public.derived_city_day_price to anon, authenticated, service_role;

do $migration$
begin
  if to_regclass('public.band_probabilities') is null or to_regclass('public.bands') is null
     or to_regclass('public.markets') is null or to_regclass('public.cities') is null
     or to_regclass('public.edges') is null or to_regclass('public.fact_band_outcome') is null then
    raise notice 'band price marks: a table it reads is not installed here; only the marks tables were made';
    return;
  end if;

  -- -------------------------------------------------------------------------
  -- 2. What is due to be frozen. Neither reads the marks tables, so the
  --    export and the prune, minutes apart, count the same rows.
  -- -------------------------------------------------------------------------
  -- A banked band whose local day began more than six hours ago: its pre-day
  -- and eve cutoffs have passed and fact_band_outcome (append-only) holds its
  -- priced_at. The cutoffs from the fact's own city and date, as each reader
  -- computes them.
  execute $view$create or replace view public.v_band_price_marks_due
with (security_invoker = true) as
select f.band_id, f.city_key, f.for_date, f.priced_at,
       (f.for_date::timestamp at time zone c.timezone) as day_starts_at,
       (((f.for_date - 1)::timestamp + interval '18 hours') at time zone c.timezone) as eve_at
  from public.fact_band_outcome f
  join public.cities c on c.city_key = f.city_key
 where f.city_key is not null
   -- A city with no timezone yet: v_hit_ladders has no cutoff for it, the
   -- others read UTC. Its bands keep their rows until it has one.
   and c.timezone is not null
   and (f.for_date::timestamp at time zone c.timezone) < now() - interval '6 hours'$view$;
  execute $c$comment on view public.v_band_price_marks_due is
  'Banked bands (fact_band_outcome) of a city with a timezone whose local day began more than six hours ago, with the pre-day and eve cutoffs from the fact''s city and date: what freeze_band_price_marks freezes and what lets v_prunable_band_probabilities offer the band''s pre-day, eve and priced rows. Service role only.'$c$;
  revoke all on public.v_band_price_marks_due from public, anon, authenticated;
  grant select on public.v_band_price_marks_due to service_role;

  -- Each city-day's newest published instant, with how many rows sit there
  -- and how many distinct centres and widths they carry.
  execute $view$create or replace view public.v_city_day_price_live
with (security_invoker = true) as
with pub as (
  select m.city_key, m.resolution_date as for_date, bp.computed_at,
         bp.forecast_max_c - coalesce(bp.bias_applied_c, 0) as centre_c,
         bp.forecast_sigma_c
    from public.band_probabilities bp
    join public.bands b   on b.band_id = bp.band_id
    join public.markets m on m.market_id = b.market_id
   where bp.sigma_c is not null and bp.sigma_c > 0
     and bp.forecast_sigma_c is not null and bp.forecast_sigma_c > 0
     and bp.forecast_max_c is not null
),
newest as (
  select city_key, for_date, max(computed_at) as published_at
    from pub
   group by city_key, for_date
)
select n.city_key, n.for_date, n.published_at,
       min(p.centre_c)                    as centre_c,
       min(p.forecast_sigma_c)            as forecast_sigma_c,
       count(*)::int                      as n_rows,
       count(distinct p.centre_c)::int    as n_centres,
       count(distinct p.forecast_sigma_c)::int as n_widths
  from newest n
  join pub p on p.city_key = n.city_key and p.for_date = n.for_date and p.computed_at = n.published_at
 group by n.city_key, n.for_date, n.published_at$view$;
  execute $c$comment on view public.v_city_day_price_live is
  'Per city and market date, from band_probabilities as it stands: the newest published instant (what v_trajectory_evidence reads), the centre and forecast width there, and how many distinct ones the rows at that instant carry. Service role only.'$c$;
  revoke all on public.v_city_day_price_live from public, anon, authenticated;
  grant select on public.v_city_day_price_live to service_role;

  -- Two days past its date, and one centre and one width at the instant.
  execute $view$create or replace view public.v_city_day_price_due
with (security_invoker = true) as
select l.city_key, l.for_date, l.published_at, l.centre_c, l.forecast_sigma_c, l.n_rows
  from public.v_city_day_price_live l
 where l.for_date < current_date - 1
   and l.n_centres = 1
   and l.n_widths = 1$view$;
  execute $c$comment on view public.v_city_day_price_due is
  'City-days whose date is two days past and whose newest published rows all carry one centre and one forecast width: what freeze_band_price_marks freezes and what lets v_prunable_band_probabilities offer the published ladder. Service role only.'$c$;
  revoke all on public.v_city_day_price_due from public, anon, authenticated;
  grant select on public.v_city_day_price_due to service_role;

  -- -------------------------------------------------------------------------
  -- 3. What the archive exports and the prune deletes
  -- -------------------------------------------------------------------------
  execute $view$create or replace view public.v_prunable_band_probabilities
with (security_invoker = true) as
with priced as (
  select bp.prob_id, bp.band_id, bp.computed_at, m.city_key, m.resolution_date,
         coalesce(bp.sigma_c > 0 and bp.forecast_sigma_c > 0 and bp.forecast_max_c is not null,
                  false) as published,
         (m.resolution_date::timestamp at time zone coalesce(c.timezone, 'UTC')) as day_starts_at,
         (((m.resolution_date - 1)::timestamp + interval '18 hours')
            at time zone coalesce(c.timezone, 'UTC')) as eve_at
    from public.band_probabilities bp
    join public.bands b on b.band_id = bp.band_id
    join public.markets m on m.market_id = b.market_id
    left join public.cities c on c.city_key = m.city_key
),
ranked as (
  select pr.*,
         -- Each reader's own order: computed_at, then prob_id, newest first.
         row_number() over (partition by pr.band_id
                            order by pr.computed_at desc, pr.prob_id desc) as newest,
         row_number() over (partition by pr.band_id, pr.computed_at < pr.day_starts_at
                            order by pr.computed_at desc, pr.prob_id desc) as newest_before_day,
         row_number() over (partition by pr.band_id, pr.computed_at <= pr.eve_at
                            order by pr.computed_at desc, pr.prob_id desc) as newest_by_eve,
         -- v_trajectory_evidence takes any row at the city-day's newest
         -- published instant (no tie-break), so every row at it stays.
         max(pr.computed_at) filter (where pr.published)
           over (partition by pr.city_key, pr.resolution_date) as city_day_published_at
    from priced pr
),
-- A band whose pre-day, eve and priced rows are frozen, or are frozen by the
-- prune before it deletes (sql/ad4_band_price_marks.sql).
band_marked as (
  select d.band_id from public.derived_band_price_marks d
  union
  select u.band_id from public.v_band_price_marks_due u
),
-- A city-day whose published ladder is frozen, or is frozen by the prune.
day_marked as (
  select d.city_key, d.for_date from public.derived_city_day_price d
  union
  select u.city_key, u.for_date from public.v_city_day_price_due u
)
select r.resolution_date, p.*
  from public.band_probabilities p
  join ranked r on r.prob_id = p.prob_id
  left join band_marked bm on bm.band_id = p.band_id
  left join day_marked dm on dm.city_key = r.city_key and dm.for_date = r.resolution_date
 where r.newest > 1
   and (bm.band_id is not null
        or (not (r.computed_at < r.day_starts_at and r.newest_before_day = 1)
            and not (r.computed_at <= r.eve_at and r.newest_by_eve = 1)
            and not exists (select 1 from public.fact_band_outcome f
                             where f.band_id = p.band_id and f.priced_at = p.computed_at)))
   and (dm.city_key is not null
        or not (r.published and r.computed_at = r.city_day_published_at))
   and not exists (select 1 from public.edges e where e.prob_id = p.prob_id)$view$;
  execute $c$comment on view public.v_prunable_band_probabilities is
  'band_probabilities rows no reader selects from the table: never the newest of their band nor one an edge cites; not the newest before the local day, the newest by 18:00 local on the eve or the row fact_band_outcome was priced at, unless the band''s marks are frozen or due (derived_band_price_marks, v_band_price_marks_due); not a row at the newest published instant of the city-day, unless its mark is frozen or due (derived_city_day_price, v_city_day_price_due). With the market''s resolution_date, which the caller cuts on. What the archive exports and prune_band_probabilities deletes. Service role only (sql/ad4_band_price_marks.sql).'$c$;
  revoke all on public.v_prunable_band_probabilities from public, anon, authenticated;
  grant select on public.v_prunable_band_probabilities to service_role;
end $migration$;

-- ---------------------------------------------------------------------------
-- 4. The freeze. Idempotent: a frozen mark is never rewritten. Created here,
--    outside the guard: a PL/pgSQL body is compiled when it is called.
-- ---------------------------------------------------------------------------
create or replace function public.freeze_band_price_marks()
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $body$
declare
  t0 timestamptz := clock_timestamp();
  v_bands int;
  v_days  int;
begin
  insert into public.derived_band_price_marks (
         band_id, city_key, for_date, day_starts_at, eve_at,
         pre_prob_id, pre_computed_at, pre_raw_prob, pre_calibrated_prob, pre_forecast_max_c,
         pre_sigma_c, pre_confidence, pre_regime_label, pre_centre_c,
         eve_prob_id, eve_computed_at, eve_raw_prob, eve_calibrated_prob,
         priced_at, priced_rows, priced_raw_probs)
  select u.band_id, u.city_key, u.for_date, u.day_starts_at, u.eve_at,
         pre.prob_id, pre.computed_at, pre.raw_prob, pre.calibrated_prob, pre.forecast_max_c,
         pre.sigma_c, pre.confidence, pre.regime_label, pre.centre_c,
         eve.prob_id, eve.computed_at, eve.raw_prob, eve.calibrated_prob,
         u.priced_at, pr.n, pr.raw_probs
    from public.v_band_price_marks_due u
    left join lateral (
      select bp.prob_id, bp.computed_at, bp.raw_prob, bp.calibrated_prob, bp.forecast_max_c,
             bp.sigma_c, bp.confidence, bp.regime_label, bp.centre_c
        from public.band_probabilities bp
       where bp.band_id = u.band_id
         and bp.computed_at < u.day_starts_at
       order by bp.computed_at desc, bp.prob_id desc
       limit 1) pre on true
    left join lateral (
      select bp.prob_id, bp.computed_at, bp.raw_prob, bp.calibrated_prob
        from public.band_probabilities bp
       where bp.band_id = u.band_id
         and bp.computed_at <= u.eve_at
       order by bp.computed_at desc, bp.prob_id desc
       limit 1) eve on true
    cross join lateral (
      select count(*)::int as n,
             coalesce(array_agg(bp.raw_prob order by bp.prob_id), '{}'::numeric[]) as raw_probs
        from public.band_probabilities bp
       where bp.band_id = u.band_id
         and bp.computed_at = u.priced_at) pr
   where not exists (select 1 from public.derived_band_price_marks d where d.band_id = u.band_id)
  on conflict (band_id) do nothing;
  get diagnostics v_bands = row_count;

  insert into public.derived_city_day_price (city_key, for_date, published_at, centre_c, forecast_sigma_c, n_rows)
  select u.city_key, u.for_date, u.published_at, u.centre_c, u.forecast_sigma_c, u.n_rows
    from public.v_city_day_price_due u
   where not exists (select 1 from public.derived_city_day_price d
                      where d.city_key = u.city_key and d.for_date = u.for_date)
  on conflict (city_key, for_date) do nothing;
  get diagnostics v_days = row_count;

  return jsonb_build_object(
    'ok', true, 'bands_frozen', v_bands, 'city_days_frozen', v_days,
    'bands_total', (select count(*) from public.derived_band_price_marks),
    'city_days_total', (select count(*) from public.derived_city_day_price),
    'ms', round(extract(epoch from (clock_timestamp() - t0)) * 1000));
end;
$body$;
comment on function public.freeze_band_price_marks() is
  'Copy, for every band v_band_price_marks_due lists and derived_band_price_marks does not hold, its pre-day, eve and priced rows of band_probabilities into derived_band_price_marks, and for every city-day v_city_day_price_due lists, its published centre and width into derived_city_day_price. A frozen mark is never rewritten. Called by prune_band_probabilities before it deletes (sql/ad4_band_price_marks.sql).';
revoke all on function public.freeze_band_price_marks() from public, anon, authenticated;
grant execute on function public.freeze_band_price_marks() to service_role;


-- ---------------------------------------------------------------------------
-- 5. The prune: the guards of 20261008190000:34-155, and the freeze first
-- ---------------------------------------------------------------------------
create or replace function public.prune_band_probabilities(
  p_keep_days     integer,
  p_dry_run       boolean default true,
  p_before        date    default null,
  p_expected_rows bigint  default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $function$
declare
  -- A cutoff may be older than the floor, never newer (plan v2 P1.1).
  v_before date := least(coalesce(p_before, current_date - p_keep_days), current_date - p_keep_days);
  -- Tonight's mirror exports every row computed since this instant, after
  -- the prune has run.
  v_unmirrored timestamptz := (date_trunc('day', now() at time zone 'UTC') - interval '1 day') at time zone 'UTC';
  v_doomed bigint;
  v_young  bigint;
  v_rows   bigint;
  v_bands  bigint;
  v_gone   bigint;
  v_freeze jsonb;
  v_unmarked bigint;
begin
  -- THREE DAYS (Fresh Supabase, Hassan 8 Oct). Every live reader takes the
  -- markets of yesterday on, the newest row of a band (never offered), or a
  -- mark: frozen into derived_band_price_marks and derived_city_day_price
  -- before the rows behind it go (26 Dec). station_width_score reads older
  -- prices from the archive's committed files (archived_prices).
  if p_keep_days < 3 then
    return jsonb_build_object(
      'ok', false,
      'error', 'keep_days must be at least 3 - live readers take the markets of yesterday on; older prices are read from the archive'
    );
  end if;

  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object(
      'ok', false,
      'error', 'p_expected_rows is required for a committed prune - it is the count '
               'read back from the committed archive file'
    );
  end if;

  -- A late price for an old band must become a count mismatch, not slip past
  -- the verified file.
  if not p_dry_run then
    lock table public.band_probabilities in share row exclusive mode;
  end if;

  select count(*), count(*) filter (where computed_at >= v_unmirrored)
    into v_doomed, v_young
    from public.v_prunable_band_probabilities where resolution_date < v_before;

  -- Never a row the mirror has not had yet, whatever the window.
  if v_young > 0 then
    return jsonb_build_object(
      'ok', false,
      'error', format('%s of the %s rows for markets dated before %s were computed since %s and are '
                      'not in the repo mirror yet - nothing deleted', v_young, v_doomed, v_before, v_unmirrored),
      'would_delete', v_doomed,
      'not_yet_mirrored', v_young
    );
  end if;

  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object(
      'ok', false,
      'error', format('archive row count mismatch: verified %s rows but prune would delete %s',
                      p_expected_rows, v_doomed),
      'expected_rows', p_expected_rows,
      'would_delete', v_doomed
    );
  end if;

  if v_doomed = 0 then
    return jsonb_build_object('ok', true, 'deleted', 0,
                              'note', format('no unread prices for markets dated before %s', v_before));
  end if;

  -- The number that says the guard works: bands still priced. Every band
  -- keeps its newest row, so it cannot change.
  select count(*), count(distinct band_id) into v_rows, v_bands from public.band_probabilities;

  if p_dry_run then
    return jsonb_build_object(
      'ok', true, 'dry_run', true,
      'would_delete', v_doomed,
      'rows_now', v_rows,
      'bands_priced', v_bands,
      'older_than', v_before,
      'expected_rows', p_expected_rows,
      'marks_to_freeze', jsonb_build_object(
        'bands', (select count(*) from public.v_band_price_marks_due u
                   where not exists (select 1 from public.derived_band_price_marks d where d.band_id = u.band_id)),
        'city_days', (select count(*) from public.v_city_day_price_due u
                       where not exists (select 1 from public.derived_city_day_price d
                                          where d.city_key = u.city_key and d.for_date = u.for_date))),
      'note', 'call again with p_dry_run => false to actually delete'
    );
  end if;

  -- THE MARKS FIRST, from the rows as they stand, in this transaction: a
  -- band or city-day the view lets go because it is due is frozen before any
  -- of its rows leave. A due one left without its mark rolls everything back.
  v_freeze := public.freeze_band_price_marks();
  select (select count(*) from public.v_band_price_marks_due u
           where not exists (select 1 from public.derived_band_price_marks d where d.band_id = u.band_id))
       + (select count(*) from public.v_city_day_price_due u
           where not exists (select 1 from public.derived_city_day_price d
                              where d.city_key = u.city_key and d.for_date = u.for_date))
    into v_unmarked;
  if v_unmarked > 0 then
    raise exception 'prune_band_probabilities: % due band(s) or city-day(s) have no frozen mark - rolled back, nothing frozen or deleted',
      v_unmarked;
  end if;

  delete from public.band_probabilities p
   where p.prob_id in (select v.prob_id from public.v_prunable_band_probabilities v
                        where v.resolution_date < v_before);
  -- The lock holds the table, not the facts and edges that mark a row: one
  -- written between the count and the delete changes the set. Then nothing
  -- is deleted, rather than something other than the verified file.
  get diagnostics v_gone = row_count;
  if v_gone <> v_doomed then
    raise exception 'prune_band_probabilities: counted % rows but the delete took % - rolled back, nothing deleted',
      v_doomed, v_gone;
  end if;

  return jsonb_build_object(
    'ok', true,
    'deleted', v_doomed,
    'rows_now', (select count(*) from public.band_probabilities),
    'bands_priced_before', v_bands,
    'bands_priced_after', (select count(distinct band_id) from public.band_probabilities),
    'older_than', v_before,
    'expected_rows', p_expected_rows,
    'marks', v_freeze,
    'table_now', pg_size_pretty(pg_total_relation_size('public.band_probabilities')),
    'note', 'request_reclaim returns the space the same night'
  );
end;
$function$;

-- SECURITY DEFINER and deletes rows: service_role only (plan v2 P1.1).
revoke execute on function public.prune_band_probabilities(integer, boolean, date, bigint) from public, anon, authenticated;
grant execute on function public.prune_band_probabilities(integer, boolean, date, bigint) to service_role;

comment on function public.prune_band_probabilities(integer, boolean, date, bigint) is
  'Delete the band_probabilities rows v_prunable_band_probabilities offers for markets dated before the cutoff (at least 3 days back), only when the caller''s count read back from the committed archive file matches exactly and none was computed since yesterday''s UTC midnight (the repo mirror copies those after the prune). A committed prune first freezes the marks (freeze_band_price_marks) and rolls back if a due band or city-day has none. Every band keeps its newest row, so the bands priced cannot change (sql/ad4_band_price_marks.sql).';

-- ---------------------------------------------------------------------------
-- 6. The readers: the mark first (a band's by band_id), band_probabilities
--    for the rest. Each one only where it exists, with its options
--    (reloptions) put back.
-- ---------------------------------------------------------------------------
-- v_calibration_evidence: 20260926100000:30-52, the pre-day row's raw_prob.
do $mig$
declare opts text[];
begin
  if to_regclass('public.v_calibration_evidence') is null
     or to_regclass('public.derived_band_price_marks') is null
     or to_regclass('public.band_probabilities') is null
     or to_regclass('public.v_verified_fact_band_outcome') is null
     or to_regclass('public.cities') is null then
    raise notice 'band price marks: v_calibration_evidence is not installed here; nothing to replace';
    return;
  end if;
  select c.reloptions into opts from pg_class c where c.oid = 'public.v_calibration_evidence'::regclass;
  execute $v$create or replace view public.v_calibration_evidence as
with l as (
  select f.band_id, f.city_key, f.for_date, f.settled_yes,
         (f.for_date::timestamp at time zone coalesce(c.timezone, 'UTC')) as day_starts_at
    from public.v_verified_fact_band_outcome f
    left join public.cities c on c.city_key = f.city_key
)
select l.band_id,
       l.city_key,
       l.for_date,
       p.raw_prob        as prob,
       p.computed_at     as priced_at,
       l.day_starts_at,
       l.settled_yes
  from l
  -- The pre-day mark, by band: frozen at the cutoff that held then, whatever
  -- the city's timezone is now (derived_band_price_marks), else the table
  -- itself (sql/ad4_band_price_marks.sql).
  left join public.derived_band_price_marks k
         on k.band_id = l.band_id
  join lateral (
    select k.pre_raw_prob as raw_prob, k.pre_computed_at as computed_at
     where k.band_id is not null and k.pre_prob_id is not null
    union all
    (select bp.raw_prob, bp.computed_at
      from public.band_probabilities bp
     where bp.band_id = l.band_id
       and bp.computed_at < l.day_starts_at
       and k.band_id is null
     order by bp.computed_at desc, bp.prob_id desc
     limit 1)
  ) p on true$v$;
  if opts is not null then
    execute format('alter view public.v_calibration_evidence set (%s)', array_to_string(opts, ', '));
  end if;
end $mig$;

-- v_city_hit_history_live: 20260930004500:41-213, the pre-day row.
do $mig$
declare opts text[];
begin
  if to_regclass('public.v_city_hit_history_live') is null
     or to_regclass('public.derived_band_price_marks') is null
     or to_regclass('public.band_probabilities') is null
     or to_regclass('public.v_fact_band_outcome_clean') is null
     or to_regclass('public.cities') is null
     or to_regclass('public.v_canonical_bands') is null
     or to_regclass('public.derived_edge_marks') is null
     or to_regclass('public.edges') is null then
    raise notice 'band price marks: v_city_hit_history_live is not installed here; nothing to replace';
    return;
  end if;
  select c.reloptions into opts from pg_class c where c.oid = 'public.v_city_hit_history_live'::regclass;
  execute $v$create or replace view public.v_city_hit_history_live as
with ladder as (
  select o.city_key, o.for_date, o.band_id,
         o.band_lo, o.band_hi, o.open_low, o.open_high,
         o.settled_yes, o.observed_max_c,
         -- THE VENUE'S OWN LABEL: "22°C", "70-71°F", "18°C or below". Built
         -- from the edges this read "22-23" for the single-degree bucket 22°C
         -- and "70-72" for 70-71°F, because a band is half-open [lo, hi): a
         -- Celsius bucket is ONE temperature, a Fahrenheit one two. The
         -- computed form below is only a fallback, and it is half-open too.
         coalesce(cb.band_label,
           case
             when o.open_low  then '<= ' || trim(to_char(o.band_hi - 1, 'FM999990.#'))
             when o.open_high then '>= ' || trim(to_char(o.band_lo, 'FM999990.#'))
             when o.band_hi - o.band_lo = 1 then trim(to_char(o.band_lo, 'FM999990.#'))
             else trim(to_char(o.band_lo, 'FM999990.#')) || '-' || trim(to_char(o.band_hi - 1, 'FM999990.#'))
           end) as band_label,
         -- The city's own midnight at the start of the day being called.
         (o.for_date::timestamp at time zone coalesce(c.timezone, 'UTC')) as day_starts_at
    from v_fact_band_outcome_clean o
    left join cities c on c.city_key = o.city_key
    left join v_canonical_bands cb on cb.band_id = o.band_id
   where o.observed_max_c is not null
),
settled as (
  select city_key, for_date
    from ladder
   group by city_key, for_date
  having bool_or(settled_yes)
),
priced as (
  select l.*,
         p.prob          as p_pre,
         p.forecast_max_c, p.sigma_c, p.confidence, p.regime_label, p.centre_c,
         p.computed_at   as priced_at,
         case when k.band_id is not null then k.market_price
              else e.market_price end as market_pre
    from ladder l
    join settled d on d.city_key = l.city_key and d.for_date = l.for_date
    -- The desk's probability as it stood before the day began: the one it
    -- would have traded on (calibrated where calibration existed).
    -- The pre-day mark, by band: frozen at the cutoff that held then,
    -- whatever the city's timezone is now (derived_band_price_marks), else
    -- the table itself (sql/ad4_band_price_marks.sql).
    left join public.derived_band_price_marks bm
           on bm.band_id = l.band_id
    left join lateral (
      select coalesce(bm.pre_calibrated_prob, bm.pre_raw_prob) as prob,
             bm.pre_forecast_max_c as forecast_max_c, bm.pre_sigma_c as sigma_c,
             bm.pre_confidence as confidence, bm.pre_regime_label as regime_label,
             bm.pre_computed_at as computed_at, bm.pre_centre_c as centre_c
       where bm.band_id is not null and bm.pre_prob_id is not null
      union all
      (select coalesce(bp.calibrated_prob, bp.raw_prob) as prob,
             bp.forecast_max_c, bp.sigma_c, bp.confidence, bp.regime_label, bp.computed_at, bp.centre_c
        from band_probabilities bp
       where bp.band_id = l.band_id
         and bp.computed_at < l.day_starts_at
         and bm.band_id is null
       order by bp.computed_at desc, bp.prob_id desc
       limit 1)
    ) p on true
    -- The market's YES price at the same cutoff: the frozen mark, else the
    -- edge itself.
    left join derived_edge_marks k
           on k.band_id = l.band_id and k.mark = 'day' and k.cutoff_at = l.day_starts_at
    left join lateral (
      select x.market_price
        from edges x
       where x.band_id = l.band_id
         and x.side = 'YES'
         and x.computed_at < l.day_starts_at
         and k.band_id is null
       order by x.computed_at desc
       limit 1
    ) e on true
),
model_day as (
  select city_key, for_date,
         count(*)        as ladder_bands,
         count(p_pre)    as model_bands,
         sum(p_pre)      as model_mass
    from priced
   group by city_key, for_date
  having count(p_pre) > 0 and sum(p_pre) > 0
),
model_scored as (
  select p.*, d.ladder_bands, d.model_bands,
         p.p_pre / d.model_mass as p_model
    from priced p
    join model_day d on d.city_key = p.city_key and d.for_date = p.for_date
),
model_picks as (
  select m.city_key, m.for_date,
         max(m.ladder_bands)                                         as ladder_bands,
         max(m.model_bands)                                          as model_bands,
         max(m.observed_max_c)                                       as observed_max_c,
         max(m.forecast_max_c)                                       as forecast_max_c,
         max(m.sigma_c)                                              as sigma_c,
         max(m.confidence)                                           as confidence,
         max(m.regime_label)                                         as regime_label,
         max(m.priced_at)                                            as called_at,
         -- THE CENTRE THE CALL WAS PRICED ON (audit repair 3): from the newest
         -- row before the day, the same run as called_at - never the raw
         -- forecast_max_c the engine started from.
         (array_agg(m.centre_c order by m.priced_at desc nulls last, m.band_id))[1] as centre_c,
         max(m.day_starts_at)                                        as day_starts_at,
         max(m.band_label) filter (where m.settled_yes)              as winner,
         -- The most probable band; a tie goes to the lower one.
         (array_agg(m.band_label order by m.p_model desc nulls last,
                                          m.band_lo asc nulls first))[1] as model_call,
         max(m.p_model)                                              as model_call_prob,
         coalesce(max(m.p_model) filter (where m.settled_yes), 0)    as model_prob_on_winner,
         -- Multiclass Brier over the whole settled ladder; an unpriced band is 0.
         sum(power(coalesce(m.p_model, 0) - (case when m.settled_yes then 1 else 0 end), 2)) as brier_model,
         sum(power(1.0 / m.ladder_bands   - (case when m.settled_yes then 1 else 0 end), 2)) as brier_uniform
    from model_scored m
   group by m.city_key, m.for_date
),
-- Head to head: both sides, over the bands BOTH priced before the day,
-- renormalised over that same set, and only when it holds the winner.
common as (
  select * from priced where p_pre is not null and market_pre is not null
),
common_day as (
  select city_key, for_date,
         sum(p_pre)            as model_mass,
         sum(market_pre)       as market_mass,
         count(*)              as n_common,
         bool_or(settled_yes)  as winner_priced_by_both
    from common
   group by city_key, for_date
),
h2h as (
  select c.city_key, c.for_date, t.n_common,
         (array_agg(c.band_label order by c.market_pre desc nulls last,
                                          c.band_lo asc nulls first))[1]  as market_call,
         max(c.market_pre / t.market_mass)                                 as market_call_price,
         max(c.market_pre / t.market_mass) filter (where c.settled_yes)   as market_prob_on_winner,
         sum(power(c.p_pre / t.model_mass       - (case when c.settled_yes then 1 else 0 end), 2)) as brier_model_common,
         sum(power(c.market_pre / t.market_mass - (case when c.settled_yes then 1 else 0 end), 2)) as brier_market,
         sum(power(1.0 / t.n_common             - (case when c.settled_yes then 1 else 0 end), 2)) as brier_uniform_common
    from common c
    join common_day t on t.city_key = c.city_key and t.for_date = c.for_date
   where t.winner_priced_by_both and t.model_mass > 0 and t.market_mass > 0
   group by c.city_key, c.for_date, t.n_common
)
select
  m.city_key,
  c.display_name,
  c.unit,
  m.for_date,
  m.ladder_bands,
  m.model_bands,
  m.observed_max_c,
  m.forecast_max_c,
  round((m.forecast_max_c - m.observed_max_c)::numeric, 2)                  as error_c,
  m.sigma_c,
  m.confidence,
  m.regime_label,
  m.winner,
  m.model_call,
  round(m.model_call_prob::numeric, 4)                                      as model_call_prob,
  round(m.model_prob_on_winner::numeric, 4)                                 as model_prob_on_winner,
  (m.model_call = m.winner)                                                 as model_hit,
  round(m.brier_model::numeric, 4)                                          as brier_model,
  round(m.brier_uniform::numeric, 4)                                        as brier_uniform,
  m.called_at,
  round((extract(epoch from (m.day_starts_at - m.called_at)) / 3600.0)::numeric, 1) as hours_before_day,
  (h.city_key is not null)                                                  as head_to_head,
  h.n_common                                                                as bands_scored,
  h.market_call,
  round(h.market_call_price::numeric, 4)                                    as market_call_price,
  round(h.market_prob_on_winner::numeric, 4)                                as market_prob_on_winner,
  (h.market_call = m.winner)                                                as market_hit,
  round(h.brier_model_common::numeric, 4)                                   as brier_model_common,
  round(h.brier_market::numeric, 4)                                         as brier_market,
  round(h.brier_uniform_common::numeric, 4)                                 as brier_uniform_common,
  round(m.centre_c::numeric, 2)                                             as centre_c,
  round((m.centre_c - m.observed_max_c)::numeric, 2)                        as centre_error_c
from model_picks m
left join h2h h on h.city_key = m.city_key and h.for_date = m.for_date
left join cities c on c.city_key = m.city_key
where m.winner is not null
order by m.for_date desc, m.city_key$v$;
  if opts is not null then
    execute format('alter view public.v_city_hit_history_live set (%s)', array_to_string(opts, ', '));
  end if;
end $mig$;

-- v_hit_ladders: sql/ad4_88:39-70 = 20260929220000:124-155, the eve row.
do $mig$
declare opts text[];
begin
  if to_regclass('public.v_hit_ladders') is null
     or to_regclass('public.derived_band_price_marks') is null
     or to_regclass('public.band_probabilities') is null
     or to_regclass('public.v_fact_band_outcome_clean') is null
     or to_regclass('public.cities') is null
     or to_regclass('public.v_canonical_bands') is null
     or to_regclass('public.v_canonical_markets') is null
     or to_regclass('public.v_verified_weather_outcomes') is null
     or to_regclass('public.derived_edge_marks') is null
     or to_regclass('public.edges') is null then
    raise notice 'band price marks: v_hit_ladders is not installed here; nothing to replace';
    return;
  end if;
  select c.reloptions into opts from pg_class c where c.oid = 'public.v_hit_ladders'::regclass;
  execute $v$create or replace view public.v_hit_ladders as
with day as (
  select o.city_key, o.for_date,
         (((o.for_date - 1)::timestamp + interval '18 hours') at time zone c.timezone) as cutoff_at
    from public.v_fact_band_outcome_clean o
    join public.cities c using (city_key)
   group by o.city_key, o.for_date, c.timezone
  having count(*) filter (where o.settled_yes) = 1
)
select d.city_key, d.for_date, d.cutoff_at, o.band_id,
       cb.band_lo, cb.band_hi, cb.open_low, cb.open_high, cm.unit,
       o.settled_yes, v.observed_max_c,
       -- The eve's price, by band: frozen at the cutoff that held then,
       -- whatever the city's timezone is now (derived_band_price_marks,
       -- sql/ad4_band_price_marks.sql), else the table itself.
       case when bm.band_id is not null then coalesce(bm.eve_calibrated_prob, bm.eve_raw_prob)
            else (select coalesce(bp.calibrated_prob, bp.raw_prob)
                    from public.band_probabilities bp
                   where bp.band_id = o.band_id and bp.computed_at <= d.cutoff_at
                   order by bp.computed_at desc, bp.prob_id desc limit 1) end as live_prob,
       -- The eve's mark, frozen once its cutoff passed (derived_edge_marks,
       -- sql/ad4_80), else the edge itself: the edges prune keeps two days
       -- and never takes a mark it has not copied (plan v2 P1.6 phase 3).
       case when k.band_id is not null then k.market_price
            else (select e.market_price
                    from public.edges e
                   where e.band_id = o.band_id and e.side = 'YES' and e.computed_at <= d.cutoff_at
                   order by e.computed_at desc limit 1) end               as market_price
  from day d
  join public.v_fact_band_outcome_clean o on o.city_key = d.city_key and o.for_date = d.for_date
  join public.v_canonical_bands cb on cb.band_id = o.band_id
  join public.v_canonical_markets cm on cm.market_id = cb.market_id
  left join public.v_verified_weather_outcomes v
         on v.city_key = d.city_key and v.for_date = d.for_date
  left join public.derived_edge_marks k
         on k.band_id = o.band_id and k.mark = 'eve' and k.cutoff_at = d.cutoff_at
  left join public.derived_band_price_marks bm
         on bm.band_id = o.band_id$v$;
  if opts is not null then
    execute format('alter view public.v_hit_ladders set (%s)', array_to_string(opts, ', '));
  end if;
end $mig$;

-- v_probability_reliability: sql/ad4_75:60-144, every row at priced_at.
do $mig$
declare opts text[];
begin
  if to_regclass('public.v_probability_reliability') is null
     or to_regclass('public.derived_band_price_marks') is null
     or to_regclass('public.band_probabilities') is null
     or to_regclass('public.v_fact_band_outcome_clean') is null
     or to_regclass('public.cities') is null then
    raise notice 'band price marks: v_probability_reliability is not installed here; nothing to replace';
    return;
  end if;
  select c.reloptions into opts from pg_class c where c.oid = 'public.v_probability_reliability'::regclass;
  execute $v$create or replace view public.v_probability_reliability as
with priced as (
  -- The probability the model produced, beside what actually happened. Joined
  -- on the exact pricing instant: fact_band_outcome.priced_at is copied from
  -- band_probabilities.computed_at when the outcome is frozen, so this pairs a
  -- settlement with the row that priced it rather than with a later reprice.
  select p.raw_prob, o.settled_yes
    from public.v_fact_band_outcome_clean o
    join public.cities c
      on c.city_key = o.city_key and coalesce(c.status, 'active') = 'active'
    -- Every row at priced_at, frozen (derived_band_price_marks: their raw_prob,
    -- one element a row), else the table itself (sql/ad4_band_price_marks.sql).
    left join public.derived_band_price_marks k
      on k.band_id = o.band_id and k.priced_at = o.priced_at
    join lateral (
      select x.raw_prob
        from unnest(k.priced_raw_probs) as x(raw_prob)
       where k.band_id is not null
      union all
      select bp.raw_prob
        from public.band_probabilities bp
       where bp.band_id = o.band_id and bp.computed_at = o.priced_at
         and k.band_id is null
    ) p on true
   where o.settled_yes is not null
     and p.raw_prob is not null
     and p.raw_prob >= 0 and p.raw_prob <= 1
),
bucketed as (
  select least(9, greatest(0, floor(raw_prob * 10)::int)) as bucket,
         raw_prob, settled_yes
    from priced
),
agg as (
  select bucket,
         count(*)::numeric                                        as n,
         sum(case when settled_yes then 1 else 0 end)::numeric     as wins,
         avg(raw_prob)::numeric                                    as mean_stated
    from bucketed
   group by bucket
),
wilson as (
  -- Wilson score interval, z = 1.96. Chosen over the normal approximation
  -- because the low deciles hold rates near 3% where the normal interval can
  -- run below zero and would hand back an impossible probability.
  select a.*,
         (a.wins / a.n)                                           as realised,
         ((a.wins + 1.9208) / (a.n + 3.8416))                     as centre,
         (1.96 / (a.n + 3.8416))
           * sqrt(a.wins * (a.n - a.wins) / a.n + 0.9604)         as halfwidth
    from agg a
),
bounds as (
  select w.*,
         greatest(0.0, w.centre - w.halfwidth) as wilson_lo,
         least(1.0,    w.centre + w.halfwidth) as wilson_hi
    from wilson w
)
select
  b.bucket,
  (b.bucket / 10.0)::numeric                                      as bucket_lo,
  ((b.bucket + 1) / 10.0)::numeric                                as bucket_hi,
  b.n::bigint                                                     as n,
  round(b.mean_stated, 6)                                         as mean_stated,
  round(b.realised, 6)                                            as realised,
  round(b.realised - b.mean_stated, 6)                            as gap,
  round(b.wilson_lo, 6)                                           as wilson_lo,
  round(b.wilson_hi, 6)                                           as wilson_hi,
  -- The nearest point of the interval to what the model said. Equal to
  -- mean_stated whenever the model's figure is already inside it.
  round(least(b.wilson_hi, greatest(b.wilson_lo, b.mean_stated)), 6) as adjusted,
  -- What to add to any probability falling in this decile. Zero unless the
  -- measurement both clears the sample floor AND excludes the stated value.
  round(
    case when b.n >= 30
          and least(b.wilson_hi, greatest(b.wilson_lo, b.mean_stated)) <> b.mean_stated
         then least(b.wilson_hi, greatest(b.wilson_lo, b.mean_stated)) - b.mean_stated
         else 0 end, 6)                                           as shift,
  (b.n >= 30
     and least(b.wilson_hi, greatest(b.wilson_lo, b.mean_stated)) <> b.mean_stated)
                                                                  as applies,
  -- 30 band-rows is a floor against a freak decile, not a claim that 30 is
  -- enough: the Wilson rule is what actually decides, and it self-gates,
  -- because a thin bucket has an interval too wide to exclude anything.
  case
    when b.n < 30 then b.n || ' settled bands — too few to say anything'
    when least(b.wilson_hi, greatest(b.wilson_lo, b.mean_stated)) = b.mean_stated
      then 'stated ' || round(100 * b.mean_stated, 1) || '% sits inside the 95% interval ['
           || round(100 * b.wilson_lo, 1) || '%, ' || round(100 * b.wilson_hi, 1)
           || '%] on ' || b.n || ' bands — measured gap '
           || round(100 * (b.realised - b.mean_stated), 1) || 'pp is not yet distinguishable from zero'
    else 'stated ' || round(100 * b.mean_stated, 1) || '% is outside the 95% interval ['
         || round(100 * b.wilson_lo, 1) || '%, ' || round(100 * b.wilson_hi, 1)
         || '%] on ' || b.n || ' bands'
  end                                                             as note
from bounds b
order by b.bucket$v$;
  if opts is not null then
    execute format('alter view public.v_probability_reliability set (%s)', array_to_string(opts, ', '));
  end if;
end $mig$;

-- v_trajectory_evidence: sql/ad4_86:100-249 = 20260929160000:61-210, the published instant.
do $mig$
declare opts text[];
begin
  if to_regclass('public.v_trajectory_evidence') is null
     or to_regclass('public.derived_city_day_price') is null
     or to_regclass('public.band_probabilities') is null
     or to_regclass('public.bands') is null
     or to_regclass('public.markets') is null then
    raise notice 'band price marks: v_trajectory_evidence is not installed here; nothing to replace';
    return;
  end if;
  select c.reloptions into opts from pg_class c where c.oid = 'public.v_trajectory_evidence'::regclass;
  execute $v$create or replace view public.v_trajectory_evidence as
with
-- THE FIRST WHOLE DAY OF EACH CITY (plan v2 P1.6 phase 2). The prune cuts
-- every city at one instant; a local day that began before the oldest
-- reading held is cut (refresh_feature_cache's rule). From that day on the
-- readings are whole and read directly; before it the day comes from
-- derived_city_day_hours, written every night while it was whole.
held as (
  select min(valid_at) as oldest from weather_observations
),
whole_from as (
  select c.city_key,
         coalesce(case when ((h.oldest at time zone coalesce(c.timezone, 'UTC'))::date::timestamp
                              at time zone coalesce(c.timezone, 'UTC')) < h.oldest
                       then (h.oldest at time zone coalesce(c.timezone, 'UTC'))::date + 1
                       else (h.oldest at time zone coalesce(c.timezone, 'UTC'))::date end,
                  'infinity'::date) as first_whole
  from cities c cross join held h
),
hourly as (
  select o.city_key,
         (o.valid_at at time zone coalesce(c.timezone, 'UTC'))::date            as local_date,
         extract(hour from o.valid_at at time zone coalesce(c.timezone, 'UTC'))::int as local_hour,
         max(o.temp_c)                                                          as temp_c
  from weather_observations o
  join cities c on c.city_key = o.city_key
  join whole_from f on f.city_key = o.city_key
  where o.temp_c is not null
    and (o.valid_at at time zone coalesce(c.timezone, 'UTC'))::date >= f.first_whole
  group by 1, 2, 3
  union all
  select d.city_key, d.obs_date, (s.slot - 1)::int, s.temp_c
  from derived_city_day_hours d
  join whole_from f on f.city_key = d.city_key
  cross join lateral unnest(d.temp_c) with ordinality as s(temp_c, slot)
  where d.obs_date < f.first_whole
    and s.temp_c is not null
),
-- THE CLIMB PROFILE AS OF THE DAY BEFORE (plan v2 P3.4). derived_climb_profile
-- is measured over every day it has, the graded day included, so a
-- trajectory fitted against it had already seen part of the answer. These
-- columns carry the same statistic built only from the days BEFORE each row's
-- date - the window stops one day short - and trajectory.py fits on them.
--
-- THE 30 DAYS BEFORE IT, as the profile the engine serves (29 Sep, plan v2
-- P1.6 phase 2). This read every earlier day the readings held, which was
-- whatever the prune left - 60 days lately, and it would have been the ~30
-- of step 5 with no one choosing it. The served profile reads the last 30
-- whole days because that window scored best out of sample (0.5359 CRPS
-- against 0.5444 at 60 days, docs/HISTORY_WINDOWS_2026-09-29.md), so the
-- evidence the trajectory is fitted on now describes the same statistic the
-- engine prices with. On 29 Sep's 19,990 rows this moved the as-of climb
-- by 0.226 C and its spread by 0.145 C on average; every row kept 20 days.
ahead as (
  select city_key, local_date, local_hour,
         max(temp_c) over (partition by city_key, local_date order by local_hour
                           rows between current row and unbounded following) - temp_c
                                                                        as climb_left_c,
         count(*) over (partition by city_key, local_date)             as n_hours
  from hourly
),
asof as (
  select city_key, local_date, local_hour,
         avg(climb_left_c)          over w as climb_left_asof_c,
         stddev_samp(climb_left_c)  over w as climb_sd_asof_c,
         count(*)                   over w as climb_n_asof
  from ahead
  where n_hours >= 12
  window w as (partition by city_key, local_hour order by local_date
               range between interval '30 days' preceding and interval '1 day' preceding)
),
walked as (
  select city_key, local_date, local_hour, temp_c,
         -- THE RUNNING MAXIMUM IS THE FLOOR, and it has to be the maximum of
         -- the hours SO FAR, not of the day: using the day's would hand the
         -- fit the answer it is being asked to predict.
         max(temp_c) over (partition by city_key, local_date order by local_hour
                           rows between unbounded preceding and current row)    as running_max_c,
         max(temp_c) over (partition by city_key, local_date)                   as series_max_c,
         count(*)    over (partition by city_key, local_date)                   as n_hours
  from hourly
),
-- THE PUBLISHED DAY, frozen once its date is two days past and every row at
-- its newest published instant agrees (derived_city_day_price,
-- sql/ad4_band_price_marks.sql); the table itself for every other city-day.
published as (
  (select distinct on (q.city_key, q.for_date)
         q.city_key, q.for_date,
         q.forecast_max_c - coalesce(q.bias_applied_c, 0) as centre_c,
         -- THE BASELINE IS THE FORECAST'S OWN WIDTH, NEVER THE PUBLISHED ONE.
         -- Where the trajectory fired, sigma_c IS the trajectory's sigma while
         -- forecast_max_c - bias_applied_c is still the forecast's centre.
         -- Pairing those two scores the trajectory against a baseline wearing
         -- the trajectory's own narrow spread: the baseline loses by
         -- construction, more hours get applied, more rows are written that
         -- way, and the layer ends up proving itself.
         --
         -- NULL forecast_sigma_c IS NOT COALESCED TO sigma_c, and the reason
         -- is that the two mean different things at different times. Every row
         -- written before derived_trajectory first existed (2026-09-22
         -- 17:50:46) has forecast_sigma_c = sigma_c as a matter of fact -
         -- nothing could have replaced it - and those 66,345 rows were
         -- stamped. The 1,056 rows written by the one intraday run between
         -- that fit and this column existing are the only rows where the
         -- forecast's width is genuinely unrecoverable, and guessing it from a
         -- neighbouring run would be inventing the number this view exists to
         -- report. They are dropped; those city-days fall back to the
         -- preceding run of the same day, which is a real published
         -- forecast-path row.
         q.forecast_sigma_c                                 as sigma_c,
         q.computed_at
  from (
    select m.city_key, m.resolution_date as for_date,
           bp.forecast_max_c, bp.bias_applied_c, bp.sigma_c,
           bp.forecast_sigma_c, bp.computed_at
    from band_probabilities bp
    join bands b   on b.band_id = bp.band_id
    join markets m on m.market_id = b.market_id
    where bp.sigma_c is not null and bp.sigma_c > 0
      and bp.forecast_sigma_c is not null and bp.forecast_sigma_c > 0
      and bp.forecast_max_c is not null
      and not exists (select 1 from public.derived_city_day_price k
                       where k.city_key = m.city_key and k.for_date = m.resolution_date)
  ) q
  order by q.city_key, q.for_date, q.computed_at desc)
  union all
  select k.city_key, k.for_date, k.centre_c, k.forecast_sigma_c as sigma_c, k.published_at as computed_at
    from public.derived_city_day_price k
)
select
  w.city_key,
  w.local_date,
  w.local_hour,
  w.temp_c,
  w.running_max_c,
  coalesce(v.observed_max_c, w.series_max_c)  as final_max_c,
  (v.observed_max_c is not null)              as final_is_verified,
  cp.typical_climb_left_c                     as climb_left_c,
  cp.climb_left_sd_c                          as climb_sd_c,
  cp.n_days                                   as climb_n_days,
  p.centre_c                                  as forecast_c,
  p.sigma_c                                   as forecast_sigma_c,
  -- as of the 30 days before; null under 20 of them, as the profile's own floor
  case when a.climb_n_asof >= 20 then round(a.climb_left_asof_c::numeric, 2) end as climb_left_asof_c,
  case when a.climb_n_asof >= 20 then round(a.climb_sd_asof_c::numeric, 2) end   as climb_sd_asof_c,
  a.climb_n_asof::int                         as climb_n_asof
from walked w
join derived_climb_profile cp
  on cp.city_key = w.city_key and cp.local_hour = w.local_hour
join published p
  on p.city_key = w.city_key and p.for_date = w.local_date
left join v_verified_weather_outcomes v
  on v.city_key = w.city_key and v.for_date = w.local_date
left join asof a
  on a.city_key = w.city_key and a.local_date = w.local_date and a.local_hour = w.local_hour
where w.n_hours >= 12
  and cp.typical_climb_left_c is not null
  and cp.climb_left_sd_c is not null$v$;
  if opts is not null then
    execute format('alter view public.v_trajectory_evidence set (%s)', array_to_string(opts, ', '));
  end if;
end $mig$;
