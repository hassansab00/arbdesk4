# Getting the database under 425 MiB: 7 days of history

Hassan asked on 22 Dec for a plan: 7 days of history, 1 day of trades and live
captures. This is that plan. Nothing here is built yet. Figures come from
read-only queries on the live database on 22 Dec, 20:36-20:42Z. "Freeable" is
the bytes of rows older than the window as a share of the table's size, so it
is an estimate. Daily growth is not measured.

## Three findings that change the arithmetic

1. **Trades and live captures already keep 1 day.** `trades` and `live_capture`
   have `keep_days=1` in `scripts/archive_observations.py`. They are pruned once
   a night, so by evening they hold nearly two days: at 20:40Z, 57% of
   `trades_observed` and 48% of `live_capture` rows were older than 24 hours
   (about 34 and 18 MiB). Getting that back means pruning them more often, not
   a shorter window.
2. **Many prunes already keep 7 days or less.** What is older in those tables is
   what they keep on purpose: the newest row per band, rows a ledger still
   names, rows whose payload was stripped, stored page copies.
3. **The batches below do not reach 425 by themselves.** They reach about
   465 MiB. At least 40 MiB more has to come from the rows kept on purpose
   (about 62 MiB), which is not yet analysed table by table.

## The arithmetic

| Step | MiB freed | Database after |
|---|---|---|
| Now | | 745.5 |
| Scheduled rewrites, 23-31 Dec (empty space) | 49.8 | 695.7 |
| 1. Job history rewritten | 19.6 | 676.1 |
| Skill rows folded (PR 626, from tonight) | 7.6 | 668.5 |
| 2. Trades and live captures pruned through the day | 51.7 | 616.8 |
| 3. Price marks and band outcomes | 38.1 | 578.7 |
| 4. Original-side and temperature records | 24.3 | 554.4 |
| 5. Whole-history summaries | 30.1 | 524.3 |
| 6. Windows longer than 7 days | 26.1 | 498.2 |
| 7. Temperature bands | 32.9 | 465.3 |
| Rows kept on purpose (to analyse) | up to 62.4 | 402.9 |

## The batches, safest first

Each batch is one pull request. Nothing is removed before its verified archive
copy, and every changed view is proven equal in one snapshot first.

1. **Job history** (`cron.job_run_details`). Done 22 Dec 21:04Z: our role
   holds MAINTAIN on it, so one VACUUM FULL ran. 22.8 to 1.2 MiB; the database
   read 726.5 MiB after.
2. **Trades and live captures: not as first described.** Running their prunes
   more often removes nothing: both cut at whole UTC days, and the mirror copies
   a whole day once a night. Holding them nearer one day needs hourly mirroring
   and private export of both, and new cut rules in both prunes. The saving
   would be part of the 51.7 MiB in the table above, not all of it, and it is
   not measured. So the totals below row 2 are about 52 MiB too hopeful until
   that is built.
3. **Price marks and band outcomes** (`derived_edge_marks`,
   `derived_band_price_marks`, `fact_band_outcome`). Read by the hit history,
   hit ladders, calibration and reliability views, which need all of history.
   Each needs totals (as for forecast skill) or the reader moved to the archive.
4. **Original-side and temperature records** (`original_side_calls`, `_books`,
   `_evaluations`, `_rule_receipts`, `temperature_calls`). `temperature_calls` is
   marked "Retained without pruning" in `scripts/mirror_to_repo.py`, and the
   all-city NO inputs read the original-side tables. Changing either is
   Hassan's decision.
5. **Whole-history summaries** (`checkpoint_call_summary`,
   `fact_forecast_outcome_compact`, `fact_checkpoint_outcome`,
   `proprietary_data_corrections`, `derived_city_day_features`). All are read by
   views over all of history. `v_canonical_bands` and `v_canonical_markets` read
   the corrections.
6. **Longer windows.** `ingest_log` job rows 16 days, hit forecasts 41, latest
   forecasts and forecast outcomes 46, market rules and resolution evidence 16.
   Each has a floor with a reason in its prune function; lower it only where the
   reason no longer holds.
7. **Temperature bands**, last and hardest: many views and database functions
   join `bands`. Moving old ones needs every one of those checked. Narrowing old
   rows (the long token ids) may be cheaper; not measured.

## Decisions for Hassan

- Whether temperature and original-side records may leave the database (batch 4).
- If analysing the rows kept on purpose does not yield 40 MiB, the choice is a
  3-day window (about 417 MiB at best) or keeping a paid plan.
