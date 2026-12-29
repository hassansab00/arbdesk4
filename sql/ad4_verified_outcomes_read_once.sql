-- The calibration refresh reads the verified outcomes in one pass (29 Dec).
--
-- pipeline_daily failed on 27, 28 and 29 Dec: refresh_calibration_adjustment()
-- passed the client's 120 s read timeout again. 20261227110000 had set
-- enable_nestloop = off on it, because the planner estimates one confirmed band
-- and re-runs the whole v_venue_market_resolution aggregate for every fact.
-- 20261231080000 (applied 26 Dec) then took condition_id out of the tallies, so
-- that aggregate's per-band lookup became a join of bands and tallies, and
-- without nested loops that join can no longer look its rows up by key.
-- With them on, the plan read on 29 Dec still puts the aggregate (cost 507,566)
-- inside a loop. No single setting suits both halves.
--
-- verified_band_outcome_rows() returns exactly v_verified_fact_band_outcome:
-- the two venue views and the coherence view are each read once into a
-- temporary table, analyzed, and joined as the view joins them (the band view
-- carries its band's market_id). The refresh
-- reads that instead of the view; its formula, bounds and wording are not
-- touched (the installed text is edited in place, one FROM, or this refuses).
-- Idempotent. Without the function or the views, nothing happens.
do $migration$
declare v_def text; v_new text; v_refresh regprocedure;
begin
  v_refresh := to_regprocedure('public.refresh_calibration_adjustment(integer, integer, numeric, numeric)');
  if v_refresh is null or to_regclass('public.v_verified_fact_band_outcome') is null then return; end if;

  execute $create$
create or replace function public.verified_band_outcome_rows()
returns setof public.v_verified_fact_band_outcome
language plpgsql volatile
set search_path = public, pg_temp
set enable_nestloop = on
as $fn$
#variable_conflict use_column
begin
  drop table if exists pg_temp.vbo_band, pg_temp.vbo_market, pg_temp.vbo_day;
  create temp table vbo_band on commit drop as
    select band_id, market_id, settled_yes from public.v_venue_band_resolution where resolution_state = 'confirmed';
  create temp table vbo_market on commit drop as
    select market_id from public.v_venue_market_resolution where resolution_state = 'confirmed';
  create temp table vbo_day on commit drop as
    select city_key, for_date from public.v_band_outcome_coherence where coherent;
  analyze pg_temp.vbo_band;
  analyze pg_temp.vbo_market;
  analyze pg_temp.vbo_day;
  return query
    select f.band_id, f.city_key, f.for_date, f.band_lo, f.band_hi, f.open_low, f.open_high,
           f.model_prob, f.sigma_c, f.confidence, f.regime_label, f.forecast_max_c, f.market_price,
           f.edge_net_pp, f.volume_usd, f.depth_5c, f.priced_at, f.observed_max_c, f.settled_yes,
           f.captured_at
      from public.v_fact_band_outcome_clean f
      join pg_temp.vbo_band br on br.band_id = f.band_id
      join pg_temp.vbo_market mr on mr.market_id = br.market_id
      join pg_temp.vbo_day c on c.city_key = f.city_key and c.for_date = f.for_date
     where f.settled_yes is not distinct from br.settled_yes;
end $fn$$create$;
  revoke all on function public.verified_band_outcome_rows() from public, anon, authenticated;
  grant execute on function public.verified_band_outcome_rows() to service_role;
  comment on function public.verified_band_outcome_rows() is
    'The rows of v_verified_fact_band_outcome, with each venue view read once. For whole-table passes; service role only.';

  v_def := pg_get_functiondef(v_refresh);
  if position('verified_band_outcome_rows()' in v_def) > 0 then return; end if;
  if (select count(*) from regexp_matches(v_def, 'from\s+(?:public\.)?v_verified_fact_band_outcome\s+b\M', 'gi')) <> 1 then
    raise exception 'verified_outcomes_are_read_once: the refresh does not read the view exactly once; nothing changed';
  end if;
  v_new := regexp_replace(v_def, 'from\s+(?:public\.)?v_verified_fact_band_outcome\s+b\M',
                          'from public.verified_band_outcome_rows() b', 'i');
  execute v_new;
end $migration$;
