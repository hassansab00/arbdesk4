-- All-City NO's secondary and tertiary picks may use market-bar-v1 (25 Dec, scripts/market_bar.py).
-- Its picks are likely and dear, so their edge is measured against today's market price and is small: at least 0
-- instead of the main rule's 6c. The database holds the version to its own bounds: never rank 1, never before
-- 27 Dec, never under 75% likely. Every other version keeps the 6c floor. No stored row changes. Re-runnable.
alter table public.all_city_no_picks drop constraint if exists all_city_no_picks_edge_check;
alter table public.all_city_no_picks add constraint all_city_no_picks_edge_check check (
  case when version = 'market-bar-v1'
       then edge >= 0 and p_no >= 0.75 and rank > 1 and target_date >= date '2026-12-27'
       else edge >= 0.06 end);
