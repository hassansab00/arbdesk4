-- ===========================================================================
-- The calibration refresh plans without a nested loop (21 Dec).
--
-- pipeline_daily failed on 20 and 21 Dec: refresh_calibration_adjustment()
-- passed the client's 120 s read timeout. It passed on every run 15-19 Dec.
-- The first failure was the first run after 20261220100000_settlement_history
-- went live (19 Dec 16:40 UTC), which made v_venue_band_resolution and
-- v_venue_market_resolution read the verdict ledger and its tallies together.
--
-- The live plan of the function's read (EXPLAIN, 21 Dec 10:45 UTC, notebook
-- "pipeline_daily calibration timeout"): the planner now estimates ONE
-- confirmed band (ledger 4,904 rows joined to bands on three columns, plus
-- 55,189 tally rows), so it puts the whole v_venue_market_resolution
-- aggregate (cost 539,490, a lateral over all 66,230 bands) on the inner side
-- of a nested loop with no Materialize. That aggregate is re-run for every
-- fact row that really comes out, which is what runs past 120 s.
--
-- This sets enable_nestloop = off for the duration of this one function only.
-- A planner setting changes how the answer is found, never the answer, and it
-- touches no view, no other reader and no row. It is reset when the function
-- returns.
--
-- Re-runnable. If the function is not installed, nothing happens.
-- ===========================================================================

do $migration$
begin
  if to_regprocedure('public.refresh_calibration_adjustment(integer, integer, numeric, numeric)') is null then
    return;
  end if;
  alter function public.refresh_calibration_adjustment(integer, integer, numeric, numeric)
    set enable_nestloop = off;
end $migration$;
