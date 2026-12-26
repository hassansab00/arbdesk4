-- ===========================================================================
-- THE LAST PRICE OF A LONG-SETTLED BAND LEAVES THROUGH THE ARCHIVE (Hassan,
-- 25 Dec: the migration "needs to be done before dec 28 so keep moving").
-- 24 Dec: 36,562 of band_probabilities' 61,301 rows were of markets more than
-- 30 days old, nearly all held by one rule: v_prunable_band_probabilities
-- never offered the newest row of a band.
--
-- WHO COULD MISS ONE. The four readers of settled history take market dates
-- from current_date - 31 on (ad4_band_price_marks_window.sql).
-- v_trajectory_evidence reads the city-day's published ladder, which stays
-- unless its mark is frozen or due. v_latest_prob and the readiness views
-- serve open markets. databank.py reads the newest price of a band it has not
-- banked, so an unbanked band keeps its rows at any age. station_width_score
-- reads 14 days, and older prices from the committed archive.
--
-- So one condition is added: a market dated more than 35 days ago whose band
-- fact_band_outcome holds may let its last, pre-day, eve and priced rows go. A
-- row an edge cites stays, as before, and so does a published ladder without
-- a mark. The dataset, the archive, the count check and the mirror check of
-- prune_band_probabilities are untouched.
--
-- Same text as supabase/migrations/20261231100000_old_prices_leave.sql.
-- Re-runnable.
-- ===========================================================================
do $migration$
begin
  if to_regclass('public.v_prunable_band_probabilities') is null
     or to_regclass('public.derived_band_price_marks') is null
     or to_regclass('public.v_city_day_price_due') is null then
    raise notice 'old prices: the price marks are not installed here; nothing to do';
    return;
  end if;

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
 where (r.newest > 1
        -- LONG SETTLED: past every reader's window and banked, the last price
        -- goes too (sql/ad4_old_prices_leave.sql).
        or (r.resolution_date < current_date - 35
            and exists (select 1 from public.fact_band_outcome f where f.band_id = p.band_id)))
   and (bm.band_id is not null
        or (r.resolution_date < current_date - 35
            and exists (select 1 from public.fact_band_outcome f where f.band_id = p.band_id))
        or (not (r.computed_at < r.day_starts_at and r.newest_before_day = 1)
            and not (r.computed_at <= r.eve_at and r.newest_by_eve = 1)
            and not exists (select 1 from public.fact_band_outcome f
                             where f.band_id = p.band_id and f.priced_at = p.computed_at)))
   and (dm.city_key is not null
        or not (r.published and r.computed_at = r.city_day_published_at))
   and not exists (select 1 from public.edges e where e.prob_id = p.prob_id)$view$;
  execute $c$comment on view public.v_prunable_band_probabilities is
  'band_probabilities rows no reader selects from the table: never one an edge cites; not a row at the newest published instant of the city-day unless its mark is frozen or due; not the newest of its band, unless the market is more than 35 days old and fact_band_outcome holds the band; not the newest before the local day, by 18:00 local on the eve or at priced_at, unless the marks are frozen or due or the market is that old and banked. With the market''s resolution_date, which the caller cuts on. What the archive exports and prune_band_probabilities deletes. Service role only (sql/ad4_old_prices_leave.sql).'$c$;
  revoke all on public.v_prunable_band_probabilities from public, anon, authenticated;
  grant select on public.v_prunable_band_probabilities to service_role;
  comment on function public.prune_band_probabilities(integer, boolean, date, bigint) is
    'Delete the band_probabilities rows v_prunable_band_probabilities offers for markets dated before the cutoff (at least 3 days back), only when the caller''s count read back from the committed archive file matches exactly and none was computed since yesterday''s UTC midnight. A committed prune first freezes the marks and rolls back if a due band or city-day has none. A band keeps its newest row until its market is more than 35 days old and banked, so bands_priced falls by the bands that left whole (sql/ad4_old_prices_leave.sql).';
end $migration$;
