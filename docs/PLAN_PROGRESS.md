# Plan progress — `docs/AD4_IMPROVEMENT_PLAN.md` (v2)

This file is where a new session resumes. Keep it accurate. Update it in every
PR that advances a step.

## Old rows also leave at 14:36 and 20:36 UTC (P6.1) — 2 Jan

Size, toward the free plan. Compaction receipts of 2 Jan: 484.4 MiB at 00:50Z,
501.3 at 03:14Z, 459.0 at 05:20Z, 480.6 at 09:50Z. A whole extra day of rolling
history piled up before the one clean-up a night. `pipeline_intraday.yml` gains
the job `daytime_retirement`: books, edges, ladders, research and resolution
leave twice more a day through the same verified private archive, and the 15:50Z
and 21:50Z compactions return the space. Every window is as long as before, and
only the queued backtest reads these files. The minute budget goes from 6,500 to 7,000
(not billed on a public repository). Saving: not measured until its first runs.

## The favourite's quotes of archived calls are packed, one row a date — 2 Jan

Size, toward the free plan; no row or number leaves. `checkpoint_call_market_top`
held 23,366 rows in 4.2 MiB (sizes notebook, 2 Jan). The same rows become equal
arrays in `checkpoint_call_market_top_packs`; the migration compares them, and
the scoreboard view that reads them, both ways before it empties the table.
On 23,366 made-up rows of the same shape in PGlite with every join method on: 5.8
MiB before, 1.8 after; the join took 10 and 23 ms. Live saving: not measured until
`20270108190000` is applied.

## FreezeLedger stops buying cheap YES bets, from trade date 3 Jan — 2 Jan

Hassan, 2 Jan: "Yes, stop only the cheap YES bets". The qualified ledger (edge at
least 6¢) takes NO only. `scripts/freeze_ledger_replay.py`, on the archive of 2 Jan:
its YES picks (fl-cal-v2) won 10 of 29, claimed 58%, mean ask 0.49, -15¢ a share
before fees. The replay has no NO asks, so the NO side is untested there; live it is
2 of 3. Live YES picks: Dallas 21 Dec won, Chengdu 2 Jan missed by a degree. The
daily pick, the second and third, and every other list are unchanged.

## Yesterday's replaced live inputs leave the same night — 1 Jan

`live_capture` was 24.1 MiB (sizes notebook, 1 Jan 17:48Z): today and all of
yesterday. Runs read only the newest value of each kind and key, so a row of
yesterday that a newer one had replaced by 18:00 UTC, and the books and packets
nothing reads in the database, now leaves the same night (dataset
`live_capture_superseded`) instead of a night later. It waits until the private
mirror has the day, and goes through the same verified archive. On archived 22
and 28 Dec the newest rows alone are 7% and 8% of the payload
(`sql/ad4_superseded_live_capture.sql` names every reader). Live saving: not
measured until the first night after `20270108180000` is applied.

## Old forecast results are packed, one row a day — 1 Jan

Size, toward the free plan; no row or number leaves. `fact_forecast_outcome_compact`
held 55,078 small rows in 8.1 MiB (sizes notebook, 1 Jan 16:08Z). The same rows
are now equal arrays in `fact_forecast_outcome_packs`, one row per date and prune,
and the old name is a view over them, so the whole-history readers are unchanged.
Measured on the 53,529 rows in the archive's forecast_outcomes files: 7.66 MiB
apart, 0.41 MiB packed; the same grouped read took 47 ms and 109 ms (PGlite). The
migration compares the packs with the table both ways before it drops the table.
Applied 1 Jan 17:48Z as `forecast_outcomes_packed`; the database read 471.5 MiB just after.

## The night clean-up runs after the night's deletions, and scoring leaves the night — 1 Jan

Size, toward the free plan. The 03:10:00Z clean-up of 1 Jan measured the empty
space 29 to 52 s before the archive removed the day's rows, so their space
waited for 05:20Z (496.1 MiB, the day's peak). It now runs at 03:14Z
(`20270108160000`). Accuracy scoring moves from 02:36Z and 14:36Z to 08:36Z and
14:36Z: at 02:36Z it added 8.5 MiB of dead report rows just before the peak.
Effect on the peaks: not measured until the night of 1-2 Jan.

## Accuracy reports twice a day, and each hour's forecast reads its own cities — 1 Jan

Egress and storage, toward the free plan. In the 24 h to 10:10Z on 1 Jan the
jobs took 167.2 MB from Supabase (5.01 GB in 30 days) and the size receipts
peaked at 496.1 MiB (05:20Z; the limit is 477). The score-only accuracy step
took 21.3 MB of that in three runs; it now runs at 14:36Z and in the 02:36Z
archive, so the accuracy pages can be 12 h old instead of 6. It writes no model
selection or forecast. `ptw_run.py infer` downloads the buckets of the cities
that are due, not of every city of the day; the forecast is the same. Saving:
not measured yet. Size still needs a cut of its own.

## The morning settlement sweep reads two weeks, and all 180 days on Mondays — 1 Jan

Egress, toward the free plan. `tools/supabase_received.py` counted 147.7 MB in
the 24 h to 05:44Z on 1 Jan (4.43 GB in 30 days; the website is not in it). The
sweep's own run was 12.6 MB of that and 666 s of reading, for 165 candidates,
none older than 24 Dec on 30 Dec, 31 Dec or 1 Jan. It now reads 14 days a day
and the whole window on Mondays. Held bands are checked every time, as before.
Saving: not measured yet.

## FreezeLedger's daily picks need our model and the market to agree — 29 Dec

Asked by Hassan. From trade date 31 Dec the daily, secondary and tertiary picks
are YES where our frozen call and the market's favourite are the same
temperature at 65c to 75c (docs/FREEZE_LEDGER.md). Replay: 122 of 166 won,
+3.7c a share, 90% interval -1.6c to +8.7c: not a proven profit. Not yet
checked on a live run.

## The hit tournament's frozen forecasts keep 11 days — 29 Dec

Storage, toward the free plan: `derived_hit_forecasts` was 5.5 MiB (29 Dec
08:39Z). Days past 11 leave through the verified archive instead of days past
41; the tournament, off today, reads them back from it. Freed: not measured yet.

## The calibration refresh reads the verified outcomes in one pass — 29 Dec

`pipeline_daily` failed on 27, 28 and 29 Dec at `refresh_calibration_adjustment`
(120 s read timeout), so the corrections kept their earlier values. The 26 Dec
tally change made the 21 Dec setting (`enable_nestloop = off`) slow, and the
plan read on 29 Dec shows it is slow without the setting too. `20270104100000`
adds `verified_band_outcome_rows()`, which reads each venue view once and returns
`v_verified_fact_band_outcome`'s rows, and points the refresh at it. In PGlite:
the same rows both ways and the same corrections. Live run time: not measured.

## The nightly export accepts a late settlement attempt that moved — 29 Dec

The 29 Dec 02:36Z archive run failed on `original_side_evidence`, and again on
its re-run. The four parts retired on 28 Dec moved their late settlement
attempts to `private_original_side_late_events`; the export had archived 557 of
them as live rows and refused because they were no longer there. No row was
lost: both copies exist. `20270104090000` lets the export check each one's
sha256 against the bytes it archived. Not yet checked on a live run.

## Replacement picks when one falls under 20% — 28 Dec

Asked by Hassan. An open pick under a 20% live chance gets one extra paper pick
from another city of the same trade date, beside it and never instead of it
(docs/FREEZE_LEDGER.md, "Replacement picks"). Replay: 15 of 17 won; the wider
sample of the same kind of pick won 258 of 325 at 79.3c, break-even. Not yet
checked on a live run. The hourly job's limit is 24 minutes, one more.

## Open picks show where they are heading — 28 Dec

Asked by Hassan. Every open FreezeLedger, night and All-City NO pick card shows
"Heading for a win", "Leaning to a win", "Too close to call", "Leaning to a loss"
or "Heading for a loss" with an arrow and the live market's chance
(`/api/pick-heading`, read again every 2 minutes while the page is open). It is
display only: nothing is saved, no model reads it, and a pick is still won or
lost only by the verified venue payout.

## City accuracy reports carry only what the page shows — 28 Dec

The database was 501.7 MiB after the 28 Dec clean-up (receipt round r28) and
507.7 half an hour later; the free plan is about 477.
derived_city_prediction_validation was 20.5 of it (13.3 live) and is rewritten
nightly. Each report repeats its 14 newest calls with the whole saved forecast
input: 1,634 bytes on average over 610 calls of 22-24 Dec, of which the page
shows 112. The report now carries those; the whole input stays with the original
call. What it frees is not measured until the 29 Dec rewrite.

## The tick asks again when its private download hangs — 28 Dec

At 02:36 UTC on 28 Dec the hourly run's private download hung for the step's
two minutes (13-17 s in the five runs around it). The hour's checkpoints and the
PolyTherm calls of Los Angeles, San Francisco and Seattle for 28 Dec were never
made; they are not backdated. The step now makes three tries of 36 s. That day's
archive run retired the five waiting sealed parts (1,258 calls).

## A sealed call is not asked about again — 27 Dec

The 27 Dec 02:36 UTC archive run retired two sealed parts of settled paired
YES/NO records (736 calls) and stopped at the third: `original_side_settlement_candidates`
still asked the venue about sealed calls until day 7, and each attempt writes a
stage event the part does not hold. Compared row for row at the private commit
of that run: three parts have 196, 58 and 47 such events more than their sealed
copy and nothing missing. `20270102090000` leaves sealed calls out of the
candidates, and the retirement moves those attempts whole to
`private_original_side_late_events` before its unchanged digest check. A stopped
retirement now names its refusal and its part. A rewrite round is added on
28 Dec from 05:50 UTC. Measured 27 Dec 11:12 UTC (rewrite receipt cat2):
515.9 MiB; the free plan's 500 MB is about 477 MiB. Not verified until the
28 Dec run: the five waiting parts retire, and the size after the round.

## Live retirement through the private archive — 11 Dec

Hassan chose the Supabase free plan (11 Dec: "Free plan"). Measured from the
workflow file's history: the legacy `archive` job, the only path that deleted
archived rows, has been `if: false` since 30 Nov (commit 2779792), so no live
table has been pruned since; the private archive's committed pending record
also holds exports of 17 Nov whose prunes never ran. The nightly storage check
read 1,299.6 MiB on 2 Dec and 2,087.6 MiB on 11 Dec against the 425 MiB target.

`scripts/private_retirement.py` restores the two-phase archive against the
private repository, in a new `private_retirement` job after private
preservation. Every night it counts, by dry-run prune, what each dataset's
cutoff would take, and names every job that reads archived history without
the private mount; it exports, commits and deletes nothing. It retires only
when the repository variable `AD4_PRIVATE_RETIREMENT` is `on` (Hassan's
decision; not set by this PR), and then only datasets whose every reader job
prepares a private mount listing that dataset in `--with-history`. The mount
is sparse (tick.yml lists only `forecasts`) and can check out 7 of the 19
archive datasets (`private_capture_prepare.HISTORY`); the other 12 could not
retire until it could (changed below: they may while no job reads them). Then each eligible dataset is exported into a fresh private clone, committed with its receipts,
read back from the pushed commit through `private_archive_read.verify_file`,
and only then pruned with the exact count. `is_committed` fetches the private
remote with the archive token in a header.

**Reader jobs mounted (PR after #563).** The scan now finds readers by what
they read: a module that names a `data/archive/<dataset>` path in code (a
message or help text that only says where rows went is not a read), and for
the generic `weather_history` the datasets its callers in the job name. A
module that verifies private files outside `data/archive` (the capture
mirror, the training seed) is no longer counted. A reader that globs the
source checkout instead of going through `private_archive_read` blocks its
dataset even when the job is mounted. Measured on this branch against main
(`unmounted_readers(dataset=...)`, jobs blocked): books 10 -> 0,
forecast_models 9 -> 0, forecasts 8 -> 0, ladders 10 -> 0, observations
9 -> 0, probabilities 9 -> 0, resolution 10 -> 0. To get there, a
`--history-only` mount (`private_capture_prepare.py`: only the listed
datasets, no live capture files, and no capture-reader environment) was
added to `weather_model` (forecasts, forecast_models, observations),
`forecasts` (forecasts, forecast_models) and `backtest` (forecasts,
forecast_models, books, ladders); `tick` and `private_candidate_proof` list
`forecast_models` as well; private preservation's scoring step mounts
forecasts and forecast_models; and `private_candidate.activate` points the
archive reader at its own full clone, which a test pins.
`test_every_reader_job_mounts_each_history_dataset_it_reads` keeps it so.
Not verified yet: the new mount steps on a real run (they need the private
token, which only the workflows hold). **Fixed in #529:** `archive_readers`
memoised a depth-first walk, which on import cycles lost readers depending on
set order (`PYTHONHASHSEED`), so CI found `temperature_verify` reaching
`weather_history` where a local run did not. Each module now gets its own
walk (checked on 8 hash seeds: 0 blocked jobs for each of the 7 datasets),
and `temperature_verify` mounts forecasts and forecast_models.

**Datasets no job reads may retire (this PR).** The mount is what lets a
reader job see pruned days; a dataset no enabled job reads needs no mount.
`retirable` now refuses a dataset only when a job would miss its days, and a
dataset outside `HISTORY` retires only while no enabled job reads it at all;
the first job that does closes the gate again, named in the nightly plan.
Listing a dataset the mount cannot check out in `--with-history` no longer
counts as a mount (`private_capture_prepare` refuses it). Measured on this
branch (`retirable` over the 19 datasets): 18 may retire, `live_capture` may
not (7 jobs reach `tools/wxpredict/live_reader.py`, whose `record_files`
globs the source checkout). Still read only from the source checkout, by
tools no enabled job runs: `trades` (coverage, maker_backtest, trade_history,
what_is_p), `books`, `observations`, `forecasts` and `edges`
(restore_edge_marks, whose workflow is `if: false`); those tools have seen no
archive day since 30 Nov either way. Nothing is switched on: retiring still
needs `AD4_PRIVATE_RETIREMENT=on` (Hassan, 11 Dec 16:22Z: "Not yet").

**The old first calls go to the archive before the checkpoint prune (17 Dec).**
The 17 Dec 02:36 UTC nightly's checkpoint prune refused: "first calls in this
range have no original-side record yet", reporting 14,188 unregistered first
calls and 18,792 rows it would delete. Those calls predate the original-side
record and nothing will ever register them, so the guard would hold the prune
for good. Migration `20261217100000` (sql `ad4_original_side_source_parts.sql`,
last in INSTALL_ORDER) adds an append-only registry of source parts in
`arbdesk_private`, `plan_original_side_source_v1` (the oldest ISO week's next
calls dated before `current_date-7`, each frozen as the exact
`original_side_calls` row the projection would write, with `registered_at`
null, or its error if the projection refuses it) and
`register_original_side_source_v1` (recomputes the rows and digest live and
refuses any difference, a registered call, a call that is not an unregistered
first call or one too recent). It re-states `prune_prediction_checkpoints`
with one change: a call listed in a registered source part no longer holds
the prune. Every other refusal is unchanged; without the registry the guard is
the old one. `freeze_sources()` in `scripts/private_original_sides.py` runs
after sealing in the nightly private preservation step (only while
`AD4_ORIGINAL_SIDE_SEALING` is on): plan, write
`data/original_sides/sources/<sha256>.json.gz` to the private archive, commit
and push, read it back at the pushed commit, then register. Design bounds, not
measurements: 250 calls a part, 20 parts and 15 minutes a night. The private
history reader (`web/lib/privateHistory.ts`) reads a source part only for one
call or exact rows, never for history pages; a registered row wins over a
source row, and a call listed in both a sealed and a source part is refused.
These reads need `AD4_PRIVATE_ARCHIVE_READ_TOKEN`; without it the page uses
the live readers, which cannot show a pruned unregistered call. NOT applied
live. Nights until every first call in range is covered, time per part, and
space freed: not measured. Nothing is deleted by this change; the prune still
needs `AD4_PRIVATE_RETIREMENT` on.

**S10's shadow calls keep a week; strategy_learn reads the older days from
the private mirror (17 Dec).** Hassan, 17 Dec: "Move all five" (the
whole-history tables, `s10_shadow_checkpoints` among them).
`s10_shadow_checkpoints` was append-only and never pruned: 45.6 MiB in the
17 Dec 02:36 UTC storage receipt (row count not read here). Its readers, from
the code: `strategy_learn` reads every rd1 row before today (the market
weight); `s10_shadow.record` reads back the tick's own rows;
`engine_replay_live` yesterday's decisions' city-days; `v_prediction_contract`
reaches the page only through `v_prediction_lineup`, from `current_date-7`;
`v_decision_prediction` a live decision's call (decisions keep 3 days);
`record_model_versions` 2 days. `strategy_learn` now reads through
`scripts/checkpoint_history.py` (the database's rows plus the private
mirror's copy of every older day), with S10's first date (27 Sep, the lowest
`target_date` in the repository's mirror) as its lower bound and the rd1
filter as a LIKE the reader now understands; `pipeline_daily` mounts every
`s10_shadow_checkpoints` mirror file for it (`--with-checkpoints`,
`WHOLE_HISTORY`). What it learns is unchanged; only where the old rows come
from. New dataset `s10_shadow` exports every column through
`v_prunable_s10_shadow` and prunes with `prune_s10_shadow`: keep 7, floor 7,
exact count, refuses a row decided since yesterday's UTC midnight (not yet in
the mirror) and holds a committed prune while a live decision names a doomed
call, as `prune_variant_shadow`. The hand-run research exports
(`tools/fec_s10_forward.py`, `tools/p11_intraday_ablation.py`) query the
database by SQL and will see only its week; the mirror keeps every row.
Migration `20261217110000` (sql `ad4_s10_shadow_archive.sql`). NOT applied
live; after merge and that apply, the next 02:36 UTC nightly exports, commits,
then prunes. Space freed: not measured.

**The scheduler's run history goes through the archive (16 Dec).** Hassan,
16 Dec: "fix and proceed" (to putting #584's database change up again; the
next saving named with it was the scheduler's run history). pg_cron writes a
row into `cron.job_run_details` for every run of every job and nothing removed
one: 22.6 MiB in the 16 Dec 02:36 UTC storage receipt
(`largest_outside_public`). No view, function, script or page reads it; past
sessions read it by hand a few hours after a night's run. New dataset
`scheduler_runs` exports it through `v_prunable_scheduler_runs` (each run with
its job's name joined from `cron.job`; `runid` pages the export and is not
exported) and prunes it with `prune_scheduler_runs`: runs that started more
than 7 days ago, floor 7, exact count. The view runs with its owner's rights,
since `service_role` has no grant on the cron schema, and only `service_role`
may read it. No reclaim receipt: `request_reclaim` covers public tables, and
routine autovacuum keeps pg_cron's table. Migration `20261216090000` (sql
`ad4_scheduler_run_archive.sql`). NOT applied live; after merge and that apply,
the next 02:36 UTC nightly exports, commits, then prunes. Space freed: not
measured (row count and size per row not read here); the prune frees pages for
reuse, and the file shrinks only on a rewrite.

**The checkpoint tables keep a week; the older days are read from the
private archive (15 Dec).** Hassan, 15 Dec: "Supabase keeps recent data only,
full history in the private archive hassansab00/arbdesk4-archive-001, the
platform reads history from the archive". `checkpoint_rows` and
`variant_shadow` now keep 7 days (floor 7, was 40 and 36). The two readers
that reached further, `forward_audit` (35 days of both tables) and
`predictive_validation` (30 days of `prediction_checkpoints`), read through
`scripts/checkpoint_history.py`: the database's rows plus the private
mirror's copy (`data/mirror/<table>`, never pruned, each file verified against
the snapshot receipt and the manifest's hash and row count) of every day older
than the oldest `target_date` the database still holds. A prune removes whole
dates, so that boundary has no gap and no row twice; if the oldest date moves
during the read, or the mirror is older than the start of yesterday (UTC), the
read refuses. It reads the mirror rather than `data/archive`, so the
retirement gate does not ask the 15 jobs that reach `forward_audit` to mount
these datasets. Mounts: the nightly scoring step and the candidate stages use
their full private clone; the intraday scoring mount adds
`--with-checkpoints prediction_checkpoints` (the last 40 days of mirror
files). `belief.py`'s report reads `checkpoint_call_record`. Readers left on
the database: `v_prediction_lineup` (the /predictive page) from
`current_date-7`, which a keep of 7 never touches; `day_review` 4 days; the
rest a day or less. Migration `20261215120000` (sql
`ad4_checkpoint_tables_keep_a_week.sql`) re-states `prune_prediction_checkpoints`
and `prune_variant_shadow` with only the floor and its message changed. It is
NOT applied live. After merge and that apply, the next 02:36 UTC nightly
(`AD4_PRIVATE_RETIREMENT` on) exports, verifies and commits, then prunes,
target dates before `current_date-7`; until it is applied, the old functions
refuse a keep of 7 and these two datasets prune nothing. Estimate of space
freed on the first such night (16 Dec): rows dated before 9 Dec in the mirror
(commit 7eb90df), 18,487 checkpoint rows and 49,244 variant rows, scaled by
each table's size per row on 15 Dec: about 100 MiB and 50 MiB, an estimate
assuming bytes spread evenly over rows; the prune frees pages for reuse, and
the file shrinks only on a rewrite. Whether the original-side guard holds the
checkpoint prune that night: not measured.

**The full prediction checkpoint rows can go to the archive (13 Dec).** New
dataset `checkpoint_rows` exports `prediction_checkpoints` through
`v_prunable_prediction_checkpoints` and prunes it with
`prune_prediction_checkpoints`: target dates older than 40 days, floor 36
because `forward_audit` reads 35. Which rows are offered depends only on the
target date. A committed prune is held, and the dry run says why, while a
doomed row is younger than the mirror (decided since yesterday), while any
foreign key still points at the table (apply `20261213190000` first), while a
doomed call is missing from `checkpoint_call_record` or differs from it, and
while a doomed first call of its slot has no original-side record yet. The
delete claims the append-only guard's archive exemption and checks its count.
`v_wx_frozen_learning` and `v_city_predictor_pairs` shrink to 40 days with it;
no code reads them. Bytes freed: not measured. Migration `20261213200000` is
NOT applied live; it needs `20261213160000` and `20261213190000` first. With
`AD4_PRIVATE_RETIREMENT=on`, merging this and applying the migration starts
nightly removal of these rows once each is archived.

**The outcome banking, the nightly learner and the outcome table's key read
the call record (13 Dec).** Three of the whole-history dependants of
`prediction_checkpoints` move onto `checkpoint_call_record`, which keeps every
call's ladder and market and is never pruned: `fact_checkpoint_outcome`'s
foreign key now references the record (before, its NO ACTION key refused every
delete of an old call), `bank_checkpoint_outcomes()` reads the record (same
function as `20260926090000`, only the source table changed), and
`strategy_learn` reads the record for every settled day. A call whose market is
confirmed after its full row has left is still banked, with the same scores.
Nothing is pruned. Still in the way of an archive of `prediction_checkpoints`:
the original-side fallbacks for calls frozen before 11 Nov, `forward_audit`'s
35 days, and `v_wx_frozen_learning` / `v_city_predictor_pairs` (no window, no
code reader found). Migration `20261213190000` is NOT applied live; it needs
`20261213160000` first.

**The scoreboard's views read a narrow record of every call (13 Dec).**
`prediction_checkpoints` is the largest table not yet archived (105.5 MiB,
about 19,800 rows on 13 Dec), and four readers want all of its history: the
checkpoint scoreboard and hit record and each city's daily status (through
`v_checkpoint_calls`) and the calibration page (`v_city_calibration_forward`).
None reads the ladders, inputs or `predictive_context`. New append-only table
`checkpoint_call_record` keeps only the columns those two views read, plus
the published ladder (`probs`), which the outcome banking and `strategy_learn`
also need (about 1,682 of a row's 12,030 bytes of text in the mirror's copy of
18-19 Nov),
filled once from every call and then by an after-insert trigger in the same
transaction; both views move onto it, and the install refuses if either
returns anything different. Nothing is pruned. Still blocking an archive of
`prediction_checkpoints` (census, from the code): the
`fact_checkpoint_outcome` foreign key (NO ACTION) refuses every delete;
`strategy_learn` reads every settled day and its market weight needs 40;
`bank_checkpoint_outcomes` reads every unbanked row; the original-side
fallbacks (`resolve_original_side_history_rows`, `original_side_source`) read
calls frozen before 11 Nov from it; `forward_audit` reads 35 days; and
`v_wx_frozen_learning` and `v_city_predictor_pairs` have no window (no code
reader found). Migration `20261213160000` is NOT applied live.

**The engine variants' shadow calls get an archive dataset, `variant_shadow`
(13 Dec).** `variant_shadow_checkpoints` (53.2 MiB, about 51,856 rows on 12
Dec) was append-only and never pruned. Its readers, from the code: the
database ones read at most 35 days (`forward_audit` by `target_date`;
`day_review` 4 days; `current_shadow` from yesterday; `wxrd_live` 6 hours;
`v_prediction_lineup` 7; `record_model_versions` 2), and the research tools
read the mirror, which keeps every row. No foreign key points at it;
`decisions.prediction_id` names a call softly. That does not move the set
`v_prunable_variant_shadow` offers (Codex on #571: the run prunes `decisions`
between this export and this prune); a committed prune refuses while a live
decision still names a doomed call, and the next night finishes the same
file. `prune_variant_shadow` keeps 36 days at
least (40 wanted), refuses a row the mirror may not have, a signed manifest,
or a count that differs from the archive's, and deletes by claiming the
append-only guard's transaction-local exemption (`ad4_70`). target_date never
changes, so the set one cutoff offers is the same at the export and the prune.
Retirement gate: no job reads the dataset from `data/archive`, so it may
retire. The migration (`20261213130000`) is NOT applied live; it re-states
`request_reclaim` and comes after the job log's two. Not done:
`s10_shadow_checkpoints` (`strategy_learn` fits the market weight on every
`rd1` row; `v_decision_prediction` links old decisions to their S10 row),
`prediction_checkpoints`, `resolution_verdicts`, `bands`.

**The job log's prunable set is fixed by the cutoff (12 Dec, Codex review of
#569).** A row older than an exported cutoff could become prunable after the
export, when its job and status ran again; the prune's exact count would then
exceed the file and the stranded-export recovery would refuse every night.
`v_prunable_ingest_log` now gives each row `prunable_after`, the time a row
superseding it under every protecting order had itself been logged, and the
export and the prune both filter on it. At one cutoff the set depends only on
rows older than that cutoff, so later runs cannot change it. Each job and
status keeps its newest row before the cutoff until a newer one ages past it.

**The job log gets an archive dataset, `job_log` (12 Dec, row removal still
off).** `ingest_log` (100.7 MiB on 12 Dec) was never pruned. Its readers, read
one by one in the code (not measured on the database): none needs all
history, but several need one particular old row. `v_prunable_ingest_log`
offers a row only when it is older than 16 days (`v_outcome_pipeline` reads
15 days from midnight) and it is none of: the newest per job and status under
every order a reader uses (`should_run`, `v_workflow_runs`, `v_job_last_ok`,
`v_calibration_status`, the trade ingest and backfill cursors); an archive_*
ok row naming `archived_through` or `asset` (`prune_boundary`,
`observation_cut`, `prune_was_recorded`); the newest `P0.4_trade_history` row
with `since` (`prune_trades`' ingest mark). `prune_ingest_log` refuses below
16 days, counts exactly and rolls back if a kept row went. The dataset is
named `job_log`, not `ingest_log`, because weather_history names the table
and the retirement gate would read that as an archive read. How much it
frees is not measured: the dry run's first count comes with the night run
after merge.

**live_capture's record is named on the command line (12 Dec).** The 7 jobs
reached `live_reader` as a library; its one read of `data/archive`
(`record_files`, the default of `--record`) ran only in the `live_reader.py`
and `sdyes_forward.py` command lines, which no workflow runs. The jobs read
live inputs from the database and the private mirror (`capture_history`).
After retirement that default would have read a source archive that stops
where retirement starts, and built rows from an incomplete record without a
word. Both command lines now require `--record`; the library reads no
archive. Measured on this branch: `unmounted_readers(dataset="live_capture")`
is empty, and `retirable` allows all 19 datasets. Nothing is switched on.

**The storage receipt shows the whole database (12 Dec).** The 12 Dec list
named 15 tables holding 1,536.5 MiB of 2,162.5. `v_storage_report` lists only
public tables, so the other 626.0 MiB was partly tables past the 15th and
partly what the view never shows: `arbdesk_private`, materialized views and
the catalogs. The receipt now lists 40 tables and adds `public_tables_mib`
and `outside_public_tables_mib`, from one read of every public table (a read
that returns 1,000 rows may be cut short and is refused, not summed). The
next nightly run measures both.

**Six large tables with no archive dataset: who reads them (12 Dec, from the
code; not measured on the database).** `resolution_verdicts` (49.5 MiB) is
never pruned by design (plan v2 P4.5) and the nightly `--restore-verdicts`
would put rows back. `bands` (41.5) is held by NO ACTION foreign keys from the
paper and settlement tables and joined by kept books and edges.
`prediction_checkpoints` (102.9) is immutable, referenced by the immutable
`fact_checkpoint_outcome`, and read for all history by `strategy_learn`, the
hindsight and scoreboard pages and `v_city_calibration_forward`.
`s10_shadow_checkpoints` (42.2) is read for all history by `strategy_learn`.
`variant_shadow_checkpoints` (53.2): only `forward_audit` (35 days) reads
past a few days. `ingest_log` (100.7): a prune would have to keep the newest
row per job and status (`prune_boundary`, `prune_was_recorded`,
`v_workflow_runs`, `v_calibration_status` and the trades backfill read them).
So these 390.0 MiB do not leave with a plain age cut.

**Growth since the prunes stopped**, from each night's storage receipt
(`storage_acceptance.py` in the archive run's log): 912.3 MiB on 12 Nov,
1,100.3 on 19 Nov (20-30 Nov failed before the receipt), 1,299.6 on 2 Dec,
1,389.1 on 3 Dec, 1,570.0 on 5 Dec, 1,734.5 on 7 Dec, 1,925.1 on 9 Dec,
2,087.6 on 11 Dec: 788.0 MiB in the 9 days from 2 Dec, 87.6 a day. Which
tables hold it is not measured yet; the first largest-tables list (#561) comes
with the 12 Dec run. One lead to check against it: `predictive_validation`
rewrites `derived_city_prediction_validation` four times a day (10 Dec:
44,365,638 + 13,313,418 + 26,313,957 bytes of report JSON at 08:36, 14:36 and
20:36Z, and 53,095,904 at the 11 Dec 02:36Z run, every row's fingerprint
changed); whether that churn leaves the table bloated is not measured.

**The first largest-tables list, 12 Dec 02:36Z** (run 48920152420 on
`d96dd7f`, `storage_acceptance.py`): database 2,162.5 MiB, 74.9 more than on
11 Dec. Top 15, MiB (approx rows): `trades_observed` 405.3 (666,447),
`live_capture` 231.3 (277,123), `book_snapshots` 178.3 (283,413),
`paper_resolution_evidence` 105.1 (8,832), `prediction_checkpoints` 102.9
(19,497), `ingest_log` 100.7 (38,600), `edges` 70.5 (185,722),
`variant_shadow_checkpoints` 53.2 (51,856), `band_probabilities` 52.0
(176,838), `resolution_verdicts` 49.5 (60,123), `s10_shadow_checkpoints` 42.2
(27,849), `weather_forecasts` 41.8 (70,179), `bands` 41.5 (56,428),
`derived_model_forecast` 32.2 (104,295), `derived_city_prediction_validation`
30.0 (1,128). They hold 1,536.5 MiB; 626.0 MiB is in smaller relations. The
validation table's four rewrites a day leave it at 30.0 MiB, so it is not
where the growth is.

The same night's retirement plan (dry-run prunes, nothing deleted) would
take 1,474,283 rows: trades 621,600 of `trades_observed`, live_capture
255,379, edges 85,580, books 81,718 and ladders 53,275 of `book_snapshots`,
forecasts 47,710 of `weather_forecasts`, resolution 7,219 of
`paper_resolution_evidence`, probabilities 2,948, and the smaller datasets.
That run predates this PR, so it still shows trades, edges and the other
mount-less datasets as not retirable.

**Archive plan, biggest first.** Space is NOT measured per row; the figures
below assume each table's bytes are spread evenly over its rows, which is an
estimate, and a prune frees pages for reuse without shrinking the files
until a table rewrite (Hassan's yes). Retirable on main today: books,
resolution, forecasts and probabilities, about 167 MiB of row share. This PR
adds trades and edges, about 411 more (trades alone about 378). live_capture
would add about 213, but 7 jobs read it through `live_reader.record_files`
from the source checkout; it needs that reader moved to the private mount.
Even all three together (about 790) leave the database near 1,370 MiB. The
rest needs archive datasets for tables that have none: `prediction_checkpoints`,
`ingest_log`, `variant_shadow_checkpoints`, `resolution_verdicts`,
`s10_shadow_checkpoints` and `bands` hold 390.0 MiB together; the 626.0 MiB
outside the top 15 is not broken down yet (`LARGEST` is 15). So 425 MiB
needs, in order: this PR; live_capture's reader on the mount; datasets with
retention for those six tables; a longer largest-tables list; then, with
Hassan's yes, retirement switched on and a rewrite of the pruned tables.

**Mounts checked on real runs.** Private preservation's scoring mount, 12 Dec
02:53Z: `{"ok": true, "files_verified": 114}`, job success. Tick's mount, 11
Dec 12:36Z: ok, 663 files. Not run since #564 merged: weather_model (weekly,
next 14 Dec 08:36Z), forecasts, backtest, temperature_verify (dispatched only).

Open, in order: check the remaining mounted jobs on their next real runs;
move live_capture's reader to the private mount; tables no archive dataset covers (for example
`book_snapshots_full`) need their own guarded prunes, sized from the nightly
largest-tables list (#561); a prune frees pages but does not shrink files, so
getting under the limit needs a table rewrite, with Hassan's yes; then three
nights under 425 MiB before the plan can be downgraded.

## Private historical worker storage — 2 Dec

PR #541 mounts complete required legacy datasets from one verified private
commit before forecast gap checks, regime reads, skill measurement, station
learning and queued backtests. Private preparation keeps its failure and
commit gates. The forecast ingest remains the first actual producer; model
recipes, frozen predictions, financial rules and learning gates are unchanged.

The legacy seed reconciliation copies exact committed source bytes, validates
complete CSV counts and verifies the private remote publication. A source
revision that shares an earlier private filename is preserved separately;
neither version is replaced. Historical file, original-reader and live-boundary
proofs passed, followed by existing tick and shadow entry-point dry runs.
Whole repository CI and a normal run on the final main remain acceptance
requirements. The tick test now checks the private mount, its pinned identity,
failure behavior and ordering instead of requiring a public archive checkout.

PRs #539 and #540 already provide private retained raw-book reconciliation and
independently restored original-side recovery. Owner-safe app cold reads,
capacity recovery and measured billable egress remain separate open work.
No live retirement, deletion, compaction or billing change is enabled here.

## Original-bucket YES/NO paper integration — 12 Nov

Continuation found an actual intraday encoding defect: frozen noon/peak
contexts contain JSON array band IDs, while the side-source validator split
them as delimited text. The new parser supports both saved encodings and
checks exact ID membership, ordinal bounds, unique complete coverage and open
tails; malformed or changed geometry stays blocked. A database regression
reproduced the false rejection before the fix. Existing immutable registrations
and rejected attempts are retained, without reconstructing missed quotes.
Only newly registered calls use the corrected parser. Deployment, later normal
worker acceptance and real future fill/settlement remain separate gates.

Additive private side quote receipts, explicit inactive paper v2 policies,
settled-cash reservations, existing simulator execution and immutable payout
revisions share one read model across both Predictive history surfaces and
the paper ledger. v1 keeps its original YES/$10 cohort. Native original calls
retain metadata during freeze. Direct NO books, fees, minimum shares, numeric
finance, owner access, bounded storage and verified private restore are gated.
Production activation of the mixed preset and real forward fill/settlement
acceptance remain separate from source deployment. Model weights and frozen
prediction accuracy are unchanged. Source checks and later live receipts must
be reported separately; no accuracy improvement is implied.

## Sparse market source-learning guard — 11 Nov

Live validation found 8/10 recent early calls lacked two-sided books on every
band. Valid source evidence must still freeze and train. Complete market
comparisons use the existing bounded Tick marks; incomplete/invalid markets
stay uncomparable and cannot enter promotion validation. No original packet or
production forecast is rewritten. Coverage distinguishes source and market
availability. The integrated build remains held pending actual forward gains.

## Integrated city ensemble build — 11 Nov

The build in `docs/CITY_ENSEMBLE_BUILD.md` connects all-city pre-day capture,
seven-source early candidates, private recency-weighted city learning,
intraday source/weather/history/market features, stricter incumbent AND market
gates, and visible capture/readiness status. Original calls and existing fixed
trials are preserved. Production promotion and accuracy claims remain gated
on later original forward calls, not source deployment. Acceptance results
are recorded in the PR; the next normal capture/learning runs remain required.

## Learning history integrity — 10 Nov

Calibration must not fit or replace state after the verified older-history
reader fails. Previously its error was recorded and fitting continued on the
30-day reporting slice. The learner now fails before any fit, state write or
report refresh; score-only runs retain their independent path. This does not
relax chronological validation, infer missing inputs or activate held models.
Current source history was readable during diagnosis; this failure path is not
established as the cause of the present insufficient-date holds. PR CI and a
subsequent normal learning run remain acceptance gates.

## Shared weather forward experiment — 3 Nov

### Weather-label completeness repair — source checkpoint, not deployed

AWC collection reads bounded overlapping windows ending in the past and
cross-checks them against independently seen reports. Partial/stale replies,
conflicting versions and parser failures cannot certify absence or enable
fallback. Successful replies and failed retrieval receipts retain provenance.
A retained-response reviewer prepares append-only disputes without replacing
the original response or inventing a recovered maximum. A clean narrow review
does not certify full-day coverage.

Forecast post-processing reads the verified forecast projection and requires
a matching venue reading. A bucket-derived proxy is excluded from its point
error/width fit, with eligibility counts in existing run reporting. Existing
shared-weather experiment parameters, serving paths and schedules are unchanged.

This checkpoint still needs the full required Python 3.11 suite, source PR
checks, permitted deployment and a subsequent real collection/learning run.
Local focused tests and database contracts alone do not establish deployment
or improved accuracy. Live evidence reviews and their receipt verification are
recorded separately from source deployment.

One fixed global bounded model augments the original early forecast with
hourly weather actually received before its decision. No market or outcome
features, city-model selection, historical call rewrites or unbounded fits.
Fitted artifacts and research exports stay private. Public source and tests
carry no fitted coefficients or private research inputs.

The separate new storage keeps server-stamped original candidate calls and
immutable scores. Existing prediction tables, constraints, triggers, grants,
trading settings and schedules are unchanged. A fixed cohort and twenty-date
window bound collection; the normal nightly mirror retains safe call/score
evidence. Morning collection needs saved seasonal and received forecast peak
leads of at least one hour. These are as-of expectations, not realized peaks.

The Predictive page shows the candidate separately, with local issue times,
training cutoff, fixed future evaluation dates, coverage, pending labels,
paired incumbent/market scores and heartbeat errors. Only actual future calls
after private registration can count. Earlier live captures remain outside
formal evaluation. No automatic production promotion or portfolio activation.
Production deployment and verified capture receipts are recorded separately.

## Trade API retirement repair — 3 Nov

Production follow-up: both trade collection paths reached the mandatory
progress receipt, then failed because the shared RPC client decoded the
successful empty HTTP 204 acknowledgement as JSON. Accept void receipts
without decoding a body; non-void malformed JSON and HTTP failures still
fail. Original saved marks, condition cohorts, predictions and data remain
unchanged. Recovery acceptance requires a real run after this correction.

The trade collector and discovery-history reader migrate to Data API v2:
condition cohorts, explicit response envelopes, exact cursor finality and
client-side date windows. Partial collections retain their original mark and
opaque cursor. A mandatory progress receipt precedes any insert, so a crash
or failed final summary cannot advance the mark past unread trades. The
research reader shares that protocol. Existing deduplication, workflow
schedules and prediction freezes are preserved. Production recovery and
verification are recorded separately from source validation.

Resumed ranges include newly discovered conditions before advancing their
completed prefix. A fixed upper timestamp separates collection cycles, and
unread conditions remain retained even after their markets close or leave
the rolling discovery window.

Validation reports retain a canonical payload fingerprint. The scorer reads
only prior metadata and model-selection state; identical derived reports
refresh their as-of timestamp through an exact-row concurrency guard instead
of rewriting their full JSON. Changed reports retain all evidence and use the
existing bounded writer. Loading, preparation, payload writes and freshness
updates are measured independently. Original calls and scores are untouched.

## Partial weather recovery and explicit training readiness — 3 Nov

The forward-only refresh retries unanswered cities in smaller cohorts and
retains each independently received response when another city still fails.
It keeps the existing request deadline and complete-local-day requirements;
no historical call or learned parameter is changed. Replacement-cycle status
now distinguishes a training window that predates recorded inputs from
missing original calls, insufficient complete dates and missing input
receipts. Eligibility thresholds and promotion gates remain unchanged.

## Miami day-ahead failure trace and input lineage — 31 Oct

Read-only live queries of `v_day_max_original_calls`, `band_probabilities`,
`model_versions` and `fact_band_outcome`, and the retained 24/25 Oct
`derived_mos_forecast` mirrors, isolate the two evening-to-late reversals:

- 23 Oct: the evening centre was 27.904C; the late served centre was
  27.493C. The exact matching retained MOS input names station centre
  27.558C and MOS centre 27.429C. At the stored 0.7888C width, replaying the
  engine's lattice gives the station centre 43.8382% on 82-83F versus
  40.1541% on 80-81F; the served blend gives 41.8289% versus 42.2744%.
  Thus the MOS blend's -0.065C shift crossed the bucket boundary and hurt
  this one exact-bucket outcome. This is retrospective attribution, not
  forward evidence for disabling MOS.
- 25 Oct: the evening centre was 27.681C; the late station centre was
  27.310C and MOS centre 27.335C, yielding served 27.323C. MOS moved the
  late station forecast +0.013C; the station forecast already favoured the
  losing 80-81F bucket. Disabling MOS does not repair this failure.

One confirmed recording defect prevents reliable version-level attribution:
forecast version `686b6271-0ad7-419e-b214-d6ab047535e3` is shared by ten
city-days; its config records Los Angeles's 25.204C combination, while
Miami's own probability rows under it carry 27.323C. The registration cache
keys on `(kind,label)`, but the label previously named the shared recipe/run
and its config contained city-specific values.

The repair gives new station forecast inputs a deterministic identity over
their config, including city and target date. Complete source combinations,
station/MOS component centres, input run bounds and MOS calibration evidence
are copied into each new checkpoint's existing forecast-input context.
Original probabilities, outcomes and historical version rows are preserved.
The regression reproduces the measured LA/Miami collision through the real
registration cache and compares actual pricing probabilities with the old
label behaviour. No predicted-accuracy gain is claimed from this lineage fix.

The complete database contracts passed. The first Python 3.11 run reached
4,893 passing tests, with two failures: one archive fixture was still being
restored in the sparse checkout, and the fixed-variant isolation fixture
unexpectedly admitted the newly generated automatic challenger. The restored
archive replay tests pass; the variant fixture now isolates its explicitly
configured frozen variants from both automatic registries. Its complete
19-test module passes. Final complete Python 3.11 validation: 4,895 passed,
9 skipped (233.41 s). The complete database contracts passed. The original
main-branch provenance function reproduces the LA/Miami collision; the repaired
function gives the two inputs distinct identities.
No serving setting,
portfolio allocation, schedule or historical record has been changed.

## Paper execution audit follow-up — 28 Oct

P5.2 re-tests now count only trades opened after the latest recorded
`suspended -> shadow` transition. Earlier and late-closing old trades still
compound ledger equity, but cannot immediately repeat the old suspension;
the existing minimum sample and loss bound remain unchanged. Promotion does
not reset the re-test boundary. No historical trade is rewritten.

The settlement sweep keeps held inventory eligible even when another collector
already proved its condition. It reuses retained fully verified payloads, or
recaptures Gamma/CLOB evidence after payload archival, before the existing
idempotent payout RPC. Compact verdicts alone cannot authorize a payout.

Paper Trades displays the latest hourly execution receipt separately from the
legacy signal chain, labels suspended strategies in the desk selector, and
shows their 14-day eligibility time without offering an ineffective Start.
No portfolio allocation, risk limits, or workflow schedules change.

## The six frozen cities — 15 Nov: not shown profitable; one ledger from 16 Nov

Hassan, 15 Nov: "Is this strategy profitable. And how much profit did we make to
date." and the six cities to freeze: YES Shanghai, Helsinki, Amsterdam; NO
Houston, Austin, Sao Paulo. Section 13 of `docs/STRATEGY_STUDY_2026-11-15.md`;
`tools/frozen6_study.py` rebuilds `data/eval/frozen6_2026-11-15/result.json`;
the rule is fixed in `docs/FROZEN6_PREREG.md` (`frozen6-v1`).

- **Profit to date** (the 18 trades of 12-14 Nov, the $30 account staking
  equity / 7.5 a trade, fee included; an earlier version of this entry used
  $100 a trade, which was not his rule): as the list stakes it, $67.51 (+$37.51)
  at the evening call's frozen book and $45.69 to $47.79 (+$15.69 to +$17.79) at
  the live book of his recording window; on cash that had settled, +$0.70 to
  +$1.31 at the live book.
- **Profitable? Not shown.** The six cities over the live books (33 evenings,
  194 trades): +1.4%, -0.4%, -2.0% a dollar, intervals about +-12 points;
  the same rule on every city -9.6%. In-sample: the cities were chosen on this
  record, and a city's rank does not carry forward (+0.06).
- **Forward ledger:** `python tools/frozen6_study.py --ledger` from 16 Nov;
  first look at 23 valid dates, last at 46.

## Hassan's Codex test, 12-14 Nov — 15 Nov: the trades check out; three days are not evidence

Hassan, 15 Nov: his Codex test of the three-YES / three-NO strategy "is up
+98% supposedly", with the 18 trades listed. Section 12 of
`docs/STRATEGY_STUDY_2026-11-15.md`; `tools/codex_trade_check.py` rebuilds
`data/eval/codex_test_2026-11-12/result.json` from the list
(`trades.json`, as pasted).

- **Section 11's "not reproduced" is withdrawn for his trades.** It was my own
  build of the rule. With his list, on the recorded evening-before book with
  the fee, from $30 and staking 80% of the equity a day: +125.0% (+35.5% per
  dollar staked); +84.8% with Buenos Aires on 14 Nov as a loss. That adds a
  whole day's profit before the next day's stakes; replayed settlement-aware
  with the cash in hand (Codex on #515) it is +105.7%, with 3 orders cut to
  the cash and one not placed.
- **Checks passed:** 14 of 15 listed prices are the recorded evening book
  (the other, Shanghai on 14 Nov at 80 cents, is the next morning's); all 15
  venue-settled buckets agree; shares and P&L follow from the stakes. The list
  has no fee ($1.38 on these trades).
- **Why it is not evidence yet:** 18 trades on 3 dates; one trade is 36% of the
  profit; on 14 Nov two buckets (Helsinki, Warsaw NO) are not the model's pick
  and, on the model's pick, the three days return +31.4%; three 14 Nov
  outcomes are not settled in our record (Buenos Aires conflicts with our last
  call).
- **Hassan's answers (15 Nov):** selection is 23:30 Beirut (21:30Z) on frozen
  forecasts for the next day; "no ranking, just what historically was accurate
  and what wasn't". At 21:30Z the evening-before calls of Buenos Aires, Miami,
  Houston and Austin do not exist yet (they are made at their own 18:00), yet
  10 of the 18 listed trades use them and the 8 with a price match those later
  books: the run's inputs came after 23:30 Beirut. On what existed at 23:30 the
  listed buckets give +135.1% (day-end) / +65.3% (settlement-aware); on the
  model's pick at that call +35.5% / +36.8%, and 14 Nov loses.
- **Hassan's second answer (15 Nov):** "Codex is selecting the 6 cities and im
  recording them 11 to 2am beirut time" (21:00Z-00:00Z). The listed prices are
  the evening call's frozen book, hours before that window for Asia and
  Europe. At the live book of the three hourly `live_capture` snapshots inside
  it the same 18 trades give +52.3% to +59.3% on $30 under the list's staking
  (+18.7% to +20.4% per dollar staked, against +125.0% and +35.5% at the
  frozen call books) and +2.4% to +4.4% settlement-aware. The Shanghai trade behind
  36% of the profit is listed at 0.22; its ask in the window was 0.41-0.48.
- **The rule as described** (hit rate, cities picked on outcomes settled by
  21:30Z): all history -8.9% over 278 trades (-18.1% to +0.8%); no
  window of seven separable above zero; all-history does not reproduce the six
  cities (some are mid-table), a ten-day window does better (12 of 18);
  12-14 Nov is the best of 45 runs of three dates.
- **A forward test needs** 8 dates if the true return is +35%, 23 at +20%, 90 at +10%.
- **Open:** how Codex chooses each bucket (16 of 18 are the model's pick, the
  other two the market's favourite) and where its "historical accuracy" comes
  from; not pre-registered until Hassan gives them.

## The evening-before call, where Hassan trades — 15 Nov: fairly priced, one thin lead

Hassan, 15 Nov: he trades the evening before, and his own test of the
three-and-three rule read "+98% supposedly" over 12-14 Nov. Section 11 of
`docs/STRATEGY_STUDY_2026-11-15.md`; `tools/evening_rules_study.py` rebuilds
`data/eval/evening_rules_2026-11-15/result.json`.

- **Agreement decides it.** The model's pick is the market's favourite on
  53.6% of 2,336 calls. When they disagree the model is right 25.1% and
  the market 46.3%.
- **YES on the model's pick against the market:** -18.1% a dollar
  (1,084 trades), wholly below zero in both halves.
- **The one positive estimate:** YES when they agree and the model gives 50%
  or more, +12.1% over 53 trades (90% -6.8% to +30.1%); best of
  nine rules; about 285 trades (275 days) to settle. Not pre-registered:
  Hassan has not asked for it.
- **Costs:** the market's favourite returns +1.9% at the midpoint with no fee
  and -3.4% at the ask with it.
- **The +98% is not reproduced:** the same rule on 12-14 Nov gives +3.6%
  (14 trades, cities by hit rate) or -23.9% (13 trades, by past return). His trade
  list has not been seen.

## YES on the three best cities, NO on the three worst — 15 Nov: not supported

Hassan, 15 Nov: "bet YES on the top performing 3 cities, and NO on the least
performing ... recommend to me the 6 cities". Section 10 of
`docs/STRATEGY_STUDY_2026-11-15.md`; `tools/city_sides_study.py` rebuilds
`data/eval/city_sides_2026-11-15/result.json`.

- **Traded forward** (cities chosen each date on their outcomes settled before
  its first call): both legs lose at every call, from -2.6% a dollar at the
  morning call (90% -13.7% to +8.6%) to -34.3% one hour after the peak.
- **The NO leg** had a positive return in 0 of 12 tests; no test of 24 had an
  interval above zero.
- **Codex on #512, fixed before merge:** the first version ranked cities on
  outcomes not yet settled at the call, and dropped a NO whose pick had no
  ask. The same settled-only rule now applies to the study's section 5
  (cities chosen by past profit); its figures moved by up to 4 points and its
  conclusion did not.
- **A city's rank does not carry forward** at the evening and morning calls
  (rank correlation +0.06 and -0.07 between halves of the record).
- **The six cities the rule names at the morning call** (record to 14 Nov):
  YES on NYC, Miami and Helsinki; NO on Buenos Aires, São Paulo and Beijing.
  On the record that chose them they return +14.0%; that is hindsight.
- **No capital and no shadow registration:** it is Hassan's own test.
- **Hassan trades the evening before** (15 Nov: "We're trading evening before
  / night before the trade date"). At that call the rule names YES on
  Amsterdam, Miami and Helsinki, NO on Busan, São Paulo and Buenos Aires.
  Traded forward there: both legs -7.6% a dollar (90% -17.2% to +2.2%, 248
  trades); +8.8% on the record that chose them. The morning fix and
  `postpeak-v1` are not at the time he trades; `own_w:v1` is the one open
  test that scores the evening-before call.

## Two shadow tests fixed — 15 Nov: `postpeak-v1` and `own_w:v1`

Hassan, 15 Nov, on the two shadow proposals of the audit and the strategy
study: "Yes do whats recommended and necessary". Both are pre-registered and
scored from the repository's record. Neither prices, trades, writes to the
database or adds a schedule (Rules 6 and 7).

**`postpeak-v1`** (`docs/POSTPEAK_PREREG.md`, `tools/postpeak_forward.py`,
`data/eval/postpeak/design_2026-11-15.json`).
- **Rule:** at the first post-peak call, YES on the top bucket when the model
  gives it 0.90 or more and its recorded ask is below 0.97; one dollar a
  trade, held to settlement.
- **On the study's dates** (they chose it): 80 trades, +4.3% a dollar (90%
  -0.6% to +8.8%); +2.4% without its best date; the same call below 0.90
  returns -13.8%.
- **Forward from 16 Nov.** First look at 110 graded trades (it can only stop
  the test), last at 220 (80% power at +4.3% and the study's spread). At the
  study's 2.76 trades a day that is about 40 and 80 days.
- **Next:** `python tools/postpeak_forward.py --count` (counts only) until a
  look is due; then `--look 1 --out data/eval/postpeak` and append the result
  to the prereg.

**`own_w:v1`** (`docs/OWN_W_PREREG.md`, `tools/own_w_forward.py`,
`data/eval/own_w/design_2026-11-15.json`).
- **Candidate:** the station bias learned from the served forecasts' own
  errors, each model weighted by its skill at the city, under Rule 11 (5
  city-days before a cell leaves its pool; bias within 3.0 C; skill 0.5 to
  2.0; steps of 0.25 C and 0.10 a night; versioned).
- **On the study's dates** (they chose it), 32 dates: evening-before call
  +0.0156 log loss (90% +0.0112 to +0.0196), morning call +0.0355 (+0.0277 to
  +0.0434) over the combination as it is. Rule 11 costs under 0.002 against
  the study's unbounded recipe. It does not reach the market.
- **Forward from 17 Nov.** First look at 20 valid dates (about 9 Dec), one
  more at 40 if that is insufficient. Accepted only if the gain's interval is
  above zero at both calls.
- **It is a replay of the mirror, not a live capture:** the database was not
  reachable, and the nightly learner is untouched. An acceptance is a proposal
  to build it into the nightly fit.
- **Next:** `python tools/own_w_forward.py --count` until a look is due.

**The morning fix is switched on (15 Nov 12:31Z).** Hassan: "proceed to the
migration". `supabase/migrations/20261115120000_same_day_station_pricing.sql`
was applied through the Supabase connector; the database lists it as
migration `20261115123157 same_day_station_pricing`.
- **Not verified before applying:** the settings in force and the corrected
  rows. The connector offered no SQL read in this session, and its notebook
  route was refused by the session's permissions. The migration only inserts
  the `station_same_day_pricing` row, and does nothing if the row exists.
- **To verify on real runs** (scheduled for 16 Nov 11:15Z): in the mirror,
  morning first calls decided after 15 Nov 12:36Z should carry
  `forecast_model = station_correction`. On target dates from 12 Nov, all 141
  morning rows in the mirror read `open_meteo_forecast`.

## Strategy study — 15 Nov: no rule on the predictions paid at the book's prices

Hassan, 15 Nov: "devise the best most profitable strategy based on the
predictions", YES or NO, across cities by accuracy. The study is
`docs/STRATEGY_STUDY_2026-11-15.md`; `tools/strategy_study.py` rebuilds it into
`data/eval/strategy_study_2026-11-15/result.json`.

- **Replayed:** 158,650 candidate trades from 9,504 served first calls (25 Sep
  - 14 Nov), bought at the recorded touch with the taker fee, held to
  settlement, one dollar a trade. Rules compared on dates to 31 Oct; the
  holdout (1-14 Nov) read once.
- **Betting where the model sees an edge:** 132 variants on the development
  dates, none with an interval above zero, 101 wholly below. Best: -6.6% a
  dollar.
- **The market alone, and the model's top pick:** every price range and every
  checkpoint loses or is not separable from zero.
- **Cities chosen by their record:** loses walk-forward; the ten best cities
  return +17% to +18% only when picked afterwards.
- **Post-peak rule** (top pick at 0.90 or more, offered below 0.97, one hour
  after the peak): +6.7% on development (55 trades), -1.2% on the holdout (25
  trades), +4.3% over both with an interval that includes zero.
- **Recommendation:** no capital on any rule; accuracy first. The post-peak
  rule is the only candidate for a pre-registered shadow test.
- **Follow-up:** that test is fixed as `postpeak-v1` (above).
- **Not tested:** resting orders, exits before settlement, the direct NO book.

## The station correction learns from the served forecasts, skill-weighted — 16 Nov (own_w:v1 live)

Hassan, 16 Nov: "yes for improved station bias learner. But depends on the
timing is nightly the most accurate or what".

- **Timing, measured** (long record, lead 1, 1 Oct 2025 - 15 Nov 2026, 19,592
  city-days, 411 dates; MAE at the station; a scratch run of
  `tools/station_weights_study.py`'s record arrays and fit with the window
  ending 1, 2 or 3 days before the target day): equal weights 0.905 / 0.910 /
  0.912 C, skill weights 0.877 / 0.883 / 0.886 C. Each day of delay costs 0.003
  to 0.006 C (90% 0.002 to 0.0065); skill weights gain 0.026 C (0.024 to 0.028)
  at two days, the freshest possible at the evening call. Nightly is enough:
  the truth arrives once a day. The 04:00Z run leaves the US cities west of New
  York one day staler (their day ends after it), worth about 0.003 C.
  **Correction:** the audit's long-record +0.040 log loss fitted through the
  day before the target day, which the evening call cannot see.
- **Built:** `scripts/station_correction.py` (`fit_weights`, `own_pairs`,
  `learner_of`; `combine` weights the corrected sources when the table carries
  weights). While `settings.station_correction_learner` names `own_w:v1`,
  leads 0-2 are fitted on the served forecasts (`open-meteo-models-current`,
  each model's newest run of each run date) and each source carries a skill
  weight; lead 3 keeps the previous-runs fit at equal weight.
  `refresh_station_forecasts.py` combines with the same weights. Rule 11: a
  weight's prior is 1 (the equal weight in force), bounds 0.5 to 2.0, at most
  0.10 a night, 5 city-days before a cell leaves its pool, versioned; a lead-0
  bias with no night before it steps from the lead-1 cell the engine used for
  lead 0.
- **Proved before switching:** switched off, the new code wrote the same rows
  as `main`'s on the mirror as of 8 Nov, both directions: 1,008 cells, 141
  widths, 541 corrected forecasts, 0 differences. Switched on, that night:
  43,673 served-forecast pairs (one per city, target day and lead), 1,008
  weighted cells, weights 0.9 to 1.1 (739 held by the step), corrected
  forecasts moved by 0.068 C on average (0.30 at most). The weight target
  equals `tools/own_w_forward.target` (`tests/test_station_correction_own_w.py`).
- **Codex on #521, three findings, all fixed:** a city or source with no data
  tonight served its pool's weight unstepped (now at most 0.10 from the weight
  in force); the nightly log scored only the previous-runs fit (it now scores
  own_w on the served forecasts by lead: mirror 8 Nov, 14 days, lead 1 raw
  1.071, own bias at equal weight 0.857, weighted 0.828 C; lead 0 0.983 /
  0.743 / 0.711; lead 2 1.179 / 0.961 / 0.940); and samples were grouped by
  UTC run date, so two refreshes of one local day west of UTC counted twice.
  The shadow study (`tools/station_weights_study.Fits`) grouped the same way;
  its numbers are reported as measured.
- **Migration:** `20261116130000_station_correction_learns_from_served_forecasts.sql`
  adds `learner`, `rel_weight`, `pooled_rel_weight`, `prev_rel_weight` (bounded
  0.5 to 2.0) and seeds the switch on. Setting `enabled` false returns every
  lead to the previous-runs fit at equal weight on the next run.
- **Not changed, stated:** the station width is still fitted on the
  previous-runs combination's errors, so it is a little wide for a centre that
  is nearer the station; the station model (MOS) blend is unchanged. The
  truth is the production labels (`settings.truth_labels`), where the shadow
  test used the station maximum.
- **To verify on the next nightly run:** cells for leads 0-2 carry
  `learner = own_w:v1` and a weight, lead 3 `p39`; the evening-before and
  morning calls price from the new combination.

## Learning held for lack of dates — 16 Nov: minimum training sample 20 -> 10

Hassan, 16 Nov: "WHY ISNT THE FUCKING LEARNING IDLE ... THIS NEEDS TO FICKING BE
ACTIVE", then "Yes for learning".

- **Measured** (`data/eval/wxpredict/city_calibration/2026-11-16.json`): 391 of
  391 cells held. Calibration of the same-day model by city and phase (141
  cells) and model choice by city and horizon (188) had at most 9 older
  training dates of the 20 required; early-city strength (124) had at most 3;
  the seven-source ensemble (126) 4 learning dates. Most cells already had 13-14
  later validation dates of the 10 required. Their histories start on 24 Oct
  (rows before it came from a different observation feed) and 1 Nov (earlier rows
  lack a verified freeze or use an older recipe).
- **Not idle:** the station correction moved 995 of 1,008 cells on 15 Nov (mean
  step 0.030 C); the station model and the station width refit nightly.
- **Changed:** `min_train_dates` 20 -> 10 in `wx_city_calibration`,
  `city_model_selection` and `early_city_adaptation`, with the reason in each
  constant. Unchanged: 10 unseen later dates, the interval and no-regression
  gates, the bounds, the steps and the versions. The seven-source ensemble keeps
  its 20 (not part of this decision).
- **To verify on the next nightly run:** the cells with 10 or more older dates
  are fitted and each reports applied, revalidated or held by its validation
  gate (not by its sample).

## Model audit — 15 Nov: the same-day forecast path prices from the station correction

Hassan, 15 Nov: audit the prediction model city by city, its learning and
calibration, and implement what needs improving. The audit is
`docs/MODEL_AUDIT_2026-11-15.md`; its numbers are rebuilt by
`tools/model_audit.py` and `tools/station_weights_study.py` into
`data/eval/model_audit_2026-11-15/`.

- **Found:** the morning call scored worse than the evening-before call
  (17 Oct - 14 Nov: top pick 34.6% against 39.4%, log loss 1.681 against
  1.518). At lead 0 the engine dropped the station-corrected combination and
  priced from the public forecast less a per-city bias.
- **Evidence:** `sd_corr:v1`'s forward rows, split by what served the call.
  Against the forecast path the corrected ladder gains at every same-day
  checkpoint (morning +0.2413 log loss, 90% +0.2044 to +0.2814, 1,866 calls,
  41 dates); it loses only to `wxrd3`. Not pre-registered; the morning gain on
  the 20 dates after the first look is +0.2320 (+0.1864 to +0.2758).
- **Built:** `probability_engine` prices a same-day call on the forecast path
  from the combination's own centre and stored width while
  `settings.station_same_day_pricing` is on. `wxrd3` keeps noon and later.
  Day-ahead prices are unchanged.
- **Run on 15 Nov 12:31Z:**
  `supabase/migrations/20261115120000_same_day_station_pricing.sql` (database
  migration `20261115123157`). Before it the engine behaved as before.
- **Acceptance after it is on:** morning first calls carry
  `station_correction:` in `priced_from`, and the morning log loss over the
  next 14 settled dates is below the forecast path's 1.68.
- **Verified on real runs (16 Nov 11:16Z):** in the mirror
  (`data/mirror/prediction_checkpoints`, updated 16 Nov 02:49Z), morning calls
  decided after 15 Nov 12:36Z: 17 rows, all 17 `forecast_model =
  station_correction` and `priced_from = station_correction:station-correction:20`
  (16 for 15 Nov, 1 for 16 Nov). The same field read `open_meteo_forecast` on
  141 of 141 morning calls of 12-14 Nov. Only 17 because most cities' morning
  checkpoint on 15 Nov was before the switch. Not yet measured: the morning log
  loss (needs 14 settled dates, due about 30 Nov, against the forecast path's
  1.68).
- **Measured, not built:** learning the station bias from the served
  forecasts' own history, with skill weights. Mean absolute error on the rows
  served, 12 Oct - 14 Nov: lead 0 0.752 to 0.709 C, lead 1 0.892 to 0.850,
  lead 2 0.994 to 0.963. On the long record, with yesterday's miss added back:
  0.906 to 0.855 C and +0.040 log loss on 9,902 venue ladders. It needs a
  stored weight per cell and a shadow build first.
- **Follow-up:** the shadow test is fixed as `own_w:v1` (above).
- **Checked and not supported:** stale inputs at the evening call (they were a
  median 1.7 h old); a `wxrd3` refit (the challenger scores the same on 13
  dates). More forecast models: not measured (Open-Meteo's daily limit).
- **Not verified:** the settings in force (the mirror's last snapshot is 13
  Oct); the database was not reachable from this session.

## sd_corr:v1 second and last look — 15 Nov: rejected, capture switched off

The pre-registered last look (`docs/SD_CORR_PREREG.md`) was run from the
committed mirror by `tools/p11_sd_corr_look.py`, unchanged; it names the 194
files it read, with sha256 (`data/eval/p11/sd_corr_second_look_2026-11-15/`).
- **Rows:** 41 scored target dates (5 Oct - 14 Nov), 9,292 rows; 104 were left
  out with no graded outcome yet.
- **Pooled log-loss gain, served minus `sd_corr`:** -0.0528 (90% -0.0943 to
  -0.0058).
- **By checkpoint:** morning +0.2413 (+0.2044 to +0.2814). Noon, prepeak_2h,
  prepeak_1h and postpeak_1h are each wholly below 0 (postpeak -0.2044).
- **Top-1:** at those four checkpoints, `sd_corr`'s top-1 is below the served
  Wilson lower end.
- **Verdict: rejected.** The test stops. As the prereg fixes, the capture is
  switched off (`scripts/variant_shadow.py` `SD_CAPTURE_OFF`): no `sd_corr` row
  is read or written from the next tick on main. `da_floor:v1`'s capture is
  unchanged, and the rows already captured stay.
- **Against `da_floor` on the same rows:** `da_floor` minus `sd_corr` +0.0248
  (+0.0076 to +0.0427).
- **The served comparator changed during the window:** 256 engine versions;
  4,987 rows were served on the wxpredict path (since #409) and 4,305 on the
  forecast path.
- **Not done here:** the registry row (`model_registry`, `sd_corr:v1` blind
  shadow) still reads shadow. Moving it to `retired` is a database write this
  session cannot make (no database connection).

## da_floor:v1 second look — due 14 Nov, blocked

The mirror counts 41 target dates with scored rows (4 Oct - 13 Nov, 9,205 rows;
the first look's row definition), so the last look is due. The prereg runs it
as a query on the live database with its md5 checked, and the session had no
Supabase connector on 14 Nov. It was not scored from the mirror instead: over
4-24 Oct the mirror gives 4,671 rows against the query's 4,666. The trigger
retries daily (`trig_01D6fCuEL6KDsHRe1EVPmMeq`). 15 Nov: still no database
connection (the Supabase connector is installed but off in the session).

## sd_corr:v1 first look — 26 Oct: insufficient evidence

The pre-registered first look (`docs/SD_CORR_PREREG.md`) at 21 scored target
dates (5-25 Oct, 4,656 rows; 109 left out with no graded outcome yet), run from
the committed mirror by `tools/p11_sd_corr_look.py` (it names the 114 files
read, with sha256). Pooled log-loss gain, served minus `sd_corr`, +0.0460 (90%
-0.0221 to +0.1094); morning +0.2411 (+0.1771 to +0.3058); post-peak -0.0672
(-0.1444 to +0.0110). Rule 1 fails, rule 2 holds, rule 3 fails at prepeak_2h,
prepeak_1h and postpeak_1h (top-1 below the served Wilson lower end).
**Insufficient evidence**; second and last look at 40 dates (about 13 Nov,
`trig_01PFzq7b8YbCvk6WFf8UiB91`). Against `da_floor` on the same rows:
`da_floor` minus `sd_corr` +0.0595 (+0.0338 to +0.0872). Nothing changes in
serving.

## Handoff — 25 Oct ~11:15Z (session paused by Hassan)

#434 merged (`e9c46e7`): the da_floor:v1 first look, the live_capture prune
check, the weekly-refit research and the display-test date pin. Open, in this
order:
- **Same-day YES pilot evaluator:** `tools/wxpredict/sdyes_forward.py --to
  <last settled date>` on the mirrored record from 13 Oct, counts only
  (decisions, skips by reason, valid dates) until the first look at 20 valid
  dates (`docs/SAME_DAY_YES_PREREG.md`). Not run yet; 13 Oct's books were
  whole (above, Same-day YES pilot row).
- **WP3b parity, 13-15 Oct** (live reader rule rows against the table, then
  arrival against rule): not run yet; its trigger fired late (25 Oct).
- **Weekly refit of wxrd-v3** (`tools/wxpredict/wxrd_retrain.py`, unwired):
  waits on Hassan. Since #409 v3 serves noon onwards, so a refit changes the
  served model (G5), and the model files' home (repository, about 80 MB a
  week, or Release assets) is his choice.
- **Pre-registered looks already scheduled** (they wake this session and count
  dates first): the P3.10 ensemble record test's first look 17 Nov 10:30Z
  (`trig_01KbKRaWUvyM5rVwzkZLZvim`; counted 29 Oct, below the look), da_floor:v1 second look
  (`trig_01D6fCuEL6KDsHRe1EVPmMeq`; due since 14 Nov, waits on a database
  connection, retries daily). sd_corr:v1's second look ran 15 Nov: rejected (above).

## 30 Nov: the platform has been down since 19 Nov 22:36Z (Supabase egress quota)

- **What:** every AD4 clock run since 19 Nov 22:36Z fails. Supabase answers
  every REST request with HTTP 402: "Service for this project is restricted
  due to the following violations: exceed_egress_quota. The project owner must
  upgrade their plan or remove spend caps to restore service." (job logs of
  run 44630149679, 19 Nov 22:36Z, and run 46392058129, 30 Nov 09:36Z). No tick,
  checkpoint, price, nightly fit, archive or paper trade has run since; the
  nightly mirror commits only the market and station-report files it fetches
  from outside the database. **Needs Hassan:** the plan or the spend cap
  (Supabase dashboard, billing).
- **The learning changes of #521, on the nights that ran (17-19 Nov):**
  - The station correction went live on 17 Nov as built
    (`data/mirror/derived_station_correction`): leads 0-2 `own_w:v1`, 329
    cells each; lead 3 `p39`, 329 cells. First-night weights 0.9 to 1.1; 18 Nov
    0.8 to 1.2. Of 987 stepped weights, 0 moved more than 0.10.
  - Model choice by city and horizon learns
    (`data/eval/wxpredict/city_calibration/2026-11-19.json`): 179 cells with 10
    or more older dates. 61 validated, 112 held by their unseen-date gate, 6 kept
    a still-fresh previous choice; one cell switched on 18 Nov.
  - **Failed: same-day calibration by city and phase.** 93 cells had 10 or
    more older training dates on 19 Nov and every one was still held for
    "insufficient ... dates": its pooled sample has its own gate,
    `min_pool_dates` 20, which #521 missed (12 of 20 available). Lowered to
    10 here, the same decision; `min_pool_rows` 200 is unchanged.
  - Early-city strength: at most 6 older dates on 19 Nov; not yet 10.
- **Morning log-loss acceptance (due 30 Nov): not measurable yet.** 4 settled
  target dates (15-18 Nov, 137 scored first calls) before the outage, against
  the 14 the acceptance needs. Their mean log loss is 1.366; that is not a
  verdict. Re-armed to wait for the platform.
- **da_floor's last look:** still no database read tool in the session, and
  the database refuses reads anyway.

## P3.10 ensemble record test (R23) — 17 Nov: first look, does not add to the price

The scheduled first look, run unchanged (`tools/p310_ensemble_test.py`, design
committed 17c93c36 before any count) on the venue's record refreshed the same
day.

- **The refresh** (`data/training/market_history/README.md`): the index first
  failed with HTTP 406 `gzip_required`. Gamma now serves `/events` pages above
  50 compressed only, so `tools/market_history.py` accepts gzip. Checked against
  the record before it: all 11,498 events, 125,572 buckets and 7,270,319 price
  points are still there unchanged except 139 events closed since and 1,529
  buckets' winner filled. Now 12,437 events (to 19 Nov), 135,901 buckets,
  7,883,728 points. The 25 events settled from 23 Oct without a `station_icao`
  are all Hong Kong (a national service).
- **Count:** daily fold 21 dates at 00:00, 22 at 08:00 (at least 20 at both:
  the look was due); November's monthly fold has MIN_TRAIN behind it (16 dates).
- **Verdict (P3.10's rule): does not add to the price (not shown)**, both folds
  and both cutoffs.

| Fold, cutoff | Dates | Pooled minus recal | Recal over market | Pooled over market |
|---|---|---|---|---|
| Daily, 00:00 | 21 | +0.0006 [-0.0014, +0.0025] | -0.0003 [-0.0048, +0.0036] | +0.0002 [-0.0044, +0.0049] |
| Daily, 08:00 | 22 | +0.0001 [-0.0001, +0.0003] | -0.0002 [-0.0027, +0.0022] | -0.0001 [-0.0027, +0.0025] |
| November, 00:00 | 16 | +0.0012 [-0.0005, +0.0028] | +0.0024 [-0.0009, +0.0056] | +0.0035 [-0.0006, +0.0075] |
| November, 08:00 | 16 | -0.0002 [-0.0007, +0.0003] | +0.0002 [-0.0024, +0.0028] | 0.0000 [-0.0031, +0.0031] |

- The ensemble's fitted exponent b is 0.00 to 0.02: the raw ensemble mixture
  adds almost nothing to the market's ladder. Nothing changes; a pass would
  only have been a proposal.
- **Last look:** November's monthly fold once every November date is
  settled (scheduled).

## P3.10 ensemble record test (R23) — 29 Oct: counted, below the first look

The test P2.10 part 1 names ("the P3.10 one: does it add to the price,
walk-forward, once 30 days have accrued"), due on 29 Oct with 31 nights of
record (29 Sep - 29 Oct, 12,636 rows).
- **The design the plan left open was committed before any count**
  (17c93c36, `tools/p310_ensemble_test.py`). The model is all 82 members of
  ECMWF and GFS as one ensemble: the mixture's exact mean and SD, priced on
  the venue's ladder by the engine's `compute_band_probabilities`, over the
  whole local day. Only rows fetched by the cutoff are used, and both models
  are needed. The test is P3.10 Q3's own code (`market_vs_model.py`: recal,
  pooled and anchor, MIN_TRAIN 1,000, 90% date bootstrap, 4,000 resamples,
  seed 11). It is run twice: by calendar month exactly as written, and by
  day, each date fitted on dates two or more days before it.
- **The venue's record was refreshed first.** 11,498 events to 31 Oct; every
  earlier row is unchanged except 143 closings (`market_history/README.md`).
- **Found by Codex on #448: the venue changed its settlement page on 23 Oct.**
  It is now Aviation Weather's METAR API (`...metar?ids=EHAM`), and
  `market_history.station_icao` did not read `ids`. So the 424 events of
  23-31 Oct had no station and were left out as "other settlement station".
  The first run, on that input, had 898 / 921 city-days and fitted no fold.
  Fixed at the parser; only those events' `station_icao` changed.
- **Count, 29 Oct (no fit, no score):** 1,172 settled city-days at 00:00 and
  1,192 at 08:00 (29 Sep - 28 Oct). 227 and 208 were left out because no
  ensemble of both models had been fetched by the cutoff. No month has
  MIN_TRAIN behind it. The daily fold would score 2 dates at 00:00 and 3 at
  08:00, under the first look's 20, so nothing was scored
  (`data/eval/p310/ensemble_test_2026-10-29/counts.json`).
- **Next, with the tool unchanged:**
  - First look: when the daily fold has 20 scored dates at both cutoffs.
    That is about 16 Nov, a projection from 47 city-days a date and the
    record settling about a day late. Trigger 17 Nov 10:30Z refreshes the
    record, counts first and re-arms daily.
  - Last look: Q3's November fold, once November has settled.
- **Worth knowing beyond this test:** the venue's settlement source changed
  on 23 Oct. Whether the live platform's resolution and station agreement
  read the new page was not checked here.

## rd3 forward test (Challenger C) first look — 25 Oct: accepted (final); recorded 11 Dec

The pre-registered first look (`docs/CHALLENGER_C_PREREG.md`, "Forward shadow"
and "Scoring"), run by its trigger on 25 Oct. Its commit never reached GitHub
(the push was refused, then the session's container was replaced), so it is
recorded on 11 Dec. The detail and the proof are in the pre-registration.
- 4,395 pairs on the 20 settled dates 3-22 Oct; 4,390 scored on 47 cities. 5
  were left out: Cape Town 18 Oct, with no winner on record on 25 Oct. 0 winners
  disagree with `fact_band_outcome`. The versions held throughout
  (`rd1:2026-09-25:f5372ebb05`, `rd3:2026-09-25:555719d4a1`).
- Log loss rd1 1.1738, rd3 1.0973; pooled gain **+0.0765 (90% +0.0602 to
  +0.0936)**. Every checkpoint's interval is above 0: postpeak_1h the least,
  +0.0176 (+0.0061 to +0.0283); morning the most, +0.1384. Top-1 51.25% to
  54.33%. 80% coverage 0.8107; width 2.251 to 2.092 °C.
- The market, for information only, on 3,956 synced pairs: log loss 0.7912
  against rd3's 1.1006 (rd3 minus market -0.3094, 90% -0.3477 to -0.2733);
  top-1 65.82% against 53.94%.
- **The files** (`data/eval/fec_v1/s10_forward/`): the 25 Oct export was lost
  with the container. The same statement, re-run on 11 Dec, is committed
  (`rows_2026-10-25_rerun-2026-12-11.csv.gz`). Cape Town's 18 Oct has settled
  since. With those five rows set back to no winner, the re-run reproduces the
  25 Oct report byte for byte (`report_2026-10-25.json`, sha256 `6efe2ac4…`).
  Scored as it is, with them, it is accepted again: +0.0764 (+0.0602 to
  +0.0934).
- **Not done with the result; each needs Hassan's word:** switching S10's
  shadow ladders from rd1 to rd3 (what acceptance means under the rule);
  lifting rd3's `blind` registry flag (still event 16 of 4 Oct on 11 Dec, so the
  board withholds rd3's past calls); and D6 (S10's future,
  `docs/WXPREDICT_BUILD.md`).

## da_floor:v1 first look — 25 Oct: insufficient evidence

The pre-registered first look (`docs/P11_DA_FLOOR_PREREG.md`), run when 21
target dates had scored rows (4-24 Oct; 4,666 rows, 117 left out with no graded
outcome yet). Read-only query, its result committed with the md5 the database
computed (`data/eval/p11/da_floor_first_look_2026-10-25/`), scored by
`tools/p11_da_floor_look.py` with fec-v1's `cluster_boot` (seed 11, 1,000).
- Pooled log-loss gain, served minus `da_floor`: +0.0020, 90% -0.0569 to
  +0.0655. Morning +0.1746 (+0.1134 to +0.2405); post-peak -0.1067 (-0.1861 to
  -0.0180, wholly below 0). Top-1 (ties by bucket id): served 51.46%, `da_floor` 48.26% (below the
  served Wilson 95% lower end, 50.02%).
- **Verdict: insufficient evidence.** Not accepted (rules 1-3 fail), not
  rejected (the pooled interval includes 0). The second and last look is at 40
  dates, about 13 Nov (`trig_01D6fCuEL6KDsHRe1EVPmMeq`, 14 Nov 10:30Z, counts
  first). Nothing changes in serving.
- Descriptive: the market is ahead of both (log loss about +0.51 for each,
  4,122 rows with a whole book). From 17 Oct the served noon-to-post-peak calls
  are WXPredict's frozen v3 (#409, 1,274 of 4,911 first calls).

## live_capture archive and prune — verified 25 Oct (the 15 Oct check, late)

The check set for the first prune (15 Oct 02:36Z run) reached this session
only on 25 Oct, so it covers all eleven nights since. Read-only:
- **Archive files:** 11 in `data/archive/live_capture/`, read back from the
  repository: 12 Oct 08:36Z to 23 Oct 23:37Z, back to back (each file starts
  at the next tick after the last ends). Rows per file 17,428-27,724.
- **Prune:** every `archive_live_capture` log row, 15-25 Oct, status ok, with
  deleted equal to the expected rows and to the file's read-back count
  (15 Oct: 18,068 of 18,068, older than 13 Oct 02:39:55Z; from 16 Oct the cut
  is 00:00 UTC of the day before the run, so two days are kept).
- **Now:** `live_capture` holds 34,799 rows, 24 Oct 00:36Z to 25 Oct 10:39Z,
  27 MB, so nothing at or after the cut was touched.
- **Reclaim:** each log row reports `ad4_reclaim_after_archive_live_capture`
  requested ok. Its run is not in `cron.job_run_details` under that name (the
  one-off job is not listed after it runs); the run itself and the 03:05
  backstop's runs were not verified here.

## Contract-authorized Weather Underground fallback — 22 Oct, release checks pending

The final-weather collector recognizes the saved NOAA-to-Weather-Underground
fallback clause. When the named WRH interface explicitly withholds international
observations, it waits for 23:59 America/New_York on the following date before
reading the exact airport's public WU Daily Observations table. Local connection,
authorization and parser failures do not establish primary-source unavailability.
The anonymous WU unit preference requests the contract's own unit; a response in
another unit is refused rather than converting a rounded display value. Airport,
local date, timezone, column identities and the table's timestamped observation
twin must agree. Canonical observation data and response digests retain provenance
without copying unrelated page configuration. Evidence names WU as its actual
authority. Previously finalized evidence and frozen predictions remain immutable;
the independent Gamma/CLOB settlement verifier, fitting and schedules are unchanged.
This adapter handles the verified WRH publication restriction; other primary-source
failures remain visible for investigation.
The complete Python suite and database contracts passed locally. Public airport
pages were checked read-only against already frozen weather evidence; provider
pages reporting an invalid location remain refused, with no station substitution
or invented lowest-bracket outcome. Hosted CI and deployed acceptance pending.

## Settlement sweep capacity and fair rotation — 22 Oct, release checks pending

The hourly confirmation queue visits never-polled or least-recently-polled
city-days first, using local day-end and market identity to break ties. A run
that exhausts its allowance therefore leaves its untouched cities first for
the next run. Other collectors retain their existing ordering and backoff.
P6.1/P4.7 raises the bounded hourly sweep allowance to 120 seconds, still cut
by the same tick deadline and bank reserve, with a matching 180-second shell
backstop and collector wait. Dispatch cadence, total job timeout, proof checks,
prediction freezes and immutable banking are unchanged. The full Python suite
and database contracts passed. Hosted CI and live acceptance are pending.

## Recent settlement checks on every hourly tick — 22 Oct, release checks pending

For the first 48 hours after a city's local day ends, the hourly confirmation
collector checks the venue even when a manual or intraday poll happened just
before its scheduled slot. Other collectors retain the recent backoff; older
backlog retains the growing backoff. The existing sweep deadline, oldest-first
ordering, exact Gamma/CLOB proof checks and immutable banking stay in place.
This prevents a recovery poll from postponing the next scheduled check.
The full Python suite and database contracts passed. Hosted CI and production
acceptance are pending.

## Hourly settlement banking and book freshness — 22 Oct, release checks pending

The hourly tick follows its confirmation collector with the existing immutable
whole-ladder band bank when recent confirmed markets remain unbanked. Newly
banked results request the existing durable page refresh, whose acceptance is
reported separately from completion. This closes the delay between checkpoint
scoring and the day-ahead hit history without capturing historical predictions
or changing fitting, source verification, capital settings or dispatch cadence.
The follow-up has its own two-minute backstop outside the confirmation deadline.
For the first 48 hours after each city's local day ends, unresolved answers
wait at most 50 minutes so an overnight venue delay cannot suppress the next
hourly poll. Older backlog retains its existing backoff and oldest-first order.
The refresh client makes one final status read before reporting a timeout, so
a completion committed at its polling boundary can still be acknowledged.
The header now describes the book collector's actual two-hour cadence and uses
the pipeline panel's three-hour stale threshold. Partial captures still surface
as attention. Full Python and database suites, web types, route tests and the
production build passed. Hosted CI and deployed acceptance are pending.

## Recent settlement result visibility — 22 Oct, release checks pending

Recent settlement details read the selected moment's bounded recent result
metadata independently of the full prediction history. Recorded venue bands and
the exact Polymarket event links appear beside each city; the latest date with
recorded results opens automatically. A loading, failed or truncated result read
keeps the record status unknown instead of claiming a confirmed result is missing.
This changes display reads only, with no prediction, settlement or scoring writes.
Full Python and database suites, web type and route checks and the production
build passed. Hosted CI and deployed anonymous-read acceptance are pending.

## Settlement recovery and date visibility — 22 Oct, release checks pending

The WRH collector now reads the active JavaScript token assignment, ignoring
retired assignments in comments. Upstream authorization failures retain their
source-unavailable classification. The named WRH interface currently restricts
publication to US stations; accessible international API data is held as a
source-coverage limitation, retried, and never promoted to final authority evidence.
Existing finalized evidence stays intact. Recovery filters ongoing city-local days
before applying its cap and prioritizes untried or least-recently-attempted
city-days inside the recent/backlog pools. The existing intraday deadline is
unchanged; its candidate cap accommodates the active roster.

Predictive shows recent dates for the selected cities and prediction time,
with recorded results, venue-confirmed dates awaiting a record, pending venue
settlements, and ongoing local days. Pending dates do not enter accuracy totals.
This is a read of existing public market metadata and frozen result availability;
it adds no database privileges, prediction backfill, fitting or schedule.
PR #423 merged and deployed. Full local and hosted checks passed, as did the main
intraday acceptance run, including weather recovery, banking, scoring and page
refresh. International publisher coverage remains an explicit attention state.

## Superseded model skill archive — 21 Oct, release checks pending

The existing nightly archive adds superseded model skill measurements while
retaining each city/model/lead/evidence scope's latest full row. Mirror-first,
committed export/read-back/count guards, signed-dataset refusal and latest-row
rollback checks protect the cut. Content-addressed assets preserve overlapping
date ranges. Details are in docs/MODEL_SKILL_ARCHIVE_PROGRESS.md. No prediction
or outcome is rewritten. This cut alone does not establish free-tier capacity.

## Bounded weather recovery — 21 Oct, deployed with provider coverage open

The existing intraday workflow now retries recent final authority evidence
within a request budget. Provider cooldowns cover subsequent city-days;
forward requests use a shorter optional timeout so later retry rounds have
room. Daily historical timeouts, predictions, frozen calls, calibration gates
and capital settings retain their existing policies. Implementation and scope
are in docs/WEATHER_RECOVERY_PROGRESS.md. Free-storage capacity remains open.

The restored implementation tree matches the version that passed the full
Python and database suites and web types, routes and production build.
PR #421 passed hosted Python/database and web CI and merged as c46431614f6f.
Its real intraday run 39579985584 refreshed all forward inputs without refitting.
Bounded outcome recovery retained successful evidence and deferred remaining
work, but provider HTTP 429 responses kept that step and the overall run red.
Later scoring and page refresh completed. Source availability is still open;
no clean recovery or accuracy improvement is claimed. Frozen history matches
its original verification hash.

## Frozen city learning and validation — 17 Oct, in progress

Hassan requested immutable predict → freeze → settle → score → learn → validate
for every city, and a ranked accuracy view with evidence about misses. This
change adds database receipt/schedule/outcome guards; exact raw/baseline/input
and calibration lineage; bounded city/peak-phase/season calibration validated
on later dates; nightly committed fit evidence; and all-city horizon rankings.
It preserves every historical call, outcome, archive and blinded experiment.
The existing nightly candidate, intraday and archive workflows provide the
cadence; no scheduled workflow or capital setting is added. Policy priors and
interpretation limits are in docs/FROZEN_CITY_LEARNING.md. Held identity cells
are the expected initial state until sufficient newly receipted calls settle.

PR review also preserves the causal six-hour shadow retry window while keeping
late/outcome cutoffs, isolates refused shadow rows, and scopes displayed active
calibration to the currently serving raw model version.

The temporary workspace reset before publication. The work was restored from
current main and the implementation handoff; earlier local test claims do not
stand in for the fresh complete checks. Current CI, migration, deployment,
real capture/learning acceptance and ranking results will be recorded in the
PR body after verification. No claim of accuracy improvement is made yet.

## City clocks and the primary prediction — 17 Oct, in progress

Hassan requested that the best predictive model take the heavy lifting while
keeping multiple weather models and ensemble feeds active, and asked for all
cities' checkpoint clocks to be checked, using Jeddah's early peak as the
example. This is his G5 authorization for the forecast-serving choice below;
it changes no capital allocation or safety rail. Four live dates are preliminary
evidence, not an automatic statistical promotion or proof of a trading edge.

The production audit found all 282 checkpoints for 16 Oct across 47 active
cities on the correct city-local schedule, zero early captures, and a maximum
capture delay of 46.77 minutes. Jeddah's October reference already is 12:00
local (10:00/11:00/13:00 relative calls); Madrid's is 17:00. All 47 clocks,
monthly references and sample sizes are in docs/CITY_CLOCK_AUDIT_2026-10-17.md.
The references are typical monthly medians, not today's actual maximum. Their
seasonal fits were last updated 13 Sep. No historical prediction or outcome is
rewritten. The actual capture must stay visible beside its scheduled moment.

The web now says city-local calendar instead of UTC for target dates, shows
city-local and viewer capture times separately, names typical peaks explicitly,
and offers a timing table for every selected city. The common viewer conversion
now resolves the full local date as well as its hour, preserving dates across
UTC and daylight-saving boundaries. Friendly predictor names distinguish
WXPredict's five seeds from seven independent weather inputs and two weather
ensemble feeds. All those inputs and the blinded experiments remain active.

`wxrd3-horizons-v1` selects the hash-checked frozen v3 distribution at same-day
noon/later and peak-relative calls (from 09:00, excluding morning). Morning,
evening and day-ahead keep their existing horizon-specific paths. Whole exact
ladders, reports at most 90 minutes old, four models, twenty known forecast
hours and a saved exact input vector/hash/history vintage are required. These
are versioned priors, not freshly learned thresholds. Failure keeps the baseline
and is logged. Its direct bucket probabilities receive no legacy calibration;
the old normal centre/width and single public run are not mislabelled as v3's.
Existing trading-eligibility blocks remain. No new schedule or cadence is added;
the two existing pricing workflows use pinned WXPredict dependencies. The local
production-input rehearsal at 07:02:20 UTC built 18 valid eligible distributions
in 8.08 seconds; production job latency still needs a real run before merge.

The first full check had 4,199 Python passes, 9 skips and two failures in old
wording/prop-order assertions. The required wording now says "typical peak";
the component keeps the original row-prop order. The database contracts passed.
Targeted checks, web types/routes/build passed before the final small changes.
Final Python validation passed 4,203 tests with 9 skips in 172.19 seconds;
the complete database contracts passed, as did web type and route checks.
CI, merge, rendered-page and real model-serving acceptance remain pending and
will be recorded in the PR. The recent timing diagnostic covers all 47 cities:
last-thirty-completed-day medians differ from the monthly references by as much
as 1.5 hours (Paris and Istanbul). These operational readings do not establish
a new settlement truth or authorize rewriting frozen checkpoint schedules.

Pre-merge real-workflow rehearsal 39039991832 completed in 55 seconds, with
8 due calls and no failed/deferred checkpoint. Its primary correctly fell back
because the shared canonical-band projection omitted band_index; the live
ladder reader requires it. The shared projection now includes the index, with
a regression assertion covering both tick and intraday readers. Initial CI's
new persistence-failure test imported optional LightGBM; it now uses an injected
predictor so the base CI environment can test the write gate without ML. Neither
issue reached main. Updated complete checks and a second workflow rehearsal
are required before merge.

PR: https://github.com/hassansab00/arbdesk4/pull/409. The updated local suites
passed: 4,203 Python tests, 9 skips (176.89 seconds), full database contracts,
and the five primary gate tests in a separate base environment without ML.
The PR body records final CI, merge, runtime and rendered-page acceptance.

The second real-workflow rehearsal 39040608977 passed in 60 seconds: the
primary built three eligible ladders in 8.99 seconds with no fallback, and
the tick captured all eight due calls with none failed/deferred (45.1 seconds).
CI passed on 5e0f735. Review also identified that a historical --at rehearsal
must pass its supplied instant to the primary's arrival reader. The tick now
preserves that explicit instant while a normal live run still takes its actual
post-ingest input snapshot. A regression test exercises the historical call.
The city cards/popups also label today/tomorrow on the city's clock; viewer
midnight cannot roll the weather day forward. Popup peak conversions use the
target date so a future day crossing daylight saving keeps the right offset.
Final review-fix validation passed 4,204 Python tests with 9 skips (172.06
seconds), all database contracts and the web types/routes/production build.

Final freshness review also guards the handoff between capture and station
ingest: a v3 input snapshot cannot replace a baseline that already knows a
higher venue-rounded daily maximum. Both Celsius and Fahrenheit settlement
rounding are exercised, and a change within the same settlement degree does
not reject the primary. A stale primary keeps the complete baseline and its
eligibility gates, recording `newer_station_maximum`; the frozen distribution
is never reshaped. CI and the third dry tick passed on 1fc4a0a before this
last guard. Its complete validation passed 4,206 Python tests with 9 skips
(188.06 seconds), plus the full database contracts. Release acceptance will
be recorded in the PR after final checks.

## Remaining reliability and forward checks — 16 Oct, in progress

The #407 release merged as 44c5f15c69a3. Its real capture completed at
17:02:23 UTC in 44.7 seconds, with all 47 cities and five writes per forecast
family. The complete intraday run 38936141217 and tick 38936460420 succeeded.
Vercel deployed that source. These close #407's pending release checks below.

The next audit found 596,544,659 database bytes at 17:41 UTC; the organization
API confirms the free plan. Archives and reclaim do not make its permanent
evidence stop growing. No retention rule is weakened, data removed, paid
upgrade initiated, or capital setting changed by this repair. Capacity remains
open pending a separately authorized plan decision or proven further archive
reader work. The 24 hours to 17:35 UTC still contained page query timeouts,
including 44 on freshness, 42 on city volume and 24 on the prediction lineup.
The anon freshness read measured 3,855.265 ms plus 634.937 ms planning.

P6.5 now gives only browser reads half-hourly samples of freshness and city
volume. Each sample records its time; health ages and thresholds still use
the current clock. A sample older than forty minutes raises an explicit error,
so a stopped sampler cannot claim current health or silently report zero
volume. The original live views and engine readers retain their definitions.
P6.1 schedule review: auto-review rejected the proposed new two-minute cron.
The revised design adds no job or cadence: refresh_page_status runs at the end
of the existing :12/:42 page refresh and after existing pipeline refreshes.
This reduces sampler rebuilds from the proposed 30/hour to the existing two
scheduled refreshes/hour, plus pipeline calls. The browser still polls its
small stored rows; sample times are explicit. Actions workflows and their
run/minute budgets are unchanged. The existing heavy refresh gets a transaction advisory try-lock: a concurrent
caller reports a skip instead of queuing another full rebuild. Neither change
claims zero page timeouts over the required 24-hour acceptance window.

Forward scoring is separate from recipe validation. At this audit the new
blend widths had priced six cities for 17 Oct, with one recorded first
checkpoint call (Milan); no completed target day was eligible yet. A readonly
per-city view now reports served width versions separately by checkpoint,
using only the first call across all engine versions, dates after the fit,
valid inputs, completed local days and venue-confirmed outcomes. The popup
shows pending calls separately from hit rate, Brier and log loss. These are
actual forward scores, not a counterfactual comparison or a claim of gain.
No candidate holdout or promotion rule changes. The global probability map's
stopped label now names that map, so it cannot imply city learning stopped.

The lineup's anon read measured 11,048.437 ms for 1,000 rows. Its top-label
join removed 32,126,870 nonmatching band rows. The lineup needs only band_id
and band_label, which the canonical view passes through unchanged. Joining
those columns from bands directly avoids the correction overlay's nested
loop, without changing ranking, withholding, registry blindness or scores.
The final lookup guards a canonical lowercase UUID cast and uses the UUID
key; invalid/noncanonical strings remain unmatched. The initial direct-label
change alone still measured 8,052.065 ms, so it was not accepted as sufficient.
With the guarded key lookup the anon read measured 1,492.957 ms. In one
REPEATABLE READ production snapshot all 11,241 lineup rows, freshness rows
and city volumes had zero EXCEPT ALL differences in both directions.

Release validation passed: 4,181 Python tests, 9 skipped, on the CI's Python
3.11 (188.49 seconds); the complete database contracts, web type checking,
route contracts and production build passed. The guard's rehearsal used
isolated copies of all 12 production cache relations in one REPEATABLE READ
transaction: both row differences and both return-key differences were zero.
Elapsed milliseconds are measurements and were not compared for equality.

Production migrations: serialized refresh 20261016175849, city forward record
20261016175857, lineup labels 20261016175905, and the revised page sampler
20261016180320. No new cron job exists. Two real refreshes completed and logged
successful sampler runs at 18:04:01 and 18:04:57 UTC; the two caller requests
did not overlap, so this did not prove a live lock conflict. Anon
reads 69 freshness rows, 47 city volumes and Milan's one pending call, with
no fabricated accuracy score. The cached freshness read measured 0.286 ms.
The two sample copies occupy 180,224 bytes. Their base relations and refresh
functions remain service-only; owner-rights read views are intentional under
the project's existing single-operator design. CI, merge and rendered-page
acceptance will be recorded in the PR after publication. The required clean
24-hour timeout window and forward accuracy gain are not yet established.

## City calibration and capture recovery — 16 Oct, in progress

**Release #406:** merged as `15f149c9b503`, CI and Vercel passed. A real
station-model run at 16:23:06 UTC fitted 94 city/lead calibration cells:
23 passed their later-date CRPS gate and 71 held. All 94 respected the width
bounds and prior-night step. The 16:24 pricing run used six distinct blend
width versions across six cities and 66 bucket prices. The production
browser loaded all 47 active cities and London's popup showed its fit date,
448 training days and held calibration with 14 validation days. This closes
the earlier rendered-page blocker; forward accuracy remains to be measured.

**Capture write follow-up:** the 16:28:45 UTC production capture was partial.
Both forecast families answered all 47 cities without provider errors, but
database latency exhausted the write budget (including a 20.1-second report
write during the intraday cache refresh). The follow-up combines disjoint
response chunks into bounded transport batches, preserving each row's actual
receipt as metadata. Current responses are compacted separately first.
Successive versions stay ordered in separate calls; failed packs retain the
successful counts. The RPC keeps legacy callers' timestamp behaviour and
rejects future row receipts or conflicting versions in one transport batch.
No missing capture is fabricated or backdated. Release checks are pending.

The intraday workflow's final step failed at its default 120-second HTTP
deadline while the database refresh continued and logged success. Both
pipeline callers now use a 270-second request inside a five-minute step.
The refresh remains bounded and its real result is awaited; this does not
claim that heavy maintenance or the page-query timeout checkpoint is fixed.
The receipt RPC's production rehearsal used isolated temporary copies in
one REPEATABLE READ transaction: return values and stored payload/receipt
rows had zero EXCEPT ALL differences in both directions for legacy calls.

Follow-up validation passed: 4,181 Python tests, 9 skipped (286.98 seconds),
and the complete database contracts. The production receipt migration is
`20261016163916`; execution remains service-only. The existing deployed
capture recovered on its next scheduled run (16:37:09 UTC, ok, 50.9 seconds).
The batching release still needs its own CI and actual write-count check.

Hassan asked to continue the repairs and make learning respond to hits and
misses per city. Production checks found nightly source-bias, station-model
and width fits running, with city-specific parameters updated on 16 Oct.
The station model already learns residual temperature errors using forecast
cloud, rain, humidity, wind, model disagreement and season. Day reviews
record the observed differences beside each checkpoint's outcome; those
differences are not established causes. Frozen WXPredict candidates retain
their independent holdout and shadow promotion gates.

The audit found a width mismatch: the engine can serve the station-model
blend but retain a width fitted to P3.9's combination. The blend now fits
its own per-city/lead residual width against venue truth in the existing
nightly station-model step; missing venue labels are not replaced by station
labels. Its temperature fit ends before the 30-day calibration window. The
first 16 dates fit candidate and comparator widths; the later 14 validate
them around the same blended centre. A city needs five earlier errors, the
existing 200-error lead pool, ten later dates, and a positive lower 90%
date-bootstrap CRPS gain. These are design priors, chosen before measuring
the new recipe on production outcomes. Final live widths refit the completed
window, retain the existing 0.5–3 C bounds and 10% nightly step, and record
their versions. Repeated runs use the prior-night anchor; a first passing
fit steps from the earlier combination width. Recipe validation is distinct
from forward performance of the final refit. A held or failed calibration
keeps the existing width; the existing pricing switches still apply.

Each city popup now shows its training date/sample, whether its temperature
correction uses the city or pool, and the blend calibration's decision. The
read-only diagnostic view exposes no model coefficients or forecast inputs.

Research capture now uses smaller serial requests, splits a transient failed
chunk once after other first attempts, and preserves each response's receipt.
Hourly capture and a missing station-file wait cannot consume the models'
reserved turn. Rate limits and malformed answers are not retried. Current
and frozen lead inputs remain separate. On the previous source version,
14:37 UTC capture failed all forecast requests; 15:36 UTC recovered all 47
hourly and model cities. The repaired source still needs a real-run check.

Storage remains an open capacity constraint: the audited database was
585,215,123 bytes, archives/reclaims were running, and no exact duplicate
public indexes were found. No data was removed by this repair. Reaching the
configured storage target and the remaining browser/24-hour acceptance
checks are not claimed complete. Local suites, migration rehearsal, CI,
publication and production acceptance are pending below.

Release validation: 4,179 Python tests passed, 9 skipped (327.35 seconds),
including the complete CI-path recording run. Database contracts passed;
web type checking, route contracts and the production build passed. The
provenance generator distinguishes the opt-in manual refit from scheduled
learning. Deployment and real-run acceptance will be recorded in the PR's
release notes after publication; forward accuracy of the final refit is not
claimed by these implementation checks.

The production migration is installed as `20261016155739`. Its rolled-back
REPEATABLE READ rehearsal found zero differences in both directions for the
existing coefficient and forecast rows. After installation, `anon` reads all
96 diagnostic rows across 48 recorded cities; calibration is null until the
first new fit. No pricing switch was changed by the migration.

The intraday workflow has an opt-in manual recovery input that runs the same
station-model/calibration entry point before pricing. Clock dispatches and
the nightly cadence are unchanged. The earlier last-24-hour timeout check
did not pass: 67 SQLSTATE 57014 cancellations, led by v_data_freshness (23)
and v_city_volume (19), were observed for 15 Oct 16:00–16 Oct 16:00 UTC.

## Station delivery release acceptance — 16 Oct

PR #405 merged as 4efed3584cf8 and Vercel deployed that source. The production
tick at 14:36:48 UTC returned status ok, fresh IEM reports for all 47 active
cities and no stale station list. Earlier AWC fallback recovery was also
verified. The browser gateway continued to prevent rendered-page acceptance.

## Predictive station delivery repair — 16 Oct (original record)

The city cards' readiness badge became unavailable while forecasts remained
present. The IEM six-hour response was returning old reports; the tick
counted any historical row as successful station ingestion. The repair checks
per-city reading-time freshness and requests AWC METAR/SPECI reports only for
stale or missing stations, inside the existing hourly tick. Requests are
bounded and split below the provider's result limit. A response at that limit
is reported as incomplete. Missing temperatures, wrong ICAOs, inconsistent
report times and future readings cannot restore freshness. AWC stays its own
source with our receipt time, and never masquerades as an IEM research input.

Routine floors include this second delivery, deduplicating city/reading time
and preferring IEM where both exist. The stored refresh uses the same rule;
NWS five-minute readings stay outside the routine floor. Status views accept
the real station delivery without changing thresholds or rules. Card badges
name the unavailable input, for example "Station data stale", separately
from the recorded forecasts and picks. Models, allocation and schedules are
unchanged.

A rolled-back REPEATABLE READ production rehearsal returned zero EXCEPT ALL
differences in both directions: both status views (658 rows each), health
and running maxima (47 each), and refreshed live-weather rows (54). Browser
reads remained available and the live gate view remained private. A read-only
probe with the repaired reader returned 434 reports, fresh coverage for all
47 active stations, three requests and no errors. These are validation probes;
production ingestion and rendered-card acceptance remain pending release.

Production migration `station_report_fallback` is installed as
`20261016082238`. A logged recovery inserted 434 genuine station reports as
AWC, preserving reading times and local receipts. Anonymous read-back found
fresh reports for all 47 active cities, zero unavailable today, 39 Candidate
and 8 Watch (forecast disagreement). The initial probe's one timed-out batch
was rejected before insertion; the successful recovery fetched all batches
without errors. The card's Reload also refreshes its parent-owned readiness
query, which previously stayed stale until a full page reload. The automatic
writer uses separate provider batches because PostgREST requires homogeneous
JSON keys. Final release checks and rendered-card acceptance follow.

Final local validation passed: 4,159 Python tests, 9 skipped (179.32 seconds),
the complete database contracts, web type checking, route contracts and the
production web build. The public Predictive route returns HTTP 200. The
visual browser check is currently blocked by its gateway returning 502;
this is not counted as rendered-card acceptance. Publication, CI, deployment
and an automatic production ingestion run are the remaining release checks.

## Current forecast research export — 15 Oct

Built a separate, explicit research export of receipt-timed current context
from exact first-call vectors. It verifies the independent context hash,
keeps missing context missing, retains the checkpoint and source hashes,
preserves numeric precision and reports every checkpoint-date's coverage.
All first calls remain in its coverage denominator, including those without
labels, books or on-time vectors. A whitelisted feature adapter expresses
current forecast gaps and spread in venue steps without learning provenance
or outcomes. The default dataset and automatic candidate recipe are unchanged.
Capture writes are isolated per batch, keep successful counts after a partial
failure, and write the established forecast kinds before current snapshots.

Local validation passed: 4,123 Python tests, 9 skipped (177.88 seconds),
the complete database contracts, and 48 focused tests. No model was fitted
or promoted. Independent recorded training/evaluation data and a registered
recipe remain necessary. See `docs/CURRENT_FORECAST_RESEARCH_2026-10-15.md`.

## Current forecast follow-up — 15 Oct, approved for release

Starting main is `a25454a` (#402). The follow-up repairs late American
local-day coverage in the immutable hourly forecast record and captures
current forecasts in the existing live requests. Current forecasts stay in
separate receipt-stamped snapshots, with complete local-day coverage required
for maxima and a separately hashed context beside exact decision vectors.
The frozen vectors, models, serving and allocation remain unchanged. No new
workflow or request cadence is added. The schema migration must precede the
first code run that writes the new capture kinds.

The fixed forecast-error challenger was rejected on previously inspected
September development dates. It has no serving or registry connection. The
automatic candidate recipe still uses its existing features; a recipe using
current context needs separate evaluation. Accuracy, historical/live parity,
archive/reclaim acceptance and independent forward evidence remain open.
Implementation and the rejected experiment are described in
`docs/CURRENT_FORECAST_BUILD_2026-10-15.md`.

Hassan approved public publication, merge and deployment on 15 Oct, after CI
passes. Local validation passed: 4,118 Python
tests, 9 skipped (166.49 seconds), and the complete database contracts. A
read-only NYC API probe returned current hourly and model forecasts with no
reported errors. #403 passed CI and merged as `57b2047`. Production migration
`current_forecast_capture` is installed as `20261015192116`: both new kinds
are accepted and the RPC remains service-role only. Vercel reports success
for the merge and the production Predictive page returned HTTP 200. The
first production capture with current context remains pending.

## Checkpoint scoreboard cache — 14 Oct UTC / 15 Oct Beirut

Hassan approved merging/deploying #399 and asked for remaining findings to be
listed before acting. At 14 Oct 23:00 UTC, production `storage_pressure()`
reported **562 MiB, 112.4% of the configured 500 MiB limit**. The 24-hour
window 13 Oct 23:00–14 Oct 23:00 UTC has **12 timeout entries in postgres_logs
and 12 in postgrest_logs**, separate streams rather than 24 distinct failures.
There were no open GitHub issues after #399 merged. Public operator access,
historical station-report identity, actual-arrival training/live parity,
forecast quality and profitable execution remain unresolved. The first
`live_capture` prune is due 15 Oct 02:36 UTC; three whole days of parity can
be checked from 16 Oct. Neither future check is called failed or accepted.

**Next repair:** the page's `v_checkpoint_scoreboard` reads stored rows, using
the existing page-cache machinery. Its exact live definition (including the
first-call filter and common-ladder denominators) is copied; the view is
replaced in place, retaining columns, grants and dependencies. The existing
:12/:42 and post-pipeline refresh adds the copy. New scores appear at a
refresh. No model, allocation, raw record or schedule changes.

**Rehearsal, rolled back:** one REPEATABLE READ production snapshot, 294 rows,
EXCEPT ALL **0 in both directions** before/after. Full scoreboard read before
as owner: 1,674.432 ms; after as anon: 2.512 ms. These are this rehearsal's
query timings, not a page-wide benchmark or a 24-hour timeout acceptance.
Stored copy plus unique index: 114,688 bytes. The live scoreboard's only view
dependency is `v_checkpoint_calls`; neither view contains a clock expression.
No production function body reads the scoreboard. Executable scripts and
workflows do not read it; `tools/audit_baseline.sql` remains an audit reader.

**Validation:** full local suites passed: 4,054 Python tests, 9 skipped
(168.75 s), and the complete database contracts. CI and production application
are recorded in the PR deployment notes. The regression contract
checks actual score columns and first-call logic, EXCEPT ALL both ways,
anonymous reads/private copies, unchanged view identity and dependents,
refreshing a new settled row, repeat applies, and reinstall recovery. R11's
24 hours without browser timeouts remains open even after this repair.

## Audit repair batch — 14 Oct UTC / 15 Oct Beirut, #399 live

Hassan asked Codex to work directly on the repository after the fresh audit.
The starting main is `30bde426` (the code remains #398; later commits add data).

- **Workflow configuration exposure:** GET `/api/operator?what=workflows`
  returns only configured flags and `webhooks: null` in both sign-in modes.
  The page replaces one URL through the existing server/operator boundary;
  saved URLs and the RPC's configuration payload are not returned. Reads that
  fail stop replacement rather than overwriting other workflows with an empty
  configuration. Single-user sign-in stays off by default; deployment access
  protection is still required to secure mutations. No claim that hiding URLs
  authenticates the deployment.
- **Lucknow hourly training record:** `honest_record.py` now asks non-:00
  recorded grids for local-hour lead-1 forecasts under the same deadline and
  retry policy. Each answer's fixed UTC offset restores the existing grid;
  old rows remain immutable, daily aggregates still use UTC, and a missed
  supplemental request logs `hourly_unreached` and partial status. Read-only
  live probe: committed Lucknow file has 10,920 rows through 11 Oct 17:30 UTC;
  the new request/conversion produced 78 usable rows, through 13 Oct 23:30 UTC,
  for the padded 12–13 Oct request. No forecast file was changed by the probe.
- **Overnight recovery checked, not rebuilt:** production SQL at 14 Oct
  22:18 UTC: `mirror_to_repo` last status ok (14 Oct 02:45:21 UTC),
  `derived_day_review` 172 rows, newest computed 14 Oct 02:48:59 UTC. The
  separate nightly record still logged 264 off-grid hours. The prior audit's
  day-review/mirror failure has recovered; the grid defect has not.
- **Deployment:** #399 merged at 14 Oct 23:00 UTC (`bcfbd4f8`). Vercel
  reports deployment success; production GET returned 200 with `webhooks:
  null` and 14 configured flags. The nightly grid repair is on main; its
  first scheduled record run is still pending. Local validation and CI
  passed (4,054 Python tests, database contracts and web checks).
  Database pressure, remaining page timeouts, historical report identity,
  actual-arrival parity, forecast accuracy and profitable execution remain
  open; this batch changes no model, trading allocation or schedule.
- **Validation repairs:** the anonymous-RPC scan now excludes server API
  routes, whose service-role writes must not be granted to anon. Three
  discovery tests compare against UTC today, matching the workflow's UTC
  dates instead of the test host's local date. The first full run exposed
  both issues; no database grants or production discovery behaviour changed.

**Latest handoff: `docs/handoff-2026-09-30/` (start with `00_START_HERE.md`)** (30 Sep ~09:00Z). It answers Hassan's three questions from the live database: are we running in circles, why the predictive section trails the market, and why US cities are missing from the hit/miss view (a regression since 25 Sep, plus a table cut to 8 cities). It lists the fixes in order (F1, F2, F3) and the checks due on 1 and 5 Oct. Read it after `CLAUDE.md` and before this checklist. The 27 Sep handoff (`docs/HANDOFF_2026-09-27.md`) is superseded.

**WXPredict, the predictive core engine (Hassan, 5 Oct: "WE NEED TO BEAT THE MARKET ... APPROVED, PROCEED TO PHASE 1").** **The build is governed by `docs/WXPREDICT_BUILD.md`** (v2.2, the final build document, 5 Oct ~17:30Z, awaiting Hassan's approval; wave A, the Actions revamp, approved by Hassan: "as long as we maintain quality, don't cut corners, and improve the accuracy of the engines"; v2.2 adds wave P, the paper desks, which Hassan reported on 5 Oct are not visible or working: measured, the API answers and the page opens on an empty desk, and no paper trade has opened since 29 Sep 22:36Z because the strategies that traded were retired that day and the remaining ones made 0 BUY in 11,591 decisions since 30 Sep). It holds every open item on the platform, measured 5 Oct (section 3: minutes on course for about 3,300 in October, the database at 575 MB / 114.9%, the jobs warning, the unfinished plan steps), one order of work (waves A, 0, P and 2, phases 1-5), the full test that ends it (section 7), and Hassan's decisions (section 9). The sealed test (1 Sep - 4 Oct and later) is untouched. Resume from its status table. Everything else stops until it is built. The plan has five phases, set out in `docs/WXPREDICT.md`: (1) clean, refresh, one training table; (2) the market's price fresh at each decision; (3) the model: A weather, B buckets, C market fusion, D calibration; (4) walk-forward against the market; (5) nightly cycle, shadow and the board, with Hassan deciding serving. numpy and scikit-learn may be added to the jobs (approved).
- **Phase 1 (this PR).**
  - **Market record:** refreshed to 7 Oct (`tools/market_history.py seed`). All 9,977 old events, 108,841 buckets and 107,215 price series are unchanged, except the 143 events that closed since.
  - **Station reports:** every report of the 50 settlement stations with every field, 1 Jun 2025 - 5 Oct 2026 (902,238 rows), plus station days back to 2020 for climatology (`tools/wxpredict/fetch_obs.py`).
  - **Hourly forecast record:** extended to 4 Oct (`tools/wxpredict/fetch_forecasts.py`). The 10,368 hours are new; the 2,304 overlapping hours matched exactly.
  - **The table:** `tools/wxpredict/build_table.py` gives 686,111 rows, 9,586 listed events and 11,855 unlisted station days. Two builds gave identical bytes (sha256 `097799a77116...` in `data/training/wxpredict/table_meta.json`).
  - **Leak rules:** a report counts from valid + 20 min, measured against IEM; a forecast hour counts from H - 17 h (P2.9's assumption); the market is the hour's own snapshot, stamped 0-59 s past the hour; past days count only once whole.
  - **Label:** the venue's winner. The station's maximum agrees on 9,410 of 9,586 listed days; 118 of the 176 that disagree are Shenzhen's, Mar - Aug.
  - **Tests:** `tests/test_wxpredict_table.py`.
  - **Not done:** phases 2-5. Market activity is only a proxy: there is no volume in the record.

**Handoff items, 30 Sep session (updated in each PR; the P4.7 row holds F1's detail).**
- **F1** (US and late days reach hit/miss): built and merged as [#290](https://github.com/hassansab00/arbdesk4/pull/290) (~10:25Z 30 Sep); migration applied live as `20260930100045`. **Accepted 3 Oct on three consecutive days** (`v_outcome_pipeline`, pending markets in the denominator, read 3 Oct 16:28Z): every ended market of 30 Sep, 1 Oct and 2 Oct is `on_page`, 0 pending (48, 48 and 47 markets; zhengzhou has no venue event for 2 Oct, Gamma's newest is 1 Oct). Local day end to the page, median / worst: F 4.7 / 6.7 h each day (28 Sep, before F1: 24.0 / 25.0 h); C 6.2 / 13.7, 6.7 / 13.7, 5.9 / 13.7 h (28 Sep: 13.0 / 25.0 h). The venue closed the US ladders a median 1.6 h after the day ended and we first saw them resolved at 2.6 h. Real runs 30 Sep 12:00Z - 3 Oct 16:00Z (`ingest_log`): `venue_confirm_queue` 19 and `databank_bands` 19 (every intraday run, all ok); the tick's `P4.7_confirm_recent` 76 (47 ok, 29 partial, 0 skipped, where it was skipped 10 times in the 3 days before). F1-c as anon: 11 of 11 US cities current. **Watchdog:** `clock_expected_jobs` now expects all three jobs (migration `20261003170000`, applied live as `20261003163948`; 40 rows; the last 24 h: 162 arrived, 0 missing).
- **F2** (every city on /predictive): this PR. The scorecard is read ordered and paged, and every row is rendered (797 rows, 48 of 48 active cities, 11 of 11 US, as anon 30 Sep). The forward table renders every open city-day (96 on 30 Sep, was 60). The lean chart says "8 of N" and can show all. The scatter counts city-days and models rather than calling model-rows "days". The scorecard's "Hit rate" is relabelled "Same whole °C" (it is floor(°C) = floor(°C), not a Fahrenheit city's 2 °F bucket). Hit and miss names the station, timezone and unit, shows the centre error in the city's unit (it was °C with no unit beside °F readings), and lists recent days still pending with the reason.
- **F1, first real tick (10:36Z 30 Sep): the step was skipped** (`P4.7_confirm_recent` "no time left in the tick", budget 0.0 s; 10 such skips in the 3 days before). It ran after tick.py and the NWS steps on what they left. **Fix (this PR):** tick.yml starts it in the background before the checkpoints, like the trade prints, budget up to 25 s still ending 8 s before `TICK_DEADLINE`, `timeout 40` backstop, collected without failing the job.
- **F3 (prediction), this PR:** the evaluation contract `fec-v1` (`docs/FORECAST_EVALUATION_CONTRACT.md`: two lanes, venue buckets, as-of rules, a date-clustered bootstrap, two separate promotion decisions); Challenger A pre-registered before any score (`docs/CHALLENGER_A_PREREG.md`); `remaining_day.features_at` (`rd2`, a separate feature contract, not used by any live path); `tools/fec_same_day.py`, the reproducible harness. **Challenger A result (the untouched window, 1 Aug - 25 Sep, 29,308 city-day-hours, 56 dates, 48 cities, approximate as-of at a 10 min receipt lag): not accepted.** Pooled log-loss gain +0.0042 [90%: +0.0024, +0.0060] with clear afternoon gains (13h +0.0099, 15h +0.0153, 16h +0.0124) but significant regressions at 7h (-0.0062) and 8h (-0.0056), which fails pre-registered rule 2; development (Jan-Jul) was flat (+0.0000 [-0.0005, +0.0007]). rd1 stays. Both trail the market by -0.36 in log loss on the same rows. Detail: the pre-registration's result section. Sensitivity runs (0 and 20 min lag) follow in the next PR. **Challenger B** (fresh forecast) cannot be trained honestly yet: receipt-timed fresh runs exist only from 6 Sep, under the 2,000 rows a decision hour needs until about mid-October.
- **F3, Challenger C (this PR): accepted as a better same-day forecast, research only.** Pre-registered before any score (`docs/CHALLENGER_C_PREREG.md`, the result appended there). `rd3` = rd1's twelve features plus three from the seven day-before model maxima, each bias-corrected per model and city (shrunk to the pooled bias, prior 30 days, bound ±4 °C, refitted per cutoff on training days only): the mean rise above the running maximum, the share of models more than 0.5 °C above it, and the count. Untouched window (1 Aug - 25 Sep, 29,334 city-day-hours, 56 dates, 48 cities, 10 min receipt lag, `data/eval/fec_v1/sd_holdout_lag10_rd3.json`): log loss rd1 1.0942, rd3 1.0224, gain +0.0718 (90% +0.0644 to +0.0787); every hour 7-17 positive (7h +0.1415 ... 17h +0.0028); top-1 55.8% to 58.6%; 80% coverage 0.844, width 2.152 to 2.001 °C. All four rules hold. Development (Jan-Jul, 70,071 rows, 165 dates): +0.0646 (+0.0593, +0.0699). The market is still far ahead on the same rows: rd3 minus market -0.2909 (-0.3065, -0.2760), market top-1 70.0% vs 58.9% (28,017 complete-ladder rows). Next: forward shadow under its own `model_version`, not feeding any price (`fec-v1` §8); it replaces rd1 only on forward evidence. **The day-ahead lane (`tools/fec_day_ahead.py`, a frozen anon export 13-29 Sep):** 706 city-days, 17 dates, 49 cities: engine top-1 33.4%, log loss 1.769; the raw forecast's bucket 30.4%; engine minus raw top-1 +0.030 (90% -0.007, +0.067), not shown; on 693 head-to-head rows the market's top-1 is 46.9% vs the engine's 33.6% and the engine's shared-bucket Brier is worse by +0.134 (+0.119, +0.152). The priced centre beats the raw forecast on MAE by 0.137 °C (+0.048, +0.228) on the 306 rows with a recorded centre, 7 dates only (`da_report_2026-09-13_2026-09-29.json`).
- **F3, Challenger C forward shadow (this PR, after #293):** `data/models/remaining_day/challenger_rd3.json` (`rd3:2026-09-25:555719d4a1`), fitted by `tools/fit_remaining_day.py --challenger rd3` on the live rd1 file's inputs. The same run refits rd1 to its live version exactly (`rd1:2026-09-25:f5372ebb05`, identical hours). Each tick checkpoint S10 records now also gets an rd3 row under its own `model_version`, from the same readings and `s10_day1_inputs` row. rd3 never reaches the engine's `ladders`, and `strategy_learn` now reads rd1's rows only (`like.rd1:*`), where it read every version. Rule 11: the bias gains a 30-day minimum sample, a no-op on every scored fit (smallest sample 161 days), and its table is in the version. Replay: three live rd1 rows of 30 Sep noon reproduce exactly from the database's own inputs. The forward rule is fixed in `docs/CHALLENGER_C_PREREG.md` before the first row: first look at 20 settled dates, final at 40. **Storage:** about 240 more rows a day at about 1.7 KB each on disk (688 rd1 rows, 1,171,456 bytes, 27-30 Sep), so about 0.4 MB a day, with the database at 542.2 MiB (108.4% of the tier, 30 Sep). Deleting the file switches rd3 off. Merged as [#294](https://github.com/hassansab00/arbdesk4/pull/294) 3 Oct 16:27Z. **Live from the 16:36Z tick** (run on `adaa515`, success, 57 s): `s10.shadow` wrote 12 rd1 rows and `challenger` 12 rd3 rows (15 inputs each), the same one checkpoint skipped by both (local hour 18, no fit); the shadow step took 1.3 s (0.8-1.0 s before) and rd3's upsert landed 0.23 s after rd1's (`decided_at`). **Forward scoring built 4 Oct** (`tools/fec_s10_forward.py`, rule clarifications in `docs/CHALLENGER_C_PREREG.md` "Scoring", fixed before any rd3 score existed). The first look needs 20 settled dates: rd3's 20th date is 22 Oct, settled from an export on 25 Oct. The plumbing check (rd1 against itself, 1 Oct, the real export statement): 234 pairs, every one with exactly one winner agreeing with `fact_band_outcome`; five of its rows, verbatim, are the tests' fixture, which scores a gain of exactly 0. **Found while building it, not acted on:** for US cities S10's label (`derived_city_day_features.max_c`, the whole-°C METAR maximum) is not the settlement's figure (°F reports). On 30 Sep - 2 Oct the two differ by more than 0.05 °C on 108 of 602 pairs (houston 1 Oct: 33 vs 31.67 °C). For those cities the model is trained toward a quantity the venue does not settle on. **First look, 25 Oct: accepted (final)**, recorded 11 Dec: the section "rd3 forward test (Challenger C) first look" and `docs/CHALLENGER_C_PREREG.md`.
- **F4, this PR:** the 401s diagnosed from the gateway log (audit row 7) and a GET refused with PGRST303 retried once; `ingest_forecasts` logs `partial` (with the cities) when a city's current run failed, where it logged `ok` with `current_failed` 1-4 on 29-30 Sep; corrected verification queries (`docs/handoff-2026-09-30/05_VERIFY_QUERIES_CORRECTED.sql`).
- **Dated check B (1 Oct archive night, P1.6 step 3.2), run 3 Oct ~16:30Z (late: the session was idle when it fired):** every `archive_*` row of 1 Oct ok; exported = expected = deleted for each dataset that logs them (books 30,343, band-days 39,625 before and after; edges 10,318; trades 55,163, kept 69,513; ladders rows 3,878 = deleted). `archive_books` keep_days 3, archived_through 28 Sep 02:36:59Z, `data/archive/books/books-2026-09-22-to-2026-09-28.csv.gz` on main; the 2 and 3 Oct books nights also ok and matched (9,626 and 9,715). The 55 eve marks of 30 Sep (denver, mexico_city at 00:00Z, los_angeles, san_francisco, seattle at 01:00Z, 11 each) frozen 1 Oct 02:38:02Z, before that night's prune; their edges have since been pruned (0 left), so the marks hold them. The held trades are not counted separately in the log (5,871 not checkable from it). **The books proof:** `tools/p16_step32_proof.py check` SQL: 26 Sep n 52 = ref 52, same = true, from_archive 52; 27 Sep n 62 = 62, same = true, from_archive 62 - every reference row the prunes took reads back exactly. **Past windows** (cut 30 Sep 02:37Z, `books-2026-09-29-to-2026-09-30.csv.gz`): 42 groups, 0 differ, 13,792 rows; bands whose answer is not the newest of mirror + archive: 0. **Step 3.2 holds.** **Size (B-7):** `book_snapshots` 83,329 rows, 55,123,968 bytes (52.6 MiB); database 586,075,283 bytes = 558.9 MiB (bytes / 1,048,576, the unit `storage_pressure()` reports) = 586.1 MB decimal, 111.8% of the 500 MB tier, up from 542.2 MiB on 30 Sep. The P1.6 acceptance (under 450 MB) is not met; the database still grows.
- **401s (F4), production:** since #292 merged, 78 of 78 tick runs succeeded (Actions, 30 Sep 11:36Z - 3 Oct 16:36Z), against 9 failures in 83 runs 27-30 Sep, each the trade prints' first GET answered 401 PGRST303. The other non-ok rows in those days are external: `P0.4_trade_history` attention 6 times (the venue's data API answering 429), two tick attention rows (IEM's station API answering 503).
- **Minutes (F4, awaiting Hassan):** Actions jobs API, 23-30 Sep 09:00Z, each job rounded up: 2,453 billed minutes in 7 days (CI tests.yml 1,131 + web.yml 281; scheduled 1,036). The scheduled work alone projects to ~4,440 a month against `SCHEDULED_MINUTE_BUDGET` 3,000 and the 2,000 CLAUDE.md names. Plan and billing endpoints refuse this session (403), so the entitlement is not measured.
- **Minutes, decided (4 Oct, P6.1, [#302](https://github.com/hassansab00/arbdesk4/pull/302); migration applied live 13:14:57Z as `the_minutes_fit_the_pro_plan`).** Read back live: intraday due at 02/08/14/20 UTC, `forecasts.yml` never due, `pipeline_daily` expected to log `ingest_forecasts`. Hassan: GitHub Pro, 3,000 minutes a month, keep the total under it. CLAUDE.md, the plan's rule 7 and `docs/compute_budget.md` say so.
  - **Checked 21:50Z:** after the merge (12:50Z) the clock dispatched `pipeline_intraday` at 14:36 and 20:36 only (not 16:36), and `forecasts.yml` not at all.
  - **Measured** (Actions jobs API, each job rounded up):
    - Scheduled, full days 1-3 Oct: 114, 116 and 101 billed minutes, about 3,310 a month. Per run: pipeline_daily 29.0, pipeline_intraday 3.95 (21 runs), tick 1.01 (83 runs), forecasts 15-25 a night (2-3 links), archive_observations 13.5, observations and paper_trade_log 1.0 each.
    - CI, 4 Sep - 3 Oct: 2,240 (tests.yml 1,532 over 749 runs; web.yml 708). The last 20 green test runs had a median job of 274 s (pytest 148 s, contracts 105 s), billed 5.
  - **Changed** (`20261004170000_the_minutes_fit_the_pro_plan.sql`):
    - forecasts.yml leaves the clock and pipeline_daily's existing first step is the night's ingest. That step wrote 0 archive rows on each of the 7 nights 28 Sep - 4 Oct. It still takes the night's newest current-run snapshot. The chain's second link wrote 150-400 archive rows a night for cities whose first pass timed out (Codex, on this PR). `scripts/forecast_nightly.py` keeps that as a second pass inside the step:
      - at most 3 passes;
      - none started after 26 minutes;
      - a pass only after an incomplete one that refused nothing and made progress (the backfill job's own rule);
      - current runs fetched again only for the cities the first pass missed (`FORECAST_CURRENT_CITIES`);
      - the step goes red where the chain did (Codex's second finding): a refused chunk, a last pass that completed no date, or a pass that crashed or timed out. A pause after progress stays green.
    - pipeline_intraday runs every 6 hours (02, 08, 14, 20 UTC). The checkpoint record does not depend on it: the tick prices every checkpoint itself, and `v_model_promoted` is empty. The day-ahead hit record does, because its call is the last `band_probabilities` pricing before local midnight, and only this job writes that table. The hours are chosen for it. Arithmetic from the 48 cities' midnights on 10 Oct, with a pricing landing 4 min after the dispatch: the call's mean age falls from 2.01 h (six runs) to 1.64 h (median 2.33 -> 1.33 h; oldest 3.33 -> 4.33 h: karachi and the US west coast). 00/06/12/18 would have made it 3.14 h. Decisions (8 h), edges and band_probabilities (12 h) stay inside their freshness limits.
    - pipeline_daily is expected to log `ingest_forecasts`; it did, within 105 min, on each of its 7 dispatches since 28 Sep.
    - **The new schedule's first night (checked 5 Oct 08:56Z, Actions API and `v_run_arrivals`):**
      - **Dispatches:** no `forecasts.yml` run since 4 Oct 13:15Z. `pipeline_intraday` ran at 14:36Z and 20:36Z on 4 Oct and at 02:36Z and 08:36Z on 5 Oct, all successful.
      - **pipeline_daily (04:36Z):** success, 04:36:06-05:12:10Z, 37 billed against `MEASURED_MINUTES` 38. Its forecast step took 10 min 27 s for both passes (04:36:28-04:46:55Z). All 17 of its expected jobs arrived, `ingest_forecasts` included; none `missing`.
      - **Missing since 4 Oct 13:15Z:** one row, the 08:36Z tick's `P4.7_confirm_recent`.
        - The tick succeeded, but the background step left an empty log and no row. Its exit-code file was there at 08:36:54Z, 42 s after the start, consistent with its 40 s `timeout` killing it before its one log call.
        - It ran beside the 08:36Z intraday pipeline's confirmations (both read `market_confirmation_attempts` at 08:36:16Z). Every other hour since 21:36Z logged.
        - Not investigated further; the collect step does not print the exit code, so a kill is visible only as this missing row.
      - **The variant capture overnight** (tick rows, 4 Oct 22:36Z - 5 Oct 08:36Z): every tick wrote one `da_floor:v1` row per same-day checkpoint due, none skipped and no error (6, 2, 4, 12, 6, 15, 19, 9, 15, 13 and 6). `sd_corr:v1` matched it from its first tick: 13 of 13 at 07:36Z and 6 of 6 at 08:36Z.
      - **Minutes, measured** (jobs API, each job rounded up):
        - 4 Oct 13:21Z - 5 Oct 08:41Z: scheduled 90 and CI 257.
        - The scheduled runs at about 93 a day (about 2,800 a month), as projected: tick 1.0 a run, intraday 3.75, daily 37.
        - `archive_observations`: 29 Sep - 5 Oct billed 14, 14, 14, 13, 13, 14 and 15 (mean 13.86); `MEASURED_MINUTES` corrected from 13.5 to 13.9.
      - **The total does not hold this month.** October to date (1 Oct - 5 Oct 09:00Z, 264 runs): scheduled 511 and CI 379 (302 of them on 4 Oct), 890 in all. At about 93 a day the scheduled work alone needs about 2,470 more by 31 Oct, against the 2,110 left of 3,000.
        - Most of the CI is this work's PRs: 31 test runs on PRs and 10 on main since 4 Oct; each merge runs the suite again on main.
        - Levers, for Hassan:
          - fewer pushes and PRs (progress records ride the work's PR);
          - not re-running the suite on main for a squash of a green PR;
          - intraday every 8 hours (-120 a month).
        - **WXPredict build, wave A (the Actions revamp), governed by `docs/WXPREDICT_BUILD.md` (on #314's branch until G1; Hassan, 5 Oct: "D0: approved", "wave A (the Actions revamp) first, keeping quality and improving the engines' accuracy"; overage allowed up to 400 minutes in October as insurance, the goal still under 3,000).**
          - **A.1 (5 Oct, read-only):** every scheduled step's cost, readers and class are in the build document, section 3.6 "A.1 result". `pipeline_daily` billed 24-37 a night (mean 31.0, 7 nights, jobs API). Five steps whose output reaches no price or page (model promotion, calibration refit, strategy learning, trajectory fit, hit tournament: 366 s a night on the medians) are A.3's stops; skill measurement (the engine prices on it) and the engine replay (the nightly acceptance check) stay.
          - **A.2, merged as [#315](https://github.com/hassansab00/arbdesk4/pull/315) (5 Oct 20:07:42Z, `9dc1a75`; Hassan: "merge 315"): a pull request that changes only documents no test reads skips the suites.** Its checkpoint (the next 10 PR runs measured) is open. The `pytest` job always runs, so a required check is never left pending (Codex on #315, P1): its first step (`tools/ci_paths.py --decide`) reads the pull request's own diff, the merge commit against its base, and every later step runs only when a changed file can reach a test. Any doubt (not a pull request, no two-parent merge, git failing) runs everything. A docs-only pull request costs about 1 billed minute instead of 4-6; a code run is unchanged. What may be skipped is `.github/ci-paths.txt`: `docs/**` and the root's `*.md`, with the 8 documents a test opens put back. It is measured: `tools/ci_paths.py --write` runs the suite with a recorder in `tests/conftest.py`, and an independent audit-hook trace found the same 8. **Child processes count too (Codex, P2):** Python and Node children inherit hooks (`tools/ci_child_hook/`) that record what they read; any other child's command line is checked for a skipped document. Re-measured with the hooks on: the same 8. `tests/conftest.py` fails any run in which a test or a child reads a skipped path; `tests/test_ci_paths.py` holds the list, the decision, and that every step after it is bound to it. Mutation checks: a test reading `docs/PLAN_PROGRESS.md`, a Python child reading it from a file, a bash child naming it, a step unbound from the decision and an unreadable diff that skips are each caught. With the hooks the suite took 143.0-147.7 s locally (four runs; 139.0 and 141.3 s without them, 5 Oct).
            - **Replay** (the committed list through `ci_paths.decide`, over October's 72 `tests.yml` runs to 5 Oct 16:43Z; each PR run's diff from its merge base): of 53 PR runs, 51 still run (245 billed), every one that touched code; 2 skip (10 billed), each changing only `docs/PLAN_PROGRESS.md`. 0 code-or-SQL runs skipped. (19 runs were pushes to main, which no longer run CI since #313.)
            - **Not built: the contracts-only half (A.2a).** Since #302 the contracts run beside pytest and pytest is the longer leg (job 111872816946: paired step 211 s, setup-node 6 s, `npm ci` 1 s), so skipping them saves about 7 s a run, not the ~105 s the plan assumed. 12 of the 51 code PR runs in October touched nothing the contracts read (traced: `supabase/migrations`, `sql`, `tests/database`, `data/repairs/2026-09-29-day-features`). Put to Hassan.
          - **A.3, merged as [#316](https://github.com/hassansab00/arbdesk4/pull/316) (5 Oct 21:38Z, `250e8c8`; Hassan: "merge them"): the five nightly fits whose output reaches no price stop** (`pipeline_daily.yml`: model promotion, calibration refit, strategy learning, trajectory fit, hit tournament; `if: false`, each with its reason and how to restart). Proof each is out of the price, read live 5 Oct: 0 of 392 promotion rows promoted, and none can be while `TRAINS_ONLY_ON_ADVANCE_INFORMATION` is False; `calibration_map.applies` false (no refit has applied since 19 Sep: 5 of 42 runs applied, all a Platt map 16-19 Sep); `strategy_learning` off, and every loader returns its prior before reading; 0 of 1,176 trajectory cells applied; the hit tournament is read by nothing that prices. Two of them (calibration, trajectory) could have moved the price on their own later; stopping them closes that path too (WXPredict replaces both). Stopping a fitter does not stop what it last wrote (Codex on #316): the migration also switches off a calibration map still claiming `applies` and every applied trajectory cell, in the same transaction and with the row saying so (nothing deleted; live 5 Oct 20:20Z both were already off), and the status reads "Stopped" only while no stored map claims `applies`. Kept: skill measurement (the engine prices on it) and the engine replay (the nightly acceptance check).
            - Migration `20261005190000`: their 5 rows leave `clock_expected_jobs` (else every run reads missing); their 6 tables lose their freshness limit, with a "Stopped" note (`sql/ad4_39` the same); `v_calibration_status` gains `stopped` (`sql/ad4_78`), and the Predictive page labels it, so the page does not read "Stale" in red. Contract `tests/database/stopped-fits.cjs`; `test_the_stopped_steps_are_exactly_these`; an expected job must come from a step that runs. Mutation checks: an expected stopped job, a sixth stopped step and a view without `stopped` each fail.
            - Estimated saving 366 s a night (medians, 7 nights), about 6-7 billed. `MEASURED_MINUTES` keeps 38 until three nights are measured. After merge, live: apply the migration, rebuild `v_data_freshness` from `sql/ad4_39` with the equivalence proof (only the 6 rows may differ), read both views as anon; then 3 nights of `pipeline_daily` and 3 intraday runs' `priced_from`.
            - **Live (6 Oct).** The migration's `DELETE` waited on the Supabase tool's confirmation, which never reached Hassan (six attempts, each held 60 s and applied nothing), so Hassan ran the file in the SQL editor at about 06:58Z. Checked at 06:59:07Z against the 06:19Z snapshot: the calibration status reads `stopped` with every other column unchanged; `clock_expected_jobs` 41 -> 36 (`pipeline_daily` 17 -> 12), the 36 kept rows identical by md5; the six spec rows changed and the other 62 identical; `settings` and `derived_trajectory` unchanged (both switches were already off). Recorded in the migration history as `20261006065900`. `v_data_freshness` rebuilt from `sql/ad4_39`'s generator (`create or replace`, so `v_data_health` stays), one REPEATABLE READ snapshot, `EXCEPT ALL` both ways: 66 -> 68 rows; only the six stopped tables changed (limit and description; rows, ages and states identical), plus `current_ladders` and `market_confirmation_attempts`, in the spec since 29-30 Sep but never rebuilt into the view; states 62 ok / 2 stale / 2 empty -> 64 / 2 / 2. Read as anon: 68 rows, `v_data_health` works, the calibration status `stopped`.
            - **Night 1 (6 Oct 04:36Z):** the job ran 1,667 s, 28 billed, the five steps skipped and every other step green; 12 jobs arrived (`ingest_forecasts` partial then ok after its retry, `P2.9_station_mos` partial: houston, shenzhen). Nights 2 and 3, and 3 intraday runs, are the checkpoint.
          - **A.6 done 6 Oct (Hassan: "do what's necessary as long as nothing's broken"):** `live_weather` and `restore_edge_marks` are `if: false` in their files (this session cannot press GitHub's Disable), each with why and how to turn it back on. The hourly tick's NWS monitor (`P1.2_nws_monitor`, 84 runs in 7 days) does the first's job; the second's cause is fixed (the edge-mark freeze). `retire_desks` (the only way to retire a desk) and `verify_resolution_source` (the only test of the settlement parser, Codex on #322) stay on. Pinned by `TURNED_OFF_WORKFLOWS` in `tests/test_github_actions.py`; `gen_provenance.py` says "never - turned off (wave A.6)".
        - **WXPredict build, wave P (the paper desks).**
          - **P.2 done (5 Oct 21:19Z): the eight flat ledgers retired** ([#317](https://github.com/hassansab00/arbdesk4/pull/317), merged `eecc50f`; `retire --strategies`). Hassan ran `retire_desks.yml` (attempt 1 never got a runner and changed nothing; attempt 2 ran 43 s, 1 billed). Export `35bb52d` (`data/archive/paper_desks/2026-10-05/`, row counts equal to the snapshot); s1, s3-s9 retired with the D5 reason, each gaining only its `account_retired` row; the other 12 desks identical by md5; anon reads 198 trades; the API lists 8 desks. The checkpoint is quoted on #317.
          - **P.3 + P.4, merged as [#318](https://github.com/hassansab00/arbdesk4/pull/318) (6 Oct, `a39c84f`; Hassan: "merge 318"): the page opens on a desk with something to show, shows every desk's trades, and says when a running strategy buys nothing.** Live 6 Oct 09:00:29Z: the production API equals SQL on all 20 desks (trades, closed, net P&L, last trade, open positions) and on all seven running strategies' 24 h decision counts and reasons (s2 344 `no_signal`; s10 x3, s11 x2 and s12 253 each). Hassan's look at the page is the acceptance.
            - **Why `v_paper_desk_activity` "emptied the list" on 16 Sep (measured 6 Oct):** it did not. The view works as the service role (8 desks, the same 8 as `paper_accounts`) and is refused to anon. Production had no `SUPABASE_SERVICE_KEY` until 24 Sep 15:57:22Z (Vercel's record of the variable, never edited), so every read went to the `paper-desk` edge function, whose version 1 (12 Sep until 16 Sep 17:50:49Z) returned only the oldest desk. The view's query never ran in production; what blanked the page then cannot be recovered. Production now answers through the service key (the response carries postgrest-js's `success`, `count`, `status`).
            - **Route:** `accounts` gains, per desk, trades, last trade, open positions, the strategy's state (on, off, retired and when) and its last 24 h of decisions, computed from `paper_trades`, `paper_positions`, `strategies` and `decisions` with the service key, paged past 1,000 rows. `desks` carries every desk (archived and retired included) for All desks. A failing count read leaves the list as it was, with `activity_error`. Trades are the repository archive (`web/public/paper-trades`, shipped with the route by `outputFileTracingIncludes`) merged with `paper_trades` by `trade_id`, the archive winning, because `paper_trade_log.yml` prunes a closed trade from Postgres 30 days after export (Codex on #318); an unreadable archive is reported as `archive_error`.
            - **CI's web job now builds on Node 24**, the version Vercel runs (the project's `nodeVersion` 24.x): on Node 20 the installed supabase-js throws inside `createClient` (no native WebSocket), which the new route test was the first to reach.
            - **Page:** opens on the newest trade, then trade count, then name (`pickDesk`); "All desks" shows a line per desk and every trade. `deskState` (moved to `lib/paperDesks.ts`) gains RETIRED ("Strategy retired on <date>: this desk never trades again", or switched off) and, for a running strategy with no buy and no trade in 24 h, "Running. N decisions in the last 24 h, 0 buys. Most often: <reason> (<count>)", the reason's words taken from the code that emits it.
            - **Tests:** `web/tests/paper-desks.test.cjs` (in `test:routes`) runs the real route against `web/tests/fakePostgrest.cjs` over HTTP, in both sign-in modes, a failing count read, paging and the edge path; every `deskState` case; eight mutations, each caught. Render test `web/tests/render/paper-page.render.cjs` on a local production build with rows recorded from production 6 Oct 07:16Z: it opens on s12 with "Running. 253 decisions in the last 24 h, 0 buys. Most often: no purchase cleared the no-trade band (234)."; All desks reads 20 desks, 198 trades and net $-800.64, equal to the SQL sum -800.63922; s1 marked retired 5 Oct 2026; no error banner. Acceptance is Hassan's look at the page.
          - **P.5 (this PR): each NONE is right, by the engine's own rules** (`docs/P5_EACH_NONE_2026-10-06.md`, R44). An independent check over 29 Sep 09:00Z - 6 Oct 09:00Z, every number re-runnable from the queries in the report.
            - **s11 and s12:** 5,364 decisions on 1,788 checkpoints, all on the market prior (anchor w = 0), so the view is the book's normalised mids. Every decision with no edge on its side was NONE. s11_ladder's 16 YES edges are all under h (best λ-Kelly gain 0.00063); no s11_lock book can exist (the cheapest cover of every bucket is 1.0079). s12's 255 NO edges: 87 only on dead buckets, 18 gated, 118 under h, 2 stopped by the robust sizing (the engine's own `decide()` on the tick's recorded inputs: an empty book at α 0.25, a NO bet at α 1), and 1 traded (Seattle, 29 Sep: 0.05 of 153.45 shares filled, lost $0.0037).
            - **s10's `no_ladder`** (334): 320 are `d1_eve`, which S10's model never prices (by design); 7 are Madrid after its peak (rd1 has no fit for local hour 18); 7 had too few readings. The desk line now says S10's own words for it (`reasonWords(code, strategyId)`, tested; two mutations caught).
            - **s2's `no_signal`** (3,329, the old signal path): each decision checked on its own book (the newest `book_snapshots` row per bucket at its time, as `v_opportunities` read it; Codex on #319). 2,112 had a complete YES basket, the cheapest 1.0026 at best asks; 160 a complete NO basket, the cheapest 0.0175 above its payout; the other 1,217 could not form a basket.
            - **Three questions for Hassan, no rule changed:** the market prior's normalisation makes the leader's NO look cheap (255 checkpoints; the one bought lost); the against-market gate takes the highest ask as the favourite, so all 36 of its refusals were books whose leader had no ask; S10 never decides Madrid after its peak (a refit, held by D8).
        - **WXPredict build, phase 1 merged (G1):** [#314](https://github.com/hassansab00/arbdesk4/pull/314) as `33d90d6` (6 Oct; Hassan: "merge 314"), after phase 1.1 (the whole-day rule and `decision_local` at hh:01; both Codex threads resolved; CI green on `770c987` and on the merge with main).
        - **WXPredict build, wave F.1 ([#323](https://github.com/hassansab00/arbdesk4/pull/323), merged as `1e1cd50`): the Seasonal Focus 10, recorded before its outcomes** (Hassan, 6 Oct). The `focus_sets` row was applied live at 17:04Z on 6 Oct; anon reads it and an update is refused.
          - lucknow, karachi, helsinki, wellington, tel_aviv, milan, chicago, moscow, miami, amsterdam.
          - Ranked by how often a bias-corrected day-ahead forecast lands in the venue's bucket over 6 Oct - 30 Nov 2025 (51-56 days each), on data before 2026-09-01 only, with no blinded challenger read.
          - Recorded in `docs/FOCUS_PREREG.md`, the study's JSON (`data/eval/focus/`, sha256 `b0250963...`) and the append-only `focus_sets` row; evaluated from 8 Oct, read formally on 1 Dec.
          - Membership never reaches a price (`tests/test_focus_set.py`).
        - **P.5 question 2 fixed ([#324](https://github.com/hassansab00/arbdesk4/pull/324), merged as `3aa74aa`; Hassan, 6 Oct: "yes"): the market's favourite when the leader has no ask.**
          - A bucket's standing is its YES ask, or its YES bid when nobody sells YES. The decision engine and the edge engine read it the same way, from the top of the book (the edge engine through the rows' quoted prices, not the depth-weighted fill; Codex on #324).
          - Replayed on the 36 `against_market` refusals of 29 Sep - 6 Oct: 34 were false (the engine agreed with the bought-up leader); 2 (Austin, 1 Oct) now block on the real favourite.
          - Tests for both engines; a mutation back to asks only fails each.
        - **WXPredict build, F.7 (this PR): the Candidate gate, in shadow** (Hassan, 6 Oct: "each strategy trades only cities whose status is Candidate").
          - `engine_shadow.candidate_gate`, after the engine decides: a BUY where `v_city_status` is not `candidate` for that city-day and checkpoint becomes NONE (HOLD if holding), reason `not_candidate`, no order, the BUY it would have been kept in `params_version.status.would`. An S10 SWITCH's buy half is gated too: held back, the switch holds, as an unsized one does (Codex on #330). S10's own SELL is never gated. Every decided row names the status and rules version.
          - The read: one request, one try, on a daemon thread started right after the tick writes this hour's station reports (so a fresh report counts; Codex on #330); 2.7 s for all 672 rows (EXPLAIN ANALYZE, 7 Oct). The engine waits at most 2 s. Unread, or a full 1,000-row page (possibly cut by the row cap), and every BUY is held back. Tick jobs ran 43-59 s wall time on 7 Oct, against whole billed minutes, so the read stays off the critical path.
          - Recorded in the tick's `engine.inputs.status`; `engine_replay_live` applies it, and a run recorded before the gate replays without it.
          - `tests/test_candidate_gate.py` (14); `test_city_status` now allows exactly this one reader under `scripts/`. Mutations caught: the gate call removed, an unread status passed, the tick not handing the read over, the switch's gate removed, the read started before the station reports.
          - Why it rarely bites today: the engine views are anchored on the market at w = 0 (`settings.strategy_learning.enabled` false, the learning step off), so no engine strategy bought in the 7 days to 7 Oct ~09Z: every decision other than NONE was S10's own WAIT (28 per S10 strategy).
        - **Strategy learning is on (this PR; Hassan, 7 Oct: "turn learning on").** Applied live 10:23:33Z (migration `20261007100000`; Supabase records it as `20261007102333`), read back: `settings.strategy_learning.enabled` true, with why; `P5.8_strategy_learn` expected again within 105 min as seeded; `strategy_params` fresh within 30 h; the other four stopped fits stay unexpected. `pipeline_daily`'s "Learn strategy parameters" runs again from tonight.
          - What the tick now reads: the market weight per view and checkpoint class, off 0 only after 40 settled days (the first 20 choose a weight, the next 20 score it forward: `market_anchor._forward`; `test_market_anchor` holds 39 and passes 40) with a forward lower 90% bound above zero, at most 0.05 a night (on 5 Oct every scope was held: 8 to 11 settled days); and the city clusters, which only tighten the cluster rail. The tick does not load the belief maps.
          - The earliest a weight can move, if the evidence holds: about 3 Nov for the engine scopes (11 days on 5 Oct) and 6 Nov for S10's (8), at one settled day a day. My first report said 14 and 17 Oct, counting 20 days; Codex on #332 caught it. Until then the desks stay idle.
          - `v_data_freshness` writes each limit into its own definition, so it was rebuilt live from `sql/ad4_39`'s generator after the migration (Codex on #332): CREATE OR REPLACE in one REPEATABLE READ transaction, `EXCEPT ALL` both ways, exactly the `strategy_params` row differed; anon reads all 68 rows. It reads `stale` (53.6 h old when rebuilt) until tonight's fit.
          - Tests: `tests/database/strategy-learning-on.cjs` (new); `test_github_actions` no longer lists the step as stopped; `test_run_arrivals` puts the expectation back after the stop.
        - **Nothing reaches capital without Hassan (this PR; Rule 6, Hassan 7 Oct: "move forward with everything").** `meta_allocator.py` promoted any shadow strategy through the P5.10 gate into the portfolio state, and activated the $10,000 portfolio account, under the approver "Hassan (delegated to Claude, 24 Sep)". It now reports a strategy through the gate under `eligible`, status `attention`, and never promotes; with a strategy in the portfolio state and the account not active it reports `activation_awaits_hassan` and never activates. Allocating inside an account Hassan activated goes on as before. The delegated approver is gone from the code. Tests: the two that expected promotion and activation now expect a report and no calls; a third holds that the job cannot call either function.
          - Why now: the paper page is idle because no engine strategy buys. Measured 7 Oct ~09:15Z: the seven shadow desks placed 0 orders in 7 days, one ever (s12_no, 29 Sep, -$0.004). Every engine view is anchored on the market at w = 0 until learning moves it, and on 5 Oct every market-weight scope was held at 0 for "fewer than 20 settled days" (8 to 11). Switching learning on (settings.strategy_learning, the nightly step) was refused by this session's permission check as a feature-flag write; it is Hassan's to switch.
        - **P.5 question 3 fixed ([#325](https://github.com/hassansab00/arbdesk4/pull/325), merged as `4e8377f`; Hassan, 6 Oct). The registry row was applied live on 6 Oct: S10 decides at each city's own peak, late hours included.**
          - Measured 29 Sep - 6 Oct: the checkpoints follow each city's peak, at 9-18 local. Only Madrid's post-peak (18:xx, 7 checkpoints) fell outside rd1's hours 7-17.
          - rd1's hour 18 is fitted beside the served fit (`tools/fit_remaining_day.py --late-of`), under its own version `rd1:2026-09-25:66d6600c72` (`data/models/remaining_day/late_hours.json`, registered as shadow).
          - Walk-forward (each month fitted on the days before it), 15,695 city-days: log loss 0.122 against the floor-atom proxy's 1.491, gain 1.369 (95% 1.318-1.421). Hour 17 on the same data: +1.321.
          - `current.json` is byte-identical and its version `f5372ebb05` still names hours 7-17, so Challenger C's forward comparison (which selects by that version) is unchanged. A late hour never replaces a served one.
          - At 18:00 the rest of the day is every forecast hour left (19-23); the rule is unchanged for hours up to 17.
        - **The strategies board reads the engine's ledgers (this PR; Hassan, 9 Oct, after the paper-trade audit).** `v_strategy_board` counted `signals` alone, and the engine strategies (S10, S11, S12 and the model-only twins) fire none, so the three twins that had bought read "on, but nothing has met its conditions in 30 days". For engine strategies only, the counts, P&L, win rate and verdict now read the paper trades of their own shadow ledger (one strategy to a ledger; desks, other ledgers and non-engine shadow trades never count); the verdict waits for 30 settled trades, as the signals' does.
          - Migration `20261009100000` (no DELETE; applied through the Supabase tool). Proved live before applying, one statement, `EXCEPT ALL` both ways: 22 rows each side, the 4 that differ are the engine ledgers with trades (s10_growth_model, s11_ladder_model, s12_no, s12_no_model), the other 18 identical. After: owner, ACL and options unchanged; anon reads 22 rows. Live then: s12_no_model "too few settled trades to judge - 6 of 30, net $65.31", s10_growth_model 1 of 30 (+$45.83), s11_ladder_model 2 of 30 (−$20.60), s12_no 1 of 30 ($0.00).
          - Tests: `tests/database/board-engine-ledgers.cjs` (new; removing the ledger guard fails it); `sql/ad4_33` carries the same statement (`test_the_board_asks_the_signals_not_the_desk.py`).
          - **Review (Codex, P1): archived trades.** `prune_exported_paper_trades` deletes a closed trade 30 days after it closes, once the daily export holds it, whatever the account. From the first engine trade to go (s12_no's, closed 30 Sep 08:36Z: the export run of 31 Oct) the all-time counts, net and verdict would have fallen back. Fix: the prune's append-only `trades_archived` row also carries `by_strategy` {trades, won, realized_pnl} (`20261009110000`, `sql/ad4_67`; nothing else in the function changes; the live body equals ad4_67's with comments stripped, md5 8e94aad8 both, checked 9 Oct), and the board adds an engine ledger's own share back (`20261009110100`). A row without `by_strategy` counts its totals and leaves wins unknown (null), never 0. No `trades_archived` row existed yet (0, 9 Oct).
            - `20261009110100` (no DELETE) applied through the Supabase tool. Proved live before applying, one statement, `EXCEPT ALL` both ways: 22 rows each side, 0/0. After: owner, ACL and options unchanged; anon reads 22 rows.
            - `20261009110000`'s body deletes, so **Hassan runs it**; it has to be live before 31 Oct for the wins to be kept. To check after: the live body's comment-stripped md5 against the file's.
            - **Live, 9 Oct ~18:25Z.** Hassan's first paste was cut at character 4,300 of 9,582 (`unterminated dollar-quoted string`, nothing changed); he ran a comment-free copy (3,272 characters, the same code; the contract suite passed on it). Read back: one `prune_exported_paper_trades(integer,uuid[],boolean)`, comment-stripped md5 `0b93427d319dd3edb3f28478812d4bd1` = the file's, `by_strategy` in it, security definer, `search_path=public, pg_temp`, ACL postgres and service_role only, owner postgres, comment kept. A dry run (30 days, no ids) answered ok: eligible 0, would_delete 0.
            - Tests: the board test adds archived-only, live-plus-archived, a pre-`by_strategy` row (wins null) and a non-shadow account naming an engine strategy (never counted); without `20261009110100` it fails, and without the shadow-only guard it fails. `paper-contracts.cjs` asserts the real prune writes the archived trade's `by_strategy` share; on the old `sql/ad4_67` it fails.
        - **Every active strategy has its walkthrough again (this PR; Hassan, 9 Oct: "we need the how it works explanation for each strategy, we used to have it visible when we clicked but now no").** The "how it works" button and panel never went; the text did not exist for the strategies registered since 27 Sep. `web/components/StrategyExplainer.tsx` had walkthroughs for s1-s9 only (written 21 Sep, #84), so 12 of the 13 active strategies (S10's three, S11's two, s12_no and the six model-only twins) said "No walkthrough is written". `tests/test_the_strategy_walkthrough_is_arithmetic.py` checked only `strategies.REGISTRY` and the legacy one, never `engine_shadow.STRATEGIES`, so it stayed green; P7.5 had listed the walkthroughs as needed before shadow.
          - Each engine strategy now explains its rules (from `scripts/strategies/s10_max_temp_winner.py`, `s11_ladder_optimiser.py`, `s12_overpriced_no.py`, `engine_views.py`), and the anchored ones why they take nothing at w = 0. A twin shows its base's rules at w = 1. What each buys on the worked market is what `holdings_solver` buys on it, computed in the browser by `web/lib/kelly.ts` (a port of `solve`, `single_bucket_growth`, `effective_cost`): s10_growth 31–32; s11_ladder 30–31 and 31–32; s12_no NO on 32–33 to ≥35; s10_winner nothing (the favourite is priced at its probability); both locks nothing (the ladder costs more than $1.00).
          - Tests: the walkthrough test reads the engine's ids and the page's summaries (it fails on main's files: 3 tests), `web/tests/kelly.test.cjs` (the TS solver gives holdings_solver's numbers), `web/tests/render/strategies-page.render.cjs` (not in CI: all 13 active strategies and a retired one open a walkthrough in Chromium).
        - **Fresh Supabase, part 2b: the readings and the forecasts keep three days ([#349](https://github.com/hassansab00/arbdesk4/pull/349), merged as `8f2bb7b`; Hassan, 8 Oct: "offload Supabase completely daily to the repo, keep it fresh each run day").** Measured 9 Oct 05:41Z: database 512,363,667 bytes; `weather_observations` 34,922,496 bytes, 142,122 rows from 7 Sep (4,580-4,927 a UTC day, 3-8 Oct); `weather_forecasts` 44,294,144 bytes, 105,542 rows from 9 Sep (3,623-3,631 a for_date, 3-8 Oct). How much the keep frees once both prunes and reclaims have run: not measured until the first night.
          - Migration `20261009090000` (contains DELETE in the function bodies, so Hassan ran it in the SQL editor on 9 Oct; the live bodies equal the file, md5 `1d6309fd...` and `a8464ef4...` with the editor's carriage returns removed; execute for service_role only; both reclaims daily): `prune_observations` floor 32 to 3, `prune_forecasts` 30 to 3, each the live body (md5 `088aab4d`, `87e57a47`, equal to `20260929210000` and `20260929180000`) with the floor changed. One guard added to the observations prune: every whole local day going must have its peak in `derived_city_day_peak` (refresh_city_day_hours' rule: from the local day of the oldest reading, the next if that day began before it). `sql/ad4_29`, `ad4_63` match; `archive_observations.TABLES` keeps 3 and 3. Both tables now shed a day every night, so their reclaim backstops go daily at their old times (06:20, 06:35; 6.76 s and 3.75 s on 5 Oct at 30 and 32 days held).
          - Forecasts three, not two: `ingest_forecasts` refills only the days the table holds (`first_held_date`). Of what it held on 9 Oct, every forecast written two or more days after its day came in on 12-14 Sep, an outage's catch-up: 378 two days late, 378 three, 140 four, 21 five. Three days still refills the 756; the 161 would now stay missing.
          - Audit of every reader (live definitions, 9 Oct 05:44Z): no live view or job reads either table further back than the caches and the repository cover, except these, which now see only the days kept: `v_archive_inventory` and `v_data_freshness` row counts (databank page, freshness tooltips), `v_backtest_window.n_obs` (not rendered), `v_forecast_audit.observed_max_14d` (no reader), `v_city_daily_max` (databank prints a count), the databank page's proprietary export of the two tables (up to 31 days asked, three held), and `scripts/verify_resolution_source.py`, run by hand, for a date older than three days (it has no archive fallback). `v_city_utc_day_max`'s partial oldest UTC day is merged with the archive's readings by `city_correlation` (the 2a fixture test cuts part-way through a UTC day).
          - Found by the audit and fixed here: (1) the features refresh walked active cities only, but the prune cuts every city's readings and refuses a day `derived_city_day_features` lacks. Taipei (retired 20 Sep) left its 21 Sep uncached (8 readings from 16:00Z on 20 Sep) and Zhengzhou (retired 8 Oct) its 9 Oct (one reading at its local midnight); a three-day prune tonight would have been refused. `common.refresh_feature_cache` now also refreshes a retired city while the readings still hold it (7 retired cities, one lookup each; 5 hold readings today). Every other guard at a three-day cut passed live: 0 of 1,454 whole days doomed without a peak, 0 unkept hours or station days, 0 unfrozen hit forecasts or forecasts at a lead, skill computed 04:55Z. (2) `v_city_observation_health`'s feed age read the readings alone, so a city silent for more than three days would show none ('never' on the Live page, sorted as fresh); it now falls back to the newest `derived_station_day_sources.last_reading_at` (migration `20261009090100`, its own file: no DELETE, so applied through the Supabase tool). Proved live before: the same 47 rows both ways (`EXCEPT ALL`, one statement); no active city without a cached day.
          - The tick's regime history (60 days) now comes almost all from `data/archive/forecasts`. On 27 synthetic daily files shaped like 5 Oct's (3,631 rows), reading twelve cities took 1.32-1.38 s typing every row and 0.64-0.72 s typing only the cities asked (`weather_history._city_rows`, the same rows, md5 equal); 48 cities 1.42-1.72 s. The tick used 27.8-36.8 s of its 48 on 9 Oct 00:36-05:36Z. The database part of that read falls from about 30 days to three; its time on a runner is not measured.
          - Tests: `tests/database/weather-tables-keep-three-days.cjs` (new: both floors; a whole day without its peak refuses, the first part-day is never asked for, the counted rows go, and again the next night; removing the guard, or its first-whole-day rule, fails it), `observation-health.cjs` (a city the readings no longer hold reads its newest cached day), `tests/test_the_weather_tables_keep_three_days.py` (each body is the live one with only the floor and the guard changed; install files, view statement and reclaims match), `test_a_retired_city_stays_retired.py`, `test_weather_history.py`.
          - **The first night, 10 Oct (`ingest_log`, `cron.job_run_details`, queried 03:37-03:52Z).** The archive (02:44-02:45Z) took `weather_observations` 132,244 rows (7 Sep-7 Oct) and `weather_forecasts` 85,694 (9 Sep-6 Oct), each exported, committed and counted before the delete; all 20 reclaims ran 02:47-03:35Z and succeeded. Left: `weather_observations` 14,303 rows from 7 Oct 03:36Z, 3,496 kB (36 MB before its reclaim); `weather_forecasts` 22,719 rows, `for_date` from 7 Oct, 11 MB (46 MB). **Database 432,368,787 bytes (412 MiB) at 03:37:55Z**, from 512,363,667 on 9 Oct 05:41Z: under 2.A's 450 MiB for the first time (2.A's checkpoint is 3 nights). The features refresh kept the five retired cities (`retired_still_held` dc, jakarta, lagos, taipei, zhengzhou; 23,197 city-days cached); dc, jakarta, lagos and taipei now have no readings and keep 427, 425, 411 and 426 cached days, taipei's 21 Sep among them; zhengzhou holds 37 IEM readings from 7-8 Oct. The 03:36Z tick took 30.9 s (26.3-63.0 s over the 8 ticks from 9 Oct 20:36Z).
        - **Fresh Supabase, part 2a: every long reader of the readings and the forecasts reads the caches or the repository ([#348](https://github.com/hassansab00/arbdesk4/pull/348), merged as `bbe1f50`; Hassan, 8 Oct: "offload Supabase completely daily to the repo").** `weather_observations` keeps 32 days and `weather_forecasts` 30 because six readers read them a month back. Each now reads what a short keep leaves; part 2b lowers the keeps after one real night on this. Nothing here removes a row.
          - SQL (migration `20261008200000`, applied live 8 Oct ~19:25Z through the Supabase tool; `refresh_city_day_hours` md5 `211032ab...` and `refresh_weather_peak_city` `5def53cd...` equal the file, grants and the peak function's search_path unchanged). `v_city_climb_profile_live` and `v_city_climate` read the readings for every whole local day they hold and `derived_city_day_hours` / `derived_station_day_sources` before, the rule `v_trajectory_evidence` uses. Proved live before applying, `EXCEPT ALL` both ways, as the view stands and with the first whole day forced two days back (what a 3-day keep leaves): climb profile 1,152 rows 0/0 both times, city climate 54 rows 0/0 both times. Anon reads both after (54, 1,152). The climate's seasonal branch reads the same 30 days, so it stays never chosen, as it has been since the keep fell under a year (all 54 cities trailing_30d or none); switching it on is a separate decision.
          - The peak hour needs 20 days of a month, so its days are kept: `derived_city_day_peak` (new), written by `refresh_city_day_hours` for whole days only; `refresh_weather_peak_city` reads every day the readings hold as before (the cut day included, as today) and the cache for days they no longer hold. A whole-day rule here would have dropped the 6 Sep cut day and changed 31 of 47 September city-months (measured), so it was not used. First refresh live: 1,625 days in 2,070 ms, each equal to the day's first-ranked reading; the month aggregates with the cache equal those without, 47 of 47.
          - `recompute_correlation` becomes `scripts/city_correlation.py`: the same computation over the same dates (for_date from today-30, all the 30-day forecast keep left it; measured live 12,905 errors, 8 Sep-8 Oct, none older), the forecasts through `weather_history`, the UTC-day maxima from `v_city_utc_day_max` (new, service role only) and below the readings' prune from `data/archive/observations`. One insert per run, one `computed_at`. Proved on `tests/fixtures/city_correlation_sql.json`, the live SQL (byte for byte, md5 `648475c2...`) run in PGlite over seeded data: the same 21 pairs and counts, correlations within 1e-16 (18 of 21 identical to the 15th digit), also with both tables pruned into the archive. Not yet proved on live data: the first daily run after merge is compared with the SQL computation on the same rows.
          - Live, first nightly run (capacity ok 05:00:33Z on 9 Oct; `city_correlation` wrote 1,326 pairs at 04:59:44Z). The SQL's own computation, run read-only over the rows observed by then (13,160 errors, 9 Sep-9 Oct): 1,326 of 1,326 pairs, `n_days` identical in all; `err_corr` identical in 443, at most 6e-15 apart, 206 more than 1e-15 apart (the 1e-15 bar the fixture met is not met live). Postgres against itself with only the order of the sum changed: at most 7e-15 apart, 347 more than 1e-15, 349 identical.
          - `databank.bank_forecasts` reads through `weather_history` (it read the database only); `weather_model.recent_days` takes the view's days from each city's first whole day and `derived_city_day_features` before (`weather_history.first_whole_days`).
          - Tests: `tests/database/weather-readers-caches.cjs` (new: old and new definitions equal with every reading held; after a 3-day prune the climb profile and climate unchanged and the peak hour equal to the old function over the days held plus the whole days before; each cache branch removed, or the cut day cached, fails it), `city-correlation-sql.cjs`, `tests/test_city_correlation.py`, `test_databank_reads_the_archive.py`, `test_recent_days_read_the_cache.py`, `test_climb_profile_window.py` (the definition that wins in install order is the migration's).
        - **Fresh Supabase, part 1: the prices keep three days and each model's forecasts two (this PR; Hassan, 8 Oct: "offload Supabase completely daily to the repo, keep it fresh each run day", no paid plan).** The database keeps what a day's runs read; history is read from the files the archive commits before every prune (export, verify, commit, then delete). Measured live 8 Oct 17:59Z: database 582,806,675 bytes; `band_probabilities` 147,492 rows, 43,663,360 bytes, of which the prune's view offers 96,802 for markets dated over 3 days back (39,316 over 18); `weather_forecast_models` 95,637 rows, 19,906,560 bytes, 86,107 dated over 2 days back (62,775 over 7).
          - Migration `20261008190000`: `prune_band_probabilities` floor 18 to 3, `prune_forecast_models` 7 to 2. Nothing else in either function changes: the old bodies in the repo have the live bodies' md5 (`cae28844...`, `4a48151b...`, CR removed), and the new bodies differ from them only in the floor block. The verified count, the mirror-first refusal, the frozen hit forecasts and the lock all stay. `sql/ad4_95`, `sql/ad4_96` match. `archive_observations.TABLES` keeps 3 and 2. Both tables now shed rows every night, so their reclaim backstops go from weekly to daily, at their old times (06:50 and 07:05; `sql/ad4_66`), as `test_a_daily_prune_is_reclaimed_daily` requires of every dataset kept three days or less. First set at 03:00 and 03:05; Codex on #347 pointed out the archive is dispatched at 02:36 with up to 45 minutes (on 8 Oct it asked for reclaims until 03:14), so a VACUUM FULL then could lock a table it is exporting or pruning. The archive still asks for its own reclaim after each prune.
          - The one reader that went further back: `station_width_score` read every price of the last 14 days. It now reads the pruned ones from `data/archive/probabilities` (`archived_prices`) through the guard `weather_history` uses (the newest prune's file must be in the checkout, or the run refuses), and only when a market reaches below the cut. Tests: a market below the cut scores the same from the archive as from the database; a checkout without the file refuses; no file is opened when nothing reaches below the cut. Skipping the archive read fails two of them.
          - Contracts: `band-probabilities.cjs` (2 refuses, 3 accepted, the rest of the contract runs under the new function) and `model-forecasts-week.cjs` (1 refuses; unfrozen days refuse; a 2-day prune leaves `v_hit_forecasts` row for row unchanged; service role only). With the old floors both fail.
          - When it lands: last night's price file (39,316 rows) is still waiting for its prune, so tonight's run finishes that and exports nothing new for prices; the three-day keep takes effect on the 10 Oct run. Model forecasts take two days from tonight's run. Not measured yet: the bytes returned after the reclaim.
        - **WXPredict build, 2.A group C: a trade print is deduped by its 16-byte hash (this PR; Hassan, 8 Oct: "proceed to all in that order", storage first).** `trades_observed` keeps one day, but the nightly prune takes only what the mirror has, so it holds 27-51 h and refills by about 55,000 prints a day (54,845 ingested in the 24 h to 8 Oct 14:52Z). Measured then: 88,746 rows, 63.0 MB, 26 MB heap and 34 MB indexes; the five-column dedupe index `ad4_uq_trade_dedupe` alone 19 MB (about 220 bytes a print). It cannot go: `trade_id` is a serial and the ingest re-sends each run's overlap (sql/ad4_53).
          - `trade_dedupe_key(condition_id, traded_at, price, size, proxy_wallet)`: the md5 of the five columns as 16 bytes, the texts length-prefixed, the instant as its 8 binary bytes, each numeric through `trim_scale`, NULL when any of the first four is (as a NULL never conflicted); every function in it IMMUTABLE (`pg_proc`). Proved on live data first (~15:00Z): 88,746 rows, 88,746 distinct five-column keys, 88,746 distinct hashes, none shared, none split.
          - PostgREST cannot name an expression in `on_conflict` (ad4_53), so the ingest inserts through `insert_trade_prints(jsonb)` (`ON CONFLICT (trade_dedupe_key(...)) DO NOTHING`, returns the inserted `trade_id`s; service role only). Not `insert_trades`: production holds an `insert_trades(jsonb)` returning jsonb, security definer, in no file of this repository; the first apply was refused for it and rolled back whole, and it is left as it is.
          - **Live, 8 Oct.** Migration `20261008170000` (additive; the wide index stays, so the ingest on main kept working) applied ~15:35Z: `ad4_uq_trade_dedupe_hash` **3.6 MB (3,694,592 bytes) against the wide index's 19 MB (20,160,512)** on 90,437 prints; both bodies md5-equal to the file (`8a575606...`, `83bf670e...`); anon and authenticated cannot execute the insert. Re-sending the newest 200 live prints through it inserted 0, the count unchanged. `20261008170100` drops the wide index once this ingest is on main (Hassan, SQL editor): 16.5 MB at today's size, more at the evening peak.
          - Tests: `tests/database/trade-dedupe-hash.cjs` (new: re-sent overlap turned away; numeric scale and a zone-shifted instant equal, the session zone irrelevant; NULLs and wallets apart; texts that would run together unprefixed apart; a batch duplicate once; before the drop both keys agree; after it the overlap is still turned away; immutable; service role only; re-runnable; three mutations caught: no `trim_scale`, no length prefixes, a zone-dependent instant); `test_ingest_trades` (batches of 500 to `rpc/insert_trade_prints`, the new count, a refusal fails its batch). `paper-contracts.cjs`' fixture takes the live columns and the wide index.
          - The other writer (Codex on #344). n8n P0.4 (`SA3nGidtSpXOrz9g`) keeps the Workflows page's Run button, and its `Insert trades` posted `trades_observed?on_conflict=` the five columns, which the drop would turn into 42P10. It now calls `insert_trade_prints` too, live (published 8 Oct ~15:52Z, version `3fe005f4`) and in `n8n/P0.4_trade_history.template.json`. One manual run to prove it (execution 9856, 15:53:51-15:54:07Z): 5,000 prints sent, 2,034 inserted, the rest turned away, rollups refreshed, `ingest_log` ok. `test_every_on_conflict_target_has_a_unique_key` now drops an index a later file drops (install order), so the old node fails it.
          - **The first hourly run refused 4 of 9 batches (8 Oct 16:36Z), fixed at the root (this PR).** `ingest_log` P0.4_trade_history: attention, 1,614 new, 4 errors `insert_trade_prints -> HTTP 400 42P10` "there is no unique or exclusion constraint matching the ON CONFLICT specification"; the Postgres log has exactly four, 16:36:18-23Z, each "SQL function insert_trade_prints during startup" in a PostgREST connection opened at 16:35:57. Cause: ON CONFLICT (trade_dedupe_key(...)) is matched to the index after the planner simplifies both, and it inlines a SQL function only for a role that may EXECUTE it; only postgres and service_role may execute the key (live `proacl`). A connection keeps the index's simplified expression from its first plan of the table, so where that first plan was a browser read (anon) the cached expression is the un-inlined call, the service role's target is inlined, and inference fails. Reproduced in PGlite: first plan as service_role inserts, first plan as anon gives 42P10. Fix: migration `20261008180000` drops the conflict target (`ON CONFLICT DO NOTHING` checks every unique index; the hash index turns a print away as before, `trade_id` never conflicts); applied live 17:02:30Z (`schema_migrations` 20261008170230), body md5 `85b4c7b3...` equal to the file, grants unchanged; live, 500 re-sent prints inserted 0 after an anon plan in the same connection. `tests/database/trade-dedupe-hash.cjs` case 8 runs both orders with the live grants; with the targeted insert it fails with 42P10. Nothing lost: the run logged `complete: false`, cursor `""`, since 14:46:50Z, so the next run reads the whole cycle again from that mark (duplicates turned away).
          - `scripts/ingest_trades.py` spells out the path `/rest/v1/rpc/insert_trade_prints`, so `tools/gen_provenance.py` still names the hourly Tick a writer of `trades_observed` (Codex on #344).
        - **WXPredict build, 2.A: each model's forecasts keep a week in the database ([#338](https://github.com/hassansab00/arbdesk4/pull/338); Hassan, 7 Oct: "proceed to next storage cut").** `weather_forecast_models` kept 30 days, as `weather_forecasts`. Measured 7 Oct 16:5xZ: 60,305 of its 95,059 rows are dated over 7 days back, 6.79 of its 10.79 MiB of row data in an 18.91 MiB table. Every row stays readable: the archive's `forecast_models` dataset exports it, and `weather_history` (station correction's 75-day fit) reads it from there.
          - Why it waited: the hit tournament and the forecast ingest took one boundary for both forecast tables, the later of their oldest days. A week would have frozen `weather_forecasts`' hit rows at a week too, and its previous-runs rows arrive up to 7 days after their date (1,295 rows 3-7 days late in the 30 days to 7 Oct); and the ingest's catch-up would have shrunk to a week.
          - Now each takes each table's own oldest day. `derived_hit_forecasts.source_table` says which table a row came from: `v_hit_forecasts_live` writes it from its own branch, and the 22,411 rows frozen before take it from their model: `weather_forecasts`' three series and any model it holds are its, every other model `weather_forecast_models'` (the `FORECAST_MODELS` override may change that list; Codex on #338). A model both tables hold would be ambiguous and refuses the migration; none does on 7 Oct (18,543 rows classed `weather_forecast_models`, 3,868 `weather_forecasts`, read once per table: 2.2 s live). `v_hit_forecasts` and `freeze_hit_forecasts` take each row's own table's oldest day. On 7 Oct both tables start on 7 Sep, so `v_hit_forecasts` returns the same rows. The ingest's window follows `weather_forecasts` (30 days); no model row is written below `weather_forecast_models`' own oldest day (`models_first_held_date`), and the count is logged. Since 26 Sep every model row has been written within a day of its date (51,061 rows); the 20,898 written 8-18 days late were the table's first seeding on 24-25 Sep (P2.8).
          - `prune_forecast_models`' floor 30 -> 7; the archive keeps 7.
          - Tests: `tests/database/model-forecasts-week.cjs` (new; seven mutations caught: one boundary in the view, in the freeze's insert, the freeze deleting below the model table's day, the backfill swapped, no ambiguity check, an override's model sent to `weather_forecasts`, the floor at 30); the ingest's per-table boundary (`tests/test_ingest_forecasts_span.py`, two mutations caught).
          - **Live, 8 Oct.** Hassan ran migration `20261007210000` in the SQL editor. The live `freeze_hit_forecasts` and `prune_forecast_models` bodies are md5 `97898fe1...` and `4a48151b...` once the editor's CRs are removed, the same as the migration and `sql/ad4_97`/`sql/ad4_95`. `derived_hit_forecasts.source_table` is NOT NULL under its check: 19,159 rows `weather_forecast_models`, 3,969 `weather_forecasts` (23,128). `v_hit_forecasts` against the old one-boundary definition inline, one snapshot (~10:10Z): 23,300 rows each, 0 and 0 both ways; both tables still start on 8 Sep, so the boundaries coincide until the archive keeps 7. anon and authenticated read neither view nor run either function. Dry run `prune_forecast_models(7, true)`: 62,775 rows before 1 Oct, 32,862 kept. `scripts/common.py` on main reads only `rows_written` and `ms` from the freeze, both still returned.
          - **Not live until 7 Oct's fix ([#339](https://github.com/hassansab00/arbdesk4/pull/339); Hassan, 8 Oct: "mere 339"):** the tick's sparse checkout held `current.json` and `challenger_rd3.json` but not `late_hours.json`, so `load_late` found no file. The 16:36Z ticks of 6 and 7 Oct skipped Madrid's post-peak checkpoint (18:00 local) with "no fit for local hour 18", and S10 decided `no_ladder` on it (7 Oct: s10_winner, s10_growth, s10_lock). `tick.yml` now checks the file out, and `tests/test_tick.py` reads every `*_PATH` `s10_shadow` defines (it failed on the old checkout, naming `LATE_PATH`). The other intraday `no_ladder` since 6 Oct 21:43Z (all-city check, 7 Oct 17:2xZ) were four cities at 15:36Z with a station reading missing where the features need one (Buenos Aires and São Paulo no 11:00, Panama City no 09:00, Mexico City's nearest to 08:00 at 08:47): the rule as designed. The rest were `d1_eve` (39 a strategy).
          - **Live, 8 Oct 16:36Z** (tick on `340641c`): Madrid's post-peak checkpoint (18:00 local) written under `rd1:2026-09-25:66d6600c72`, model hour 18, top band 0.898; S10's shadow due 13, written 13, nothing skipped; the challenger (rd3, no hour-18 fit) skipped that one checkpoint as "no fit for local hour 18", as expected.
        - **The model-only twins: each engine strategy's rules on the model's own ladder, the market anchor at w = 1, on paper ([#341](https://github.com/hassansab00/arbdesk4/pull/341), merged as `310125c`; Hassan, 8 Oct: "run the shadow, and the w = 1 thing ... the strategies must make trades daily"; "mere 341").**
          - Why the desks are idle, measured: from 27 Sep 16:36Z to 8 Oct 06:36Z the six engine strategies decided 16,182 times (2,697 each; `decisions` live and `data/archive/decisions`) and bought once. Every view is `p_market + w (p_model - p_market)` and the 04:54Z learning run kept all nine weights at 0 (11-14 settled days per scope, 40 needed), so every view is the market's own price.
          - Replayed first (`engine_shadow.decide_all` on each run's recorded inputs, as `engine_replay_live` does; the harness reproduced live on 15,734 of 15,780 rows, 99.7%, at the weights live used): at w = 1 the 246 recorded runs would have bought on 877 strategy-city-days, 70-109 on every full day (s12_no 471, s11_ladder 201, s10_growth 198, s10_winner 7, the locks none). With the Candidate gate, recorded on the last 22 runs only, 89.
          - Scored on settled outcomes (`fact_band_outcome.settled_yes`, final station authority; the first BUY of each strategy-city-day held to settlement, shares = dollars / fee-inclusive cost): 806 settled city-days, $19,875.03 staked, **-$2,672.84 (-13.4%)**; s10_growth -30.6%, s11_ladder -29.8%, s12_no -5.4%, s10_winner +53.9% on 7. One of 11 market dates was positive. Partial anchors, replayed the same way and in-sample (for information, not to choose a weight): w = 0.5 bought 652 city-days, 600 settled, $13,820.38 staked, -$864.23 (-6.3%); w = 0.25 bought 185, 175 settled, $3,433.51 staked, -$494.84 (-14.4%). On this record no fixed weight tried makes money: the anchor at 0 is doing its job, and a twin's P&L is the cost of seeing what the model alone would do.
          - The twins: `engine_views.MODEL_ONLY` (`s10_winner_model` ... `s12_no_model`) decide by their base's rules, constraints and sizing, the anchor fixed at 1 and recorded on every decision as `{"w": 1.0, "version": "model-only:w1"}`; the learned table is never read for them. They decide after the six anchored strategies, so they can never cost their bases a city-day, and they stop `MODEL_ONLY_RESERVE_S` (8 s) before the engine's deadline, decisions 5 s earlier still, so the tick's same-day variants keep their time (1.63 s median, 5.38 s max over 70 ticks to 8 Oct); `model_only_out_of_time` counts what they lose. Their orders go after the anchored strategies', on their own deadline, and fill only what the anchored orders left of `MAX_FILLS` (12 per tick; Codex on #341). The twins are not in `engine_views.ENGINE_STRATEGIES`, so the historical replay (`scripts/backtest/replay_engine.py`) keeps its strategy set (Codex on #341). Replaying at w = 1 cost about 17 s of CPU a run here against about 2.4 s at w = 0 (not measured on a runner): expect the twins to be cut on busy ticks. `engine_replay_live` treats the fixed version as no learned table.
          - Migration `20261008100000`: the six rows (state research, their $1,000 shadow ledgers opened by the trigger), automatic exits off as their bases', then shadow with the reason recorded, only from the registered state. To be run after the code is on main (signal_engine skips `engine_shadow.STRATEGIES`).
          - Tests: `test_engine_strategies` (a twin's view is its base's at w = 1, field for field; its anchor is fixed whatever the learned table says; S10 twins take their base's S10 rule), `test_engine_shadow` (the migration; the anchored pass first; the S10 rows' recorded anchors), `test_candidate_gate` (the gate holds the twins alike), `paper-contracts.cjs` (registered, shadow, $1,000, exits off, a re-run changes nothing and never switches a twin back on). Mutations caught: the fixed weight removed, the exits update removed, the shadow step removed.
          - **Live, 8 Oct.** Hassan ran `20261008100000` after the merge; read back 09:49Z: all six twins enabled, state shadow with the reason, one active automatic ledger each with $1,000 cash, `auto_exit_enabled` false at policy version 2, two state-history rows and `account_opened` + `policy_changed` activity each. Their first tick is 10:36Z.
          - **The first tick reached none of the twins' city-days (10:36Z).** `ingest_log` tick: the anchored six decided all 22 city-days (`out_of_time` 0, 132 rows, all NONE), `model_only_reached` 0, `model_only_out_of_time` 22; tick 39.6 s, engine 10.5 s, variants 15/15 in 1.91 s. The twins' stop is 32 s into the tick (`MODEL_ONLY_RESERVE_S` plus two fills before the 45 s deadline); the anchored engine ended about 37.7 s in (the tick's seconds less the variants').
            - Cause, measured: at w = 1 a twin sees an edge on most ladders and solves its book, where its base at w = 0 skips the solve (`no_book_grows`). The 24 recorded runs to 8 Oct 06:36Z, replayed in this session with each twin on a fresh $1,000 ledger, took 375 s of CPU for the six twins against 46 s for their bases: 1.48 s a city-day (s11_lock_model 612 ms, s12_no_model 444, s11_ladder_model 202, s10_growth_model 189, s10_lock_model 107, s10_winner_model 6), nearly all in `holdings_solver.solve_book`'s robust objective (4,000 iterations over 200 draws). Over the 93 ticks of 4-8 Oct the anchored engine ended a median 5.1 s before the twins' stop (1.3 s at the 25th percentile, 7.7 s at the 75th). The runner's CPU against this session's is not measured.
            - A bit-identical rewrite of the solver's hot loops (no number changes, 315 of 315 recorded solves equal) was only 1.11x faster, so it is not made.
            - The twins take turns (this PR): their pass takes the tick's city-days least recently decided first (`least_recent_first`; a city-day they have not decided in 48 h first), read from the first twin's rows in `decisions` on a thread when the engine starts (index scan, 4.3 ms live) and collected only when the twins have time (`model_only_order` in the tick's detail says what was read). Taken in the tick's order, the same city-days would be cut every hour. From the 4-8 Oct spare time, 456 s over 93 ticks (about 118 s a day), roughly 80 twin city-days a day at 1.48 s each, against about 254 the anchored six decide (985 in 93 ticks): an estimate, to be measured on the live ticks. Tests: `test_engine_shadow` (the order; a short deadline reaches the least recently decided; the read's request and parse; record's collector, unread keeping the tick's order); five mutations caught. Merged as [#342](https://github.com/hassansab00/arbdesk4/pull/342) (`1247635`; Codex: the order read waits no longer than the twins have left).
          - **11:36Z, the first tick on #342: the twins' first BUYs, and none filled.** The anchored six decided 9 of 9 city-days; the twins reached 6 and ran out on 3 (`model_only_order` read 0, nothing decided yet). Three twin BUYs (s12_no_model ankara and milan, s10_growth_model tel_aviv): two plans refused by the city-day rail, "Rail: 30.05 on milan 2026-10-08 would exceed 0.03 of the account" and 30.01 on tel_aviv; the third queued at $13.94 and never filled (`fills` {}), the tick nearly out, and expired. `paper_fill.yml` runs only by hand, so an order fills in its tick or not at all.
            - The rail, measured: decide caps a city-day at 3% of equity on cost at the fee its price carries ($30.00); the plan reserves each leg's cost at its limit plus the worst fee plus a cent, rounded up (milan 46.75 x 0.63 + 46.75 x 0.0125 + 0.01 = 30.05; tel_aviv 30.01), and the rail sums the reservations. Any BUY sized to the rail was refused whole by a few cents; the anchored strategies never met it because at w = 0 they do not buy. Fixed in this PR: `engine_orders.fit_to_room` scales every leg of a plan by one factor until its reservations fit the room decide sized it to (`room_usd`, in whole cents, down), drops a leg that falls under the venue minimum, and records `fitted_to_room` in the plan's evidence. Both refused plans fit once scaled (tests use their published legs).
            - The twins' solver: on the 72 recorded runs to 8 Oct 06:36Z (762 city-days, the six twins on fresh $1,000 ledgers), `solve_book` at 1,000 iterations gave the same action on all 4,572 twin decisions and the same 506 BUYs as at 4,000, $2.88 apart in all over the 506, at 0.37 s of CPU a city-day against 1.49 s (4.1x). 500 iterations x 100 draws (12.4x), 1,000 x 100 (6.3x) and 1,000 x 50 (9.1x) changed 21, 19 and 44 of the 4,572 actions and are not used. The twins solve at `holdings_solver.MODEL_ONLY_BOOK_ITERS` = 1,000 (a strategy file holds no numbers, P8.2) (their S10 lock book too), recorded on every twin decision as `versions.solver` = `book-iters:1000`; the anchored strategies keep 4,000 and their rows are unchanged.
            - Fill time: the twins' pass now stops `FILL_SECONDS` (2.5 s) earlier for every BUY or exit it has decided, inside a city-day too: once a twin has bought, the city-day's remaining twins stop when their fills would not fit (`model_only_cut_short`; Codex on #343).
            - A lock that would lose a leg is not sent: a lock's no-loss book covers every outcome, so a plan of a lock view with any leg dropped (under the venue minimum, unpriced, or fitted out) is refused whole (decide now says `lock`; Codex on #343).
            - Tests: `test_engine_orders` (the two refused plans reproduce from `plan_legs`' arithmetic and fit once scaled; one factor for every leg, a leg under the minimum dropped; end to end, a decision capped by the rail publishes a plan the rail accepts; decide passes the twins' iterations and records them), `test_engine_shadow` (only the twins solve at their iterations; S10's twins build their lock book at them; each BUY moves the twins' stop). Five mutations caught.
          - **The twins' first day, measured (S3; 24 ticks, 8 Oct 12:36Z - 9 Oct 11:36Z, `ingest_log`).** The anchored six reached 253 of 253 city-days (`out_of_time` 0). The twins reached 95 of 253 (37.5%; 158 out of time, `model_only_cut_short` in 8 ticks): about the 80 a day estimated above, although the solver now runs 4.1x faster, because the spare time, not the solve, is what binds. Their share follows when the engine starts within the tick (correlation -0.78): engine start under 20 s, 6 ticks, 38 of 45 city-days (84%); 20-24 s, 9 ticks, 45 of 91 (49%); 24 s or later, 9 ticks, 12 of 117 (10%). Engine start (tick seconds less engine and variants) ranged 16.3-34.6 s, mean 23.0; the IEM observation read is 2-3 s of it and checkpoint pricing most of the rest. Tick 25.2-43.0 s, mean 35.2. Twin orders: 32 BUYs, 30 queued, fills 16 filled, 24 partial, 1 rejected. Ledgers at 9 Oct 12:52Z: s12_no_model 30 trades (6 settled, net +$65.31, cash $812.90), s11_ladder_model 7 (2 settled, -$20.60, $955.53), s10_growth_model 6 (1 settled, +$45.83, $1,020.39); s10_winner_model, s10_lock_model and s11_lock_model none. **Not changed.** The twins get what the one-minute tick leaves (their stop is 32 s in, so the 45 s deadline and one billed minute hold). Every way to give them more costs something: a later stop or a longer deadline risks a second billed minute (+24 a day, against the Actions cap); running them before the anchored six would starve the strategies that trade; a parallel process on the runner's second core is untested for what it does to the anchored pass. A self-hosted runner (no billed minutes) would let the deadline move. Put to Hassan with the Actions decision. **Changed 9 Oct (this PR), after Hassan made the repository public** (standard runners are not billed on a public repository, GitHub's billing docs read 9 Oct): `tick.py` `BUDGET_S` 45 -> 100 s and tick.yml's `TICK_DEADLINE` 48 -> 110 s, so the twins' stop moves about a minute later. Nothing in the engine changed: it already gives the twins what is left before the deadline. From Codex's review: tick.py takes its budget from the job's deadline too (`tick.budget`: the nearer of 100 s and `TICK_DEADLINE`, never under 45 s), so a slow checkout or cold install comes out of the tick instead of running past the deadline, and the job's timeout goes 3 -> 5 minutes (deadline, then the NWS steps that carry no deadline, then the trade prints' 120 s backstop: about 240 s before the NWS steps). P6.1 (rule 7): `MEASURED_MINUTES['tick.yml']` 3.0, an upper bound until measured (a run that ends at its deadline passes 120 s in the 16 hours with an NWS step); `SCHEDULED_MINUTE_BUDGET` 2,850 -> 6,000 with the reason in the constant (a guard against a runaway schedule, about one and a half times the 4,096 a month it now totals); the rule's wording in `CLAUDE.md` and the plan says the repository is public. **Acceptance:** over the next 24 ticks, `model_only_out_of_time` near 0 with the anchored `out_of_time` still 0, and the tick's seconds under 100.
        - **Two recurring faults found at their root ([#345](https://github.com/hassansab00/arbdesk4/pull/345), merged as `340641c`; Hassan, 8 Oct: "proceed to all in that order", steps 2 and 5).** A sweep of every database contract at each hour of 9 Oct (54 files x 24 hours, the JS clock shifted) passed 1,296 of 1,296.
          - `P2.10_ensemble_record` was partial on every night 1-8 Oct, and always for the same cities. The 90 s deadline reaches about 29 of 48 cities (8 Oct run log: 15 "not asked: the run's deadline" for both models, 3 a read timeout and then not asked, Istanbul's GFS a read timeout), and the cities came in the table's own order, so the cut fell on the same tail each night. On main on 8 Oct, 17 of 48 cities had no row since the record began on 29 Sep: Beijing, Buenos Aires, Chicago, Chongqing, Guangzhou, Houston, Karachi, London, Madrid, NYC, Panama City, Paris, San Francisco, Seattle, Shanghai, Shenzhen, Zhengzhou. Open-Meteo keeps members about four days, so those nights are gone. Now the cities are asked least recently recorded first (the older of a city's two models' newest rows; a city never recorded first), so the cut moves round the list; the run logs `asked_first`. From the file on main, tonight asks those 17 first, then Wellington and Istanbul. The deadline and the Actions minutes are unchanged. Not measured: whether one request for both models, or for several cities, would fit all 48 inside 90 s (this container cannot reach `ensemble-api.open-meteo.com`).
          - First night, 9 Oct: `P2.10_ensemble_record` (02:51:41Z) partial, 47 cities, 240 rows new (2,950 in all), asked first paris, houston, shenzhen; 23 cities unreached. On main, 16 of the 17 never-recorded cities now have rows for both models (fetched 9 Oct); Zhengzhou none (retired 8 Oct, not asked). `P2.9_honest_record` (02:50:10Z) partial: 760 best-match and 4,760 model rows, 14 cities unreached. **Both cut by their deadlines, not by errors (Actions jobs API, 9 Oct run 37875342163):** the honest record's step ran 02:46:07-02:50:10Z (243 s against `RUN_SECONDS` 240), the ensemble record's 02:50:10-02:51:41Z (91 s against 90). Over 6-9 Oct every night was partial: the ensemble record left out 15-23 cities a night, the honest record 4-14 (`ingest_log`). **Wave 2.B (9 Oct, the repository public so the steps' time is not billed):** `honest_record.RUN_SECONDS` 240 -> 600 s (step 5 -> 11 minutes), `ensemble_record.RUN_SECONDS` 90 -> 360 s (step 2 -> 7 minutes); each run still ends when its cities have answered, and the archive job's 45-minute timeout covers both. At 9 Oct's pace (33 cities in 240 s, 24 in 90 s) all 47 would take about 342 s and 176 s (a straight-line projection, not measured); the Open-Meteo calls are those already designed for every city (~200 and ~480 weighted a night). `MEASURED_MINUTES['archive_observations.yml']` 26.0, an upper bound until measured. **Checkpoint (2.B):** 3 consecutive nights with every city in both records (`ingest_log` status ok, `unreached` empty) and the step's minutes measured. n8n P0.3 since 8 Oct 15:26Z: 7 runs, 6 with no failure; at 03:27:14Z on 9 Oct 63 of 1,188 bands failed, all 129 failed fetches `timeout of 20000ms exceeded`, and the run logged status ok with the 63 in its detail. **Fixed 9 Oct (claude/p03-status-honesty; live n8n version 09f534cd published ~09:45Z, then fec6351b ~09:58Z with the retry off):** P0.3 logged `ok` unless more bands failed than were written. Over the 35 runs of 6 Oct 09:26Z - 9 Oct 07:26Z, 8 lost bands (1-63 each; ingest_log) and all 8 logged ok. Now any request that brings back no book makes the run `partial` (`attention` when more bands fail than are written, as before). `Build snapshots` counts each lost fetch by kind (`timeout`, `http_<code>`, `no_levels`), and the detail carries `fetch_failed`, `fetch_failures`, `requests_made` and `no_failed`. The schedule gate counts any run that is not `skipped`, so the cadence is unchanged. The live code before the change equalled the template's (Summary less one comment line), and the saved code equals the template's byte for byte (compared from the version diff). **The 8 Oct retry did not work (Codex on #352, confirmed in n8n's source):** with `onError` continueRegularOutput a failed book is an `{error}` item, and n8n retries a node only when its first output item is an error, then re-runs every request (`workflow-execute.ts`, `checkFailure` reads `data[0][0].json.error`). So from 8 Oct 15:46Z a lost book anywhere but first got one try, not three, and the 03:27Z run's 129 timeouts were most likely single tries. `retryOnFail` is now off on both the template and the live node; `neverError` stays false so an HTTP error is counted with its status. Proposed, not built: a real per-book retry (a second fetch of only the lost books before `Build snapshots`), which would recover the transient timeouts. Checked first: the `no_book` nulls on older rows are the designed ladder prune of decided bands (`sql/ad4_prune_dead_book_detail.sql`), not lost NO books; the 01:25Z run of 9 Oct fetched 693 of 693 NO books. Tests: `tests/test_n8n_code_nodes.py` runs the template's own Code nodes on a plan with a lost YES book and a lost NO book (`partial`), on one with nothing lost (`ok`), on one losing most bands (`attention`), and on one with each kind of loss; 4 of the 5 fail on the old template. **Acceptance:** the next live runs log `partial` with `fetch_failures` when books are lost, and `ok` otherwise. Seen 9 Oct on version fec6351b: the `ok` half twice, 11:24Z (execution 9907) and 13:24Z (9909), each 1,023 bands from 2,046 requests, `fetch_failed` 0, `fetch_failures` {}, `rows_written` 1,023 = the 1,023 `book_snapshots` rows at that `observed_at`, every one with its NO book. The `partial` half waits for a run that loses books (likeliest the 03:24Z run, 1,188 bands). **Seen 10 Oct, 03:27Z (execution 9950):** `partial`, 1,119 snapshots from 1,188 bands, 69 failed, `fetch_failed` 137 of 2,376 requests, `fetch_failures` {timeout: 137}, `no_failed` 5; `book_snapshots` holds 1,119 rows at that `observed_at` (03:26:55Z), one a band, 5 without their NO book. Both halves of the acceptance seen. Not fixed here: why the 03:27Z, 07:27Z and 13:27Z runs lose books. Those runs fetch 2,000-2,400 books, and the losses are venue timeouts (20 s, one try each; see the retry above).
          - **First night after #354, 10 Oct: both partial again, now well inside their deadlines; fixed (this PR).** `P2.9_honest_record` 276 s of 600 (step 02:47:36-02:52:12Z), wuhan, lucknow and paris unreached; `P2.10_ensemble_record` 136 s of 360 (02:52:12-02:54:28Z), paris, houston and istanbul ECMWF and denver GFS unreached. **Cause, from the job log (run 38017557832):** four requests stalled together, one on each of the pool's four workers, and every ask of those URLs stalled its full 60 s: in the honest record wuhan's, lucknow's and paris's heating 4 asks of 4 (the immediate retry, then the second pass 10 s after the first and its retry; about 02:47:43-02:52:08Z), wellington's heating 2 of 2 in the second pass after answering in the first, while the 15 cities after them answered once the workers were free and wellington's models answered when asked about 4 minutes after their first stall; in the ensemble record the four stalled twice each. The honest record's 13 logged runs from 27 Sep to 10 Oct were all partial, its unreached cities close together in today's table order (within positions 16-32 of 47, besides those its deadline cut), and `P2.9_station_mos`, which asks the current-forecast API through the same code, was partial on 5 of its 7 logged runs from 2 to 9 Oct. The same 94 previous-runs URLs asked from this sandbox at 03:52Z all came back in 0.59-1.09 s (88 answers, 6 refusals for the sandbox's own daily limit); 51 current-forecast URLs answered in 0.25-0.91 s (43 more failed in the sandbox's proxy, and the ensemble host is refused there). So a stall holds one URL for minutes while others answer. **Fix:** `common.ask_in_rounds`: every part (a city's heating or models; a city's ECMWF or GFS) is asked once, then the parts still missing, and only those, are asked again after 10, 30, 60, 90, 120 and 150 s while the run's deadline leaves time; a request waits 20 s, not 60, and is not repeated at once. Used by the honest record, the ensemble record and the station model's forward rows; each run's detail carries `rounds` (when, asked, answered, slowest answer), so the next nights measure whether the waits reach a stall. The archive job (45 minutes; about 19 on 10 Oct) holds both steps at their full deadlines. Tests: `tests/test_honest_record_asks_again.py` (only the missing part is asked again; the rounds follow the waits and are counted; a stalled ask is not repeated at once; no round without time), `tests/test_ensemble_record.py` (a missing model alone asked again later), `tests/test_the_honest_station_model.py` (the rounds in the station model's detail). **Checkpoint (2.B) restarts:** 3 consecutive whole nights from 11 Oct. Also found: `tests/database/weather-readers-caches.cjs` failed whenever the suite ran from 03:37 to 06:07Z (run under a clock moved to :07 and :37 past every hour: 6 of 48 failed), because the prune's cut then fell where no fixture city's peak moved; a fourth fixture city now takes the zone that cuts it at 20:00-21:00 local, and all 48 pass.
          - **#360's first run made it worse; the cause is the request pattern (10 Oct, this PR).** `P2.9_station_mos` at 04:59Z on `c3ea8f7` (pipeline_daily run 38024632198): 13 cities unreached against 7 the day before; round 1 asked 94, 70 answered (slowest 0.71 s), round 2 at 141.8 s asked the 24 left and none answered (12 hung, 12 cut by the deadline). The job log: from 04:59:25 to 05:01:27Z 24 of 28 consecutive requests hung, 4 at a time, 20 s each; the 24 after them answered at once; the re-asks from 05:01:41Z hung again. With 60 s a hang held the 4 workers and few cities were lost; with 20 s the workers went on to new cities inside the same spell. The forecast ingest earlier in the same job (04:37-04:47Z) had hangs on both hosts and two 429s "Too Many Requests". Over the 7 days to 10 Oct (`ingest_log`): n8n's `P1.5_open_meteo`, ONE request for every city from n8n, ok on 55 of 55 runs; from the runners, asking one city a request, `P2.9_honest_record` ok 0 of 7, `P2.10_ensemble_record` 0 of 7, `P2.9_station_mos` 1 of 6, `ingest_forecasts` 7 of 15. Through the database's pg_net on 10 Oct: of 8 requests sent at once, 3 came back 429 "Too many concurrent requests" (Open-Meteo limits the requests one address has open; a runner's address is shared with other people's jobs); a 12-place request on the Previous Runs API answered (314,169 bytes heating, 324,875 models), and each place's answer equalled the answer to a request for that place alone, every series (Previous Runs 12 places, the ensemble API 3, the forecast API's seven models 2; the one extra field is `location_id`). **Fix:** the record, the ensemble record and the station model's forward rows ask `CHUNK` = 12 cities a request, one request at a time (`WORKERS` = 1): 8 requests a night for each record instead of 94, the rounds kept for a chunk with no answer, 30 s a request. Tests: chunks of cities, one request a part; only the missing chunk's part asked again; a short list is no answer, never paired with the wrong cities; one place as an object; one request at a time. Not run on a runner yet: the next are the 11 Oct 02:47Z archive run and the 05:00Z station model.
          - Two database contracts failed at one hour of every day, reproduced by running them under a shifted clock (PGlite reads the JS clock): `evidence-cache.cjs` at 04:xxZ (05:xxZ in winter), because its prune cut, the hour less 30 days, then fell on New York's midnight and the "cut day" came out whole; `confirm-queue.cjs` at 00:00-03:59Z, because its banked New York market was dated yesterday, a day not yet ended in New York. The cut is now 13:00 New York 31 days back, and the market two days back, as the Los Angeles one already was. Both pass at every hour of 9 Oct 2026 and 15 Jan 2027 (96 of 96 runs).
        - **WXPredict build, Wave 2.C, the tick's confirmations are never killed (R6; this PR, 9 Oct).** Measured: in the 72 h to 9 Oct 19:00Z six ticks wrote a `tick` row and no `P4.7_confirm_recent` row (6 Oct 22Z and 23Z, 7 Oct 18Z, 8 Oct 08Z and 18Z, 9 Oct 08Z; `ingest_log`). The 9 Oct 08:36Z job (run 37905954748) shows the collecting step found the run finished with an empty log, and its exit code was never printed; the 18Z ladders of 7 and 8 Oct are in `market_confirmation_attempts`, so the sweep had ended. What the budget never counted came after it: `bank_checkpoint_outcomes`, mean 5.4 s, at most 19.9 s over 315 calls (`pg_stat_statements`, 9 Oct), and the last ladder, which the budget does not stop once begun (median 4.5 s, p90 6.8 s, at most 11.8 s over 99 ladders of 6-9 Oct). A 25 s sweep (its reads included), a last ladder and the bank passed the 40 s `timeout`. Partial runs, 4-9 Oct: 2-9 a day, 13-61 ladders a day left to the next hour; `pending_after` 0-14 an hour, not growing over the six days. **Changed:** the sweep gets up to 60 s inside the tick's 110 s (#353); `RESERVE_S` 8 -> 25 s kept before `TICK_DEADLINE` for the bank and the log row; the backstop 40 -> 110 s, above the sweep, the slowest ladder and the reserve together (a test holds it there); the collecting step prints the exit code, and on 124 (`timeout`) writes the hour's row itself, `attention` with the exit code (`confirm_recent.py --killed`); it waits until the run's own backstop has passed, counted from when the run started (Codex on #355: a fixed 45 s from the collecting step could end before a hung run's 124), and the exit code is written whole (temp file, then `mv`); the row carries `sweep_s` and `bank_s`. Not changed here: why the bank takes seconds. Its join builds `v_venue_market_resolution` over every market (2,614 markets, 31,975 verdicts) to bank 200 checkpoints; 2.0 s on a quiet database (`EXPLAIN ANALYZE` of its read, 9 Oct about 19:15Z). That is a view rewrite with an equivalence proof, for 2.E. Tests: the backstop above the sweep, the ladder and the reserve; a killed run's row; the collecting step on exit 124 (writes the row, never fails the job); the two new timings. Each fails with its change undone. **Checkpoint (2.C):** 48 h with a `P4.7_confirm_recent` row for every tick and none killed, and `pending_after` not growing.
        - **WXPredict build, Wave 2.D, discovery and the trade prints (R7, R8; this PR, 9 Oct).** **R7, Zhengzhou: closed.** `cities.status` is `retired` (updated 8 Oct 17:23Z; last seen 4 Sep). `P0.2_market_discovery` asked 96 slugs and missed Zhengzhou's 2 on every run to 8 Oct 15:21Z, then 94 slugs with 0 missed and status `ok` on all 4 runs since (8 Oct 21:21Z - 9 Oct 15:21Z; `ingest_log`). **R8, the trade prints' 429s.** Over the 7 days to 9 Oct 19:40Z, 158 of 168 `P0.4_trade_history` runs were `ok`. Of the other 10, 5 lost a batch to `429 Too Many Requests`, 3 stopped at the 30 s budget with batches left, 1 failed on `insert_trade_prints` HTTP 400 (42P10) during the 8 Oct index change (16:36Z), and 1 on a `refresh_derived` read timeout at 120 s (7 Oct 01:39Z; the week's longest run, 136 s). Every lost batch was read again the next hour from the cursor, so no trade was lost, only an hour late. **Changed:** `fetch_batch` asks a page again once after a 429: it waits Retry-After, or 5 s if none is sent, never more than 15 s, and only if the wait ends inside the run's budget. A second 429, or no time left, is raised as before. The run's row carries `rate_limited` (waits and seconds). tick.yml gives the trade prints `--budget 60` (was 30), now that the tick has 110 s; `budget()` still clamps it to the deadline less `RESERVE_S`. Not measured: whether data-api sends Retry-After (no 429 has been seen with its headers recorded). Tests: a 429 waited out once with Retry-After; the default and the cap without it; past the budget, or twice, raised as before; the run passes its budget; the 60 s fits the deadline. The first three fail with the wait removed. **Acceptance:** over the next 7 days, no `P0.4_trade_history` row whose only error is a 429, and none stopped by its budget. R14 (the P6.3 watchdog) is the next PR.
        - **WXPredict build, Wave 2.D, the watchdog knows when each job last worked (R14, plan v2 P6.3; this PR, 9 Oct).** `run_health_watchdog()` caught a dispatched run that never logged (`v_run_arrivals`) and counted `error` rows, but could not see a job that runs and never succeeds (the nightly records, `partial` on all 7 nights 3-9 Oct) or a job whose own scheduler stopped (n8n's P0.2/P0.3/P1.5/P0.5 and the pg_cron jobs are not dispatched by the clock). And it failed on every anomaly row: all 1,054 in the 7 days to 9 Oct were edge_engine's `implausible_edge`, so all 28 of its runs that week were `attention`. **Changed:** `public.job_sla` holds every scheduled job (64), its cadence and where it is scheduled; its SLA is a generated column, one cadence plus max(30 min, cadence / 12), the rule of the plan's own examples (the tick 90 min, the databank and archive 26 h). `v_job_last_ok` marks a job overdue when its last `ok` is older, or it has none; never a job switched `off` or `manual` on the Workflows page, which logs only `skipped` by choice; it reads `ingest_log` twice in all, not twice per job (both from Codex on #357: 128 correlated scans took 109.5 ms on 9 Oct's 6,708 rows, aggregated 29.0 ms). The watchdog fails on an overdue job by name; an implausible-edge row is a note; any other anomaly kind still fails; every other check is unchanged. The Workflows page's description of the watchdog says so. **Replayed first** (the 28 watchdog runs of the 7 days to 9 Oct 19:52Z, `ingest_log`): every job it would have flagged was a real fault (discovery missing Zhengzhou's slugs to 8 Oct 15:21Z; the two nightly records never `ok`; `P2.9_station_mos` last `ok` 5 Oct 05:07Z; `archive_decisions` and `archive_probabilities` 7-8 Oct, the 504 #340 fixed; `P5.8_strategy_learn` 6-8 Oct; the weekly model refit before 5 Oct; one intraday run missed 5 Oct), apart from three archive datasets added 8 Oct, flagged only before they existed. **Rehearsed on the live database** in one transaction that was rolled back (the old function, then the migration and the new one, on the same rows; the gate's last-run rows moved back inside the transaction): every check the old one made came out equal (book 37 min, forecast 1.1 h, 51,365 trades, 0 failed, 1 missed run, the same partial/attention counts); the 128 implausible edges moved from a failure to a note; the new failure names 3 overdue jobs, `P2.10_ensemble_record` and `P2.9_honest_record` (none on record; #354 from tonight) and `P2.9_station_mos` (110.9 h). Read back after: no table, no view, the function unchanged, no new row. Tests: `tests/test_job_sla.py` reads each cadence from its scheduler (the clock's schedule, pg_cron, the n8n templates, the tick's NWS hours), checks every archive dataset and every clock-expected job has an SLA and that something writes every job; `tests/database/job-sla.cjs` runs the watchdog on a fixture (fresh: ok; the tick 2 h old and a job never ok: both named; implausible edges a note, another kind a failure; a stale book and a crash row still fail; service role only). `test_run_arrivals` now compares `sql/ad4_91` with the newest migration that defines the watchdog. Not done here: `log_run` raising when its own write fails (P6.3's last line). A lost row already shows as a missing run or an overdue job; raising would also fail the step whose work succeeded and skip the steps after it, which is a change to decide separately. **Acceptance:** the next watchdog runs name only real overdue jobs; the two nightly records drop off once #354 brings a whole night.
        - **WXPredict build, Wave 2.E, the masthead reads stored rows and indexed times (R11, R15, plan v2 P6.5; this PR, 9 Oct).** **Named:** the postgres log held 156 `canceling statement due to statement timeout` in the 24 h to 9 Oct 20:34Z, every one a browser read (user `authenticator`; the browser roles stop at 8 s). By relation: `v_data_freshness` 57, `v_opportunities` 38, `v_city_status` 13, `v_prediction_hindsight` 10, `v_edge_scaling` 7, `v_prediction_hindsight_summary` 6, `v_city_volume` 6, 19 across 12 more. The 38 are all the masthead's count of tradeable edges (`Header.tsx`, every open page once a minute); the 57 the freshness chips (`useFreshness.ts`, every two minutes). By hour: 07Z 5, 08Z 25, 09Z 13, 10Z 6, 15Z 12, 17Z 59, 18Z 28, 19Z 1, 20Z 7, and none in the other fifteen hours. **Why:** the same work runs at very different speeds here. `v_data_freshness` executed in 9.6 s and, minutes later with the same buffers, 1.0 s; one `max(computed_at)` of `band_probabilities` took 2.4 s, then 21 ms. Since 12 Sep the browser's role spent 94,391 s of the database's 151,366 s (`pg_stat_statements`); the masthead count alone 16,748 s over 7,529 calls. So the reads have to be cheap, not just fit at a quiet moment. **Changed:** (1) the eleven tables whose `max()` the freshness view scanned at a measurable cost get ad4_44's own index on that column (`ad4_ix_fresh_<table>`, DESC NULLS LAST): ad4_44 built them only for tables of 1,000 rows at install, and these grew since (`band_probabilities` 112,620, `resolution_verdicts` 32,050, `derived_model_forecast` 36,243, ...). Left out: `derived_band_day_volume` and `markets`, whose upserts rewrite the column (an index would take HOT from 881,105 and 16,332 updates), and four tables under 10 ms; ad4_44 now skips the two as well. Rehearsed, rolled back: 2.9 MiB; the view 7,001 / 263 / 71 ms (first, second, third run in a connection) -> 254 / 26 / 17 ms. The view is untouched. (2) `v_opportunities` is stored rows, as the plan names it: `v_opportunities_live` (the definition, service role) -> `mv_opportunities` (1.1 MiB, refreshed CONCURRENTLY by `refresh_page_cache`, at :12/:42 and after both pipelines) -> `v_opportunities`, replaced in place, so its grants and the five views on it (`v_trade_plan`, `v_city_reasoning`, `v_city_stats`, `v_band_ladder`, `v_data_health`) stay bound and read stored rows. The wrapper re-applies the live view's row condition on the clock (a market shows until its date has passed in its city) and its order; between refreshes the 24-hour volume figures lag the clock (below). `signal_engine.py` reads `v_opportunities_live`: it runs after the edge engine and before the pipeline's refresh; no other script, n8n workflow or function reads the view or one built on it (the morning brief aside, email off). The migration takes no lock longer than 5 s and holds no DROP: three applies through the Supabase SQL tool (21:17-21:26Z) ran past its 60 s and changed nothing, and none reached the database's log, which records every DDL statement; the tool's own description says destructive statements may wait for a person to confirm, so the likely cause (inferred, not seen) is the two no-op `DROP ... IF EXISTS` it then carried; the migration now refuses where an old copy is left instead. **Proved before applying**, one REPEATABLE READ snapshot, the build run and rolled back: `v_opportunities` 1,694, `v_trade_plan` 1,694, `v_city_reasoning` 47, `v_city_stats` 54, `v_band_ladder` 847, `v_data_health` 1, EXCEPT ALL 0/0 both ways. Tests: `tests/database/masthead-cache.cjs` (the indexes only where named, never a second, never on the two left out; the wrapper the same view, columns and grants, the view on it untouched, closed markets hidden, the order kept, the copy and live definition the service role's, the refresh carries it, re-runnable; after a reinstall the migration refuses, since it removes nothing, and ad4_89 stores the view again); `tests/test_the_masthead_reads_stored_rows.py` (both installs the same; the condition is ad4_13's own; the strategies read the live definition and run before the refresh; no script reads the stored view; every index is a table the view reads, in ad4_44's shape). **Applied 9 Oct 21:41Z** (`apply_migration`, the version without DROP). Read back in one REPEATABLE READ snapshot: the 11 indexes, 2.9 MiB in all, DESC NULLS LAST; `mv_opportunities` 1.1 MiB, owner postgres; it and `v_opportunities_live` the service role's only, the wrapper's grants unchanged. Refreshed and compared in one snapshot: 1,562 rows, EXCEPT ALL 0/0 both ways. Two minutes after the build, 198 rows differed from the live view, all in the 24-hour volume figures (city volume up to 2.15 %, band volume 0.58 %, no score changed sign): the volume window moves with the clock, which an earlier draft of this note said it did not. Read as `anon`: the masthead count 4 ms (1,960 ms before), `v_opportunities` 36 ms, `v_trade_plan` 129 ms, `v_city_stats` 77 ms, `v_band_ladder` 3 ms, `v_data_health` 442 ms, `v_city_reasoning` 1,063 ms, `v_data_freshness` 55 ms (7.6-11 s before). **Acceptance (R11):** 0 statement timeouts in 24 h. Not done here, measured again after 24 h first: `v_city_status`, `v_prediction_hindsight(_summary)`, `v_edge_scaling` and the rest, and `bank_checkpoint_outcomes` (2.C).
        - **WXPredict build, Wave 2.D/2.C, the first evening on #355-#357 (9 Oct 22:02Z check).** The watchdog's first run on the SLA (21:58Z, `P4.1_health_watchdog`, not gated) is `attention` with two failures, both real. (1) Three jobs past their SLA, the three expected: `P2.10_ensemble_record` and `P2.9_honest_record` (none on record; the first whole night under #354 is tonight) and `P2.9_station_mos` (last ok 112.8 h ago). (2) One dispatched run that never logged its job, `P4.7_confirm_recent` dispatched 9 Oct 08:36Z, before #355 (one of the six killed runs it fixed); the count was 2 at 15:58Z and leaves the 24 h window at 08:36Z on 10 Oct. The 122 implausible-edge rows are a context note, not a failure. The summary reads on `v_workflow_runs` as `anon`. Since #353/#355/#356 went live (19:36Z): 3 ticks, all `ok`, 44.0, 31.5 and 36.7 s of a 100 s budget; the 21:36Z tick reached 6 of 6 city-days for the engine and the model-only twins, 0 out of time; 3 `P4.7_confirm_recent` rows, all `ok`, none killed (sweep 45.9 / 7.7 / 9.1 s, bank 7.6 / 5.1 / 8.8 s); 3 `P0.4_trade_history` rows, `ok`, budget 60 s from 20:36Z, 0 rate-limit waits.
        - **WXPredict build, Wave 2.F, two record items closed (R20, R31; 9 Oct).** **R20, mirror coverage:** 112 live public tables (`pg_tables`, 21:5xZ); 93 in `mirror_to_repo.TABLES` and 19 in `NOT_MIRRORED`, each with its reason; 0 live and unlisted, 0 listed and gone. `mirror_to_repo` was `ok` on all 5 nightly runs 5-9 Oct, 0 failed tables, 93 tables on 9 Oct. **R31, n8n executions:** 254 on the whole instance from 1 Oct 00:00Z to 9 Oct 21:30Z (n8n API, count exact), about 29 a day, about 856 a 30-day month: under the 2,000. **R28** (repoint the hit-history page) is a decision put to Hassan: the page's call is already frozen at a declared cutoff (the last price before local midnight) and scores every settled day it priced (1,144 city-days); `fact_checkpoint_outcome` has 4,029 calls over 16 dates (24 Sep - 9 Oct), which no page shows. **R13** is due at 7 graded days after the 4 Oct fix; the re-measure is scheduled for 12 Oct.
        - **WXPredict build, Wave 2.F, R13 closed: US near-impossible misses at 7 graded days after the 4 Oct fix (12 Oct, 10:00Z trigger).** Same measure as the baseline, which it reproduces exactly: US (`cities.unit` F) calls in `v_checkpoint_outcome` with the model's probability on the venue winner under 0.01; 24 Sep - 3 Oct gives 71 of 617, the market 2 (of 512 calls with a market price).
          - **5-11 Oct: 19 of 457 (4.2%, against 11.5%); the market 1 (of 369 with a price).** By date: 5 Oct 6 of 66 (market 1), 6 Oct 2 of 65, 7 Oct 6 of 62, 8 Oct 0 of 66, 9 Oct 3 of 66, 10 Oct 2 of 66, 11 Oct 0 of 66 (Denver's and Seattle's 12 calls were graded after 10:10Z; counted again at 11:46Z, Codex on #384). 4 Oct, the first graded day: 3 of 66, market 0. The market's price is missing on most of 8 and 9 Oct (16 and 28 of 66).
          - **Each of the 19 traced to its inputs (`prediction_checkpoints`).** All are on the forecast path: 18 centred on Open-Meteo's current forecast, 1 (Dallas, the evening before) on the station correction. Width 0.42-1.80 C, mean 0.66 (the pre-fix misses: 0.71). The floor is no longer behind them: 26 of the 71 pre-fix misses had a running maximum already above the centre, 1 of the 19 now. (`reading_source` says `station` on 70 of the 71 pre-fix misses too, so that column does not tell the feeds apart.) Three kinds:
            - **11 before the peak, the centre 4-7 F from the outcome with a narrow width:** Chicago 5 Oct morning (centre 63.1 F, winner 68-69), Dallas 5 Oct evening-before, morning and noon (80.0-80.7, winner 86-87), Houston 5 Oct morning (81.5, 86-87), Atlanta 9 Oct morning, noon, prepeak_2h (79.0-80.4, winner 72-73), Los Angeles 7 Oct morning, prepeak_2h, prepeak_1h (89.4, winner 84-85).
            - **7 at or after the peak, the centre still above a running maximum that had stopped:** San Francisco 5 Oct postpeak_1h (centre 83.5 F, max 75.0, winner "75 or below"), Los Angeles 6 Oct noon and postpeak_1h (97.8 against 94.0, winner 94-95), 7 Oct noon and postpeak_1h (91.2 against 85.0, winner 84-85), 10 Oct noon and postpeak_1h (82.7 against 77.0, winner 76-77). The market put 0.82-0.98 on the winner at all six Los Angeles calls.
            - **1 where the maximum went on rising past the floor:** Seattle 7 Oct prepeak_1h (running maximum 65.0 F above the centre 62.5; 0.989 on 64-65; winner 66-67).
          - Los Angeles is 9 of the 19, each at a width of 0.42-0.44 C. Not fixed here (the engine's same-day width, and a centre that does not give way to the running maximum after the peak); WXPredict's US check is in `WXPREDICT_BUILD.md` section 4.
        - **Actions minutes re-measured (this PR; Hassan, 8 Oct, step 4).** Every job of every run started 1 Oct 16:00Z - 8 Oct 16:00Z (435 runs, 438 jobs; Actions jobs API; each job billed in whole minutes, rounded up; recomputed independently): **1,464 billed minutes**, scheduled 695 and CI 769 (pull_request 659, push 110). Per day since 6 Oct: scheduled 91.5, CI 120 (104-136); at that pace about 2,745 + 3,600 = 6,345 a month against the 3,000 the account includes. The scheduled side fits its 2,850 budget; CI does not fit at all: `tests.yml` bills 5 minutes a run (median job 289.5 s), and ran 128 times in the window (55 on #314's branch, 3-6 Oct). The push runs on main stopped after 5 Oct. `MEASURED_MINUTES` takes the measured per-run figures: pipeline_daily 38 -> 31 (A.3's three nights off, 28/31/27), archive 13.9 -> 15, tick 1.02 -> 1.04, intraday 4.0 -> 4.1, weather_model 4.0 -> 1.0; the scheduled total the test computes is 2,684.8 of 2,850. Not measured: GitHub's own billed figure (its usage endpoint returned 0), 1 Oct 00:00-16:00Z, and whether 6 jobs that never got a runner (5 Oct) were billed. Hassan's decisions: read the billing page for October's real usage and the spending limit, and how CI is cut; fewer pushes per PR starts now.
        - **WXPredict build, 2.A group A, the price prune finds its edges by index ([#340](https://github.com/hassansab00/arbdesk4/pull/340); the first eighteen-day prune, 8 Oct, timed out).** The 02:36Z run committed `probabilities-2026-09-13-to-2026-09-19.csv.gz`, 39,316 rows, then `prune_band_probabilities` returned HTTP 504 (`ingest_log` `archive_probabilities`, attention). Nothing was lost and nothing left: at 03:40Z the dry run still offered exactly 39,316 rows for markets dated before 20 Sep.
          - Cause, measured: `edges.prob_id` references `band_probabilities` with no ON DELETE and no index, so each removed price is checked by a sequential scan of `edges` (45,714 rows, 1,088 buffers, 9.85 ms, explain analyze 03:41Z). 39,316 of them is about 387 s against the service role's 180 s timeout; the dry run over the same rows took 6.5 s. The same fault 20260921160000 fixed for `book_snapshots`.
          - Migration `20261008040000`: partial indexes `ad4_ix_edges_prob_id` and `ad4_ix_ledger_trade_id` (`ledger.trade_id` into `paper_trades`, the one other foreign key into a pruned table without an index; 362 ledger rows). Built live 03:43Z (848 kB and 32 kB); the referential check's generic plan uses each. The removed set's view and its 39,316 lookups, forced to nested loops, took 5.7 s. Live: 14 tables pruned, 5 foreign keys into them, 0 unindexed.
          - The prune itself resumes on the next nightly run: `finish_stranded_export` queues the committed file when the database still holds exactly its rows. Check that run's `archive_probabilities`.
          - Test: `tests/database/paper-contracts.cjs` reads the tables every `prune_*` function removes rows from and asserts each foreign key into them leads an index, and that the referential plans use the two new ones. Without the migration it fails naming `edges_prob_id_fkey` and `ledger_trade_id_fkey`.
        - **WXPredict build, 2.A: a decided band's last ladder goes to the repository ([#337](https://github.com/hassansab00/arbdesk4/pull/337), merged as `59571ce` on 8 Oct; Hassan: "mere 337"; 7 Oct: "proceed to next storage cut").** `prune_dead_book_detail` never touched a band's newest snapshot, so when a market closed, each decided band (DEAD_LOSER / DEAD_WINNER) kept its last ladder forever. Measured 7 Oct ~15:45Z: 10,268 such books; the 8,145 over three days old hold 8.77 MiB of the 18.56 MiB of row data in `book_snapshots`' rows that old; about 510 a day (8,145 over 16 market dates, 19 Sep - 4 Oct). The ladders dataset now exports each once its market's date is two days past (9,012 on 7 Oct, 9.74 MiB stored, 17.8 MiB of text before gzip), and the hourly prune nulls it once stamped and once `book_ladder_cache` no longer holds the snapshot. Every row and every number stays.
          - Readers (code, web, n8n, every live view and function body): the edge engine, `v_opportunities`, `v_opportunity_context` and the Board, Opportunities and Goals pages read upcoming markets only. `recompute_capacity(_city)` reads every band's newest book; without these ladders it falls back to the depth tiers on the row, and the 166 city-hours they touch move by at most $0.00066 at 2c, 5c, 10c and full depth (measured 7 Oct). The backtest (`book_as_of`) reaches 147 of the 8,145 at lead 0, none at lead 1; `book_history.with_ladder` puts the ladder back from `data/archive/ladders` by snapshot_id, so the backtest reads what it read. No code reads the ladders archive otherwise. In the 7 days to 7 Oct no book was written two days after its market's date, so a market two days past has its last book.
          - The prune's newest is now every row at its band's newest instant, so neither row of a tied pair is nulled by age: the view takes the higher snapshot_id as the last book, the readers (`v_latest_book`, `book_as_of`) order by observed_at alone and may take either (Codex on #337). Before, the prune picked one row of a tie arbitrarily, and the contract showed it nulling the view's last book before the archive had it. 0 tied pairs live on 7 Oct; the new set equals the old one, 21,388 rows, 0 and 0 both ways (16:2xZ).
          - Tests: `tests/database/decided-ladders.cjs` (new, four mutations caught); `tests/test_book_history.py` (the restore, a refusal on a missing file, the ladders files' names). `tools/p16_step32_proof.py` notes the move.
          - **Live, 8 Oct.** The 02:36Z archive exported and stamped the ladders (`ladders-2026-09-19-to-2026-10-06.csv.gz`, 12,769 rows, `archive_ladders` ok). All 9,012 decided last books of the 7 Oct baseline are in the file and stamped (02:44:22Z); recast as jsonb, the file's 9,012 ladders hash to the database's (`674d8641...`, every row, not a sample); ids md5 and numbers md5 unchanged. Hassan then ran the migration in the SQL editor: the live `prune_dead_book_detail` body is md5 `39eefa35...` once the editor's CRs are removed, execute service-role only.
        - **WXPredict build, 2.A: a week-old forecast's payload goes to the repository, the rows and their numbers stay (this PR; Hassan, 7 Oct: "proceed to the next storage cut").** Two jsonb payloads no reader opens once a row is a week old, moved the way signals' `decision_inputs` are (P1.6 phase 1). Measured 7 Oct 14:59Z: `weather_forecasts.variables` is 13.59 MiB of the table's 24.08 MiB of row data, 8.07 MiB of it on 53,364 rows dated over 7 days back; `derived_model_forecast.contributions` and `inputs` are 10.47 of its 14.90 MiB, 3.62 MiB on 11,665 such rows, and the table, never pruned, grows about 1,600 rows a day.
          - Readers (code, web, n8n, every live view and function body): nothing opens `variables` (`v_forecast_issued` passes the column through, its issue time comes from `run_at`/`observed_at`; every reader of the view selects named columns); `contributions`/`inputs` are read by `v_model_forecast_current` only, from yesterday on. Both weather model write paths write forward predictions only.
          - New archive datasets `forecast_variables` and `model_payloads` (views `v_forecast_variables_export`, `v_model_payloads_export`; strips `prune_forecast_variables`, `prune_model_payloads`): payloads of rows dated at least 7 days back, exported by each table's natural key, the exact verified count or nothing, never a row the mirror has not had (0 such rows on 7 Oct); the row keeps every number and is marked `variables_in_repo` / `payload_in_repo`. `request_reclaim` takes `derived_model_forecast`; a weekly backstop Monday 07:15.
          - Tests: `tests/database/forecast-payloads.cjs` (new; fails when a strip touches a number); the archive tests name both datasets.
        - **Hassan's research review checked against the live system (this PR; Hassan, 7 Oct: "what can we apply to WXPredict").** `docs/research/DAILY_MAX_TEMPERATURE_RESEARCH_2026-10-07.md`, item by item in `docs/WXPREDICT_BUILD.md` section 3.9. Already in place, each re-measured 7 Oct: the settlement target (48 of 48 rules name NOAA's timeseries, Weather Underground fallback, whole degrees, the city's own station; 11 hourly), training on the venue's reading, the fee (Gamma's live schedule: rate 0.05, taker only, as the engine), per-member maxima, the same-day floor, the evaluation contract, the daily status. Added to phase 3's pre-registration, which is not yet written, so nothing was measured on development months: an EMOS baseline (A0) the boosted model must beat with its interval above 0; the models' spread named in group C; the report cadence and reports left in group A (20 of 37 non-US stations file twice an hour); a named check before and after the 12 May ECMWF upgrade. RRFS (3 Nov) replaces no feed we read; a dated check on 4 Nov.
        - **WXPredict build, 2.A: the page cache keeps the days it shows (this PR; Hassan, 7 Oct: "proceed with the next storage cut").** `mv_prediction_ladder`, the stored copy the Predictive page and the city cards read through `v_prediction_ladder`, held the ladder's whole window, 45 days back to 16 ahead: 39,742 rows, 15.0 MiB, of which 36,640 were for days before yesterday (7 Oct 13:06Z). Nothing is deleted: it is a copy, and `v_prediction_ladder_live` still computes any day from the tables.
          - Readers (repo, n8n, live dependents and function bodies): the Predictive ladder reads from today (UTC), the city cards from yesterday (UTC), `v_city_prediction_confidence` from `current_date` three times. The funnel's bucket planes read `band_lo`/`band_hi` of every day: 445 of the 1,050 edges were only in past markets, so they move to `mv_city_ladder_edges` (every edge of each active city's markets in the ladder's window), proved equal to the whole ladder's edges both ways (13:11Z), 100 ms to compute.
          - The copy keeps `current_date - 1` on. The old copy is renamed aside, the new one built under the real name, `v_prediction_ladder` repointed with CREATE OR REPLACE (same 35 columns, so its grants and the confidence view stay bound), and the old copy dropped without CASCADE. Measured: the shorter ladder computes in 442 ms; the whole one took 8.9-10.0 s a refresh, twice an hour.
          - Tests: `tests/database/page-cache-window.cjs` (new: the window, the wrapper and the view on it keep identity, columns, rows and grants, the edges exact, the refresh, re-runnable, a no-op without the cache; it fails with the window removed or the edge window moved); `tests/test_the_page_cache_keeps_the_days_it_shows.py` (every page read of the ladder starts today or yesterday UTC; it fails with a page reading 30 days back).
        - **WXPredict build, 2.A group B, the correlations (this PR; Hassan, 7 Oct: "proceed with the correlation cuts", on condition that no proprietary data is lost): every correlation but each pair's newest goes to the repository.** `derived_city_correlation` is an append-only log, one row per city pair a day (1,326 a day since 24 Sep), and nothing removed the old ones. Measured 7 Oct 11:57Z: 63,640 rows, 1,375 pairs, 8,944 kB.
          - New archive dataset `correlation`: `v_prunable_city_correlation` offers the rows a newer row of the same pair superseded (never a pair's newest, at any age), with the three-column key joined into one to page on; `prune_city_correlation` deletes those at least 2 days old, only the exact count read back from the committed file, and rolls back if the pair count moves. The mirror copies the table a day after it ends, so 2 days is the floor and the archive refuses to start while the mirror is behind. `request_reclaim` takes the table; a daily backstop at 03:10.
          - Readers (repo grep, n8n, and every live function and view naming the table): `signal_engine._correlations` reads the newest row per pair and `_context` the newest computation's rows; the freshness and inventory views read the newest time and a count; `ad4_verify` that it exists. `calc_recommendation` reads the 20 newest rows of the cities' pairs, and nothing calls it (its page was removed; its anon and authenticated grants were revoked on 23 Sep); it is not changed.
          - Proved on live data, 12:08Z, one REPEATABLE READ snapshot: at a 2-day cut 60,939 rows would leave and 2,701 stay; the newest row per pair (1,375) and the newest computation (1,326 rows) are identical with and without them (`EXCEPT ALL` both ways, 0 and 0).
          - Nothing proprietary is lost: the repo mirror already holds every row computed before 7 Oct, and matches live exactly (62,314 rows; md5 of key, n_days and err_corr to 10 decimals, `c89ffcfd...` on both sides). The archive writes its own verified copy to `data/archive/correlation` before anything is deleted.
          - Tests: `tests/database/city-correlation.cjs` (new); the table's live shape in the paper-contracts fixture; `test_archive_reads_what_the_prune_deletes` names the view.
          - Live, 7 Oct ~12:40Z, applied in parts through the Supabase tool (the whole migration timed out at 60 s, and nothing of it landed): the view (anon cannot read it, the service role can), `request_reclaim` (body md5 equal to `sql/ad4_66`'s) and the 03:10 backstop job. `prune_city_correlation` timed out the same way, as #326's prune functions did; it goes in through the SQL editor (`sql/ad4_prune_city_correlation.sql`, re-runnable), and this merges after it is live, so the archive never calls a function that is not there.
        - **WXPredict build, 2.A group A ([#326](https://github.com/hassansab00/arbdesk4/pull/326), merged as `6dd7ff0`): two keeps no reader needs, offloaded to the repository** (Hassan, 6 Oct: no subscription; offload recurrently). The migration timed out through the Supabase tool; Hassan applied it in the SQL editor on 7 Oct. Checked 07:55Z: both live function bodies equal the file's (md5, after the editor's CR line endings are removed), grants service-role only. The editor does not record it in Supabase's migration history; nothing in the repo reads that history.
          - `decisions`: archive keep 30 -> 3 days, floor 14 -> 2. The longest reader needs one day.
          - `band_probabilities`: keep and floor 30 -> 18 days. `station_width_score` reads markets of the last 14 days, priced from 3 days before.
          - Measured 6 Oct: 33,056 decisions older than 2 days (11.1 MB) and 24,785 offered price rows (7.0 MB).
          - `weather_forecast_models` moved to group B. The forecast ingest's catch-up window is the later of the two tables' oldest days, so the ingest needs a window per table first.
          - The migration copies the live functions with only the floor changed; `sql/ad4_96` matches; the contracts check the new floors.
        - **WXPredict phases 3-4, first cut: against the market (11 Oct; Hassan: "WAT ARE WE BUILDIN ... FIX AND FINALIZE").**
          - **The live engine against the market, every settled city-day 13 Sep - 10 Oct** (`v_prediction_hindsight_live`, 07:30Z): the market's favourite beats our call at every checkpoint. Day ahead 35.5% against 46.3% (1,210 city-days), evening before 38.4/45.5, morning 35.1/49.6, noon 42.0/61.6, 2 h before the peak 37.2/60.2, 1 h before 45.9/64.7, 1 h after 73.7/90.5. Brier (`v_city_hit_history_live`): ours 0.775, the market's 0.656; the market better on 854 of 1,210 days. The paper desks: 291 closed, net -$741.44, 96 won and 195 lost (the paper trade log commit `80fee66`).
          - **10 Oct** (37 of 47 settled at 07:30Z; the other ten are in the Americas, whose day ended 04-07Z): day ahead 7 of 32 against the market's 9 of 32; MAE 1.01 C (0.68 on 9 Oct); 12 of the 25 misses within 1 C.
          - **The walk-forward test** (`tools/wxpredict/walkforward.py`, `data/eval/wxpredict/walkforward_2026-10-11.json`; method and table in `docs/WXPREDICT.md`): May-Oct 2026, 216,055 decisions on 157 dates, mean log-loss: the market 0.9486, the market tempered 0.9452, the weather model alone 1.2343, the fusion 0.9414. Fusion minus market -0.0072 (90% -0.0091 to -0.0053); tempering alone -0.0034; the top bucket's hit rate 60.86% against 60.84%. Two faults in my own test were found and fixed before this run: the spread model was first fitted on the same days as the fusion weights (it gave the weather weight 1.28; cross-fitted by date, 0.04-0.37), and every fit saw the outcome of the day before its cutoff, when that day's D-1 decisions are made (Codex on #372; the gain moved -0.0068 to -0.0074, so it was not the cause). LightGBM now runs deterministic.
          - **The favourite at the real ask** (`book_snapshots` 22 Aug - 10 Oct): the outcome minus the ask per share +0.020, -0.001, +0.007 and -0.055 over 774, 1,515, 438 and 58 buys by the hour of the day, each within two naive standard errors of zero.
          - **Test 2: the fusion at the real asks** (Hassan: "yes run test 2"; `tools/wxpredict/ask_backtest.py`, `data/eval/wxpredict/ask_backtest_2026-10-11.json`; the rule fixed before the run). Buy one share at the best ask (YES, or NO) when the fusion's probability is 5 points or more above it, once per bucket, side and day, on the repository's books (22 Aug - 25 Sep, 59,628 snapshots on 28 dates): 1,738 trades, -0.0175 a share (90% -0.0309 to -0.0042), -$30.48. At 2 points -0.0182, at 10 points -0.0514; the control (the market's own prices) -0.0309; no side or hour above zero. **Test 2 fails.**
          - **Not frozen (Hassan, 11 Oct, later: "DO NOT FREEZE DO NOT ABANDON ... WE NEED TO BUILD A SOLID SYSTEM").** The freeze written above it the same morning is withdrawn. Test 2 judged the first-cut model only. Next: WXPredict phase 3A, a remaining-day model (how far the day's maximum still rises above the maximum already reported), scored on the walk-forward and then at the real asks before anything trades.
          - **Phase 3 builds, 11 Oct (docs/WXPREDICT.md, "Phase 3, the next builds").** 3A, the remaining day: fusion -0.0081 nats a decision against the market (90% -0.0099 to -0.0062), the weather model alone 1.2343 -> 1.1236. 3C, the market residual (start at the market's price, learn corrections only): -0.0083 (-0.0098 to -0.0069), better than the market in every hour group and every whole month; learned from scratch it was +0.1172 worse. With the weather model's probability added: -0.0106 (-0.0126 to -0.0087), weaker in September (-0.0056) and October (-0.0001); test 2 after the fee -0.0107, test 3 -0.0096. At the real prices it still loses: test 2 (taker) -0.0131 a share, -0.0225 after the venue's taker fee; test 3 (maker, fills only through the price) -0.0162; the market's own prices lose about 2 cents more in both. H1 (D-1 and the day before 13h, committed 3793c19 before the holdout) fails on 26 Sep - 4 Oct: -0.0019 (-0.0253 to +0.0222). From 13h loses in every window. Ladder arbitrage: none after the fee. Next: H2 (resting orders on the evening before, which paid in both windows, the market's own prices too) on dates after 4 Oct, which needs the table extended past 4 Oct. **H3 (11 Oct, later): the residual's corrections on the order book at the snapshot instead of the hour's price** (book_anchor.py): on the old windows taking the ask paid +0.0334 a share after the fee and resting +0.0300 (exploration); on 26 Sep - 4 Oct (committed a83f4a6 before the run) taking the ask +0.0525 (-0.0255 to +0.1284, 94 trades, not separable from zero) and resting -0.0416 (-0.0727 to -0.0120, fails). Codex on #376: those runs let a book take an older snapshot's anchor (a correction up to two hours old); judged against its own snapshot only, as H3 said, taking the ask +0.0662 (-0.0104 to +0.1316, 89 trades, still not separable) and resting -0.0410 (-0.0727 to -0.0104, still fails); fixed after the holdout was seen, so dates from 5 Oct are H3a's test. Trade capture doubled from 27 Sep, so earlier maker windows undercount fills. Next: H2 and H3a on dates from 5 Oct once the nightly run has extended the hourly forecasts (#375).
          - **The Codex action plan of 11 Oct, reconciled (this PR).** Hassan ran an audit on Codex that evening; its plan was checked against the code, the results and the live database before anything was built. Where things stand:

            | Item | Built | Live or measured evidence | Still to do |
            |---|---|---|---|
            | #375 nightly hourly append, station-day keep | merged df64ed3 | first nightly run 12 Oct: 7,814 hours added, none rewritten; 124 differ (Open-Meteo's revised answers, night 3) | a half-hour city (Lucknow) is not extended nightly: added by hand for 5-11 Oct on 12 Oct (`fetch_forecasts.py`'s code, answer through pg_net); not fixed |
            | Each day reaches the training data (12 Oct, Hassan: "each day needs to teach the model") | `fetch_obs.py update` in the nightly archive job: one IEM request from two days before the newest report held; new reports and the days they touch go into new files (`station_reports_nightly/`, `station_daily_nightly/`), read with the files by `common.station_report_rows` / `station_daily_rows` (build_table, coverage) | until now the station data was refreshed by hand (6 and 11 Oct). Run 12 Oct on a copy of the files: 15.7 s, 3,167 new reports for 49 stations, 0 held reports read differently, 130 days written (none on or before 9 Oct changed); with no night yet the readers return the files' rows unchanged (911,798 reports equal, station days md5 `a3ada364` before and after) | the first nightly run, 13 Oct ~02:50Z: its files, the step's time |
            | Before the peak: reports counted when they arrive (v2, 12 Oct, Hassan: "we need to nail it before the peak") | merged #393 (8fd3068) for the nightly station data; this PR: `features.report_lag()` and `REPORT_LAG_V2_S` (8 min), `build_table.py --v2` (`table_v2_meta.json` records the lag and the sources), `live_reader.build(report_lag_s=)`, `wxrd_fit.py` (model `wxrd-v2`, sha256 62b5de3e…), `v2_eval.py`, `report_latency.py`; v1 stays the default, so sdyes-v1 is unchanged | 18,336 venue decisions 15 Sep - 11 Oct, four weekly folds fitted on the days before each: 09-16h hit 56.97% -> 59.19% (+1.7 to +2.8 points), log loss 1.0072 -> 0.9616 (-0.054 to -0.038), the market 65.98% / 0.8019; 15-16h 81.2% -> 85.2%; US (F) 15-16h 71.5% -> 83.4% (market 85.7%). Same-day forecasts: as features no change (59.20% -> 59.21%), moving every forecast input worse (57.55%). Aviation Weather receipt latency, 400 reports, 47 stations: p50 4.47, p90 8.35 min. The v2 table rebuilt through the CLI has the research build's content sha256 f6a7c5c2…. Ledger: untouched dates now start 12 Oct (10-11 Oct scored here); H3a's forward dates move to 12 Oct | serve wxrd-v2 in shadow beside every same-day call (all 47 cities) and score it on the same checkpoints as the engine and the market; the remaining gap to the market (about 7 points, 09-16h) |
            | wxrd-v2 on the day, in shadow (13 Oct) | `tools/wxpredict/wxrd_live.py`, the tick's step after the live record is collected: for every same-day call the tick writes (morning, noon, prepeak_2h, prepeak_1h, postpeak_1h), the row as the live system had it at the engine's instant (`live_reader.row_at`, arrival mode, 8-minute rule), priced by the frozen wxrd-v2 and written as variant `wxrd` to `variant_shadow_checkpoints`; a checkpoint stays due for 6 h until written (at most 30 a tick, rows stop at 90 s; Codex on #395); own cached virtualenv (`requirements.wxpredict.txt`, cached only once its imports work), 3-minute step timeout, never fails the tick; job timeout 5 -> 8 min, the tick jobs' expected windows 15 -> 20 min (`20261013010000_the_tick_has_room_for_wxpredict.sql`) | rehearsed on 12 Oct's 20:36Z tick against the live tables (rows read through SQL, the job's own code): 8 checkpoints due, 8 rows, 4.1 s, ladders summing to 1 within 3e-6; the served calibration flag copied from the sibling variant rows (all 3,186 of the last 7 days false) | merged #395 (d99b240); the windows migration applied 12 Oct about 22:36Z, read back 20/20/20 (were 15). **First live tick, 22:36Z 12 Oct:** `P7.6_wxrd_shadow` ok, 30 rows written (the 6 h backlog, oldest first; decided 17:36-19:36Z, 15 cities), 20 deferred, none skipped, 11.8 s; the step 31 s with the cold virtualenv built and cached, the tick job 102 s; every ladder sums to 1 within 4e-6 | score wxrd-v2 against the engine and the market on `fact_checkpoint_outcome` as days settle; P7.6 joins job_sla after a day |
            | Why each day hit or missed (13 Oct, Hassan: "each day needs to teach the model ... why this weather hit/miss") | `tools/wxpredict/day_review.py` in the nightly archive job after the station data: one `derived_day_review` row per settled city-day (the last three settled dates re-written): the winner, the station maximum and its hour against the usual hour, the lead-1 forecast's error and the closest of the seven models, the station's cloud, dew point and wind (09-17h) and rain (00-17h) against the forecast over the forecast's own hours (z against the city's 60 days before; worded only when |z| >= 1 and large), and each checkpoint's platform, wxrd-v2 and market call; the city popup shows the newest seven with the calls before the peak tallied (`web/lib/dayReview.ts`) | rehearsed on 7-10 Oct against the live tables (rows read through SQL, no writes): 188 rows, 172 with a forecast error, 14.5 s (after Codex's fixes on #396) | apply `20261013020000_why_each_day_hit_or_missed.sql`, read it as anon, check the first nightly run (rows, seconds, `P7.7_day_review` log row); P7.7 joins job_sla after its first run |
            | wxrd-v3: five seeds averaged (13 Oct) | `tools/wxpredict/stability_eval.py` (`data/eval/wxpredict/stability_2026-10-13.json`, ledger `model_stability`): refit weekly against frozen at 14 Sep, hit 58.80% -> 59.20% (-0.03 to +0.91 points), log loss -0.0113 to -0.0023; a weekly refit changes the top bucket on 16.8-17.9% of decisions, two seeds on the same data on 17.2-17.9%, so the churn is the seed; five seeds averaged against one, hit 59.20% -> 60.27% (+0.74 to +1.45 points), log loss 0.9615 -> 0.9413 (-0.0240 to -0.0164), better every week (9,776 venue decisions, 09-16h, 15 Sep - 11 Oct). `wxrd_fit.py --version wxrd-v3 --seeds 5`: five models (id `2e88d630d16d`, the sha256 of their sha256s), the first seed byte for byte wxrd-v2's model (same sha256, same git blob), 13 min 43 s on 4 cores; `model_probs` averages the ladders; `wxrd_live.py` runs each variant on its own (`wxrd`, `wxrd3`), each its own log row | rehearsed on the 08:36Z tick of 13 Oct (rows read through SQL, no writes): `wxrd` 6 of 6 rows equal to what the tick wrote, probabilities and version; `wxrd3` 6 rows, 5.4 s with its five models loaded | the first live ticks (rows, seconds); score wxrd-v3 against wxrd-v2, the engine and the market on `fact_checkpoint_outcome` as days settle; the weekly gated refit builds on the averaged model |
            | R47 recorded rebuild | merged #369 | `--recorded` gives `d03b73e8...` | none; extended data gets its own recording |
            | #376 H3, own-snapshot matching | merged 927b335 | H3b failed; H3a +0.0662 (-0.0104 to +0.1316), not read. **H3a on 5-9 Oct (12 Oct): +0.0440 after the fee (-0.0020 to +0.0939), 55 trades, not separable; at size $10 +$18.59 net, per date -$8.05 to +$16.83** | read again from 10 Oct on |
            | #377 R46 in the watchdog | merged 7514053; applied 16:00Z | 65 SLA rows, the other 64 equal (0/0), all four backfill runs arrived | the 20:36Z run (trigger 20:52Z) |
            | Exposure ledger | #378 | H2 and H3a registered 12 Oct; `untouched_from` 10 Oct | register each new result |
            | Coverage before scoring | #378 (`coverage.py`) | found 3-4 Oct with no matchable book: the mirror holds markets 9 days late. 12 Oct: the recent definitions match the live tables (423 markets, 4,653 bands); 5-9 Oct whole once Lucknow's hours were added; 10-11 Oct no archived book yet | run before every new reading |
            | H2, resting on D-1 | `maker_backtest.py`, rule fixed 11 Oct (7c770e1) | **FAILED on 5-9 Oct (12 Oct): -0.0966 a share (-0.1412 to -0.0446), 65 fills; the market's own prices -0.0748 (-0.2099 to +0.0845), 40 fills** | none: decided |
            | Blind tests | rd3's trigger (25 Oct) existed; da_floor, sd_corr and the P3.10 ensemble test had none | triggers set (25, 26, 29 Oct), each counting its dates first | run as pre-registered |
            | Live reader and parity (2.2, 2.3) | WP3a, the live record: merged #381 (d98fd4b, 12 Oct 08:24Z): `scripts/live_capture.py`, `live_capture` (`20261011210000_the_live_record.sql`). Live 12 Oct ~08:20Z through `execute_sql`: the table, `live_capture_put` (body equal to the file), the switch, the archive SLA and its registration row, the freshness row (`anon` reads all 69). The rest live before 12 Oct 12:37Z (Hassan ran the migration file in the SQL editor; the SQL tool hangs on its `delete`/`VACUUM`), checked 12:37Z: `prune_live_capture` and `request_reclaim` bodies equal to the file (md5 `98a9d8d6...`, `bb192910...`), security definer, `search_path` pinned, execute for `service_role` only (`anon` refused: 42501), `live_capture` on the reclaim allow-list, cron `ad4_reclaim_live_capture` `5 3 * * *` active (job 247); dry run at keep 2: 0 to delete (oldest row 12 Oct 08:36Z, 3,255 rows, 1,568 kB); keep 1 and a commit without `p_expected_rows` both refused. First prune 15 Oct 02:36Z | measured 11 Oct ~21Z from the live sources: books for 847 of the 869 open buckets in 2.38 s (2 requests; 869 in one is refused), `min_order_size` 5 on all 847; 419 reports from all 47 stations in the tick's one IEM answer; 744 hourly values for 12 cities in one Open-Meteo request | **first tick, 12 Oct 08:36Z:** `P2.12_live_capture` ok in 11 s: books for 1,034 of 1,034 open buckets (`complete`, 0 failed, 0 without a book, `min_order_size` 5 on all; 5.8 s, one row, 70,971 payload bytes), 2,350 hourly values for 47 cities (11 Oct 00Z - 13 Oct 01Z, 3.6 s), 405 reports from 47 stations (0.6 s). The tick 28.1 s of its 100 (the 24 before: 25.4-63.3 s, median 37.05), the observation read 2.1 s (1.5-3.8 s before), the job 53 s. **WP3b step 1 (12 Oct): the record keeps the evening's forecasts.** A row of D-1 reads the daily forecast at lead 2 and every row the seven models' daily maxima (`features.pick_daily`); the record had neither. It now also keeps best_match's seven at `_previous_day2` to 41 h (`hourly2`, in the `hourly` request) and the seven models' temperature at `_previous_day1` to 17 h and `_previous_day2` to 41 h (`models1`, `models2`, one more request a chunk, asked as the nightly record asks it); migration `20261012150000_the_live_record_keeps_the_evening_forecasts.sql` widens the kinds. Measured first: `hourly` grows by exactly 47 rows a tick (no stored hour changed over 09-12Z); both wider requests answered 200 for 12 cities. The migration applied 12 Oct ~13:10Z before the code (checked: one kind check with the six kinds, `live_capture_put` body equal to the file, md5 `d8675ead...`, execute for `service_role` only). **WP3b step 2 (12 Oct): the live reader** (`tools/wxpredict/live_reader.py`): each decision's row from the record by `features.decision_row`, in two ways of knowing (`rule`, `arrival`); one city's three days built as the training's sources and as the record give the same row, column for column. One-sided books priced as the price record prices them: no bid ask/2 within 0.005 on 99.95% of 148,144 stable pairs, no ask (bid + 1)/2 on 99.90% of 3,067 (`what_is_p.py`). **First tick with them, 12 Oct 15:36Z (on `fe5c11f`):** `P2.12_live_capture` ok in 19.5 s (12.0 s the tick before); best_match 7.6 s (4.3 before) for 47 of 47 cities, the models 4.5 s for 47 of 47, no error; the first fill stored 3,807 `hourly2`, 2,679 `models1` and 3,807 `models2` rows (`hourly` 47 as every tick), each kind under 4 arrival times, one a 12-city chunk; books 990 buckets, reports 414 (73 new). The tick 35.5 s of its 100 (the six before: 27.8-57.7 s). Still to do: check the first prune, 15 Oct 02:36Z; storage after a day; the reader on the real record (first mirror 13 Oct); the parity test over 3 whole days (13-15 Oct, from 16 Oct); shadow records |
            | Execution and capacity audit | `tools/wxpredict/capacity.py`, `execution.py` (WP2, #379) | seen windows: +$469.77 at $10 tickets over 23 exploration dates, +$114.47 over the 7-date holdout (not separable); control loses. **H3a at size on 5-9 Oct (12 Oct): $10 tickets at the snapshot, 55 entries, +$18.59 net, per date -$8.05 to +$16.83, not separable** | H3a at size again as dates arrive (10 Oct on unseen). The minimum order is now recorded live: `min_order_size` 5 on all 1,034 open books (WP3a, 12 Oct; `markets.min_order_size` is still empty); the archive keeps no full ladder |
            | Focused event capture (Jeddah, Istanbul) | WP4: merged #380 (58b6580), applied 20:40Z 11 Oct (Hassan, 11 Oct: "yes add the poller"); a forced poll answered 200 with 9 reports (LTFM 6, OEJN 3) | Aviation Weather answers both stations in one request with its own `receiptTime` (11 Oct: OEJN 17:00Z received 17:00:22Z, LTFM 17:20Z at 17:25:10Z) | **live since 07:00Z 12 Oct:** 88 polls to 08:28Z, every one answered and read but the one in flight. Jeddah's 07:00Z and 08:00Z reports were ours 1.0 min after the reading (0.7 min after Aviation Weather's receipt); Istanbul's 07:20Z and 07:50Z 6-7 min after the reading (0.7-1.8 min after the receipt), against the tick's median 36 min. First daily summary 23:55Z; joins job_sla after its first days |
            | Same-day YES pilot | **WP5 step 1 (12 Oct, #389): the books the minute reports arrive.** The poll asks, after the reports, for the focus cities' open same-day books each minute of the window and keeps each in the live record (`focus_book`) reduced and once per change (`20261012170000_books_the_minute_reports_arrive.sql`, applied ~16:03Z, bodies equal to the file); a forced poll 16:04:21Z stored all 22 books (476-512 bytes each). Codex on #389: a failed ask and a short answer are now counted (`20261012180000_a_books_poll_that_fails_is_counted.sql`, applied ~16:32Z, bodies equal to the file; a forced poll 16:33:07Z read 22 of 22). **WP5 step 2 (12 Oct): `sdyes-v1` frozen** (`docs/SAME_DAY_YES_PREREG.md`). The development rule, written before its run (`tools/wxpredict/sdyes_dev.py`), chose the remaining-day model alone at THETA 0.10 on 13 Sep - 8 Oct: +$2.17 per entry date (90% -8.49 to +15.69), 41 entries on 24 dates, -$97.34 without the best date; THETA 0.02 and 0.05 lost with intervals below zero; where the model was 0.10 or more above the market (1,218 bucket-decisions) it said 0.473, the market 0.247, 0.295 won. The evidence leans against it; it is tested forward in shadow because the rule fixed beforehand says so. Model `data/models/sdyes/sdyes-v1_remaining.txt.gz` (sha256 f6f72d55…, refit identical) | the 28 Sep speed result below (a new maximum's bucket bought 2 min on loses); one request answers all 22 books in 0.11 s (45,723 bytes) | **WP5 step 3 (12 Oct): the evaluator** (`tools/wxpredict/sdyes_forward.py`, core `sdyes.ledger`/`counts` tested in CI): each decision's row by the live reader in arrival mode, the frozen model (sha checked), the minute books of the first clean poll 60-300 s on; the candidate, market-only and rd1 on the same books; every decision, bucket and skip recorded, counts only before the first look. Smoke run on 12 Oct's record (pulled for the two cities): 14 decisions, 4 'no row' (the record starts 08:36Z), 10 'no fresh book' (no minute books in that window); the model's ladders sum to 1 and settle on the running maximum's bucket by 16h. **The first window, 13 Oct 07-14Z** (measured ~14:25Z): 5,410 `focus_book` rows for the 22 buckets, 2,987,676 bytes of payload; books polls 420 asked, 420 answered 200, 0 failed / short / unanswered / not asked (each 22 books; 9,240 carried, 5,410 changed and stored); reports polls 420, 1 timed out (12:36Z); new reports LTFM 25 (median 8.0 min after reading), OEJN 9 (1.0 min). All 14 decision instants (07:01-13:01Z) had a clean books poll 60.0-63.8 s after t, so none is skipped for 'no fresh book'. Next: the evaluator on 13 Oct once mirrored (14 Oct 02:36Z), counts only; first look at 20 valid settled dates from 13 Oct (about 2 Nov), a second at 40, then stop |
          - **The speed angle was measured on 28 Sep** (`docs/MARKET_REACTION_2026-09-28.md`, 2,964 new daily maxima on 207 dates): buying the bucket a new maximum enters 2 min after the reading's valid time returns -0.0110 a share (90% -0.0203 to -0.0015), and later entries lose more. That price is modelled (the one-minute price plus the books' median half-spread and the fee), not an executable ask, and the entry is earlier than the report is public (8-16 min after the valid time, measured 5 Oct); it loses even so (Codex on #373). The forecast and the market's calibration were measured at the books' real asks (`docs/WXPREDICT.md`, the three angles).
          - **2.E part 2 after the merge:** the 07:36Z tick read `v_city_status_live` (edge log, 200); the 07:42Z `refresh_page_cache` carried all eleven copies, the six new ones 10,704 ms of it.
        - **WXPredict build, 2.E part 2: the heavy page views read stored rows (R11, R15, plan v2 P6.5; this PR, 11 Oct).** Night 2 found R11's acceptance failed (133 timeouts, below); this is the fix at the cause: page loads ask about a dozen views computed live at once.
          - **Stored:** the six views only pages read, chosen from the night-2 measurements: `v_prediction_hindsight` (also under `v_prediction_hindsight_summary` and `v_city_status`; read 1,000 rows a page, six requests for 5,533 rows, each computing the whole view), `v_edge_scaling` (5,149 ms alone as `anon`), `v_calibration`, `v_edge_realisation`, `v_model_forecast_skill` (1,633 ms), `v_condition_skill`. Each becomes `v_X_live` -> `mv_X` -> `v_X`, the wrapper replaced in place with its view's own options and order. The three invoker views' copies are readable by `anon` and `authenticated`, since their wrappers read as the page's role; the others, and every live copy, are the service role's only. No script, workflow, tool or function reads the six (grep; `pg_proc.prosrc` live), and no view in their trees reads the clock.
          - **The Candidate gate keeps the live hindsight.** `v_city_status` counts settled days from `v_prediction_hindsight`, so it now counts the stored rows and its 2,159 ms go with them (EXPLAIN ANALYZE, 04:03Z). The tick starts the gate's read when it starts and banks settled checkpoints between refreshes, so the gate (`engine_shadow.read_status`) reads `v_city_status_live`: the same definition with `v_prediction_hindsight_live` in its place, derived from `v_city_status`'s text (exactly one mention, or the migration refuses), service role only.
          - **Left live:** `v_city_volume` (it feeds `v_opportunities_live`, which the strategies read), `v_data_freshness`, `v_current_prediction` and `v_strategy_board`: each reads the clock (their definitions, 11 Oct).
          - **Rehearsed 04:09:06-04:09:43Z**, one REPEATABLE READ snapshot, rolled back: EXCEPT ALL 0/0 both ways for all eight readers and `v_city_status_live` against `v_city_status` (5,533 / 7 / 658 / 1 / 10 / 6 / 387 / 44 rows), the three ordered views in the same order; built in 2.28 s, 1,597,440 bytes; read as `anon` afterwards in 0.25-4.5 ms each, where the same transaction read seven of them live in 0.43-2.80 s; `refresh_page_cache()` 21.9 s whole, the six new copies 7,890 ms of it.
          - Tests: `tests/database/heavy-page-cache.cjs` (new: the same views, columns, grants, options and order; the views on them bound; who reads which copy; a settled day reaches the gate at once and the page at the refresh; re-runnable; after a reinstall the migration refuses and ad4_89 stores the views again and derives the gate's view again; a status naming the hit record twice is refused); `tests/test_the_heavy_page_views_read_stored_rows.py` (new: both installs the same; each order is its view's own; options kept; the migration drops nothing; only pages read the six; the gate reads the live view; the refresh carries the hindsight after the hit history); the gate's and the older page-cache tests follow.
          - **Applied 11 Oct 07:18:11Z** (`apply_migration`; recorded as version `20261011071811`; the call was issued about 04:21Z and returned only then). Read back at 07:18:47Z in one REPEATABLE READ snapshot: each wrapper reads its stored copy; EXCEPT ALL 0/0 both ways against its live view for all six (`v_prediction_hindsight` 5,570 rows, `v_edge_scaling` 1, `v_calibration` 10, `v_edge_realisation` 6, `v_model_forecast_skill` 387, `v_condition_skill` 45) and `v_city_status` against `v_city_status_live` (658); the options as before (three invoker, `v_city_status` and its live copy `security_invoker=false`); the wrappers' grants unchanged; the invoker copies readable by `anon` and `authenticated`, the other copies and every live view the service role's only; 1,523,712 bytes stored. Read as `anon`: all eight in 68 ms together. Between the apply and this PR's merge the tick's gate reads `v_city_status` over the stored hindsight.
          - **Acceptance (R11):** 0 statement timeouts in the 24 h after it is live.
        - **Night 2, 11 Oct (checked 03:41-03:50Z; `ingest_log`, `cron.job_run_details`, the Actions jobs API, the database's own logs).**
          - **2.B, the first whole night on #360/#361's rounds:** `P2.9_honest_record` ok, 47 cities, `unreached` empty, 7,520 rows; 7 of its 8 requests answered in the first round, the eighth stalled twice and answered in round 4 (199.1 s in). `P2.10_ensemble_record` ok, 47 cities, `unreached` empty, 476 rows; 6 of 8 answered at once, the other 2 in round 3 (165.4 s). Steps 204 s of 600 and 169 s of 360. A later round answered every stalled part. The checkpoint counts whole nights from 11 Oct: 1 of 3.
          - **2.A, night 2: 454,372,499 bytes (433.3 MiB) at 03:41:45Z, under 450 MiB; 21.0 MiB more than night 1 (432,368,787 at 03:37:55Z on 10 Oct).** All 21 reclaims since 02:40Z succeeded. The growth cannot be split by table: night 1 recorded only the total. The largest table is now `trades_observed`, 42.3 MiB (24 MB heap, 18 MB indexes, 74,094 rows, 43,897 of them still without a hash, held since 10 Oct 00:36Z); measured before the reclaim, as the archive logs it, it was 75 MB against 59 MB the night before. Every table's size is now saved (`data/eval/storage/table_sizes_2026-10-11T0346Z.json`, 97 relations), so night 3 can split the growth. At this pace night 3 would cross the line; whether it does is not measured until then.
          - **2.E, R11: the acceptance failed. 133 statement timeouts in the 24 h to 21:45Z on 10 Oct** (target 0), 08:00-18:26Z, none since. Every one is a browser read through PostgREST; the gateway logs show Hassan's own page loads (`arbdesk4-flame.vercel.app`, 500 after about 12 s). They come in 31 bursts, a page's reads failing together: `v_city_status` 28, `v_prediction_hindsight` 20, `v_data_freshness` 18, `v_prediction_hindsight_summary` 13, `v_city_volume` 11, and 15 other views 1-6 each. Timed alone as `anon` with every column computed (03:50Z, the database quiet): `v_edge_scaling` 5,149 ms (one row), `v_strategy_board` 3,054, `v_city_volume` 2,365 (the global bar, every page), `v_model_forecast_skill` 1,633, `v_prediction_hindsight` 1,577, `v_city_stats` 1,477, `v_current_prediction` 964, and eight more at 507-861 ms; `v_data_freshness` 507 ms against 2.E's 55 ms. The Predictive page asks about a dozen of these at once, about 16 s of work, and on this instance several pass the 8 s limit. The cause is page reads computed live, not one slow query; the fix, 2.E part 2, serves the heaviest from stored rows as 2.E did for the masthead.
        - **Night 3, 12 Oct (checked 08:24-08:30Z, five hours after the 03:40Z trigger; `ingest_log`, `cron.job_run_details`, the Actions jobs API, the database's own logs).**
          - **2.B, the second whole night:** `P2.9_honest_record` ok, 47 cities, `unreached` empty; 6 of its 8 requests answered in the first round, the other 2 in round 3 (168.5 s in). `P2.10_ensemble_record` ok, 47 cities, `unreached` empty, 8 of 8 in the first round. Steps 181 s of 600 (02:45:08-02:48:09Z) and 7 s of 360 (02:48:09-02:48:16Z); the archive job 12 min 17 s (run 38196415290). `P2.9_station_mos` ok at 05:05:20Z, 8 of 8 in the first round. The first nightly hourly append (#375): 7,814 hours added (46 cities, 4 Oct 11:00Z - 11 Oct 23:00Z; the file 516,096 -> 523,910 rows), 4,206 identical, 124 differ, 264 off the grid (Lucknow's :30 hours); against df64ed3's blob no committed row is missing or rewritten, no key is doubled, Lucknow unchanged (10,752 rows). **The 124 are a finding: Open-Meteo now serves different day-before values for hours it served on 5 Oct** (the file's extension, eb56643). Asked again through pg_net (12 Oct ~08:33Z, the same request, 1-5 Oct) and compared hour by hour: Milan and Munich 15 hours each, 3 Oct 15:00Z - 4 Oct 05:00Z; Paris all 94 of its overlapping hours, 1-4 Oct; no other city. Temperature moved by up to 1.0 C (Milan), 2.5 (Munich) and 1.4 (Paris), mean -0.44 C for Paris; Paris's daily maxima by 0.1-0.3 C. Paris's coordinates are the same in every mirrored cities file since 1 Oct. Cause not measured (a revision of the archived runs behind best_match is consistent with it, not shown). The record keeps the first answer, as designed (`append_hourly`), and the market definitions match the live tables (423 markets, 4,653 bands dated 4-12 Oct). The checkpoint counts whole nights from 11 Oct: 2 of 3.
          - **2.A, night 3: not measured after the reclaims.** The check ran at 08:24Z, not 03:40Z, and by then the database was 484,445,331 bytes (462.0 MiB) with the morning's writes in it, so it cannot be set against the 450 MiB line, which is read after the night's reclaims. Night 3 does not count toward 2.A's checkpoint; night 4 is read at 03:40Z on 13 Oct. All 29 reclaims from 02:40Z succeeded (02:43-07:15Z). Against night 2's sizes (11 Oct 03:46Z, after its reclaims), 28.6 h later: +30,384,128 bytes (29.0 MiB), of which 28,147,712 in the public relations of at least 64 kB: `trades_observed` +7,577,600, `book_snapshots` +3,940,352, `paper_resolution_evidence` +1,671,168, `mv_prediction_hindsight` +1,433,600 (new, 2.E part 2), `research_captures` +1,056,768, every other relation under 1 MB. Saved: `data/eval/storage/table_sizes_2026-10-12T0825Z.json`.
          - **2.E, R11: the acceptance failed again, 26 statement timeouts in the 24 h after part 2 went live** (11 Oct 07:18:11Z - 12 Oct 07:18:11Z, the postgres log holding the whole window; target 0; 133 in the 24 h to 21:45Z on 10 Oct). All 26 are browser reads through PostgREST answered 500, referer `arbdesk4-flame.vercel.app`, in four spells: 07:29Z (1), 15:32-15:48Z (9), 16:05-16:42Z (6), 20:37-20:38Z (10); none in the 10.7 h from 20:38:10Z. By view: `v_city_volume` 9, `v_data_freshness` 7, `v_checkpoint_scoreboard` 4, `v_prediction_lineup` 3, `v_current_prediction` 1, `bands` with its markets 1, one with no query text logged. None of the six views part 2 stored timed out. Three spells sit beside heavy work: 20:37:21-20:38:09Z inside the 20:36Z tick, whose read of `v_opportunities_live` took 16.4 s (ending 20:38:16Z), followed by a 26.0 s `refresh_page_cache()` called through PostgREST (ending 20:39:46Z); 16:42:35-37Z inside the 16:42Z `refresh_page_cache` (37.9 s); 15:36:35-37Z beside a 13.1 s `refresh_derived()` (ending 15:36:43Z). The others have no slow statement logged beside them. No migration caused them: the day's three applies were at 07:18:11Z, 16:00:04Z and 20:39:56Z. Timed alone as `anon` at 08:27Z (a count over the whole view): `v_checkpoint_scoreboard` 1,837 ms, `v_prediction_lineup` 1,415, `v_current_prediction` 1,201, `v_data_freshness` 520 (55 ms just after 2.E on 9 Oct), `v_city_volume` 123. `refresh_page_cache` ran 48 times in the window, all succeeded, 16.4-104.5 s (median 24.0; the longest at 02:42Z, during the archive). **Next (not built):** the page reads still computed live fail when they meet heavy work; store `v_checkpoint_scoreboard`, `v_prediction_lineup` and `v_current_prediction` as part 2 did, and find why `v_data_freshness` is back to about half a second.
        - **Night 4, 13 Oct (checked 06:49-07:10Z; the 03:50Z routine fired, but the database and GitHub tools were unreachable until about 06:45Z; `ingest_log`, `cron.job_run_details`, the Actions jobs API (run 38337647032), the postgres log, `pg_total_relation_size`).**
          - **2.B, the third whole night: accepted, 3 of 3 (11, 12, 13 Oct).** `P2.9_honest_record` ok, 47 cities, `unreached` empty, 7,520 rows; 6 of its 8 requests answered in the first round, the other 2 stalled in round 2 (78.0 s) and answered in round 3 (168.4 s). `P2.10_ensemble_record` ok, 47 cities, `unreached` empty, 332 rows added; the same pattern (round 2 at 75.5 s nothing, round 3 at 165.9 s both). Steps 182 s of 600 (02:45:40-02:48:42Z) and 171 s of 360 (02:48:42-02:51:33Z). `P2.9_station_mos` ok at 05:04:09Z, 8 of 8 in the first round. The stalls fell on the same block both times (karachi..madrid, 11 cities), and each was answered by a later round. The archive job ran 16 min 6 s and ended red for a different reason (next item).
          - **The archive job's two red steps were #396's, not 2.B's.** `derived_day_review` (#396, merged 12 Oct 23:39Z) was not yet in the database: it was not applied when #396 merged (the session's follow-up stopped there), the first attempt came at about 03:51Z when the database tool was unreachable, and `apply_migration` then timed out four times from 06:49 to 07:05Z without creating anything (`to_regclass` null, no session left behind); read-only queries worked throughout. So the mirror logged `derived_day_review FAILED 404` and exited 1 after exporting every other table (the commit 6045e4f carries 75 files, the first `live_capture` mirror among them), and `day_review.py` crashed on the same 404 (`crash:day_review.py`, 02:52:04Z) having written nothing. **To do: apply `20261013020000_why_each_day_hit_or_missed.sql` before 14 Oct 02:36Z**, or both steps go red again.
          - **2.A, night 4: not measured after the reclaims** (read at 06:53Z, not 03:40Z): 498,715,795 bytes (475.6 MiB), with the morning's writes in it, above the 450 MiB line. All 89 cron runs from 02:30Z to 06:50Z succeeded, the 28 reclaims among them, `ad4_reclaim_live_capture` (03:05Z VACUUM) included. Against 12 Oct 08:25Z (22.5 h earlier, also a morning read): +14,270,464 bytes, of which +13,246,464 in the public relations of at least 64 kB: `live_capture` +8,118,272 (new to the list; below 64 kB on 12 Oct), `s10_shadow_checkpoints` +729,088, `resolution_verdicts` +581,632, `variant_shadow_checkpoints` +548,864 (wxrd-v2's rows from 22:36Z), `prediction_checkpoints` +491,520; `book_snapshots` -1,261,568 and `trades_observed` -851,968. Saved: `data/eval/storage/table_sizes_2026-10-13T0653Z.json`. Two nights now read late; the 450 MiB line is not shown held or broken after the reclaims.
          - **WP3, `live_capture` after 22 h** (first rows 12 Oct 08:36Z; `hourly2`, `models1`, `models2` from 15:36Z): 8,118,272 bytes in all (heap 4,210,688). Rows and payload bytes by kind: `models2` 5,373 (590 kB), `hourly2` 4,538 (450 kB), `models1` 4,251 (467 kB), `hourly` 3,405 (338 kB), `report` 2,015 (385 kB), `books` 23 (1,398 kB), `focus_book` 44 (21 kB). Rows a tick from 16:00Z, mean (min-max): `report` 73 (69-77), `hourly` 48 (47-68), `hourly2` 49 (47-71), `models1` 105 (47-321), `models2` 104 (47-327), `books` 1. The 03:05Z VACUUM succeeded.
          - **WP3, the first mirror of `live_capture`** (`data/mirror/live_capture/live_capture-start-to-2026-10-13.csv.gz`, 17,052 rows, 1,006,679 bytes): `live_reader.py --from 2026-10-12 --to 2026-10-14` ran without error in 15.5 s: 1,750 rows (875 arrival, 875 rule), 94 events, dates 12 and 13 Oct, 123 columns, 56 filled on every row. Empty on every row: the label columns (`label_unit`, `station_max_c`, `station_max_unit`, `station_in_winner`, `winner`, `winner_lo`, `winner_hi`), as the live reader carries no outcomes. Least filled otherwise: `gust_now_kt` 4.7%, `rmax6_c` 11.1%, `ceiling_now_ft` 44.7%, `t_0600_c` 44.8%, `mkt_mean_d6h` 57.3% (the record began 08:36Z, so six-hour market means need six hours of books).
          - **2.E, R11: 71 statement timeouts from 12 Oct 07:18:11Z to 13 Oct 07:00Z** (the postgres log; the previous count was 26 in the 24 h before it). By hour: 07Z 3, 08Z 5, 11Z 1, 12Z 8, 13Z 4, 15Z 6, 16Z 11, 17Z 21, 20Z 6, 21Z 3, 22Z 2, 13 Oct 06Z 1. Not split by view here: the timeout lines carry no query text in this log query. R11 stays open.
        - **R47 fixed: the training table names its sources and rebuilds from exactly them (this PR; Hassan, 10 Oct: "yes do r47").** Nothing live changes.
          - Every build records the git blob id of each file it reads (`common.read_csv`) or lists (the station report files, which decide which events are eligible), and `table_meta.json` carries them as `sources`. `python tools/wxpredict/build_table.py --recorded` takes exactly those blobs from git into a scratch tree, rebuilds there, and fails unless the content's sha256 and the files read are the recorded ones. A plain build still reads the files as they are now; a changed result is a new recording.
          - **The current recording's sources** are those of #314's `770c987`, where it was written. Built on that commit's tree (`git archive`): content sha256 `d03b73e8...` and every recorded count equal. The 58 files it read or listed (50 station report files, 3 market history, 3 forecast record, `station_daily`, the 5 Oct cities file) each equal git's own blob id at `770c987`. The summary gains only `sources`.
          - **Proof:** `--recorded` from this branch, the blobs taken from git: sha256 `d03b73e8...`, 684,990 rows, the same 58 files, exit 0, 520 s. CI does not run it (a shallow checkout lacks old blobs, and it takes minutes); the tests cover each part.
          - Tests: `tests/test_wxpredict_sources.py` (new: the blob id is `git hash-object`'s; reads are recorded only during a recording build; every source path follows the root and comes back; a blob whose bytes are not its id is refused; `--recorded` passes only with the same content and the same files; the recording names its sources, one cities file, a report file per city at least). Python 3,811 passed, 9 skipped; database contracts 38 PASS.
          - **Held, not done: the width for the 10 western cities** (Hassan, 10 Oct: "turn on widt for west too"). Measured before changing anything (`fact_station_width_score`, their 100 markets, 29 Sep - 8 Oct): log-loss gain +0.0321 per market, 90% date-clustered [-0.0529, +0.1191]; Brier +0.0239 [+0.0004, +0.0461]. By date, log loss gained +0.180 a market on 29 Sep - 3 Oct and lost 0.116 on 4-8 Oct. The other cities gained on every one of their 11 dates. The switch's own rule is a lower bound above 0, which their log loss does not meet, so the change waits on Hassan's confirmation with these numbers.
        - **WXPredict build, phase 2.3 step 1: one module computes every feature (this PR; nothing live changes).** Phase 2's live steps still wait on wave 2's checkpoints (2.A's third night under 450 MiB, 2.B's three clean nights); this step is code only.
          - `tools/wxpredict/features.py` holds, moved verbatim from `build_table.py`, every function that computes a feature and the constants that say what a row may know (`REPORT_LAG_S`, `PUBLISH_H`, `SNAPSHOT_S`, `MARKET_MAX_AGE_S`, ...). It opens no file and imports no network module. `build_table.py` keeps its loaders of the committed sources, the writer and the coverage counts, and imports the rest under their old names. `build_event` is split into `event_context` (the day, the label, the two climatologies) and `decision_row` (one decision), so the live reader (2.3 step 2) can build a single instant's row with the same code.
          - **Proof, by full builds (about 8 minutes each):** on today's sources the split and the code it replaces build the same table, the whole summary equal (670,686 rows, content sha256 `806abad7...`) and the gzip files byte-identical (sha256 `bd16da92...`). On the merge commit's sources (`33d90d6`) both give `3b3ae105...`. On the sources the table was recorded from (`770c987`, below) the split gives the recorded `d03b73e8...`, the whole summary equal.
          - **Found on the way (R47): the recorded table does not rebuild from the repository, and never has on `main`.** `table_meta.json` was written at #314's branch commit `770c987` (6 Oct 08:03Z). The branch then merged `main` (`25a9e32`, 08:14Z), taking the 02:50Z mirror's `best_match_daily.csv.gz` and `models_daily.csv.gz`, and the summary was not rebuilt: from `33d90d6`'s own sources the same code builds `3b3ae105...` (the daily-forecast columns filled on 64-128 more rows; every other count equal). Since then the inputs moved twice more: the nightly mirror extends those two files (256-384 more rows filled with 6 Oct's cities), and Zhengzhou's retirement on 8 Oct took it out of `common.active_cities()`, which reads the newest mirror of `public.cities`: 48 cities -> 47, 684,990 rows -> 670,686. Proposed fix in R47; not made here.
          - Tests: `tests/test_wxpredict_features.py` (new: the builder's names are the module's own objects and it defines none of them again; the module imports no network module and calls no file reader; one decision built alone equals the whole event's row); the 41 table tests pass unchanged. Python 3,804 passed, 9 skipped; database contracts 38 PASS.
        - **10 Oct evening, checked on the live runs (this PR): the width prices, the backfill fills the gap, every new trade carries its transaction.** Read from `ingest_log`, `band_probabilities`, `trades_observed` and the Actions jobs API; the API asked again at 20:42Z.
          - **#366 merged** as `474ab4c` (10 Oct ~19:06Z), CI green on its head, the migration already live.
          - **The transaction hash, first tick on the new code (19:36Z):** P0.4 `ok`, 2,177 new of 4,377 fetched, 20.7 s, 0 errors. All 2,177 carry `transaction_hash`, none empty. No hashed row repeats another's five columns and hash. 10 groups (21 rows) share the five columns, each row with its own hash: 11 trades the old key would have merged in that hour. No hashed row repeats the five columns of a row held without a hash, so the changeover stored nothing twice. After the backfill (below) the same holds over 18,519 hashed rows; the 96,836 un-hashed rows are unchanged.
          - **The backfill's first run (20:36Z intraday, `P0.4_trade_backfill`):** `ok`, `first_run` (60 h), 94 of 94 markets, 17,095 read, 14,182 new, 0 errors, 0 capped, 0 pending, 58.1 s of its 300 s. **The 47 markets first seen 10 Oct 03:20:56Z now hold 8,584 trades up to an hour after first sight** (1,648 before + 6,936 from the backfill; all 47 have rows). Asked again, the API serves 8,600 for them, whole, each with its own hash; 8,576 by the old five columns. **The 16 not held are each the hashed twin of a trade held without a hash** with the same five columns (16 groups): the changeover's documented cost (`20261010190000`), which ends once the un-hashed rows are archived. Every other trade the API serves for the cohort is held.
          - **The intraday job with the backfill:** 204 s (4 billed), the backfill step 59 s; the five runs before took 2 min 49 s to 4 min 35 s (run times). `MEASURED_MINUTES["pipeline_intraday.yml"]` stays 4.1 until a day of runs is measured; later runs read 13 h (47 markets), not 60.
          - **Done (11 Oct, after its day): `P0.4_trade_backfill` joins the watchdog** (`20261011160000_the_trade_backfill_joins_the_watchdog.sql`). Its four runs to 11 Oct 14:39Z were all `ok`; the intraday jobs carrying them took 186-234 s, 4 billed minutes each. It is in `clock_expected_jobs` (pipeline_intraday.yml, within 45 minutes) and `job_sla` (every 6 hours). `job_sla.switch_key` names the Workflows-page switch a job follows when it is not its own: the backfill follows `P0.4_trade_history`, so a switched-off P0.4 no longer shows it overdue. `v_job_last_ok`'s other 64 rows proved unchanged live (one REPEATABLE READ snapshot, `EXCEPT ALL` both ways, 0/0, rolled back) before it was written; `tests/database/job-sla.cjs` checks the follower in auto, off and manual.
          - **The width, first run with the switch on (20:36Z, `probability_engine` ok, 847 rows):** lead 0, 495 rows, none priced with the width (as built: day-ahead only). Lead 1, 352 rows over 32 cities: **242 rows (22 cities) priced with it**, every one with `sigma_c` = `station_width_c` and `+station-width:2026-10-10:d2f5af0bbf` in its version label, mean sigma 0.927 C (the 14:36Z baseline served 1.457 at lead 1). **The other 110 rows (10 cities: austin, chicago, dallas, denver, houston, los_angeles, mexico_city, panama_city, san_francisco, seattle) keep the engine's width**, mean 1.667. Not a fault: the nightly correction (10 Oct 04:59:00Z) was made before those cities' local midnight, so its row for 11 Oct is lead 2, and the engine applies a width only to a row whose own lead is within `max_lead_days` 1 (`_station_width_for`, "the width follows the centre actually served"). The forward score did include them, as lead-1 prices: on 100 markets (29 Sep - 8 Oct) their mean log-loss gain is +0.0321 and Brier +0.0239, against +0.1380 and +0.0404 on the other 407; no interval computed for either group. Whether they price with it too is put to Hassan.
        - **R46 part 2: separate transactions are no longer merged (this PR; Hassan, 10 Oct: "yes fix dedupe too and proceed").** The dedupe key (`trade_dedupe_key`: condition, second, price, size, wallet) merged 107 trades for the 10 sampled events of 1-4 Oct. They fall in 53 groups that share that key, and every trade in a group has its own `transactionHash`. Migration `20261010190000_a_trade_is_known_by_its_transaction.sql`:
          - adds `trades_observed.transaction_hash`, and the key `trade_tx_key` (the five columns and the hash), unique where a hash is present (`ad4_uq_trade_tx_key`);
          - keeps the old key, unique where none is (`ad4_uq_trade_dedupe_untx`), so a print without a hash is turned away exactly as before;
          - drops the full five-column hash index, which would still merge them.
          - **The changeover:** `insert_trade_prints` skips a print with a hash when a row without one already holds its five columns. Without that, the ingest's 1 h overlap and the backfill would store the held prints a second time. The lookup reads a partial index on plain columns (`ad4_ix_trades_untx_print`), so it does not depend on the planner inlining a function. Until the un-hashed rows are archived (about a day), a second transaction sharing one of their keys is still merged, as before.
          - **Order:** the migration can go first; the old ingest sends no hash and is served by the old key. The archive's export gains `transaction_hash` in this PR, so this PR merges only once the migration is live. The DROP INDEX means the Supabase tool cannot apply it; Hassan runs it in the SQL editor.
          - **Live (Hassan ran it in the SQL editor, 10 Oct ~18:52Z):** `transaction_hash` exists. `ad4_uq_trade_tx_key`, `ad4_uq_trade_dedupe_untx` and `ad4_ix_trades_untx_print` exist, and `ad4_uq_trade_dedupe_hash` is gone. `insert_trade_prints` and `trade_tx_key` match the file byte for byte once the editor's CR line endings are removed (md5 `7223daa4`, `e2dd338d`). Execute is held by postgres and service_role only. 96,836 rows held, none with a hash yet.
          - **The retained n8n P0.4 (its Run button on the Workflows page) also sends the hash** (Codex on #366, P1): the template's `Map trades to bands` and the deployed workflow `SA3nGidtSpXOrz9g` were updated and published (active version `731390cb`, 10 Oct 18:54Z). Before that, a manual run would have stored separate transactions under the old key.
          - **The install files re-run over separate transactions** (Codex on #366, P2): `sql/ad4_53_trade_dedupe_plain.sql` and `sql/ad4_trade_dedupe_hash.sql` build their full five-column indexes only while `transaction_hash` does not exist. `tests/database/trade-tx-key.cjs` case 7 installs both, inserts two transactions sharing the five columns, and re-runs both files.
          - `scripts/ingest_trades.py` sends each trade's `transactionHash`; `sql/ad4_trade_dedupe_hash.sql` carries the install form; `tests/database/trade-tx-key.cjs` holds it (two transactions go in apart, the same one is turned away with scale, zone and batch duplicates, a print without a hash as before, the changeover guard, re-runnable, service role only, and a connection whose first plan was anon's still inserts).
        - **R46 fixed: the trades before discovery are backfilled; wave A's A.4, A.5 and A.7 closed (this PR; Hassan, 10 Oct: "yes fix and close, proceed").**
          - **Cause, measured:** of the 2,506 trades never stored for the sampled events of 1-4 Oct, 2,484 (99.1%) were traded before `markets.first_seen_at`. P0.2 discovery (n8n) adds the next day's markets at 03:20Z: all 94 markets first seen 9-10 Oct came then, 47 a day. The venue lists them about a day earlier. The hourly ingest (`scripts/ingest_trades.py`) reads every open market from one mark, the newest trade stored less 1 h, so the trades from before discovery were never asked for. For the 47 markets first seen 10 Oct 03:20Z, the API serves 8,600 trades up to an hour after discovery; the database held 1,648.
          - **Fix:** `ingest_trades.py --backfill`, a new step in `pipeline_intraday.yml` (02:36, 08:36, 14:36, 20:36Z). For each market first seen in the last 13 h, it reads every trade up to an hour after first sight, using the API's `end`; a window over the 10,000-offset cap is read in halves. Inserts go through the same `insert_trade_prints`, so duplicates are turned away. 13 h puts each 03:20Z discovery inside two runs (08:36Z and 14:36Z), so one failed run is made good by the next. Until one backfill has finished `ok`, each run reads 60 h. A run cut short by its 300 s budget, or failing on a market, logs those markets as `pending`; the next run reads them first, even once they are outside its window, for up to 7 days after first sight (Codex on #365). The backfill obeys the Workflows page's P0.4 switch, as the hourly run does (Codex on #365). The tick is untouched. A dry run of the read for all 94 markets took 94 requests, 58.9 s and 17,095 trades (at most 696 for one market), with no window at the cap. Job `P0.4_trade_backfill`; it joins `clock_expected_jobs` once it has run for a day, as the convention is. Its minutes are measured on the first real runs.
          - **Not fixed, named in R46:** 22 trades at 0.999 placed 35-52 h after first sight, after the market left `open_bands`; they come after the outcome is known. 107 trades merged by the dedupe key: separate transactions (distinct `transactionHash`) that share condition, second, price, size and wallet. Keeping them needs the hash in the key, a schema change on `trades_observed`; that is for Hassan to schedule.
          - **Wave A closed:** A.4 (trim the forecast ingest's waiting), A.5 (intraday every 12 h) and A.7 (measure October's minutes) each existed only to save billed minutes, and since 9 Oct the repository is public and its standard runners are not billed. The budget constants stay as the guard against a runaway schedule.
        - **WXPredict build, phase 2.4: a past volume series exists (this PR, 10 Oct; measured only, nothing live changes).** Phase 2's live steps wait on wave 2's checkpoints (2.A's third night under 450 MiB, 2.B's three clean nights). 2.4 is a read-only measurement, so it runs now. `tools/wxpredict/trade_history.py` asked Polymarket's data API for every trade of 108 settled events, 10 a month by a fixed seed, 30 Dec 2025 - 7 Oct 2026: 246,108 trades, 416 requests, 620 s. Each bucket's summed sizes were compared with Gamma's lifetime `volume`. 863 of the 1,036 checkable buckets match exactly (agreement between two of the venue's figures, not proof that every trade came back; Codex on #364). 56 (March) have no Gamma volume. 173 differ (median ratio 0.991; 62 of them above 1, so Gamma is not exact either; net 0.91% of volume short). The API filters by `start`/`end`, so its 10,000-offset cap can be worked around; no sampled event reached it. Full write-up: `docs/WXPREDICT.md`, Phase 2.4; output `data/eval/wxpredict/trade_history_probe.json`; tests `tests/test_wxpredict_trade_history.py`. Per the plan, the series enters the table only in a later version, with its own leak test. A full backfill is about 24.6 million trades and about 16 h of requests, scaled from the sample (not measured).
          - **Found on the way (R46): the hourly trade capture holds 16.6% fewer rows than the API's trades.** For the 10 sampled events of 1-4 Oct, which traded entirely inside the archive's unbroken span, the API serves 15,726 trades and we hold 13,113 rows: 2,613 short. 2,506 (15.9%) are in neither `data/archive/trades` nor the database; 107 more were merged by the dedupe key. In minutes 10-19 of the hour 27% are never stored; in every other ten minutes 8-14%. Every stored trade is still served. Readers of `trades_observed` (the paper fill simulator, the day-volume figures) see fewer trades than happened. Cause not measured; not fixed here.
        - **WXPredict build, Wave 2.F, R28 closed with option 1 (this PR; Hassan, 10 Oct: "OPTION 1 FOR R28").** The day-ahead hit and miss record (`v_city_hit_history`, one call per settled day, the last pricing before local midnight) stays as it is. Beside it, in Predictive's "Hit and miss, day by day", a new panel scores the selected city's checkpoint calls against the market at the same moment, from `v_checkpoint_scoreboard` (first calls only, graded in `fact_checkpoint_outcome`), with every city's table behind a toggle (`web/components/CheckpointScoreboard.tsx`, `web/lib/predictive.ts` `checkpointScores`, `scoreboardShort`).
          - **A correction to 9 Oct's note.** The checkpoint calls were not unshown: their hit rates, claimed confidence and market hit rates per moment have been in "Was it right?" since 4 Oct (#298, via `v_prediction_hindsight`). What no page showed was the scoreboard's proper scores: Brier and log loss against the book on the same days, and against a uniform guess.
          - **What it shows, every city, read as anon 10 Oct:** 4,131 first calls, 24 Sep - 10 Oct. On the days the book priced every bucket, the market scored a lower Brier than the engine at all six checkpoints (engine / market, days): evening before 0.7593 / 0.6489 (590), morning 0.7981 / 0.6081 (549), noon 0.7162 / 0.4975 (561), 2 h before peak 0.7589 / 0.5329 (570), 1 h before 0.6928 / 0.4513 (568), an hour after 0.4238 / 0.1419 (564). Over all its days the engine's Brier (0.4155-0.7862) is below the uniform guess's 0.9091 at every checkpoint. No interval: the view holds means, not the paired daily differences an interval needs.
          - **The read:** the whole view once (294 rows: 48 cities and the total, six checkpoints; it grows with cities, not days). Timed as anon on 10 Oct: 3,095 ms the first read, 488-940 ms after; the browser roles stop at 8 s. Each checkpoint's 48 city rows summed to its total (checked live); the panel names any checkpoint where they do not.
          - **Tests:** `web/tests/predictive.test.cjs` (the day's order, numeric read from text, no market score where no common day, a short read named); `web/tests/render/predictive-popup.render.cjs` (not in CI, PASS) renders it between the day-ahead summary and the day table, Tokyo's row exact and red where the market scored lower, every city's behind its toggle.
        - **P3.9 part 3, the width around the corrected centre is turned on (this PR; Hassan, 10 Oct: "YES TURN ON WIDT").** Migration `20261010170000_the_station_width_prices.sql` sets `settings.station_width_pricing.enabled` true once (a row carrying `enabled_at` is left alone, so a re-run never turns it back on), keeps `max_lead_days` 1 and the seed's reason, and writes who, when and why into the row. The switch's own rule held: `P3.9_width_score` 10 Oct 05:03Z (`ingest_log`), 29 Sep - 9 Oct, 11 dates, 507 markets, verdict ready, log-loss gain +0.1171 per city-day, 90% [0.0749, 0.156]; Brier +0.0372 [0.0262, 0.048]; CRPS +0.0411 C [0.0322, 0.05]; top bucket 41.4% against 40.6% served; 80% coverage 78.7% against 88.8% served; mean width 1.0058 C stored against 1.5282 C served. For this width only it reverses the build's D4 (5 Oct, no interim engine patch). **Not live yet:** the Supabase tool timed out after 60 s on the write twice (an UPDATE, then the migration) and changed nothing (read back: `enabled` false, `updated_at` 27 Sep; no session or lock was holding the table), so Hassan runs it in the SQL editor. After that, the first pricing run is checked for `+station-width:` in `priced_from` and `station_width:` in its reasons. `tests/database/station-width.cjs` holds the migration.
        - **A city's day in one popup, and the Live weather page without its event feed ([#362](https://github.com/hassansab00/arbdesk4/pull/362), merged as `4da1506` 10 Oct; Hassan, 10 Oct: "once i click on a card for the cities, i want a popup to show all details about the predictions for that particular city, including the predicted max temp of the day, and a temp ensemble, and all usable data that can help me decide on the trade, includes the accuracy of the city based on our historical data"; "remove the Event feed from the live weather section").** Clicking a Predictive card opens `web/components/CityPopup.tsx` (Escape, Close or the backdrop close it):
          - **the call:** the platform's pick and the market's, the predicted maximum (the centre the ladder was integrated on, ± its sd, the raw public input and the path that priced it), the best trade, when it was priced; the city's status with every reason;
          - **the station today:** the maximum so far, the usual peak hour for the month (`derived_weather_peak`), the public forecasts and their spread, the desk model, the seven models' span;
          - **the temperature ensemble:** ECMWF IFS (51 members) and GFS (31), asked of Open-Meteo by the browser when the popup opens (it answers `access-control-allow-origin: *`), each member's maximum over the city's own day as the nightly record computes it (`web/lib/ensemble.ts`, a port of `ensemble_record.daily_rows`, pinned to the same numbers on the same fixture in both languages): median, mean, sd, 10-90 and 25-75 ranges, the run;
          - **every bucket:** the platform's probability beside each ensemble's share of members the venue would settle there (whole degree, half away from zero, the ladder's half-open edges; floored at the station's maximum so far), the YES and NO prices and edges, what is tradeable;
          - **the record:** the day-ahead record from `v_city_hit_summary` (pick against market, the predicted maximum's miss), the record at every moment over 30 days, each public model's accuracy for the city (`v_prediction_scorecard_all`), and the last settled days.
          - Reads: everything but the peak hour and the ensemble is what the page already read (no third `v_prediction_ladder` reader). Timed as anon for one city on 10 Oct: `derived_weather_peak` 1 ms, `v_city_hit_summary` 17 ms, `v_prediction_scorecard_all` 184 ms, `v_city_hit_history` 15 ms. The ensemble members are raw model output at the grid point, not corrected to the station, and say so.
          - The Live weather page's right-hand event feed is gone; the realtime subscription still refreshes the cards and the band-cross borders, and the global rail still lists the events.
          - Tests: `web/tests/ensemble.test.cjs` (member maxima, percentiles, the city's day across zones, bucket shares in C and F, the floor, the request); `tests/test_ensemble_record.py` pins the same fixture's numbers from `daily_rows`; `web/tests/render/predictive-popup.render.cjs` (not in CI) builds the app on fake rows, answers the ensemble with five members of known maxima, opens Tokyo's card and checks the pick, the predicted maximum, the peak, both ensembles, every bucket's shares (25 C: platform 33%, each ensemble 40%) and the record, and that Escape closes it.
        - **WXPredict build, wave F.2-F.5 ([#327](https://github.com/hassansab00/arbdesk4/pull/327), merged as `7adb8ca` 7 Oct after its migration was live): one selection for Predictive, a measured daily status, the record on each card, the focus against all** (Hassan, 6 Oct). Hassan applied the migration in the SQL editor on 7 Oct. Read as anon at 08:02Z, with the page's own column lists: `v_city_status` 672 rows (48 cities x 2 days x 7 moments; tomorrow day-ahead 33 candidate, 14 watch, 1 unavailable), `city_status_rules` 1, `focus_set_universes` 1 (48 cities, sha `b0250963...`), `v_prediction_hindsight` 4,311 rows with `prob_on_winner` on every one, the summary 7. Production deployed `7adb8ca` (READY).
          - The Watch rule was measured on 19,227 pre-cutoff city-days by a rule fixed beforehand (`tools/focus/status_conditions.py`): the seven models' lead-1 span of 4.8 C or more is adopted (25.2% against 33.4%, -8.2 pp [-10.0, -5.9]); cloud near half cover, pressure change and wind change are tested and not adopted.
          - `v_city_status` (migration `20261006180000`) with the append-only `city_status_rules` row `status-v1`; read live for 7 Oct, day-ahead: 35 candidate, 12 watch, 1 unavailable.
          - All active cities · Seasonal Focus 10 · Custom selection, and the moment, drive every panel; totals come from the visible rows and are checked against the database's own total (equal at all seven moments on 6 Oct).
          - Cards show the status, the 30-day record at the moment (hit rate with N, calibration gap, temperature error, market against model) and the inputs' freshness. "Was it right?" compares the focus with the 48 cities active on 6 Oct (frozen in `focus_set_universes`) and with the other 38, over 8 Oct - 30 Nov, as `docs/FOCUS_PREREG.md` fixes.
          - `v_prediction_hindsight` gains `prob_on_winner`; its other columns proven unchanged (4,122 rows, `EXCEPT ALL` 0 and 0). Status and membership reach no price (`tests/test_city_status.py`).
          - Found while checking, not acted on: `derived_weather_peak` has no measured peak for helsinki in Nov-Jan, moscow and warsaw in Dec-Jan, amsterdam in Jan and istanbul in Feb, so those city-days have no pre- or post-peak checkpoint (tick.py's rule). Helsinki's November is inside the focus window: its pre- and post-peak rows will be missing there; day-ahead, morning and noon are unaffected.
        - **S10's late hour, checked on every city (7 Oct).** Hassan asked why only Madrid was to be checked.
          - Every active city's peak-relative checkpoints in every month (567 city-months with a measured peak, `derived_weather_peak`) fall at 9:00-18:xx local. Only madrid's post-peak in April-October reaches 18:00, the hour #325 added.
          - Since the late hour was registered (6 Oct 21:43Z to 7 Oct 07:36Z), every city-day that reached a morning, noon, pre-peak or post-peak checkpoint got S10 decisions in that tick. 72 of the 85 checkpoints carry them; the other 13 came due in the same tick as a sibling of the same city-day (10 at the same local time, e.g. pre-peak at 12:00 is noon; 3 within the hour), and the tick decides once per city-day, on the sibling, for every strategy alike. The 10 `no_ladder` rows per S10 strategy are all `d1_eve` (the evening before, at 18:36 local), which S10 never prices.
          - All 2,811 `s10_shadow_checkpoints` rows since 29 Sep used the scheduled local hour as the model hour, even when the tick ran up to 67 minutes late. Madrid's first 18:00 decision is today's post-peak, about 16:36Z.
        - **The honest station model no longer dies with Open-Meteo (this PR).** On 7 Oct the step was killed at 5 min 12 s, eight cities' current-run requests having read-timed out at 60 s, and nothing was written; on 6 Oct four timed out and it ended 5 s inside its 5 minutes. `station_mos.py` never set the request deadline `honest_record` has had since 28 Sep. It now stops asking 210 s after it starts (`FETCH_SECONDS`), writes what arrived (status partial), and a city left out prices on P3.9, as houston and shenzhen did on 6 Oct. The rest of the run took 14.8 s locally on the mirror's rows, so 90 s are left of the step's 300. Two tests; removing the deadline or raising it past the step each fails one.
        - **WXPredict build, wave 2.A (#321): storage measured; the archive cycle alone cannot reach the checkpoint (`docs/WXPREDICT_BUILD.md` section 3.8, D9).**
          - 602,647,699 bytes (574.7 MiB) at 6 Oct 13:37Z; the gap to 450 MiB is 124.7 MiB; about 5 MiB a day of growth (readings 30 Sep - 6 Oct).
          - The project is on Supabase's Free plan; Supabase's docs put a Free project in read-only mode above 500 MB. It still accepts writes; why is not measured.
          - Cuts with every reader's window met (`decisions` to 2 days, `weather_forecast_models` to 7, `band_probabilities` to 18): 30.0 MB. With four more that change a reader (correlation history, model forecasts, old closing books, forecasts to 14 days): 85.6 MB.
          - Recommended to Hassan: the Pro plan ($25 a month, 8 GB). Nothing changed live.
        - **WXPredict build, F.7 (this PR): the momentum trigger, measured first, is not adopted** (Hassan, 6 Oct: "the market movement where the likely winner starts climbing rapidly"; `docs/F7_MOMENTUM_2026-10-07.md`).
          - `tools/f7/momentum_study.py`: rules committed before the first run (`2cd1f58`, 08:21Z 7 Oct); 7,957 events before 1 Sep; output `data/eval/f7/momentum_2026-10-07.json`, the same bytes twice.
          - All twelve rules lose after the spread and the fee, -0.60 to -3.66 cents a share, and so does the favourite with no condition (-2.50 before the peak, -0.98 during). Adding the forecasts' agreement or the forecast's own bucket raises the hit rate and the price with it.
          - Not built. `tests/test_f7_momentum.py` pins the result, its report and its cutoff; CI does not re-run the 32 s study (Rule 7).
        - **WXPredict build, phase 2.1 (#320): up to a 0.10 spread, the record's `p` is the book's midpoint; over 0.10 it stays open.**
          - On hours where `p` did not move and the spread is at most 0.10, the archived books' mid matches it at the 90th percentile exactly: 54,415 pairs, 98.6% within 0.01.
          - The bid and the ask reach 0.015 at the 90th percentile, and the tick's last trade 0.99.
          - Spreads over 0.10 (271 pairs, 0.5%) miss the 0.01 tolerance: 90th percentile 0.02.
          - The venue's display rule (the last trade) does not explain them: on the 25 with an archived trade print before `p`, the last trade is within 0.01 on 5 and the mid on 15.
          - The live reader (2.2) reads the mid for every bucket, with the spread stored; 2.3 reports the wide buckets on their own.
          - Re-runnable: `tools/wxpredict/what_is_p.py`, committed files only.
        - **Taken (Hassan, 5 Oct: "stop rerunning test on main after merge"):** `tests.yml` and `web.yml` no longer run on pushes to main, only on pull requests and by hand. The PR's run is the check, and the squash lands the same tree. Pinned by `test_ci_does_not_run_again_on_main_after_a_merge`. The first lever applies from this session on; intraday's cadence is unchanged.
    - **The wrapper's first scheduled night (5 Oct, `ingest_log`):** pass 1 logged 04:46:36Z `partial`, with 3 archive chunks unreached and Milan's current run missing. Pass 2 logged 04:46:54Z `ok`: 150 archive rows and Milan's current run (21 rows). The archive was incomplete, so its continuation carried Milan.
    - **A missed current run retried on its own (audit P3, 5 Oct, this PR; Hassan: "fix the nightly run and retry gap").**
      - **The gap:** a missed current run is not `incomplete`, so a night whose archive was complete stopped after one pass and stayed green. Since 4 Oct nothing else fetches a current run, so a missed city stays on the night before's.
      - **How often** (`ingest_log`, 1-5 Oct): 10 of the 13 passes that asked for every city's current run missed 1-4 cities.
        - 3 of those had a complete archive: the 04:4x runs of 1, 3 and 4 Oct, with 4, 4 and 1 cities missed.
        - Those 9 cities still had a run from 03:44-03:50Z the same night, from the old chain (`weather_forecast_models`). On 4 Oct that was Madrid at 03:50Z.
        - On 5 Oct the first pass left the archive incomplete, so the archive's continuation carried the retry.
      - **The fix:** when the archive's passes end, by whatever rule, the wrapper asks again for the current runs of only the cities still missing.
        - Up to 2 current-only passes (`FORECAST_ARCHIVE=0`: no archive window, no coverage reads), with a 2-minute soft deadline and a 5-minute timeout.
        - None is started after 26 minutes.
        - Their results never enter the archive's verdict; a crash still fails the step.
      - **What is left is named:** the ingest's row is `partial` and lists each city still missing with the newest run it holds (`current_snapshot_of`, one 10 s read per city). The step prints a `::warning::` naming them. It does not go red: the archive's verdict is unchanged, and the next night asks again.
    - **The model inputs' freshness, tracked apart from the main forecast's (audit P3's last sentence, 5 Oct, the PR after #311; Hassan: "do the freshness tracking too").**
      - **Two clocks** (measured 5 Oct):
        - The main forecast (`weather_forecasts`) is fetched every 3.00 h for all 48 cities: 768 runs in 48 h, the largest gap 3.00 h. Each call records its age (`forecast_issued_at`).
        - The seven models' current run is fetched once a night. From 28 Sep to 5 Oct every city got one each night, with all 7 models, and the cities' newest runs were at most 0.94 h apart.
      - **The gap:** the model inputs reach pricing through `derived_corrected_forecast` (and the MOS blend that reads it). That row is stamped when the fit combined them (`computed_at`, which the engine's 36 h check reads). The fit takes each model's newest run whatever its age, so a city combined from the night before's run looked fresh. `v_data_freshness` judges each table by its newest row.
      - **Recorded:** `scripts/station_correction.py` writes `inputs_oldest_run_at` and `inputs_newest_run_at` on each corrected row, from the runs the combination used. The fit of 6 Oct is the first. Earlier rows are not backfilled: they read `not_recorded`.
      - **Judged per city:** `v_city_forecast_inputs` (`20261005110000_the_model_inputs_have_their_own_freshness.sql`).
        - **Main forecast:** the one the engine picks for today. Stale past 8 h (the freshness spec's).
        - **Model inputs:** the newest current run and its model count. Stale past 36 h (the spec's). `behind` when it is more than 6 h older than the newest any city has, meaning a missed nightly fetch (6 times the measured spread). `partial` when it holds fewer than the 7 models the ingest asks for: under 4 the correction combines nothing (review of #312).
        - **Today's and tomorrow's corrected rows:** `earlier_run` when an input was more than 6 h older than the newest run at the fit.
        - **Access:** ages and counts only. It is the owner's view (as `v_city_observation_health`), read as `anon`; `weather_forecast_models` and `derived_corrected_forecast` stay closed to `anon`.
      - **Shown:** on `/live`, under the observation panel (`CityForecastInputs`).
      - **Dry run on production** (rolled back, 08:2xZ): 48 cities; main forecasts 1.42 h old at most; model inputs 3.55–3.62 h old, 7 models each; every city fresh on both clocks. The corrected rows were judged on a reconstruction made for the dry run only (each model's newest run before the fit), and all read `current`. About 150 ms a read as `anon`.
      - **Not changed:** what prices. The engine's check still reads `computed_at`. Gating on the inputs' age would change served prices, which is Hassan's decision.
    - tests.yml runs pytest and the database contracts side by side. Every test still runs. On two cores locally the pair took 174 s. The first run on GitHub (this PR, 4 Oct) took 170 s and billed 3 minutes, where the median was 274 s billed 5.
    - /paper-trades states the cycle as the clock's (:36, every six hours); it said :15 every four hours.
  - **Budget:** `SCHEDULED_MINUTE_BUDGET` 2,850 and `MEASURED_MINUTES` from the runs above. pipeline_daily is set at 38 until its new shape is measured (29.0 plus the slowest first forecast link, 799 s, less the 276 s step it replaces). The scheduled projection is 2,835 (about 2,750 on the means), leaving 150-250 a month for CI. `SCHEDULED_RUN_BUDGET` is 1,000 (964 runs).
  - **Not verified yet:** the merged daily run's length, the new intraday cycles, the day-ahead call's age on real pricings, and CI's billing over many runs (one run measured). Re-measure after a week.
  - **CI decides whether the total holds.** 150-250 minutes covers roughly 50-80 test runs a month at 3 billed each. September's build used 749. Next levers if CI runs hot: intraday every 8 hours (-120 a month; the decisions freshness limit would move to 9 h), or fewer pushes per PR.
- **The floor and the label read the settlement feed (4 Oct, [#297](https://github.com/hassansab00/arbdesk4/pull/297); found while checking the external improvement plan of 4 Oct).**
  - **Cause.** From 5 Sep the US cities carry NWS five-minute readings (whole °C) beside the routine reports the venue settles on (source `IEM`). Two maxima took the warmer, all-source value.
  - **Floor.** `v_city_running_max` and the stored `live_weather.running_max_c` took the all-source value. On 24 Sep - 2 Oct, 19 of 450 US checkpoint calls put the floor above the winning bucket (houston 1 Oct: floor 33 °C, winner 88-90 °F, probability on it 0.0006).
    - Fixed by `20261004120000_the_floor_is_what_the_venue_reads.sql`, applied live as `20261004075821`.
    - The function body's md5 equals the file.
    - Old columns were identical in the proof; `running_max_c` moved on 6 cities, every one with settlement readings.
    - After applying: 45 of 48 rows `settlement_feed`, view = stored on all 48, anon 48/48.
    - `probability_engine.measured_floor` prefers `settlement_max_today_c` as a second lock.
    - **Follow-up (#297's review, after it merged; applied live as `the_basis_is_the_feeds`, proof in one REPEATABLE READ snapshot).**
      - `running_max_basis` now counts the settlement readings when the maximum is theirs. Los Angeles, San Francisco and Seattle had 1 IEM reading against 17-19 in all and read `series`; they now read `floor_only`.
      - `stored_max_below_latest` flags only a reading the maximum is built from: a settlement reading received at least 15 minutes ago (pg_cron runs every 10), or, on a day without one, a station reading. It had flagged 8 cities: 3 for an NWS reading, and 5 for a model value, a leftover from P2.7. The 15-minute case came from a second review round on #299.
      - After applying, as anon: the basis equals the view on 48 of 48 cities, and 0 are flagged.
    - **First tick, 08:36Z:** `git:18244ddcfb69`, ok, 6 checkpoints, all non-US.
    - **The US floors on priced calls (checked 21:50Z):** 49 same-day US calls, 12:00-21:36Z, in all 11 cities. Every one had a settlement (IEM) maximum at decision time, and its floor equals it, 49 of 49; none above it. In 23 another feed read warmer and did not move the floor.
  - **Label.** `derived_city_day_features.max_c`, which every model trains on, took the all-source value. Fixed by `20261004130000_the_label_is_what_the_venue_reads.sql`, applied live as `20261004080628` after a REPEATABLE READ proof (only `max_c` and its four derived terms moved, 180 US rows, never raised).
    - The cached rows from 2 Sep were recomputed while the readings were still held. The record, md5-checked before and after, is `data/repairs/2026-10-04-settlement-max`.
    - 152 settled US city-days were lowered: mean 0.559 °C, at most 2.11 °C.
    - On 30 Sep - 2 Oct the US label differed from the settlement on 22 of 36 city-days; it now differs on 0.
    - station_mos and station_correction use it from their next run; the 5 Oct weather fit is the first on it.
    - S10's file (rd1 and rd3) keeps 111 old labels of 22,484. It is not refitted during rd3's forward test; the dated note is in `docs/CHALLENGER_C_PREREG.md`.
  - **The morning reading, fixed 4 Oct (this PR, applied live as `one_morning_reading`).**
    - `v_city_day_features` chose it among same-hour ties arbitrarily. 253 of 402 US city-days and 431 of 1,220 others had tied readings with different temperatures.
    - Now: the settlement feed first, then nearest 08:00 by the minute, then the earlier.
    - Proof: the 17 other columns were identical on 1,658 city-days.
    - The cache from 2 Sep was recomputed, md5-checked before and after (`data/repairs/2026-10-04-morning-reading`): only morning columns moved, on 722 rows. `morning_temp_c` moved by 1.23 °C on average in the US and 1.61 °C elsewhere.
    - Days before 2 Sep keep their old pick (raw readings no longer held). The 5 Oct weekly fit is the first on these features.
  - **Seen, not changed:** `v_city_climb_profile_live` takes hourly maxima over every source.
- **External improvement plan of 4 Oct: reviewed in `docs/EXTERNAL_PLAN_REVIEW_2026-10-04.md`.** It aligns with fec-v1 on every principle.
  - **P0.1, this PR.** One call per checkpoint.
    - Cause: the tick's 75-minute window overlaps the next tick, and `engine_version` is the commit, which the nightly bots change.
    - Size: 81 second captures out of 2,498 settled calls; 19 named another bucket.
    - Fix: `v_checkpoint_calls.first_call`, which keeps every row. The scoreboard, hindsight and summary count first calls only, and the tick no longer writes a checkpoint any version holds.
    - Applied live as `one_call_per_checkpoint` after a REPEATABLE READ proof: old columns identical, exactly those 81 rows left the panel.
    - Read as anon afterwards: 2,417 calls, no duplicates.
    - After the merge ([#298](https://github.com/hassansab00/arbdesk4/pull/298), 08:42Z), checked 21:50Z: 160 calls written to 21:36Z, 160 distinct city, date and checkpoint. None twice.
  - **P0.2, this PR.** The selector names what it picks and gives the selected moment's own record. Each row shows its scheduled local time and its capture time. Pending is never shown as "miss".
  - **P0.3, this PR.** The 1 Oct `weather_forecast_models` 401 was PGRST303, per the gateway log. A write refused that way gets one retry; any other 401 still fails at once.
  - **P1.1 (4 Oct, this PR):** the component diagnosis is in `docs/P11_INTRADAY_DIAGNOSIS_2026-10-04.md` (`tools/p11_intraday_ablation.py`).
    - The replay reproduces all 1,649 served ladders to within 0.000046 a bucket, on 27 Sep - 3 Oct (7 dates, about 290 matched city-days per checkpoint).
    - The floor helps at every checkpoint.
    - Switching at local midnight to the same-day centre and width hurts every pre-peak checkpoint, by 0.110-0.297 log loss (90% date-clustered intervals exclude 0). Most of that is the width: about 26% narrower than the day-ahead, on a centre that is no better. Lead 0 gets neither P3.9 nor the MOS blend.
    - Candidate, not served: the day-ahead centre and width plus the checkpoint floor. It needs pre-registration and a forward shadow test.
    - **Pre-registered and in shadow (this PR, 4 Oct).**
      - The rule: `docs/P11_DA_FLOOR_PREREG.md`, written before any forward row. It compares with the served first call on fec-v1 scores and requires at least 20 dates. The first look is about 25 Oct. Acceptance is a proposal to Hassan, never a switch.
      - The capture: `scripts/variant_shadow.py`, run inside the hourly tick after S10's shadow. It writes `da_floor:v1` beside each same-day call into `variant_shadow_checkpoints` (append-only, service role, mirrored nightly). Each row carries the inputs the ladder was built from.
      - **Held to the research definition:** on the 1,644 P1.1 rows with a day-ahead call, its ladder equals `tools/p11_intraday_ablation.py`'s `da_floor` to the served rounding (at most 5.0e-7).
      - **Held to the graded call:** live, on all 186 graded city-days of 30 Sep - 3 Oct, its lookup returns `v_city_hit_history`'s pricing row (same time and width; the centre equal to the view's 0.01 °C rounding).
      - Bounded: it stops 6 s before the tick's budget, counts every skip by reason and never raises.
      - **Live ([#303](https://github.com/hassansab00/arbdesk4/pull/303), merged 4 Oct 16:22Z).** Its review moved the capture after the engine's decisions, with one bounded write, and made a lost row turn the tick to attention. The table is live as migration `20261004162148`, applied statement by statement through `execute_sql` after `apply_migration` timed out four times with nothing applied. Read back: 22 columns, 10 constraints, 2 triggers, RLS on, service role only.
      - **First tick, 16:36Z (`git:0eea54c818c8`):** status ok, 20 calls written, 13 of them same-day. 13 shadow rows written, 0 skipped, in 1.35 s; the tick took 29.7 s. Every row's floor equals its served call's; the top bucket agrees on 8 of 13. Atlanta's stored ladder recomputed from its stored inputs exactly (largest difference 0.0).
      - **To 21:36Z (checked 21:50Z):** 6 ticks, every one ok. 57 shadow rows for the 57 same-day engine calls, tick by tick (13, 9, 12, 11, 8, 4), none skipped and none twice. Atlanta's 21:36Z post-peak row again recomputed exactly (largest difference 0.0).
    - S10 rd1 is better than both from noon on.
    - **A second candidate, `sd_corr` (5 Oct, this PR; Hassan: "go with option 2, build the same day candidate").**
      - **What it is:** the engine's own station-corrected path kept on the day itself. The centre and the station width are those live at the checkpoint, cut by the served floor. Nothing new is fitted.
      - **Why:** the audit of 4 Oct, checked on the live database. On 350 settled city-days (27 Sep - 4 Oct), the same-day morning centre missed the high by 0.97 °C against 0.84 the evening before, and 13.7% of morning calls missed by more than two widths.
      - **Design replay** (`docs/SD_CORR_REPLAY_2026-10-05.md`, `tools/sd_corrected_replay.py`): P1.1's rows of 28 Sep - 3 Oct, with the corrected rows that were live, read from the mirror's nightly snapshots and frozen into `data/eval/sd_corr`. Six dates, 1,343 rows.
        - Better than served at every checkpoint (+0.044 to +0.481 log loss, every 90% interval above 0).
        - Better than `da_floor` before the peak (+0.090 to +0.203); pooled +0.119 [+0.083, +0.156].
        - Most of it is the station width: on these rows it is well calibrated, with 69.8% within one width and 3.6% beyond two.
        - The market is still ahead at every checkpoint.
      - **Pre-registered** (`docs/SD_CORR_PREREG.md`) before any forward row. The first look is at 20 scored dates, and it is compared with both the served ladder and `da_floor`.
      - **The capture (#309, merged `c6d35a1`):** `scripts/variant_shadow.py` writes `sd_corr:v1` beside `da_floor:v1`, in its own insert after `da_floor`'s, so a refused `sd_corr` row never costs `da_floor` its rows.
        - It reads the corrected row and its max age, two bounded reads, whatever the pricing switches say.
        - Its losses count separately and turn the tick to attention. Its registered exclusions do not.
        - `variant_shadow_checkpoints` names each variant's own inputs and none of the other's (`20261005090000_the_same_day_corrected_candidate.sql`).
        - The contract reads `sd_corr`'s own centre, width and provenance, and every earlier row is unchanged.
        - The registry holds `sd_corr:v1` blind from its first row.
        - **Held to the research definition:** on P1.1's rows it gives the same verdict as the replay on all 1,644 rows with a day-ahead call, and the same ladder on the 1,343 it scores (at most 5.0e-7).
      - **Live (5 Oct):**
        - **Migration:** applied 07:29Z as `20261005072938` with `execute_sql`, after a dry run that was rolled back. The file text ran as one literal, and its md5 `7497babb…` was checked in the transaction.
        - **The contract:** in one REPEATABLE READ snapshot, it returned all 5,288 earlier rows unchanged (EXCEPT ALL 0/0 both ways).
        - **Registry:** event 52, shadow and blind.
        - **As `anon`:** the lineup reads 4,375 rows; the contract and the table are refused.
        - **First tick, 07:36Z (`git:c6d35a1851bf`):** `da_floor:v1` 13 written and `sd_corr:v1` 13 written, 0 skipped, status `ok`, 1.8 s for both variants.
          - On all 13 `sd_corr` rows, the centre, width, both fit versions and `computed_at` equal their `derived_corrected_forecast` row: lead 0, 7 sources, 2.57 h old.
          - The floor equals the served call's, and q equals `da_floor`'s. The buckets are `da_floor`'s.
          - The engine recomputes every ladder exactly: 0 difference over 143 buckets.
          - `anon` sees the 13 rows blind, with no outcome.
        - **Next:** counts only, until 20 target dates are scored (about 26 Oct).
  - **P1.3:** done (rd3 in forward shadow).
  - **P1.2, P1.4:** aligned, no change.
  - **P2.1:** not started (it needs depth, or a stated fill assumption; checkpoints store the top of book only).
  - **P2.2 part 1 ([#304](https://github.com/hassansab00/arbdesk4/pull/304), merged 4 Oct 17:27Z):** one prediction contract and a version registry, read-only. `docs/P22_PREDICTION_CONTRACT.md` maps each of the plan's 13 fields to its source.
    - `v_prediction_contract`: every recorded call (the engine's served checkpoints, S10 rd1 and rd3, `da_floor`) in one shape. Fields: family, artifact and code version, role, station, target date, as-of, input provenance, raw forecast, priced centre, uncertainty, ladder, top, fallback state.
    - The engine's checkpoint now keeps the two fields it dropped: `priced_from` (the full label naming the station-correction, MOS and width versions) and `raw_forecast_c`.
    - `model_registry` (append-only events; states captured / fitted / shadow / eligible / served / retired, per horizon, with evidence and a rollback target) and `v_model_registry`. Seeded with 9 rows, each measured on 4 Oct. One is a find: the P3.4 forecast post-processing promoted itself by its own gate on 3 Oct, for 1 cell (1 city, lead 4).
    - **Decided (Hassan, 4 Oct: "keep nightly automatic"):** the nightly fits keep serving the morning after, bounded by Rule 11 and their own gates. That covers the P3.9 station correction, the P2.9 MOS blend and the P3.4 post-processing gate. Everything else (a new model, an S10 version, a variant, switching on a fitted map) moves only on a pre-registered result and a recorded decision.
    - **Live, 4 Oct 17:23-17:26Z, before the merge:** applied statement by statement through `execute_sql` (the `do` block and multi-statement batches timed out at the tool with nothing applied, so the triggers ran as their two statements) and recorded as migration `20261004172657`. Read back:
      - 9 registry rows, each byte-identical to the file's seed (md5 per row);
      - 2 triggers and RLS on;
      - `v_prediction_contract` 4,742 rows, equal to its three tables, none without a station (every one `cities_now`, as expected before the tick records it);
      - `anon` refused (42501); the service role reads 4,742 and 9.
    - Its review's last finding (the decision text would not reach a registry seeded earlier) did not apply: nothing had been seeded live.
    - **First tick on it, 17:36Z (`git:461377be047e`):** status ok, 10 calls. All 10 carry `priced_from`, `raw_forecast_c` and `station`, and each station equals the city's ICAO; the contract reads them as `recorded`. London's evening-before label names its corrections in full (`station_correction:station-correction:2026-10-04:da319e41d6+station-mos:2026-10-04:0656cd4985:open_meteo_forecast:…`). The 9 same-day calls name only the forecast run, because lead 0 gets neither correction (P1.1). All 9 `da_floor` rows carry the served call's station.
  - **P2.2 part 2 ([#305](https://github.com/hassansab00/arbdesk4/pull/305), merged 4 Oct 18:08Z):** /predictive shows main, S10 and the challengers apart, and the learning status in the plan's words (`docs/P22_PREDICTION_CONTRACT.md`, part 2).
    - Two owner-rights views read as `anon`: `v_learning_status` and `v_prediction_lineup` (the calls from 7 target dates ago on, one row per predictor and checkpoint, the venue's winner once settled). The page offers tomorrow too, the evening-before call's date (review of #305). Part 1's two views run as owner so the page views can read them, and stay the service role's.
    - The engine counts once per checkpoint, its first capture. Live before applying, its 2,010 graded calls equal `v_checkpoint_calls`' 2,010 first calls (EXCEPT ALL 0 both ways).
    - **Blinded versions show no past call.** rd3 and `da_floor:v1` are under pre-registered tests that report no score before their first look, so the registry gains `blind`. Their calls show only while the city's own day runs (its local date, not UTC's: the review of #305), never with a winner, and are never tallied. Live before applying (17:47Z): rd3 withheld on 61 of 61 calls for 3 Oct and 75 of 194 for 4 Oct; 45 of those 75 are in cities whose 4 Oct had ended unbanked, which the UTC rule would have shown.
    - Found: part 1's seed missed S10's first file, `rd1:2026-09-25:389620c0d9` (656 shadow rows, 27-30 Sep). It is appended as retired.
    - The panel reads one date and checkpoint at a time: at most 144 rows live, against 4,197 in the window.
    - **Its review, two findings, both fixed before merge:**
      - A blinded call's day is over on the city's own clock, not UTC's. At 17:47Z, 45 rd3 calls were in cities whose 4 Oct had ended, and the UTC rule would have shown them.
      - The page offers tomorrow, the evening-before call's date (31 such calls for 5 Oct at 17:59Z).
    - **Live, 18:06-18:07Z:** applied statement by statement and recorded as migration `20261004180811`. Read back:
      - 12 registry rows;
      - part 1's views now run with owner rights, and `anon` is refused them (42501);
      - as `anon`, `v_learning_status` has 10 rows and `v_prediction_lineup` 4,234 (at most 144 per date and checkpoint, 31 for tomorrow), with 0 blinded rows carrying an outcome and 0 withheld rows carrying a call;
      - its 2,034 graded engine calls equal `v_checkpoint_calls`' first calls, `EXCEPT ALL` 0 both ways in one REPEATABLE READ snapshot.

      Production deploy of 45a0a8a: Ready.
  - **P2.2 part 3 ([#306](https://github.com/hassansab00/arbdesk4/pull/306), merged 4 Oct 21:30Z):** decisions name their call, and no refit serves unrecorded (`docs/P22_PREDICTION_CONTRACT.md`, part 3).
    - **Found live:** every S10 decision with a checkpoint (1,833) named the engine's call, though S10 decides on its own ladder.
      - `decisions.prediction_id` and `prediction_source` now name the call each decision acted on.
      - The tick reads S10's rows back and acts on the stored ladder: 30 S10 decisions (25 Sep - 1 Oct) had acted on a recomputed ladder no row holds.
    - `v_decision_prediction` resolves all 33,497 decisions (live dry run):
      - `s10_winner`: 1,470 same tick, 30 not recorded, 344 no call;
      - `s11_ladder`: 1,844 by checkpoint, 78 no call;
      - s1-s9: on the old signal path.
    - `record_model_versions()` (pg_cron hourly at :50, no Actions minutes) records when each nightly version serves, from what the engine priced: every price's label names the correction, MOS and width versions behind it. A version is served while priced in the last 36 h and not superseded, and retired once superseded or unpriced. The newest unpriced fit is recorded as fitted, with the reason. The nightly refits stay automatic (Hassan, 4 Oct); they are no longer silent.
      - Live dry run, 19:30Z: the correction `da319e41d6` served (priced 1,574 times), MOS `0656cd4985` served (1,541), the width `d8fd4f2746` shadow (switch off, never priced); a second run appended 0.
      - The review of #306 found the function reading proxies for serving four times: the coefficient tables, the dependent switches, the forward rows' concurrency, and the horizon. Reading the price labels answers all four. A label names no lead, so the nightly versions' horizon is "as priced", with the switch's lead setting in the evidence.
      - The review's fifth round found two more gaps, both now fixed. A version whose switch is turned off is now retired at the next run, not 36 h later. The MOS blend and the width are now retired with the correction when it is off. On the page, two retirements written in one run now break their tie on `event_id`, which is appended to `v_learning_status`.
      - The sixth round: versions retiring in one run are now written in the order they first priced. An older fit that never priced (each night's width while its switch is off) is now retired once a newer fit supersedes it. `v_learning_status` marks each family's newest retired version and counts the rest, and the page fetches only the standing rows and those, so the 1,000-row cap cannot drop a standing version.
      - The seventh round: a version serves only while it has forward rows younger than its switch's `max_age_hours`, as the engine reads them. A MOS row counts only over a fresh correction row it was made from. Live, both switches set 36 h. Part 1's hand-seeded `W2 per-city width` row is retired once a nightly width version is registered, since those are now recorded one by one; the hourly function leaves every other row registered by hand alone.
    - The decisions archive now keeps every column, `decision_id` and the call included (review of #306).
    - **Live, 21:27-21:30Z:** applied statement by statement through `execute_sql`, recorded as migration `20261004213013`. Three rolled-back dry runs came first (19:30Z, 20:26Z, 20:52Z). Read back:
      - the two `decisions` columns (uuid, text) and both constraints, validated;
      - `record_model_versions()`: its body's md5 equals the file's. The first run appended 3 and retired 1:
        - the correction `da319e41d6` served (priced 1,926 times, 08:36-20:36Z);
        - MOS `0656cd4985` served (1,893);
        - the width `d8fd4f2746` shadow (its switch is off);
        - part 1's `W2 per-city width` retired.
      - pg_cron job 133 at :50; its 21:50Z run succeeded in 2 s and appended nothing;
      - both views' normalized definitions (`pg_get_viewdef`) equal the file's in PGlite;
      - `v_learning_status`: its old columns equal before and after, `EXCEPT ALL` 0 both ways in one REPEATABLE READ snapshot;
      - as `anon`: `v_learning_status` reads 13 rows, and the page's filter returns all 13. `anon` is refused `v_decision_prediction`, `decisions` and the function (42501);
      - links:
        - `s10_winner`: same tick 1,488, not recorded 30, no call 344;
        - `s11_ladder`: checkpoint 1,862, no call 78.
    - **First tick on it, 21:36Z (ed9ab95):** status ok, S10 `unrecorded` 0.
      - 30 decisions name their call, and every one is found in `v_prediction_contract`: 18 engine checkpoints and 12 S10 rows (rd1 `f5372ebb05`).
      - The 6 S10 decisions without a ladder name none.
      - The contract's `prediction_id` is text: join on `prediction_id::text`.
      - Production deploy of ed9ab95: Ready.
    - **P2.2 is complete.** Open beside it: the replay could match S10 by `prediction_id`.

**State on 28 Sep (read this before the checklist; every number is from the live database that day).**
- **No trading edge yet.** The engine's published ladders against the market on the same settled rows (24-27 Sep, `fact_checkpoint_outcome`, 3-4 dates): log loss worse at every checkpoint (morning 1.846 vs 1.097, one hour after the peak 1.180 vs 0.245); top-pick hit rate worse at every checkpoint (morning 0.321 vs 0.500, after the peak 0.642 vs 0.884). The day-ahead record (`derived_hit_summary`, 359 C days): market 0.451, live engine 0.338, tournament champion 0.292; gain vs market -0.254 [-0.406, 0.052]. Calibration (P3.6) is not the fix on its own: its fit made the held-out dates worse. **(Corrected 29 Sep, audit repair 3. The market figures first written here, log loss 1.140 and 0.652, hit rate 0.464 and 0.653, read the stored market columns, which the 98 rows banked 25 Sep 11:14Z-26 Sep 05:15Z scored before `book_mark()`: 5 market hits stored where the fixed rule gives 86. The figures above are the same 548 rows (target dates 24-27 Sep, banked before 28 Sep 12:00Z, market ladder whole) with the market scored by `book_mark()`, as `v_checkpoint_outcome` serves them.)**
- **The engine cannot trade yet, by design.** Belief = market + w x (model - market) (P5.3, approved 27 Sep) with w at its prior 0 until a scope has 20 settled days, a positive lower bound on its gain, and `strategy_learning` is switched on. With w = 0 the engine believes the market's own prices, so every decision so far is NONE (504 of 504 overnight 27-28 Sep).
- **Paper results.** Old shadow ledgers since 24 Sep: s1 -$175.59 (35 closed, 3 won), s3 -$48.71 (22, 7), s4 +$26.51 (27, 21); every desk ever: 154 closed, 42 won, -$727.55. Engine ledgers: no trades.
- **No real-money path exists or is planned now.** `paper_worker` reads public market data only and never submits an exchange order; Hassan (28 Sep): real trades in the platform are for later.
- **Storage.** 688.1 MB, 137.6% of the tier (28 Sep); P1.6's 450 MB is not met.
- **Statuses in this file were refreshed 28 Sep** where a live job log or the files on main prove them; rows still saying "PR open" (P2.7, P3.5, P3.7, P4.3, P6.5) were not re-verified. **Re-verified 5 Oct against GitHub: all five were merged (#117, #129, #130, #138, #141), and the rows say so.**


**Audit of 29 Sep (Hassan's external audit; every claim re-checked against the code, the Actions logs and the live database before acting).** All seven findings hold. The model trails the market at every checkpoint on hit rate and log loss. `v_checkpoint_calls`, first decided row per city-day, whole ladders priced, 24-28 Sep (4-5 dates) - model vs market: d1_eve 31.0% vs 40.0% (n 100), morning 30.1% vs 47.3% (93), noon 38.0% vs 62.0% (100), prepeak_1h 43.7% vs 68.0% (103), postpeak_1h 63.1% vs 89.3% (103). S10's post-peak 76% is 38 of 50 on 27-28 Sep; on the same 50 city-days the market hit 47. The repairs, in order (Hassan approved the order on 29 Sep, after the answer to the audit: "merge then proceed"):

| # | Repair | Status |
|---|---|---|
| 1 | Paper exits: a Decimal met a float on every Fahrenheit position; all 13 intraday runs 27 Sep 20:36Z-29 Sep 20:36Z failed in that step (run list and job logs; traceback of run 36627478517 read), `paper_exits` logged nothing after 25 Sep 12:38Z (`ingest_log`) | done, verified on the 30 Sep 00:36Z run (36651115043, on `d0319ea`, which carries #279): the "Paper exit policies" step concluded success, the first since 27 Sep 20:36Z; `paper_exits` logged ok at 00:37:51Z, "considered every position", 0 exits queued, 0 errors, skipped 11 (7 resolved, 4 lost and held to settlement), its first row since 25 Sep 12:38Z. 16 positions were open in the 11 auto-exit accounts then (9 open at 00:47Z + the 7 settled at 00:38:48Z, 0 entered since), 3 of them in Fahrenheit cities - the kind that crashed every run before - and none raised. The log counted 11 of the 16: a position held inside the policy's thresholds, or whose sell preview did not fill, or with a pending exit, no band or no cost basis, was counted nowhere. Follow-up (30 Sep): each of those now has a skipped reason and the log says `positions`, so positions = queued + skipped + errors |
| 2 | Failures visible: `run_health_watchdog()` counts only `status = 'error'` rows; 0 in 48 h while 19 production runs failed (Actions run list 27 Sep 21:44Z-29 Sep 21:44Z: intraday 12, tick 5, archive 1, weather model 1). Compare dispatched against arrived; log uncaught crashes; report partial/attention per job | built, applied live as `20260929225258`: `clock_expected_jobs` (37 rows: each workflow's jobs, window = its timeout + 15 min; the slowest arrival 21-29 Sep was 44.3 min for a 105-min window), `v_run_arrivals`, the watchdog's `missed_runs_24h` and `not_ok_24h`, and `common._log_crash` (an uncaught exception logs `crash:<script>`). Over the 7 days before it went live the view's query flagged exactly the known failures and nothing else: paper_exits 19 of 19 intraday runs, P0.4 5 (four 401s, the no-steps tick), tick 1, weather_model 1, P2.9_honest_record 1, engine_replay and P3.9_width_score on 27 Sep (the failed daily run), P2.10_ensemble_record 27-28 Sep (its first row is 29 Sep). Minutes after going live it flagged the 22:36Z tick's trade step: a seventh 401 (run 36640525351). `edge_engine` now logs a run with nothing to price. The live function equals the repo's (md5 of the body); anon reads neither the table, the view nor the function. First scheduled watchdog with it, 30 Sep 03:58Z: attention, "10 dispatched run(s) never logged their job: P0.4_trade_history x5, paper_exits x5" - the 24 hours' real failures (five intraday runs before repair 1, five ticks whose trade step died on a 401); before this it said 0 failed jobs. Done |
| 3 | The scores we judge by: correct the 98 stored checkpoint market scores (beside the originals, nothing deleted); /predictive's forward table and hit/miss error columns show the raw input `forecast_max_c` (the 257 settled days with a recorded centre, 23-28 Sep: raw MAE 1.117 C vs priced centre 1.051 C; 71 differ by 1 C or more), not the priced `centre_c` | part 1 (stored scores) built and applied live as `20260929232247`: `fact_checkpoint_outcome_market_fix` holds the 91 rows (of the 98 banked before `book_mark()`, 26 Sep 16:38:33Z) whose stored market columns differ from the rescoring - the originals untouched (996 rows; 5 stored market hits in the 98) - and `v_checkpoint_outcome` serves them (86 hits in the 98) and matches `v_checkpoint_calls` on all 996 rows (0 differ). The table's comments point a direct reader to the view. The 28 Sep headline above is corrected on the same 548 rows it read. Readers checked: `strategy_learn` and `belief` read only the winner columns, the web reads `v_checkpoint_calls`. Part 2 (/predictive shows the priced centre) built and applied live as `20260929234616` (the statement equals the file, md5): `v_city_hit_history(_live)` append `centre_c` (the call's own pricing run) and `centre_error_c`; `mv_city_hit_history` rebuilt with them; `v_city_hit_summary` appends `centre_days`, `centre_mae_c`, `centre_bias_c`; `v_prediction_hindsight`'s day-ahead rows take the priced centre as its checkpoint rows did. Proved before applying, one snapshot: the 30 old columns EXCEPT ALL the new definition's, 0 rows both ways (657 each), the summary's 22 likewise; after applying, the page's 30 columns, the hindsight's other columns and checkpoint rows (1,653) and the summary's 22 hash exactly as before. As anon: 657 rows, 257 with a centre (from 23 Sep); the page cache refreshes (1,436 ms). On those 257 days the raw input missed by 1.117 C (bias +0.012), the priced centre by 1.051 C (bias +0.258); 71 differ by 1 C or more. The page: forward table and record show the priced centre, the raw forecast in its own labelled column, and "not recorded" where no centre exists. Found while doing part 2, measured, not changed: the edge engine's `far_from_forecast` gate measures from `forecast_max_c - bias_applied_c`, not the priced centre. On the settled YES edge rows of 23-29 Sep (the venue's winner, 279 city-days), anchoring it on `centre_c` would put the winner more than 4 bands away on 37 rows against 24 now: better days ahead (18 to 12) and worse on the same day (6 to 25), where the trajectory's centre is the centre of a ladder cut at the day's observed floor and sat below that floor on 35 of the 55 same-day rows where the two anchors differ (by 3.877 C on average). The ladder's peak, `greatest(centre_c, observed_floor_c)`, gives 12 and 6 but lets 118 more losing rows through (of 23,189). The gate is Hassan's (`tradeability_yes`, origin hassan), so the anchor waits for his call |
| 4 | `market_anchor.fit` picks the pooled w and gates it on the same days (Rule 11); every scope has 2-5 of 20 days, learning is off, no decision used w > 0. Forward-only selection before any scope reaches 20 days | built: the scope's gate walks forward. On each settled day with 20 earlier days, the w those days alone choose is scored on the day against w = 0; a scope moves only when, over at least 20 such days, the day-block bootstrap lower 90% bound of that gain is above 0 and the latest 10 of them gain too (`RECENT_DAYS`, a prior recorded in every table). So no scope moves before 40 settled days. The w it moves toward is still the best over every day before the fit, one 0.05 step a night. Simulated (`tools/market_anchor_gate_sim.py`, fixed seeds, old in-sample verdict rebuilt beside the new one): no information, 60 days: old 0 of 100 passed, new 0; an edge for 20 days then none for 10 (the audit's case): old 60 of 60, and the chosen w lost on the last 10 days in all 60; new 0; an edge for 40 days then none for 12: old 60 of 60 (lost on the last 12 in all 60), new 0; a stable edge for 45 days: 30 of 30 both; for 39 days: old 10 of 10, new 0. The docstrings of `market_anchor` and `strategy_learn` and the P5.3 notes here and in the plan said the pooled fit was out of sample; they now say what it does. The first nightly fit after the merge (`P5.8_strategy_learn`, logged 04:58Z and 04:59Z on 28 and 29 Sep) is the first under it; learning stays off |
| 5 | `v_signal_mark` has no `fired_at`; `_earned_weights` gets HTTP 400 every run, swallowed, logged ok. Weights are not applied, so no sizing harm | built, applied live as `20260930072613` (the statement equals the file, md5 `322d415b`): `v_signal_mark` appends `fired_at` as its last column, from `fact_signal_outcome` (equal to `signals.fired_at` on every row). Proved before applying, one statement: the 9 old columns EXCEPT ALL the new definition's, 0 rows both ways (4,892 each); after: the same 4,892 marks, `v_strategy_board` hashes as before (16 rows), service role only. `signal_engine`: a failed weights read still keeps every strategy at full weight, and now turns the run 'attention' with `earned_weights_error` in its detail (the 00:38Z run logged ok with the 400 swallowed). First intraday run reading the column: 08:36Z **Checked on the 08:36Z run, 30 Sep:** `signal_engine` ok, no `earned_weights_error`, 0 strategies earning; `paper_exits` ok, positions 6 = skipped 6 (3 resolved, 3 sell preview not filled), 0 queued, 0 errors. The edge log for a 400 on `v_signal_mark` was not checked (the log query tool refused the table name). |
| 6 | Labels repaired 29 Sep 07:40-07:50Z after the 05:03Z MOS fit: confirm the 30 Sep MOS refit; refit the S10 file (140 of the 184 raised days are in its labels); rerun P2.9/P7.2 evidence | **done** (the refit in a pipeline is P7.2's, not built; see P7.2). **The MOS refit, confirmed:** `P2.9_station_mos` ran ok at 30 Sep 05:04Z, the first fit on the repaired labels (version `station-mos:2026-09-30:8c0f63208a`, 96 cells, the same hyperparameters chosen, 0 cells at the 0.25 C step cap). Against the 29 Sep fit: inner MAE lead 1 0.9141 to 0.8322 C, lead 2 1.0405 to 0.9571 C; held out (30 days) the blend 0.8181 to 0.8051 and 0.9529 to 0.9328 C, the MOS alone 0.8281 to 0.8165 and 0.9693 to 0.9502 C. The held-out window also moved a day (29 Aug-27 Sep to 30 Aug-28 Sep), so not all of the change is the labels; not measured separately. **S10's file, refitted (30 Sep, `tools/fit_remaining_day.py`)** on `data/replay/inputs_2026-09-26/labels_whole_repaired.json.gz`: the 26 Sep labels with the repair's 561 rows swapped in, 423 of 22,484 rows changed, 140 with a higher `max_c` (README there; checked against the live table). Version `rd1:2026-09-25:389620c0d9` to `rd1:2026-09-25:f5372ebb05`. The same fit on the old labels gave the old version's parameters exactly (hash `389620c0d9`), so the change is the labels: the width factor at 12-15h rose 1.10 to 1.15, 1.15 to 1.20, 1.15 to 1.20, 1.00 to 1.10 (the others unchanged), and the rows with the maximum already set fell at every hour (11h 3,004 to 2,928). `spread_median_c` 1.0633 to 1.0635 comes from the mirror's rows added to `models_daily.csv.gz` since 27 Sep, not the labels. Every S10 shadow row records `model_version`, so the shadow record splits at the change. **P7.2 walk-forward rerun** (`tools/experiments_p72_stage1.py`, same obs, folds and forecast file, repaired labels; the old labels reproduce the recorded 1.804/1.627/1.269/0.678): log loss 09/11/13/15h 1.754/1.558/1.176/0.571, baseline 2.006/1.883/1.637/1.516, gain +0.252 [0.237, 0.265], +0.325 [0.311, 0.340], +0.462 [0.441, 0.487], +0.945 [0.903, 0.982] (was +0.244/+0.318/+0.451/+0.926); hit 32.09/37.01/51.25/79.02%; 80% coverage low/mid/high 09h 83.4/81.3/81.4%, 11h 83.1/82.2/82.4%, 13h 83.3/82.2/83.1%, 15h 80.7/81.0/81.6% - still met everywhere. The baseline's log loss fell too (was 2.048/1.945/1.720/1.604); how much of either change is the 140 raised days themselves was not decomposed. **The venue replay rerun** (`docs/S10_REPLAY_2026-09-30.md`, rows `data/replay/s10_replay_2026-09-30.csv.gz`; only the labels differ from 26 Sep, and the 26 Sep report still reproduces byte for byte): top-1 morning 37.0 to 37.7%, noon 46.8 to 47.0%, prepeak_2h 45.0 to 45.6%, prepeak_1h 51.0 to 51.5%, postpeak_1h 80.1 to 79.8%; log loss 1.534 to 1.528, 1.235 to 1.226, 1.296 to 1.286, 1.128 to 1.122, postpeak 0.599 unchanged. Against the market, same rows: morning -10.2 to -9.1 pts [-14.7, -3.5], still **market better**; prepeak_2h +7.5 [-0.2, +20.6] to +8.5 [+0.6, +20.5], now "model better" by the contract's rule, a marginal result (410 rows, 22 days, the lower bound +0.6); postpeak_1h +14.8 to +15.6 [+11.2, +22.2]. **Other nightly readers of the labels** (the repaired dates are 18 Mar, 18-24 Jun and 25-31 Jul): `station_correction` reads 45 days and `station_width_score` 14, so neither reaches them; `model_promotion` pairs labels with `derived_model_forecast`, whose first `for_date` is 19 Sep (live, 30 Sep); `city_clusters` (365 days) last fitted 28 Sep 04:58Z, before the repair, and refits weekly (due from 5 Oct), and no decision reads it while `strategy_learning` is off (settings, read 30 Sep); `weather_model`'s weekly fit is row 7's crash. **`city_clusters` refitted on the repaired labels (checked 5 Oct 08:56Z, query C-3):** `city-clusters:2026-10-05:f03c8043e8`, as_of 5 Oct, n 359, fitted 04:57Z by the nightly loop; the 28 Sep fit (n 358) was the last before the repair. No decision reads it while `strategy_learning` is off. |
| 7 | Found while checking: the weekly weather-model refit crashed 28 Sep (`weather_model.py:405`, last model 21 Sep); the service key got 401 six times on 29 Sep (four in the tick's trade step, unrecorded), and a seventh at 22:36Z (`ingest_trades.switched_on`, run 36640525351) | **crash fixed; the 401s diagnosed and retried (30 Sep, this PR).** The API gateway's own log (Supabase edge logs, secrets redacted): every 401 of 29 Sep 12:36Z - 30 Sep 09:36Z - seven - was a GET answered `proxy-status: PostgREST; error=PGRST303` (the claims of the token the gateway mints for the `sb_secret_` key refused), at :36:11-:36:15, the first seconds of a new process, in 0.8-1.2 s, with the same key hash succeeding on the next requests; two crashed the tick's trade prints (07:36Z, 09:36Z 30 Sep). `common.rest()` now retries a GET refused with PGRST303 once after 2 s; any other 401 fails at once; writes and RPCs keep their own policy; the key is never printed (`tests/test_a_refused_read_is_retried_once.py`). Earlier notes: **crash fixed** (the 401 retry waits on Hassan). **The crash (30 Sep):** the traceback (run 36398320078, dispatched 28 Sep 08:36Z) ends at `predict` (`weather_model.py:405`, `float(None)`) under `select_features`. It checked a candidate on the inner three quarters of the training window and then scored it on the validation quarter. On the live table (30 Sep), cape_town - the city after busan, where the log stops - has `wind_u_mean`/`wind_v_mean` on all 243 inner days and missing on 2 validation days (31 May-8 Jun), so the first None ended the run and no city was refitted. The same job's wind backfill wrote 15,958 vectors just before the fit (its log), which is consistent with the 21 Sep fit not meeting it (then the vectors were missing on inner days too); that order of events was not checked further. Fix: a candidate must be present on every training day, validation included, as its verdict already says; test `test_a_feature_missing_on_a_validation_day_is_refused_not_a_crash` fails on the old code with the same traceback. **Checked on the live rows** (20,926 city-days, 48 active cities, read 30 Sep, `fit_city` run locally with the old and the new module): the old code crashes on cape_town only; the new code fits 48 of 48; the other 47 fits are identical, field for field. cape_town now refuses both wind vectors and keeps the base set plus `doy_cos` (held-out MAE 2.113 C against persistence's 2.688 C). This fit is scored, never promoted (`TRAINS_ONLY_ON_ADVANCE_INFORMATION = False`), so no price depended on it. Not dispatched by hand (Rule 7): the next real run is n8n's Monday 5 Oct 08:36Z dispatch; check it then. **The 401s, 30 Sep, measured:** since 29 Sep 12:00Z, 6 refusals, every one the first request of a new process 11-16 s into a tick at :36: 12:36Z, 23:36Z (29 Sep) and 06:36Z (30 Sep) on `cities` in the station step (logged as the tick's attention, 0 readings written); 14:36Z, 16:36Z and 22:36Z on `settings?key=workflow_schedules`, the first call of `ingest_trades.py`, which failed those three tick runs (Supabase's edge log holds 5 of the 6; the 14:36Z one is in the Actions log only). Other steps of the same jobs used the same key without trouble. 401 is not in `TRANSIENT_WRITE_STATUS`, so `rest()` raises at once. **Proposed to Hassan, not built:** one retry on 401 in `common.rest()`. **The Monday refit, verified 5 Oct 08:56Z (check C):** the clock dispatched `weather_model.yml` at 08:36Z (`P6.1_clock`), and run 37284638493 succeeded (08:36:06-08:36:56Z). All 868 lines of its log were read: no traceback, 48 of 48 cities fitted, 37 of 48 beat persistence on held-out days. cape_town still refuses `wind_u_mean` and `wind_v_mean` ("not present on every training day": the job's wind backfill found 0 days to fill and 2,104 cached days the archive does not reach) and keeps `doy_cos` (held-out error fell 0.141 C). `derived_weather_model`: 48 rows, fitted 08:36:49-08:36:50Z (query C-2). Noticed, not investigated: 11 cities with forecast days and an anchor produced no forward prediction (a row missing a feature the fit kept). |


- **Statuses:** `todo` · `doing` · `done` · `skipped` (the finding no longer
  holds; the reason is in the notes) · `blocked` (the reason is in the notes).
- **Done** means the step's acceptance check passed against the **live**
  database or the live Actions API, and the query and its output are in the PR
  description. A green workflow is not enough.
- The plan was written against `main @ 908427c`. Its line numbers are hints.
  Re-verify every finding in the code before changing anything.
- Every number in this file names the query or command it came from.

## Gates (🔶 = stop and ask Hassan)

| Gate | Question | Status |
|---|---|---|
| P0.2 | Repo private? | ✅ decided; the GitHub API reports `private: true` (see the session log) |
| P0.3 | Retire the existing desks? | ✅ decided: retire all of them, keep all history |
| P6.1 | Where does hourly work run? | ✅ decided: GitHub Actions, one minimum-cost tick **4 Oct: GitHub Pro, 3,000 a month for schedule and CI; forecasts.yml folded into pipeline_daily, intraday every 6 h (02/08/14/20), CI suites side by side, budget 2,850 ("Minutes, decided" above).** **Measured 28 Sep (check-in 05:45Z):** forecasts.yml, the first night with the parallel ingest (#204), ran two chained links (03:36:06-03:46:44, 03:46:46-03:50:53), billed 11 + 5 = 16 minutes, against 67 over three links on 27 Sep. Open-Meteo timed out on 17 of 48 cities in link 1's first pass; 11 answered the second pass and link 2 finished the other 6 (ALL CITIES COMPLETE); each link spent ~3.6 min on the current-run reads, mostly 20 s timeouts. pipeline_daily 29 min 39 s (billed 30), its forecast ingest 3 min 29 s (1,063 s on 27 Sep). archive_observations 10 min 43 s (billed 11) and FAILED: the honest training record (P2.9) ran into its 5-minute step timeout; 27 Sep's run took 6 min 45 s. `MEASURED_MINUTES` now reads forecasts 16, archive_observations 11, pipeline_daily 30: 2,926 of the 3,000-minute budget a month (was 2,956), 1,054 of 1,060 runs. |
| P5.9 | Fixed safety rails | ✅ decided 24 Sep: Hassan delegated it ("do what's the most optimal option"). Claude took the plan's defaults: 5% daily loss, 3% per city-day, 8% per cluster-day, price bound 0.97, no entry in the last 15 min, kill switch. Never learned. |
| P5.10 | Activate the portfolio account, and its bankroll | ✅ decided 24 Sep, delegated the same way: a $10,000 paper bankroll (the plan's suggestion). Activation is by evidence, not by date: a strategy is promoted to `portfolio` automatically once its shadow ledger meets the plan's gate (at least 30 settled dates, at least 60 decisions, a positive lower 80% bound on log-growth per dollar, no city-day over 25% of the gain). The account goes active when at least one strategy is in `portfolio`, with Thompson allocation and a 40% cap per strategy. Built in P5.10 (row below). |
| P8.1 | Consolidate the nine strategies into S10 / S11 / S12 / S2 / S13 | ✅ decided 27 Sep (in chat, after the 09:30Z update): Hassan approved the consolidation as proposed ("yes approve consolidation and proceed"); no old strategy kept as its own id. History and old signals are kept; s1, s3-s9 retire as ids once the new ones decide live (P8.2 step 5 after P5.12 part 3), so no shadow evidence stops in between. |
| P7.7 | Which S10 variant(s) go to the portfolio | 🔶 open |
| P5.3 evidence | May the nightly market-weight fit also learn from the S10 replay's history (asked 27 Sep, handoff §2)? | 🔶 open. **Recommendation (27 Sep, plan v2.3 P5.3 note): no.** The replay's dates overlap S10's design (`docs/S10_REPLAY_2026-09-26.md`: its form and width grid were chosen on a walk-forward whose test months include them), w = 0.6 was the best of a grid on that same sample, and its quotes may be up to 3 h old. The fit keeps learning from live shadow checkpoints only, which are the clean test. |
| P5.3 (amended) | Anchor the belief on the market | ✅ decided 27 Sep (in chat): Hassan approved the market-anchored belief. What a strategy believes starts from the book's own ladder, p = p_market + w (p_model - p_market), and the model earns weight w only on settled out-of-sample evidence (prior 0, bounds [0, 1]). (Until 30 Sep the scope's own gate tested its chosen w on the days that chose it; audit repair 4 made it walk forward.) Proposed after the engine replay of 12-25 Sep lost ~80% of the S11 and S12 ledgers trading the engine's probabilities against the market. |
| P3.6 cadence | When calibration may apply, and how often it updates | ✅ decided 28 Sep (in chat): Hassan: "the calibration model should kick in every 7 days, not 30, and at the 30 mark it runs a full recalibration based on the evidence collected." Built (#238): from 7 settlement dates the map updates every 7 days, weighted by dates / 30; at 30 dates a full recalibration at full weight; every update still has to beat the raw ladder on dates it never saw. |

## Merge rules (from the kickoff)

Claude merges a PR itself when CI is green and the acceptance check passes.
Hassan merges any PR that:
- changes grants, auth or security;
- deletes or rewrites existing rows;
- touches paper accounts or money settings;
- changes Actions schedules or budgets beyond what P6.1 specifies.

**In practice (session 1):** Claude merged #104 itself; the auto-mode guard
flagged it. Hassan then told Claude to merge #105–#110 in order, which Claude
did. **Hassan, 23 Sep, after #113: "yes, u can merge from here … keep that in
mind for later."** Claude merges its own PRs once CI is green. The categories
above still get Hassan's eye first: say so in the PR and ask.

## Checklist

| Step | Title | Status | PR | Acceptance result | Notes |
|---|---|---|---|---|---|
| — | Progress file and `CLAUDE.md` pointer | done | [#104](https://github.com/hassansab00/arbdesk4/pull/104) | n/a | Also adds the plan itself as `docs/AD4_IMPROVEMENT_PLAN.md`. |
| **P0.1** | Capture the baseline | done | [#105](https://github.com/hassansab00/arbdesk4/pull/105) | `docs/baseline_2026-09-23.md` holds size, A1, A2, A4–A7 and decision-time hit rates | Decision-time hit rates are a proxy (B1 in `tools/audit_baseline.sql`) until P4 writes checkpoint rows. Noon: model 23.3%, market 52.4%. |
| **P0.2** | Repo goes private | done | [#105](https://github.com/hassansab00/arbdesk4/pull/105) | `GET /repos/hassansab00/arbdesk4` → `"private": true` | `compute_budget.md` and the budget comment in `test_github_actions.py` say private, 2,000 min. **Not verified:** the anonymous `git ls-remote` (this container's proxy authenticates GitHub requests). The n8n webhook-path rotation belongs after P1.2. |
| **P0.3** | Retire every existing paper desk | **done** (verified 5 Oct) | [#106](https://github.com/hassansab00/arbdesk4/pull/106) | migration applied live 23 Sep; `v_paper_desks` re-created and checked (4 rows, EXCEPT ALL 0/0 on the 20 old columns). **Pending:** `retire_desks.yml` must be started by Hassan, because this session's GitHub token cannot dispatch workflows (403 "Resource not accessible by integration"). **Verified 5 Oct (WXPredict build, wave 0.1, live database):** `retire_desks.yml` ran 23 Sep; the 4 desks that existed then (Main paper account, Austin only, Wide edge all US, All Cities) are `retired` (23 Sep 15:38:59-15:39:00Z) with `archived_at` set; 0 open positions on all 20 accounts; their 70 trades still read. | Plan findings that did not hold: `export_paper_trades.py` exports only closed `paper_trades`; `web/public/archive/index.json` carries no sha256; `paper_accounts` had no `status`; `queue_plan` never read `archived_at`. |
| **P1.1** | Revoke PUBLIC execute on destructive functions | done | [#108](https://github.com/hassansab00/arbdesk4/pull/108) | A1 = **0** (was 4). SECURITY DEFINER functions in `public` executable by PUBLIC: 0. A2 (all anon-executable SECURITY DEFINER): 23 → 13. service_role keeps all four. `prune_trades` dry runs, before → after: cutoff 31 days ago 13,020 → 13,020; default 13,047 → 13,047; `p_before => now()` 96,312 (the whole table) → 13,339 (= rows older than the 30-day floor). | Includes `alter default privileges for role postgres revoke execute on functions from public` (Hassan: "do what you find necessary"). |
| **P1.2** | Put UI writes behind auth | **done** (verified 5 Oct) | [#109](https://github.com/hassansab00/arbdesk4/pull/109) + plan/p1-sign-in-off | **Verified 5 Oct (WXPredict build, wave 0.1, live database):** all 13 write RPCs of `20260923130000` exist and neither `anon` nor `authenticated` can execute one (`has_function_privilege`); A2 = 2 (`backtest_readiness`, `run_scope`: the allowlist); the settings policy hides `operators` and `n8n_webhooks`. Was: pending: apply the RPC revoke, then A2 | Every browser write goes through a server route using the service key; `settings` no longer shows `operators` or `n8n_webhooks` to anon (applied live 23 Sep). **Hassan (23 Sep): no sign-in for now - he is the only user.** Sign-in is off by default (`OPERATOR_SIGN_IN=required` turns it back on); the site's boundary is Vercel's deployment protection, as for reads. Remaining: revoke the 13 write RPCs from anon and authenticated, then A2 must be 2 (the allowlist). |
| **P1.3** | Align archiver floors with the SQL prune floors | **done** (verified 5 Oct) | [#102](https://github.com/hassansab00/arbdesk4/pull/102) + [#107](https://github.com/hassansab00/arbdesk4/pull/107) | **Verified 5 Oct (WXPredict build, wave 0.1, live database):** `archive_research`, `archive_resolution` and `archive_trades` logged `ok` on 7 of 7 nights, 29 Sep - 5 Oct (`ingest_log`), as did every other `archive_*` job. Was: pending: the next archive run must log research, resolution and trades `ok` | A preflight refusal now logs `status='error'` with the function's reason. The last run before #102 (08:16Z, 23 Sep) logged `attention` with `preflight.ok=false` for all three. |
| **P1.4** | Stop backfills flooding `research_captures` | done | [#107](https://github.com/hassansab00/arbdesk4/pull/107) | Live, in a rolled-back transaction on `prob_id` 72427: captures 82,350 before; **82,350** after an update of `pricing_block_reason` (non-pricing); 82,351 after a `calibrated_prob` change (the positive control). | |
| **P1.5** | Guard the prune on a confirmed push | **done** (verified 5 Oct) | [#107](https://github.com/hassansab00/arbdesk4/pull/107) | **Verified 5 Oct (WXPredict build, wave 0.1, live database):** every `archive_*` job `ok` on 7 of 7 nights 29 Sep - 5 Oct; on 5 Oct (run 37256039634) the prune ran 02:41:46-02:42:46Z, after the commit step 02:41:43-46Z (jobs API). Was: pending: the next archive run | Code merged; its proof is a real run. |
| **P1.6** | Get under the cap | doing: phases 1 and 2 done, verified on the first night at the new keeps (30 Sep 02:36Z); phase 3 steps 3.1-3.3 live; the database was 529 MB (105.8% of the tier) at 07:4xZ on 30 Sep, so the acceptance (under 450 MB) is not met | | | 622.4 MB = 124.5% of the 500 MB tier (`select storage_pressure()`, 23 Sep 08:56Z).<br>**24 Sep 10:40Z:** database 634 MB (659.5 MB at 04:45Z). The 08:07Z archive archived and pruned all seven datasets after each file was committed (books 55,929; edges 32,798; forecasts 10,850; observations 38,575; research 19,127; resolution 2,656; trades 14,145).<br>**24 Sep ~17:00Z:** 661 MB. The archive runs and prunes: the 08:07Z run exported observations 38,575, books 55,929, edges 32,798, research 19,127, resolution 2,656 and trades 14,145. What refills the database fastest is `research_captures`: 132 MB, 115,913 rows. 72,505 band_probabilities copies (55.9 MB) and 21,683 convergence copies (5.5 MB) of those were captured on 22 Sep, the backfill burst before `skip_capture`. The archive's 2-day keep removes them on its next run. Steady capture is about 1,000 band rows per engine run. Other big tables: book_snapshots 86 MB (44,404 rows older than 7 days, kept as one book per band-day), paper_resolution_evidence 63 MB (payload toast; 1,968 rows held as 'not yet banked', which P4.5's verdict ledger may make unnecessary), trades_observed 51 MB (30-day keep enforced by the preflight), signals 23 MB (21 MB payload toast, not archived). Also found: the one-off `ad4_reclaim_after_archive_*` cron entries from 24 Sep 08:08 stay scheduled as `8 8 24 9 *`, so they would fire again next 24 Sep.<br>**24 Sep ~18:00Z, applied live** (the sql files and a migration in the same PR):<br>(1) `v_prunable_resolution_evidence` releases a proof once `resolution_verdicts` holds its identity AND winner, not once its band is banked, and `prune_resolution_evidence` has a floor of 1 day (was 3). Proved first in one REPEATABLE READ snapshot: every proof the old rule released is in the new set (0 missing), the new set adds 140, and all 9,372 proofs have their verdict in the ledger. Dry run after applying: 6,754 of 9,372 would go, 2,568 kept, 50 held because a settlement cites them.<br>(2) `prune_trades` floor 30 -> 14 days. Its only readers, `v_band_volume` and `v_city_volume`, look back `volume_thresholds.lookback_hours` = 24.<br>(3) `20260924080000_capture_revisions_not_copies.sql`: a new band_probabilities row is no longer copied into research_captures, since it is already in the table (never pruned) and in the nightly mirror (74,056 rows through 24 Sep). Re-prices are still captured.<br>Not measured yet: the resulting size. Expected from row counts, not measured: the 22 Sep research burst (~94,000 rows) and ~6,750 proofs leave on the next archive run, and the 14-day trade window drops rows older than 14 days. The space returns at the 01:00Z reclaim that follows. Whether that reaches 450 MB is the acceptance check. **28 Sep (Hassan: archive, then prune; no upgrade).** The database was 692 MB, 138.3% of the 500 MB free tier (`storage_pressure()`, plan `free` per the Supabase API); Supabase puts a free project over 500 MB into read-only mode. The archive runs and prunes every night (28 Sep 02:39Z: all 8 datasets exported, verified, pruned). What refills the database is `trades_observed`, 138.5 MB, 225,491 rows (heap 66 MB, indexes 72 MB, all 6 indexes in use): since P6.2 moved the trade prints into the tick (commits 340d1dd, 824ccd3, 24-25 Sep) it takes 23,034-56,510 prints a day (24-27 Sep) against 1,174-7,995 on 14-23 Sep, and fourteen days of that is about 390 MB (arithmetic). **Found on the way, a bug the prune caused:** `refresh_derived` recounted the day the prune cut part-way through and overwrote its whole volume with the part left. Against the repository's mirror (written while the days were whole) the live `derived_city_day_volume` and `derived_band_day_volume` were short on exactly the five pruned-through days: 25 Aug 348 trades, 11 Sep 423, 12 Sep 330, 13 Sep 524, 14 Sep 634 (the mirror equals archive plus live exactly for 11-14 Sep). **Built ([#252](https://github.com/hassansab00/arbdesk4/pull/252), `20260928190000_a_days_volume_never_goes_down.sql`):** a recount may raise a stored day but never lower it (nothing else deletes a trade), which also covers a trade that arrives late for a pruned day; `prune_trades`' floor 14 -> 2 days (its readers: the two 24-hour volume views and `refresh_derived`; no replay reads it, checked) and the archive's trades `min_keep_days` with it. On the live data the new function writes exactly what the old one does (395 city-days, 5,537 band-days recounted, 0 differ); it differs only after a prune. Contract `tests/database/day-volume.cjs` (fails on the old function: 'a pruned-through day was lowered'). **Still over the tier after this:** trades at two days is about 55-85 MB (arithmetic); the next cuts are measured in P1.6 part B. **28 Sep evening, measured.** (1) #252's migration applied live as `20260928190432`; the five days restored from the mirror in one checked transaction (~19:15Z): it raised exactly the 88 city-days and 311 band-days that differed (the other 52 and 576 already matched), and every total now equals the mirror: 25 Aug 2,087, 11 Sep 1,686, 12 Sep 7,904, 13 Sep 6,198, 14 Sep 7,567 trades (volumes 87,532.71 / 28,766.77 / 182,495.35 / 134,314.86 / 164,745.17 city; band 25 Aug 31,521.54). The first try refused itself: the mirror went through a float (17 digits) and live numerics carry more, so 'equal' is within 1e-6. After the 19:36Z tick (4,106 new trades, refresh_derived ok) the five days still held; 14 Sep has 6,933 raw trades left and kept 7,567. (2) `VACUUM (FULL, ANALYZE) net._http_response`: 24 MB of dead toast around 12 live rows -> 88 kB; the database 694 -> 673 MB (134.6%). (3) **Part B measured** (the readers mapped file by file): the free tier cannot hold the platform on the archive alone; every cut that loses nothing a reader uses is ~55-70 MB (arithmetic). Hassan declined Pro and approved phase 1 of the offload plan: "YES APPROVED as long as we dont lose any collected data". **Phase 1, step 1: trades keep one day.** `prune_trades` floor 2 -> 1, but never shorter than `volume_thresholds.lookback_hours` (it reads the setting), and never a cutoff past the trade ingest's own mark (the last `P0.4_trade_history` `since`), so a stalled ingest cannot re-insert archived trades and have them archived twice. The archive's trades dataset now states `keep_days` 1: it had none, so below the 92% high-water mark it would have wanted the 90-day default. The trades backstop reclaim goes daily (03:20). `recompute_market_peak` reads all of trades_observed but has not run since 1 Sep and nothing calls it. The floor-parity test now takes the newest migration's guard (production's), plus a test that sql/ and the newest migration agree. Contract `day-volume.cjs`: 0 days refused, 1 accepted, a 48 h window refuses 1 day, a cutoff past a 30 h-old ingest mark is refused and deletes nothing (it fails with the guard removed), a cutoff before it prunes count-bound. ([#254](https://github.com/hassansab00/arbdesk4/pull/254), merged as dee4b75; migration applied live as `20260928211203` before merge: 0 days refused, a 1-day dry run would archive-then-remove 211,497 trades older than 27 Sep 21:12Z and keep 30,007; ACL postgres + service_role; the trades backstop reclaim reads `20 3 * * *`.) **Phase 1, step 2: book proof goes to the repository.** A new archive dataset `book_evidence`: `paper_book_evidence` (the order book behind every paper fill, ~6.4 KB a row, 2,100 rows, 13 MB, ~340 a day, never archived) older than a day. Its readers, checked in code and the live database: `complete_paper_order` (the order's own snapshot, no older than `max_book_age_seconds`, 120 by default, at most 900) and `queue_automatic_paper_exit` (120 s), plus `v_data_freshness` (newest row); no foreign key points at it. `snapshot_id` is exported: it is a sha256 of the book, and paper_orders cite their proof by it. The table is append-only; `prune_book_evidence` claims the same single-table archive exemption `prune_research_captures` does, after every guard and around the delete only. `request_reclaim` takes the table (appended to its list, so the others keep their slots) and a daily backstop runs at 03:25. Contract `book-evidence.cjs`: the guard refuses a direct delete or update before and after, 0 days refused, a committed prune needs the verified count and a mismatch deletes nothing, the exact count deletes only rows older than a day, request_reclaim and the backstop take the table, service role only. Merged as #255; the migration was applied live as `20260928213048` (dry run then: 1,783 rows to delete, 317 kept). **Phase 1, step 3: past forecast features go to the repository.** A new archive dataset `forecast_features`: `weather_forecast_features` (each forecast run's conditions for a city-day, 61,837 rows since 6 Sep, 14 MB, ~3,300 a day, never archived; measured 28 Sep 21:37Z). Readers, checked in code and the live database: `v_forecast_features` for `for_date >= today` (`weather_model.py`'s forward predictions; its fit reads `derived_city_day_features`), `v_archive_inventory` and `v_data_freshness`; no foreign key points at it. Its key is three columns and the export pages on one, so `v_forecast_features_export` (service role only) joins them into one fixed-width text key, `city_key|for_date|run_at` in UTC to the microsecond: 61,837 distinct keys for 61,837 rows live, no `|` in any city_key, and one 50,000-row page took 239 ms (EXPLAIN ANALYZE, under the 8 s PostgREST timeout). The key is not exported; its three columns are. **Two days, not one.** `mirror_to_repo.py` already copies this table into `data/mirror` by capture day (58,982 rows through 28 Sep 00:00Z, per its manifest), and it runs after the prune in the same workflow. 588 of 61,837 rows have a `for_date` one day before their UTC capture day and none two, so at one day the 02:36Z prune would take rows captured yesterday before the mirror had them. They would still be in the archive file, but in one copy. So the window and the floor are 2 days (40,401 rows to archive now), and `prune_forecast_features` refuses outright, dry run or commit, if any row it would delete was captured since yesterday's UTC midnight. `request_reclaim` takes the table (appended) and a daily backstop runs at 03:15. Contract `forecast-features.cjs`: one key per row, fixed width, a page-by-page walk returns every row exactly once, the view carries all 24 columns, 1 day refused, the verified count or nothing, a row captured at yesterday's midnight blocks the prune and one a microsecond earlier does not, service role only, re-runnable. Removing the mirror check or lowering the floor to 1 each fails it. `paper-contracts.cjs`'s fixture declared the table's key with `source` as a fourth column; it is now the live three-column key. **Found, not fixed (asking):** the same order problem applies to trades since #254. Tonight's prune removes trades with `traded_at` before 28 Sep 02:36Z, and 6,137 of those were ingested on 28 Sep, so the mirror (which runs after the prune) will never copy them. They are in the verified archive file, so nothing is lost. Nothing reads `data/mirror/trades_observed`; the only mirror reader, the replay, reads `band_probabilities`. Merged as #256; the migration was applied live as `20260928215302`. Checked live: dry run 40,401 to delete and 21,524 to keep at 26 Sep (tonight's cutoff is 27 Sep, and service_role reads 43,842 rows there); 61,925 keys for 61,925 rows; anon refused (permission denied); the browser's `v_forecast_features` still reads 1,469 rows as anon; a 1-day window is refused; the 03:15 backstop is scheduled. **Phase 1, step 4: a week-old signal's decision inputs go to the repository.** The rows stay, because four tables hold foreign keys to them (live: `paper_trades`, `ledger`, `paper_orders`, `paper_trade_plans`). A read-only audit (every script, view and function; confirmed live) found five readers of `signals.payload`: `v_signal_mark` has no age limit and feeds `v_strategy_board`, but reads only `payload ? 'band_ids'`, `? 'basket_group'` and `-> 'band_ids'`; `databank.py` reads `decision_snapshot` over 7 days; `paper_plans.py` reads `decision_inputs` over 15 minutes; `decision_snapshot()` reads it on a BUY fill, and the longest any of the 203 orders lived after its signal is 16 minutes; the signal engine's dedupe reads no payload. So nulling whole payloads would have changed the board's marks for s2/s6 baskets. What goes is the one key nothing old reads: `decision_inputs` is 40 MB of the 42 MB of payload in signals older than 7 days (uncompressed, measured 21:58Z), whose payloads take 16 MB on disk. New dataset `signal_inputs`: `v_signal_inputs_export` (service role only) lists `signal_id, fired_at, strategy_id, decision_inputs` while the key is still there. `prune_signal_inputs` (7-day floor, the verified count or nothing) strips the key, marks the payload `decision_inputs_in_repo`, and switches research capture off for its transaction. 0 signals older than 7 days are still unbanked. Timed live in a block that raised an error to roll itself back: the count took 0.10 s and the update of 4,546 rows 1.09 s, against the 8 s statement timeout; afterwards 4,546 still carried the key, none were marked, and no captures had been written. `request_reclaim` takes `signals`, with a daily backstop at 03:40. Contract `signal-inputs.cjs`: a floor of 7; a mismatch changes nothing; the exact count strips only week-old keys; every other key stays byte for byte (band_ids, basket_group, decision_snapshot, cycle_id); signals without inputs or under a week old are untouched; a stripped signal leaves the export view; no capture of the strip, and capture is on again for the next statement; service role only; re-runnable. Mutations caught: dropping the capture switch, stripping the whole payload, and a floor of 1. Not changed: `paper_trade_plans.evidence.signal` holds a whole copy of each planned signal, payload included. Merged as #257; the migration was applied live as `20260928221757`. Checked live: dry run 4,546 to strip and 1,766 to keep; 6 days refused; the view refused to anon and authenticated; the 03:40 backstop scheduled; `v_strategy_board` reads 16 rows as anon. Fingerprint of `v_signal_mark` over signals fired before 21 Sep 22:00Z, taken before the first strip: 3,903 rows, md5 `11bf9c2badbec7db55dfb4720b993731`. It must read the same after the strip. **The trades mirror, fixed (Hassan, 28 Sep: "yes keep trades in te mrror to, proceed.").** `prune_trades` now deletes a trade only if it traded before the cutoff and was ingested before the midnight that opens the cutoff's UTC day. That is the boundary the previous night's mirror reached, since the mirror copies `trades_observed` by `ingested_at`, a whole UTC day a night, after the prune. The count, the presence guard, the kept count and the delete all use that pair. The archiver's export filters on the same midnight (spec `mirrored_on`). Both `trades` and `forecast_features` (spec `mirror_first`) refuse to run while the committed `data/mirror/manifest.json` is behind the midnight their prune relies on. In that case nothing is exported or deleted, the run is logged as attention, and the next night takes both days. Measured 22:23Z for a 28 Sep 02:36Z cutoff: 218,304 trades under the old rule, 212,167 under the new one, and 6,137 held for the mirror. Tonight's manifest has both tables through 28 Sep 00:00Z (committed 02:46Z), which is what both need. Contract `trades-mirror.cjs`: a late-ingested trade waits a night; the old rule's count is refused; the held trade's city-day needs no presence until it goes; the prune's midnight equals the export's; the floor, window and ingest-mark guards hold. Mutations caught: the bound dropped from the delete only, and from the count only. `paper-contracts.cjs`'s trades fixture gained the live `ingested_at` (not null, default now()). Merged as #258; the migration was applied live as `20260928223307`. Checked live: dry run at a 27 Sep 22:33Z cutoff, `ingested_before` 27 Sep 00:00Z, 175,349 to delete (the same as counted by hand) and 77,764 kept, together the full 253,113; 0 days refused; service role only. **Phase 2 started 28 Sep ~22:40Z (Hassan: "okay proceed wit pase 2"). First, measured:** rows older than 30 days hold 4.6 MB of `weather_observations` row bytes (27%), 2.3 MB of `weather_forecast_models` (21%), 1.4 MB of `weather_forecasts` (7%) and none of `band_probabilities` (oldest 3 Sep). That is about 17 MB with indexes in proportion (arithmetic), against the ~65 MB I had projected for phase 2. Two read-only audits (every script, view, function and page) found 13 live readers of the three weather tables and 12 of `band_probabilities` that would get less data at 30 days, several of them in pricing. Most are SQL views and functions that cannot read repository files. `edges.prob_id` holds a foreign key to `band_probabilities` (live), and the edges prune keeps the newest edge per band and side forever. **Found on the way, and fixed first: the prune corrupted the day-feature cache.** `prune_observations` cuts every city at one instant, part-way through most cities' local day, and the next `refresh_feature_cache` recomputed that day from what the cut left, overwriting the value cached while it was whole. Measured against the raw readings in `data/archive/observations`, on the nine cut dates since 18 Jun: of 470 cached city-days, 415 held fewer readings than the raw data and 152 a daily maximum too low (by 3.49 C on average, 12.0 C at worst, never too high); nyc 28 Jul was cached at 23.89 C from 2 readings against 26.67 C from 24. The first whole day after a cut also took its `prev_max_c`, delta and pressure change from the part-day. `derived_city_day_features` is what the weekly fit trains on. Fix (`20260929010000_a_cut_day_keeps_its_cached_values.sql`, the body in `sql/ad4_28` and `ad4_29`): a local day that began before the oldest reading held is never updated, and is inserted only if it was never cached (so the prune's guard can pass on a new database); the first whole day's day-over-day terms come from the cached day before. Proved live before applying: the view holds 3,189 city-days; the fix skips 51 cut days, one per city, all on 29-30 Jul, and writes every other day exactly as before. 47 of those 51 had already been overwritten by earlier refreshes, and 4 would have been overwritten at the next one. Contract `feature-cache-cut-day.cjs` (the real view and the real climb-profile view): a nyc evening and a Tokyo afternoon keep their cached values, the first whole day measures against the cached day, whole days match the view, and a rerun changes nothing. The old body fails it with "a cut day was overwritten from what the cut left". **Not yet done:** repairing the damaged rows from the repository, and deciding phase 2's scope with Hassan. **Phase 1's first night (archive 29 Sep 02:36Z; checked 05:30-07:30Z).** Every dataset: rows exported = `expected_rows` = deleted. **trades** 212,167 (the 22:23Z dry run's number), cutoff 28 Sep 02:39:11Z, `ingested_before` 28 Sep 00:00Z, 52,158 kept, `trades-2026-09-14-to-2026-09-27.csv.gz` 9.3 MB; `trades_observed` 169 MB before its reclaim, 39 MB after. **book_evidence** 1,827 (318 kept), the file carries `snapshot_id`; the guard triggers `book_evidence_immutable` and `book_evidence_no_truncate` are still on the table (the refusal was not re-run); 13 MB -> 2.5 MB. **forecast_features** 43,842 (the 21:55Z count exactly; 18,851 kept); the file has city_key, for_date, run_at, source, lead_days, forecast_max_c and no feature_key; no mirror refusal; 14 MB -> 4.3 MB; the mirror still wrote 3,327 of 28 Sep's weather_forecast_features captures; weather_model logged ok twice on 29 Sep (last 04:36:33Z). **signal_inputs** 4,546 exported = deleted = stripped, 1,806 kept; 0 of 4,546 cells fail to parse as JSON; 4,546 signals carry `decision_inputs_in_repo` and 0 of them still hold `decision_inputs`; 0 research_captures rows during the strip; 7,690 signals (none left the table); **the board did not move:** 3,903 rows, md5 11bf9c2badbec7db55dfb4720b993731; v_strategy_board 16 rows as anon; signals 35 MB -> 14 MB. **The mirror gap is closed:** the mirror's new trades file (28 Sep by ingested_at) holds 46,959 trades, 6,224 of them traded before the cutoff; the same 6,224 are still in Postgres and leave on 30 Sep's run. **Day volumes never went down:** 25 Aug 2,087; 11-14 Sep 1,686 / 7,904 / 6,198 / 7,567; 26 Sep 56,510; 27 Sep 37,759; 28 Sep 45,481. All 19 reclaim jobs succeeded (02:43-03:55Z). **Database: 713.7 MB at the archive's start (its own storage reading), 527.4 MB after the reclaims = 105.5% of the 500 MB tier** (`storage_pressure()`, 29 Sep); 688 MB at 21:37Z on 28 Sep. Phase 1 is complete and the tier is still not met. The archive job took 13.3 min against MEASURED_MINUTES 13 (28 Sep 10.8, 27 Sep 6.8). **The cut-day fix (#259) was applied at 06:59:54Z, after this night's refresh**, so the 31 Jul cut damaged its day too (nyc 30 Jul now cached from 2 readings, max 23.33 C). **The damaged rows are repaired (29 Sep 07:40-07:50Z, `data/repairs/2026-09-29-day-features`, README there).** Every city-day around the 14 cuts (1,098 candidates; 1,063 cached) was recomputed from the repository's raw readings by `tools/repair_day_features.py`, exactly as the view does (validated first: 0 differences on 104 whole city-days still in the table). 561 rows had been cached from fewer readings than the repository holds: rewritten in 10 guarded blocks (each refuses unless its values and its rows' current values hash to the audit's), then their day-over-day terms from `lag()`. `n_obs` rose on all 561 (6,646 readings back); the daily maximum rose on 184, by 3.52 C on average and 12.0 C at most, and fell on none. 14 more rows (buenos_aires and sao_paulo 29-31 Jul, and 8 older ones) held NULL day-over-day terms although the day before was cached; fixed the same way. After: all 561 equal the recompute, no other row's values changed, and all 22,674 rows agree with `lag()`. Left as they are: 3 rows where the cache holds more readings than the repository, and 62 rows of dc, jakarta, lagos and taipei whose cached wind vector is NULL (old rows never refreshed; not prune damage). The weekly fit trains on this table. **Phase 2** (Hassan, 29 Sep: "Do phase 2 as planned") is next. **Phase 2 design (29 Sep; Hassan: "Do phase 2 as planned").** Measured 29 Sep. Rows older than 30 days: | Table | Rows older than 30 days | Of total | Table size | Rows added a day | |---|---|---|---|---| | `weather_observations` | 41,454 | 150,994 | 35 MB | ~4,491 | | `weather_forecasts` | 10,710 | 84,742 | 39 MB | ~3,385 a forecast date | | `weather_forecast_models` | 20,382 | 99,292 | 24 MB | ~4,417 a forecast date | Held at 60 days, these tables keep growing until 60 days fill. At 30 days they stop growing now. The SQL long-history readers already see only what raw retention leaves, about 60 days today: - the climb profile asks for 2 years (`v_city_climb_profile_live`); - the peak hour asks for 3 years (`refresh_weather_peak_city`); - the correlation asks for 180 days (`recompute_correlation`). The repository's raw readings go back to 22 Jul 2025. Order: 1. **A durable hourly cache.** A per-city, local-day, local-hour table written like `derived_city_day_features`: whole days only, a cut day never rewritten. Backfilled from `data/archive/observations` and the mirror. The climb profile, peak hour and correlation read it instead of raw readings. Checked to equal today's outputs on the days both cover, then run on the full history. 2. **One repository reader** for the Python long-history jobs: trajectory (120 d), regime (120 d), skill, hit tournament (120 d), station correction (75 d of model forecasts), predictive (45 d), backtest. It reads archive and mirror files plus the database for recent days. Proved equal to the database read on the days both hold. 3. **Fix the forecast ingest's 35-day gap check,** which would re-insert days 31–35 every night. 4. **Give `weather_forecast_models` a prune and an archive dataset,** mirror first. 5. **Lower the keeps to 30 days** (observations, forecasts, model forecasts): prune floors, archive specs, the peak-coverage view. 6. **`band_probabilities`** (nothing is older than 30 days until about 3 Oct): summary tables for hit history, hindsight, reliability, calibration evidence, trajectory evidence and hit ladders. Then the `edges.prob_id` foreign key. Then a 30-day keep. **Phase 2, step 1, revised by measurement (29 Sep): no hourly cache; the climb profile reads the last 30 whole days.** Before building the cache I measured whether the three long-history readers get better with more history. `tools/p16_history_windows.py` recomputes them from the repository's raw readings (22 Jul 2025 to 28 Sep 2026) exactly as the SQL does (checked first against the live table: 2,938 city-days, 0 differences) and scores each test day only on days before it; results in `docs/HISTORY_WINDOWS_2026-09-29.md`. (1) **Climb profile:** CRPS of the climb left on 259,715 city-day-hours, 1 Sep 2025 to 27 Sep 2026: 30 days 0.5359, 60 days 0.5444, 90 days 0.5568, all history 0.5767; 60 minus 30 +0.0085, 90% [+0.0072, +0.0098] (day-block bootstrap); 30 days is best in every quarter. (2) **Peak hour:** on 5,460 city-days, the recent 30 or 60 days of the same month give 1.187 h mean absolute error and 0.821 p10-p90 coverage, all history 1.182 h and 0.831: about equal. `derived_weather_peak` holds all 12 months for 53 cities and its refresh only upserts, so at a 30-day keep a month refreshes once 20 of its days are held and the existing row serves until then. (3) **Correlation:** not scored. Its only live reader is the signal engine's risk budget (`_correlations`), which sizes s2 alone now; `city_clusters.py` (P5.8) records why the estimator is weak. At a 30-day keep it reads 30 days of errors; pointing s2's budget at the clusters instead is a separate decision. Nothing needs years of history, so the cache is not built. **Built:** `v_city_climb_profile_live` reads the last 30 whole local days, stated in the view (it said 2 years and read what retention left, 60 days lately). Today is left out, as the scoring left it out: it counted once it had 12 hours, and the readings valid before the 29 Sep 05:02Z refresh give 16 Asian and Pacific cities such a day, cut at 13:00-18:00 local. `20260929100000_the_climb_profile_reads_thirty_days.sql`, applied live as `20260929090705`; the same body is in `sql/ad4_26` and `ad4_28`, held identical by `tests/test_climb_profile_window.py`, which also requires the observations archive to keep at least 32 days (step 5 must respect it). Contract `climb-profile-window.cjs` (the real migration; four zones without daylight saving, UTC-11 to UTC+14; 45 days held plus today cut at 13:00): every city-hour counts exactly 30 days with the values of those days alone. It fails on the old body (46 days), with today let in (31), with a 29-day window (29) and with a 30-day index bound (29). Checked live (09:05Z, one REPEATABLE READ snapshot): the view returns 1,217 cells for 52 cities, 20-30 days each, equal to an explicit 30 Aug-28 Sep computation (0 rows differ either way) and to the tool's count for 29 Sep. Against this morning's cache (60 days plus the part-day): the same 1,217 cells, and 31 fewer (lagos 24 -> 5, jakarta 24 -> 12, both `retired`, last market 17 Apr); the mean climb left moves by 0.270 C on average and 2.44 C at most; the SD averages 1.308 C against 1.338 C. The 30-day SQL profile over 29 Aug-27 Sep equals the tool's recompute (1,231 cells, md5 4ccb3ebefc42369e3d4bd6d5468bcc1f). **Not verified yet:** `derived_climb_profile` is rebuilt from the new view at the next refresh (30 Sep ~05:00Z); checked then. Next: step 2, the repository reader for the Python jobs. **Phase 2, step 2 (29 Sep): one reader for the Python jobs' forecast history.** Who reads the three weather tables, from the code and the live view dependencies (`pg_depend`): skill (`measure_skill.py`, `v_forecast_issued` back to the first verified outcome, 24 Aug; it sets the width the desk prices with), station correction (`station_correction.load_fit_forecasts`, 75 days of `weather_forecast_models`; it has priced the day-ahead centre since 27 Sep) and regime (the tick's history of forecast disagreement, 120 days declared; the backtest runner reads through it) read the tables directly or through `v_forecast_issued`. Trajectory and the hit tournament read SQL views that also rest on `band_probabilities` (`v_trajectory_evidence` on `weather_observations`, `v_hit_forecasts` on both forecast tables), so no Python reader can serve them: they go with step 6's summary tables, and **step 5 must not cut observations or forecasts below what those views read (60 days today) until step 6 covers them**. The predictive page and research capture are SQL too (steps 5-6). **Built:** `scripts/weather_history.py`. `read()` makes the job's own read, and when it reaches below the newest prune (`ingest_log`, job `archive_<dataset>`, ok, `archived_through`) adds that city's rows from `data/archive/<dataset>` for the dates below it. A key the database still holds (city_key, model, run_at, for_date) wins over the archive's copy. `v_forecast_issued`'s five columns are computed for archived rows as the view computes them. The read refuses (`StaleCheckout`) if the newest prune's file is not in the checkout. A read that stays above the cut is the database call, unchanged. Nothing deletes from `ingest_log` (oldest 26 Aug, 3,399 rows), so no record means never pruned. The prune is looked up once per process; the clock starts the archive and the tick together at :36, the tick is done before the prune (~02:40Z), and no pipeline runs across it. **Wired:** skill, station correction (its archive dataset, `forecast_models`, comes in step 4; a test holds the name), and regime's three reads. Regime's window is now stated as **60 days**: it said 120 and got it only while the table held that much (the archive's prunes left about 90 days from 16 Sep and 60 from 25 Sep); 60 is what its labels have been built on since 25 Sep, and whether 120 labels better is not measured. The tick's sparse checkout gains `data/archive/forecasts` (344 KB), with a test. **Proved against the live database** (`tools/p16_reader_proof.py` writes SQL that returns only what differs; every query came back empty): (1) the mirror equals `weather_forecasts` on 54 for_dates, 31 Jul-22 Sep, 49,050 rows, values and observed_at, and `weather_forecast_models` on 39, 20 Aug-27 Sep (28-30 Sep hold rows ingested after the last mirror); (2) the archive equals the mirror on 25-30 Jul, 6 x 350 rows; (3) at a 30-day cut, with the mirror standing in for the archive below it, the jobs' own reads equal the whole table city by city, in the job's order: skill 54 cities, 36,705 rows (24 Aug-21 Sep); regime 54 cities, 45,231 rows (31 Jul-21 Sep); station correction's read on 28 Sep, 48 cities, 38,913 rows (cut 29 Aug); (4) the computed view columns equal `v_forecast_issued` on those 49,050 rows, and on all 11,097 rows of 26-28 Sep, which include Wellington's clock change; (5) `text_key` orders the city keys, models and sources as the database's en_US.UTF-8 does. Cost: the 47,830 archived forecast rows parse in 0.43 s, once per process; 50 per-city reads then take 16 ms. Tests: `tests/test_weather_history.py` (20: the database read unchanged above the cut and when never pruned, the tick opens no file while the keep covers its window, the archive's rows below the cut, the database winning a key, the stale-checkout refusal, one lookup per process, the view's columns and the backtest's issued_at cut, values as REST returns them, filters, order, every committed file holding the dates its name says, the dataset names); `conftest.py` resets the reader before each test; the station-correction fakes answer the prune lookup. **What changes live now:** nothing reads a file until step 5 lowers the keep. Skill starts at 24 Aug and station correction's table was never pruned, so their reads stay above the cut. Regime's history for today starts on the cut; for the dates 1-2 days ahead it starts 60 days before them instead of at 31 Jul (1-2 fewer days of about 60). A backtest of a day older than the keep now gets the archive's forecasts instead of none. **Not verified yet:** a live read through the archive, which first happens after step 5. Next: step 3, the forecast ingest's 35-day gap check. **Phase 2, step 3 (29 Sep): the forecast ingest's gap check reads the archive too.** `ingest_forecasts.existing_dates` decides which days of the nightly 35-day window are complete, and it read `weather_forecasts` alone. At a 30-day keep, days 31-35 would be in the archive and not the table, so they would look missing. `missing_span` would then stretch from the oldest of them to today, and every night would fetch 36 days of best_match and seven models for every city (the cost `missing_span` was written to stop: forecasts.yml's three chained jobs, ~68 billed minutes, measured 26 Sep) and write those five days back into the table for the next prune to take out again. It now reads through `weather_history`, so a day the archive holds counts as present. A real hole, missing from both, is still found and filled; its rows leave with the next prune, into the archive. Above the newest prune this is the same read as before. Today the window (35 days) sits inside the keep (60), so nothing changes until step 5. Checked first: the forecast archive holds each of its 47,830 keys once (no day has been re-inserted and archived twice); forecasts.yml and pipeline_daily check out the whole repository and run at 03:36Z and 04:36Z, after the archive's 02:36Z commit; the observation ingest looks back 2 days, so it has no such window. Tests: `test_ingest_forecasts_span.py` gains two (at a 30-day keep an archived day is not fetched again and the night asks for today only; a day missing from both is still found). Both fail on the old read (it saw 30 of 35 days and asked from the window's start). `weather_history.read` now resolves its repository root when called, so tests can point it at a fixture. Suites: 3,019 passed, 9 skipped; database contracts exit 0. Next: step 4, `weather_forecast_models` gets a prune and an archive dataset, `forecast_models`. **Step 2 on its first tick:** the 10:36Z tick ran on `6c759f0` (the reader and step 3) and logged ok: 30 of 30 checkpoints, all `inputs_ok`, all with a sigma, no block reason, 28.9 s (08:36Z: 8 of 8; 09:36Z: 14 of 14, 22.9 s). **Phase 2, step 4 (29 Sep): `weather_forecast_models` gets a prune and an archive dataset.** Measured first: 99,292 rows from for_date 20 Aug, 24 MB (250 bytes a row with its indexes, 125 in the heap), never pruned or archived; two sources (previous-runs 83,248, models-current 16,044); every row observed on or after 24 Sep 08:24Z, and the mirror holds them all (step 2's proof); the ingest ignores duplicates, so a row's observed_at is when it was first written; no city key or model name holds a '|'. **Built:** `v_forecast_models_export` joins the four-column primary key into one text key in its own order (city_key|model|run_at|for_date, run_at in UTC to the microsecond), service role only. `prune_forecast_models` refuses windows under 30 days (as `prune_forecasts`), needs the verified count for a committed prune, never moves a cutoff forward, locks the table for the count and delete, and refuses outright while any row it would delete was observed since yesterday's UTC midnight (the mirror copies the table by observed_at after the prune). `request_reclaim` takes the table (appended, so every earlier table keeps its slot) and a weekly backstop reclaim runs Monday 06:50, as the other weather tables'. The archive dataset `forecast_models` (the name the step 2 reader looks in) keeps 90 days, 60 under storage pressure, as `weather_forecasts`; `mirror_first`. Body in `sql/ad4_95_prune_forecast_models.sql` and `ad4_66`; migration `20260929120000_model_forecasts_go_to_the_repo.sql`, **applied live as `20260929104940`**. **Checked live:** 99,292 keys for 99,292 rows; a 60-day dry run deletes nothing (oldest for_date 20 Aug); a 30-day dry run would archive 20,382 rows (before 30 Aug) and keep 78,910, the number in the design table; 29 days refused; anon and authenticated refused on the view and the function, the service role allowed; the backstop scheduled (12 backstops, was 11); the export's page at the 30-day cut took 79.6 ms for all 20,382 rows (EXPLAIN ANALYZE). **Nothing is pruned by this**: at 60 days the first model forecast leaves about 19 Oct. The hit tournament's `v_hit_forecasts` reads this table too, so it joins trajectory in the step 5/6 ordering note. Contract `forecast-models.cjs` (the real migration on the table's own creating migration): one key per row that pages every row exactly once, including a run's forecast of the next day, the 30-day floor, the exact count or nothing, the mirror refusal and a microsecond earlier passing, request_reclaim and the backstop, earlier slots kept, service role only, re-runnable. It fails on a key without for_date, without the mirror guard, with a 1-day floor, without the count check, with an unclamped cutoff and with the table missing from request_reclaim. Tests: the dataset in the retention, export-source and mirror-first tests (the mirror-first rule is now looked up per dataset), and the archive's file names pinned against the reader's. Generated files regenerated. Suites: 3,031 passed, 9 skipped; database contracts exit 0; web tsc, test:routes and next build pass. Next: step 5, the keeps to 30 days, which waits on step 6 for trajectory and the hit tournament. **Phase 2, step 6 part (a) (29 Sep): `band_probabilities` keeps every price a reader uses; the rest leaves 30 days after its market, archived first.** **Revised by measurement:** the plan asked for summary tables in front of hit history, hindsight, reliability, calibration evidence, trajectory evidence and hit ladders. Measured instead: ten views read the table directly (pg_depend) and thirteen more only through them, and every long-history read takes one row per band, city-day or edge. Those rows are the marks: the newest of the band (`v_latest_prob`, `v_prediction_ladder_bands`, both readiness views, databank); the newest before the city's local day (`v_calibration_evidence`, `v_city_hit_history_live`); the newest by 18:00 local on the eve (`v_hit_ladders`); the row `fact_band_outcome.priced_at` names (`v_probability_reliability`); every row at the city-day's newest published instant (`v_trajectory_evidence`, which breaks no tie: 0 of 9,253 such instants carry two different centres or widths); and a row an edge cites. `v_data_freshness` reads only the count and the newest time. The other readers of every row are manual (`data_integrity.py`, the web's proprietary export, which already reads only what Postgres keeps of seven archived tables) or recent (`station_width_score.py` 14 days, the analytics page open markets). Keeping the marks serves every reader unchanged, adds no table and repoints no view; the edges prune already works this way. **The foreign key** (`edges.prob_id`, no ON DELETE) needs no change: a cited price is a mark, and leaves the night after the edges prune removes its edge. **Proven** (`tools/p16_band_probabilities_proof.py`, one REPEATABLE READ snapshot per group, run on the live view after it was applied): with the table replaced by what `v_prunable_band_probabilities` leaves at a 7-day cut (102,678 rows -> 56,080), all nine views return the same rows, count and md5 of every row: `v_calibration_evidence` 8,289, `v_probability_reliability` 10, `v_latest_prob` 10,173, `v_hit_ladders` 20,713, `v_trajectory_evidence` 19,958, `v_city_hit_history_live` 657, `v_prediction_ladder_bands` 20,779, `v_city_day_readiness` 96, `v_city_day_execution_readiness` 96; each rebuilt view read the copy (pg_depend). Before building, the same proof with the marks written by hand gave the same results, and the view offers exactly that set (46,598 rows, 0 differences either way). One 50,000-row export page of the view takes 1.1 s at today's size. **Built:** `sql/ad4_96_prune_band_probabilities.sql` and migration `20260929140000_the_prices_readers_use_stay.sql`, **applied live 29 Sep ~11:30Z**. `v_prunable_band_probabilities` is service role only; `prune_band_probabilities` has a 30-day floor, needs the verified count and locks the table. It refuses any row computed since yesterday's UTC midnight (the mirror copies the table by computed_at after the prune), and rolls back if the delete takes a different number from the count. `request_reclaim` takes the table (appended). A weekly backstop runs Monday 07:05 (13 backstops, was 12). The archive dataset `probabilities` has keep 30 = floor 30, mirror first, exports `prob_id` (the edges archive cites it) plus the market date, and is a workflow option. `sql/ad4_85`'s "never pruned" comment is corrected. Contract `tests/database/band-probabilities.cjs` fails on 11 of 12 mutations; the one it cannot race, the table lock, is pinned in `tests/test_archive_count_contract.py`. The paper-contracts fixture gains the live `edges.prob_id` key. **Live checks:** a 30-day dry run deletes 0 (the oldest offered market is dated 3 Sep, so the first prune is on or after 3 Oct); 29 days is refused; anon and authenticated can neither read the view nor run the prune. Suites: 3,045 passed, 9 skipped; database contracts exit 0; web tsc, test:routes and next build pass. **Part (b), next, before step 5:** trajectory evidence and the hit tournament's forecasts rest on the weather tables step 5 cuts. `v_trajectory_evidence` reads `weather_observations` (from 31 Jul) and takes its as-of climb statistics over every earlier day the table holds (unbounded preceding), while pricing serves the 30-day profile (#264). `v_hit_forecasts` reads both forecast tables, from 21 Aug. They get frozen rows before any keep drops to 30 days. **Found, not fixed (the edges table, outside this step):** `v_hit_ladders.market_price` is null for all 13,233 band rows settled more than 14 days ago, because the edges prune keeps 14 days plus the newest pricing per band and side. The eve price is in `data/archive/edges`. **Phase 2, step 6 part (b) (29 Sep): the trajectory evidence and the hit tournament's forecasts outlast the weather tables' keep.** Two SQL readers look back further than step 5's ~30 days: `trajectory.py` reads 120 days of `v_trajectory_evidence` (from `weather_observations` only), and `hit_tournament.py` reads 120 days of `v_hit_forecasts` (16,560 rows from 21 Aug, off both forecast tables). **Built:** (1) `derived_city_day_hours`: each city's local day as its 24 hourly maxima. `refresh_city_day_hours` writes every day the readings hold whole and never rewrites a day the prune has cut into (`refresh_feature_cache`'s rule). `v_trajectory_evidence` reads the readings for whole days and this table before them. (2) `derived_hit_forecasts` and `freeze_hit_forecasts`. `v_hit_forecasts_live` is the old `v_hit_forecasts`; `v_hit_forecasts` serves it from the oldest date both forecast tables hold, and the frozen rows before it. (3) `prune_observations`, `prune_forecasts` and `prune_forecast_models` refuse to delete what these have not kept. Their bodies are the live ones with that one guard added (checked first: every live body's md5 equals its migration's). (4) `common.refresh_feature_cache`, which the archive runs before every weather prune and `capacity.py` runs nightly, calls both. The hours run in **one call for every city, retired ones too**: 5 retired cities still held 7,279 readings (31 Jul to 20 Sep), the prune cuts them, and an active-only walk would have made the new guard refuse the observations prune. The model-forecast archive now refreshes first too. **One deliberate change:** `v_trajectory_evidence`'s as-of climb now covers the 30 days before each day instead of every earlier day the readings held (60 lately, a window the prune chose). 30 days is the window the served profile uses (#264) and scored best out of sample (step 1). On 29 Sep's 19,990 rows: every row still has at least 20 prior days (18,925 verified), the maximum window drops from 60 to 30 days, and the climb moves 0.2263 C and its spread 0.1452 C on average. Trajectory applies 0 of 1,176 cells today (`derived_trajectory`), so no price changes. **Proven live** (29 Sep, REPEATABLE READ snapshots, EXCEPT ALL both ways): the new trajectory view with the old window equals main's view, 0/0 on 19,990 rows; the new view equals main's on every non-as-of column, 0/0. `v_hit_forecasts` equals the old computation, 0/0 on 16,560. With the weather tables cut in temp copies (`tools/p16_evidence_cache_proof.py`): trajectory at 30 days (30 Aug 13:00Z, readings 152,062 -> 110,245), 20 days and 13 days (16 Sep 13:00Z, 5,579 rows on the cut day or earlier served from the cache): 0/0 each. Hit forecasts at 30 days (3,207 rows only the frozen rows serve) and 13 days (9,820): 0/0 each. Each rebuilt view reads the cut copies (pg_depend). **Applied live 29 Sep 13:33Z** (`20260929160000_the_evidence_outlasts_the_weather_tables.sql`). The first refresh wrote 3,154 city-days for 54 cities in 3.4 s, and the freeze wrote 16,560 rows in 7.5 s. Service-role REST calls already run up to 32.7 s (`pg_stat_statements`), so the 8 s role timeout does not apply. Dry runs with the guards: observations at 60 days would delete 571 and at 30 would delete 41,817; forecasts at 30 would delete 10,710; all pass. anon still reads `v_trajectory_evidence` (20,052 rows); the new tables and views are the service role's. Contract `tests/database/evidence-cache.cjs` prunes all three tables through the real functions and checks both views return every row and column they returned before. It fails on 11 of 11 mutations: the as-of window, the cache read, a live read of the cut day, a rewritten cut day, no whole-day update, a freeze that deletes all, no frozen rows, each of the three guards, and an anon grant. paper-contracts applies the migration over the real `v_hit_ladders` (from `sql/ad4_88`) and gains the live `derived_climb_profile` and `edges.market_price`. Both tables are mirrored once 40 days old. **Step 5 can now lower the keeps** without these two readers losing a row. **Phase 2, step 5 part (a) (29 Sep): the station's days and the forecast standing at each lead outlast the weather tables' keep.** After step 6, four SQL readers still read further back than ~30 days (`pg_depend` and the function sources, 29 Sep): `v_station_day_max` (every day `weather_observations` holds; read by the settlement agreement behind each city's observation trust, the settlement-gap report and databank's late proofs), both convergence views (45 days of `weather_forecasts`: the Predictive page and the daily research capture), and `v_backtest_window` / `backtest_readiness`. The other readers of the three tables read recent windows (databank's 7 days of `v_city_daily_max`, `v_forecast_divergence` from today, `v_synthesis_findings` today to +3, the health and audit views) or are inventories. The peak-coverage view is left as it is: its `days_available` starts at the later of the month's first day and 90 days back, and for any keep of 31 days or more the oldest reading held is before the month's first day too, so the count cannot change. **Built:** (1) `derived_station_day_sources`: each city's local day per source (maximum in both units, readings, first and last reading, station), written by `refresh_city_day_hours` under the cut-day rule. `v_station_day_max` reads whole days from the readings and the days before from the cache, and still applies `obs_primary_source()` when read, so a new primary source (P2.1) reaches the cached days too. A source's day that was never cached is read from the readings (the prune deletes no reading of an uncached day). (2) `derived_forecast_latest` and `freeze_forecast_latest`: the newest run per city, day, model and lead for every day that has passed. `v_forecast_latest` serves the table for the days it holds and the frozen rows before; both convergence views read it. `v_forecast_convergence` keeps `security_invoker`: a `CREATE OR REPLACE VIEW` without it resets it (tested on Postgres 17.5; `20260913101000`'s comment says the opposite). (3) `prune_observations` and `prune_forecasts` refuse to delete what these have not kept (bodies checked first: each live md5 equals its migration's). (4) The backtest window and readiness read both caches, only for days before the first whole day the tables hold. (5) `common.refresh_feature_cache` calls the freeze; the hours call writes the station days. (6) **The forecast ingest no longer writes a day older than both tables hold.** `missing_span` fetches from the first missing day to today, so at a 30-day keep one real hole 33 days back would have re-fetched the archived days 31-32 as well, with the previous-runs API's `run_at` values. `weather_history` keys on `run_at`, so both copies would be read, and the date-split caches (`v_hit_forecasts`, `v_forecast_latest`) rely on the tables being whole from their oldest day. The window now starts at the later of its 35 days and that day; this is inert today (the tables hold from 31 Jul, the window starts 25 Aug). **Proven live** (REPEATABLE READ, EXCEPT ALL both ways; `tools/p16_step5a_proof.py`, first checked on the contract's fixture): before applying, the new `v_station_day_max` equals the live view with its cache empty, filled, and with the readings cut at 30 days (30 Aug 14:00Z, 152,549 -> 110,657 readings; 1,580 of 3,154 city-days then only the cache serves), 0/0 each; `v_settlement_agreement` over the cut equals the live one, 0/0 (52 rows). Both convergence views, empty and cut at 30 days (5,460 of 27,147 rows only the 30,028 frozen rows serve): 0/0 each. After applying and filling: the live views equal the old definitions (3,154 and 27,147 rows, 0/0), and rebuilt from their own definitions over copies cut at 30 days they equal the live ones, 0/0 for all four; each rebuilt view read the cut copies (`pg_depend`). anon reads every changed view. **Applied live:** `20260929180000` as `20260929144826`, `20260929190000` as `20260929145558`, `20260929200000` as `20260929150458`; every function body's md5 equals its file's. The first refresh wrote 3,376 source-days for 54 cities (2,467 ms with the hours) and the freeze 30,028 rows (2,389 ms); 480 kB and 4,616 kB. Dry runs through the new guards: observations at 30 days would delete 40,819, forecasts 10,710; at 60, nothing. **Caught by checking live after applying, fixed the same hour:** the backtest window said observations begin 30 Jul (a local date) instead of 31 Jul, and 40-day readiness counted 1,824 days with an observation instead of 1,823 (Taipei 21 Sep: 8 readings, the last at 07:00 local, none on its UTC date, no verified outcome - the runner skips it). `20260929190000` keeps each cached day's first reading and counts a held day from the tables only. Then a simulated 30-day cut lost Panama City 30 Aug (its one reading on that UTC day is at 00:00Z, before the 14:00Z cut); `20260929200000` counts the part-held cut day from the caches too. Now the window equals its pre-migration row field for field, and readiness is 1,931 / 1,871 / 1,871 / 1,482 for 25 Jul to today and 1,883 / 1,823 / 1,823 / 1,434 for the 40 days, before, after and with the tables cut at 30 days; market by market, none of 1,931 (475 on cut days) differs. **Timings** (warm, before -> after): convergence 233.5 -> 236.5 ms, its page-cache source 234.3 -> 235.3, settlement agreement 37.8 -> 24.4, readiness (40 days) 2,977 -> 2,887; `v_station_day_max` is slower, 120.1 -> 215.7 ms whole and 129.6 -> 166.3 for 7 days (its readers run nightly). The convergence window reaches the forecast index before the DISTINCT ON (EXPLAIN). **Contract** `tests/database/station-days.cjs` (the real migrations, as they were applied): readers equal before and after a 30-day prune, under either primary source, with a retired city, a sourceless reading, and the Honolulu, Taipei and Panama City cases; each prune refuses until the refresh has run; a cut day keeps its cached values; anon reads the invoker view. It fails on 17 of 18 mutations of the objects now live (each taken from the migration that defines it: the guards, both cache reads, the uncached fallback, the primary-source filter, `security_invoker`, the freeze's window, the refresh's cut-day rule and per-source rows, the backfill, the first reading, the window's start, and readiness with and without the caches and at the cut day); the one it cannot see (the forecast cache consulted on held days) cannot change an answer, since frozen rows are copies of rows the table holds. `settlement-agreement.cjs` lifts the cache table; paper-contracts' `weather_observations` gains the live `temp_f`, `source` and `station` and lifts `obs_primary_source()` from `sql/ad4_82`. **Noted, not changed:** `sql/ad4_31`'s `v_forecast_convergence` predates `20260913100000`'s verified gate, so re-running that file would drop the gate and `security_invoker`; `backtest_readiness` takes 2.9-5.8 s for 40 days and checks readings by UTC date while the runner scores verified outcomes. Suites: 3,055 passed, 9 skipped; database contracts exit 0; web tsc, test:routes and next build pass. **Not verified yet:** the nightly refresh (`capacity.py`, ~05:00Z) with the new calls, and the page cache's refresh over the new `_live` view. Next: step 5 part (b), the keeps. After the merge (#270), the page cache's first refresh over the new `_live` view (15:12Z, 3,840 ms against 2,819-3,757 ms in the three before) stored 27,147 rows equal to the live computation, 0/0. **Phase 2, step 5 part (b) (29 Sep): the weather tables keep 30 days.** `scripts/archive_observations.py`: observations keep 32 days, wanted and floor alike (they had no declared window, so the 90-day default, and a 60-day floor that the database's pressure has held them to); both forecast tables keep 30, wanted and floor (forecasts: the default 90 and 60; model forecasts: 90 and 60). `prune_observations` refuses under 32 days instead of 30: the climb profile reads the 30 whole local days before today, the oldest can begin 14 hours before its UTC date, and the prune cuts part-way through a day, so the readings must reach 32 days back. `20260929210000` changes that line and its message and nothing else of the body (a test compares it with `20260929180000`'s); applied live as `20260929171818`, body md5 equal to the file's; a call at 31 days is refused and a dry run at 32 passes. `prune_forecasts` and `prune_forecast_models` already refused under 30. Readers: the Python ones read a week or less, or the repository through `weather_history` (skill, regime, station correction, the backtest, the ingest's gap check), in jobs that check out `data/archive` (the tick's sparse checkout holds `data/archive/forecasts`, the rest are whole). Accepted as step 1 found: `recompute_correlation` reads 30 days of errors (its only live reader is s2's risk budget), and the peak refresh upserts per month, so a month refreshes once 20 of its days are held. **What the next archive run (30 Sep 02:36Z) should do,** from dry runs through every guard (29 Sep 15:22Z): delete 38,290 readings older than 32 days, 10,710 forecasts and 20,382 model forecasts before 30 Aug; the tables were 36, 40 and 24 MB and the database 568.7 MB (113.7% of the tier). **The readers to check after it** (29 Sep 17:18Z, one snapshot): `v_station_day_max` up to 29 Aug, 1,579 rows, md5 `4c337cd209416aaebfc61d0a67d68816`; `v_forecast_convergence` 16-29 Aug, 5,110 rows, `543308e6dca6842a581bf17d0ae4ea5a`; `v_forecast_convergence_all_live` 16-29 Aug, 5,110, `b956fe78e4572500d88fc0c1a89eacde`; `v_hit_forecasts` up to 29 Aug, 3,207, `e21612e0ff07e1552b1dc4ad8ec9d678`; `v_trajectory_evidence`'s as-of climb 1-25 Sep (it starts 3 Sep; those windows reach into the cut days), 15,974 rows, `683eb0c5872f36fa447ecf32d9fc9e1c`. Suites: 3,058 passed, 9 skipped; database contracts exit 0 (the web app is unchanged). **Not verified yet:** the 30 Sep 02:36Z archive run, its three prunes and the checksums after it; the reclaim of the freed space.<br>**Phase 3, step 3.1: the edges keep the prices the record reads (29 Sep; applied live 18:22Z as migration `20260929182201`, repo file `20260929220000_the_edges_keep_the_prices_the_record_reads.sql`).** **Found:** two readers take a superseded edge: `v_hit_ladders` (the YES price by 18:00 local on the eve; `hit_tournament.py`) and `v_city_hit_history` (the YES price before the local day; the hit-and-miss page, and the edge engine's against-market gate, which reads 30 days). The edges prune had taken both: no head-to-head day before 22 Sep (0 of 335 city-days 13-21 Sep; 10 on 22 Sep, 48 a day since), and `v_hit_ladders` carried a market price on 2,904 of its 20,713 bands, all dated 23-28 Sep. **Built:** `derived_edge_marks`, each band's eve and pre-day YES edge, frozen once the cutoff is 6 hours past (the engine stamps a run's rows with its start) and never rewritten; `freeze_edge_marks()` nightly in `common.refresh_feature_cache`; both readers take the frozen mark first, matched on their own cutoff; `v_prunable_edge_history` never offers a mark not frozen yet; the archive's edges keep 14 days (floor 7) becomes 2 (floor 2, `prune_edge_history`'s own); the marks are mirrored nightly (append by `frozen_at`). **Proven before applying** (`tools/p16_step31_proof.py`, one REPEATABLE READ snapshot each): `v_hit_ladders` (20,713 rows) and `v_city_hit_history_live` (657) equal live with the table empty, filled (7,590 marks, 7,546 with a price), and with edges cut at 2 days by the new prunable view (97,414 to 42,986 rows): 0 differences either way at every stage. At 2 days the new view offers the same 54,428 rows as the old one (every mark that old is frozen). The anti-join the view uses equals the `not exists` form, empty and filled (0/0; 385 edges are both marks of their band). **Applied, 18:22Z:** both readers' md5 unchanged with the table empty and after the first freeze (`v_hit_ladders` 20,713 rows `8c8e48314c99bc435310348f257a2535`; `v_city_hit_history_live` 657 rows `7ed599dd2f46ee37cd2fb0a1713ac523`, the page cache's the same at 18:18Z); the first freeze wrote 7,590 rows in 355 ms (1,224 kB), a second 0 in 102 ms; both live views rebuilt over edges cut at 2 days by the live prunable view: 0/0, with 5,863 marks that only the table then holds. Timings (two runs): `v_hit_ladders` 1,903 / 1,865 ms against the old definition's 1,918 / 1,861; the prunable view's 2-day count 254 / 232 ms against 346 / 125; `v_city_hit_history_live` 279 / 162 ms. **Contract:** `tests/database/edge-marks.cjs`; 9 of 10 mutations caught (the tenth, rewriting on conflict, cannot run: the freeze skips a frozen mark first). Suites: 3,067 passed, 9 skipped; database contracts exit 0; `tsc`, `test:routes` and `next build` pass (the generated `web/lib` maps changed). **Not done here:** the marks the prune already took (step 3.1b): `data/archive/edges` holds every pruned edge computed 3-5 and 12-21 Sep; the engine made none 6-11 Sep (`band_probabilities` has none either). **Noticed, not changed:** live, `v_prunable_edge_history` is granted SELECT to anon and authenticated, which `sql/ad4_80` does not grant. **Not verified yet:** the first prune at 2 days (the archive run after merge; about 54,400 edges measured older than 2 days at 18:22Z), and the page cache after its next refresh.<br>**Phase 3, step 3.1b: the marks the prune took come back (29 Sep; after #272 merged at 18:33:30Z; applied live as migration `20260929185133`, repo file `20260929230000_the_marks_the_prune_took_come_back.sql`).** Measured 18:35Z: 15,618 marks whose cutoff is six hours past, of 7,919 priced bands, are not in `derived_edge_marks` - the prune took them before 3.1. The archive exported every pruned edge first: `data/archive/edges` holds 66,322 YES edges of 7,748 bands in 7 files, no two of a band at one instant (`tools/restore_edge_marks.py plan`). **Built:** `restore_edge_marks(p_rows, p_dry_run default true)` (`sql/ad4_97`, service role only): from all of a band's archived YES edges it writes the band's missing eve and pre-day mark - only a cutoff six hours past, never over a frozen mark, never where `edges` still holds a YES edge that new by the cutoff (that one is `freeze_edge_marks`' to copy, with its `edge_id`); `edge_id` NULL, `source` the file. `tools/restore_edge_marks.py run [--commit]` sends whole bands per call (14 calls); a commit is checked mark by mark against the files (the newest archived row by the stored cutoff, its price and file), refreshes the page cache, and dry-runs again, which must find nothing. `.github/workflows/restore_edge_marks.yml`: manual, main only, a dry run unless `commit` is chosen, 10-minute timeout. **Checked live, 18:50Z:** a dry run on three archived bands (Paris 15 Sep, Denver 16 Sep, Karachi 16 Sep; 40 rows) found both marks of each, none frozen, none in `edges`, and all 6 equal the tool's own choice from the files at the cutoffs the database computed. **Contract** (`tests/database/edge-marks.cjs`): with the marks a pre-3.1 prune took gone, the restore from the rows the archive exported brings back exactly those 51 (EXCEPT ALL both ways), both readers read again what they read before the prune, a dry run and a second pass write nothing, a mark `edges` holds is left to the freeze, a day not yet passed and an unknown band are counted, anon and authenticated cannot run it; 8 of 9 mutations caught (the ninth, rewriting on conflict, cannot run: frozen marks are filtered first). Suites: 3,079 passed, 9 skipped; database contracts exit 0. **Before the run** (18:52Z): `v_city_hit_history_live` 657 city-days, 284 head-to-head, the first 22 Sep; `v_hit_ladders` a market price on 2,904 of 20,713 bands, the first 23 Sep; the edge engine's against-market gate over its 30 days: C 113 disagreement days (engine 22, market 49, lower 90% bound -0.3564, on), F 40 (5, 18, -0.5055, on). **Run, 29 Sep:** this session cannot dispatch workflows (GitHub 403, "Resource not accessible by integration"), so Hassan ran "Restore Edge Marks (one-off)" on main: the dry run at 19:07Z (run 36616977458) and the commit at 19:09Z (run 36617199376). The commit's log: 66,322 archived YES edges of 7,748 bands, 0 unknown; 11,879 marks found, 110 already frozen, 0 held by `edges`; 11,769 written; the 11,769 restored marks checked against the files, 0 not the newest archived row by their cutoff; page cache refreshed; a second dry run found 0 to write. Still missing at 19:17Z: 3,860 marks of priced bands with a cutoff six hours past (3-30 Sep; more cutoffs have passed since 18:35Z) - 22 whose YES edge `edges` still holds, which tonight's `freeze_edge_marks` takes, and 3,838 with no YES edge by the cutoff in `edges`, nor in the archive (the restore found none): those bands were first priced after it. **After** (19:15Z, one snapshot): `v_city_hit_history_live` head-to-head days 284 to 644, the first 22 Sep to 13 Sep; `v_hit_ladders` market prices on 2,904 to 7,832 of 20,713 bands, the first 23 Sep to 4 Sep; the against-market gate over its 30 days: C 113 to 289 disagreement days (engine 56, market 118, lower bound -0.2868, still on), F 40 to 81 (12, 39, -0.4658, still on); `derived_edge_marks` 7,590 from `edges` and 11,769 from the archive; the page cache equal to the live view (0 rows differ). Days 23-27 Sep unchanged: 2,541 priced ladder bands and 240 head-to-head days, as before. New reference for the 30 Sep check-in (19:16Z): `v_hit_ladders` for_date <= 27 Sep 20,339 rows, 7,469 priced, md5 `776a17df217b5a0f7e2613239b678fe3`; `v_city_hit_history_live` <= 27 Sep 623 rows, 610 head-to-head, md5 `2cfdceeeb89ff7d35f07eb6364497097`.<br>**Phase 3, step 3.3: the convergence view is not copied every day (29 Sep; Hassan: "go ahead 3.3 then 3.2"; applied live 19:39Z as migration `20260929193954`, repo file `20260929233000_the_convergence_is_not_copied_daily.sql`).** `research_captures` was 38 MB; its copies of `v_forecast_convergence` 30,018 rows, 15 MB of row data (captures of 27 Sep 5,903, 28 Sep 2,877, 29 Sep 21,238), everything else 7,885 rows, 9.4 MB (19:30Z). `capture_research_state` copies a view's rows it does not already hold by hash, and the table keeps two days, so after two days it copies the unchanged convergence rows again. Nothing reads the copies back (scripts, web, tools, SQL: only the prune, the archive, the freshness row, `data_integrity.py` and the web's manual export); the view's inputs are in the repository (`weather_forecasts` in `data/archive/forecasts` and `data/mirror`, `derived_forecast_latest` and `fact_forecast_outcome` in `data/mirror`). The function now captures `v_synthesis_findings` and `v_learning_state` only, every cycle as before; checked live: `search_path` kept, invoker rights as before, service role only. The 30,018 copies already held leave through the archive's two-day keep (exported first). Contract (`paper-contracts.cjs`): three calls add one row per captured view and none from the convergence view. Suites: 3,079 passed, 9 skipped; database contracts exit 0. **Verified live (20:45Z):** the 20:37Z intraday capture logged ok with 3 rows (`v_synthesis_findings` 2, `v_learning_state` 1) and the new note; 0 `v_forecast_convergence` captures since 19:39Z (the last at 04:37:33Z). **Not verified yet:** the table's size after the next archive and reclaim.<br>**Phase 3, step 3.2: the backtest reads the books the prune took, and the books keep 3 days (29 Sep; Hassan: "go ahead 3.3 then 3.2").** **Found:** the books prune (`sql/ad4_79`) keeps each band's last snapshot of the UTC day and takes the rest beyond the keep, after exporting them to `data/archive/books`. Its header says the backtest loses nothing by that. It does: the backtest prices on the newest book at or before 12:00 UTC (`evaluation_instant`), an intra-day one, and once that is pruned `book_as_of` answers with an older row. Measured where the repository holds the whole history (`data/mirror/book_snapshots` keeps what Postgres keeps, `data/archive/books` what the prune took; resolution dates 22 Aug-5 Sep and 12-13 Sep): at the default lead of one day, 28 Aug-4 Sep, the database answers with a book whose median age at the instant is 12.99 h, and the full history with 3.99 h (median 9 h newer, at most 17 h), for 528-539 bands a date. On 28 and 29 Aug the database has no book at or before the instant for 165 and 176 bands (363 answered, against 528 and 539), so the backtest saw no book for them at all. At lead 0 on 13 Sep: 474 bands answered against 545, median age 12.91 h against 0.98 h (`tools/p16_step32_proof.py past`). **Built:** `scripts/book_history.py`. `as_of()` makes the same `book_as_of` call. Below the newest books prune's cut (`ingest_log`, `archive_books`, `archived_through`; `weather_history.prune_boundary`), it takes the archive's newest row at or before the instant where that one is newer. A tie goes to the database. From the first UTC midnight after the cut, the database answers alone and no file is opened: a pruned row is older than the cut and is not its day's last, and every day's last stays (each prune logs `band_days_before` = `band_days_after`). A checkout without the cut's file refuses (`StaleCheckout`). Only files whose dates can hold a newer row are opened. Cells come back as `rest()` returned them (numbers by `json.loads`, `True`/`False` to booleans, `''` to null). `backtest/runner.py` reads every ladder through it. Before banking a date it calls `confirm_cut()`, which asks the log again and refuses if the prune ran while that date was read: `backtest.yml` runs up to two hours at any hour. `weather_history.prune_boundary` gains `fresh`. **The keep:** books `keep_days` 7 → 3, `min_keep_days` 4 → 3 (`prune_book_redundancy` refuses under 3). Checked 29 Sep: the Postgres readers of intra-day books read 48 h at most (`v_band_price_history`, `v_opportunity_context`; `v_band_volume` 24 h). `recompute_city_day_volume` takes each band's newest non-null `band_volume`, but no snapshot has carried one since 3 Sep 15:00Z, and none of the 6,844 bands' newest is prunable at 3 or 4 days. `backtest_readiness` and `v_backtest_window` need a band-day's kept row. Edges and signals still pin the books they cite. **Proved against the live database (29 Sep, 20:00-20:07Z):** (1) `book_as_of` today, over each of the 17 mirrored resolution dates' bands at lead 0 and 1 (34 groups, 11,628 answers), equals the newest row the mirror holds, all 29 archived columns (ladders compared as present or not): 34 of 34 groups equal. That also proves the cell parsing against the database's values. (2) The reader, with those answers standing in for the database, against a plain scan of mirror + archive, every band of those dates: 0 differ. The archive holds 254,172 rows in 9 files. Its 7,379 tied keys (two snapshots of a band at one instant) are identical in all 29 columns, and the database holds 0 tied keys. **The next real prune:** every book the backtest reads at 12:00 on 25 and 26 Sep is cited by an edge (528 of 528 each day), so tonight's books prune cannot take them. Tonight's edges prune (2-day keep) un-cites them, and the 1 Oct 02:36Z books prune takes them. Reference taken 20:06:55Z and again 20:16:17Z (identical), bands whose id starts with 0 or 1, `book_as_of` at lead 1: resolution 26 Sep, 52 rows, md5 `f688013057d6b5928b60bff28af73d19`; 27 Sep, 62 rows, md5 `98c004ad25b676f2912cee4a8a7a6939`. None of those rows has a ladder or is cited by a signal. Kept in `tools/p16_step32_reference.json`, with the band keys and a per-row hash. After that prune, `tools/p16_step32_proof.py check` must reproduce both. It takes each band's archive row from `book_history`'s own lookup, and SQL keeps the newer of that and the database's answer. The check itself was tried twice: today, 52 and 62 equal with 0 from the archive; and on 29 Aug against the mirror + archive truth, 54 of 54 equal, all 54 from the archive. Suites: 3,091 passed, 9 skipped; database contracts exit 0. 12 mutants of the reader and the runner, 12 caught. **What changes:** a backtest of a date below the cut now prices on the book it had before the prune. Re-running an old window therefore gives different results from a run made after the prune reached it. No run is queued (4 complete, the last 24 Sep; 4 failed). **Not verified yet:** the space freed; the 1 Oct check; the first backtest run through the reader. **Noted, not changed:** `band_volume` has not been written since 3 Sep 15:00Z. `sql/ad4_79`'s header still claims the backtest loses nothing.<br>**Phase 3, step 3.4: the last three large tables, mapped (29 Sep; Hassan: "go ahead with 3.4").** Measured 20:36Z: `bands` 19 MB (heap 8.7 MB, indexes 10 MB, 23,329 rows); `resolution_verdicts` 19 MB (heap 10 MB, primary key 9 MB, 25,610 rows); `paper_resolution_evidence` 19 MB (17 MB of it the `gamma` and `clob` payloads; 2,504 rows, about 6.5 KB each). Readers mapped across scripts, tools, web, SQL and n8n. **`bands`: no cut.** Every settled-outcome reader reads it over all history: calibration (all history), `refresh_calibration_adjustment` (365 days), the hit tournament and the trajectory fit (120 days), `v_venue_truth` (75 days), databank's late proofs, capacity (every band with a book), the backtest (any window), `v_edge_marks_live`, and the repo mirrors of books and edges (inner joins to bands 9-16 days old). Live foreign keys: `book_snapshots`, `edges`, `band_probabilities` and `trades_observed` reference it ON DELETE CASCADE, so deleting a band would delete its rows there too, including the closing books kept for good. `signals`, `paper_trades`, `paper_orders`, `paper_positions`, `paper_position_settlements`, `strategy_conflicts` and `book_capture_attempts` reference it with NO ACTION. It has no timestamp of its own. About 530 bands a day (3,650-3,930 a week since 24 Aug) at about 840 bytes a band with indexes: about 0.4 MB a day. **`resolution_verdicts`: no row cut.** It is the permanent verdict ledger (immutable by trigger, P4.5). `v_venue_band_resolution` reads all of it and feeds `v_venue_market_resolution` (databank, the checkpoint banking, the hourly `refresh_market_state`, `rebuild_early_band_outcomes`) and `v_verified_fact_band_outcome` (calibration, the web's calibration and edge views). A market counts as confirmed only when every band has a verdict, so a partial prune would turn markets back to partial. 4,860 conditions hold two rows: an archive capture of 15-20 Sep and an evidence re-capture made between 22 Sep 09:18Z and 24 Sep 10:12Z, with the same winner in every case. None has been made since. `paper_settlement._proven()` now skips any condition `resolution_verdicts` already holds; this checkout's history is too shallow to show what it read before. Growth: 1,006-1,206 rows a day since 26 Sep, while the settlement backfill runs. Option, not done: a primary key on (condition_id, captured_at) instead of four columns. Key bytes fall from 231 to 75 a row on average, so the 9 MB key would shrink by roughly two thirds (estimated from the key width, not measured). `restore_verdicts.py`'s conflict target would change with it. **`paper_resolution_evidence`: already archived and pruned nightly at a 1-day keep.** The prune refuses less: "a proof captured this morning is still being settled against". 2,359 of the 2,504 rows are prunable tonight; 145 are cited by settlements and kept for good. 1,375 rows (8.1 MB) are proofs for markets of 16 Apr and 21-23 Aug, from the nightly settlement sweep's backfill (180 days back). Its unreached candidates were 2,353, 1,667 and 934 on 27-29 Sep, so it ends in about two nights. After that: new markets only, about 530 proofs a day, held about two days. The payload columns are read only by `settle_paper_inventory`, in the same run as the capture, and by the operator's export (31 days, off unless enabled). **What 3.4 frees:** nothing by itself; the evidence table shrinks as the backfill ends. **The standing growth:** bands and verdicts each about 0.4 MB a day at about 530 bands a day, about 25 MB a month that no keep takes back (estimated from per-row size and the band rate). The structural answer is to move closed markets (bands, verdicts and the rows other tables keep for them) to the repository and point the all-history readers there, as phase 2 did for weather. That is a larger change, for Hassan to decide once tonight's size is known. Also fixed: two comments (`archive_observations.py`, `mirror_to_repo.py`) that still described the pre-24 Sep prune rule.<br>**30 Sep 05:30Z check-in: the first night at the new keeps** (#271, #272 and #276 merged 29 Sep 17:28Z, 18:33Z and 20:25Z, before the 02:36Z archive run 36660589488, which concluded success). **The prunes:** every dataset logged ok with exported = expected = deleted: observations 39,163 (keep 32, cut 29 Aug 02:39:06Z), forecasts 11,060 and forecast models 22,446 (keep 30, before 31 Aug; the dry runs of 29 Sep 15:22Z said 38,290 / 10,710 / 20,382 a day earlier), edges 57,112 (keep 2; band-sides priced 24,066 before and after), books 16,691 (keep 3, through 27 Sep 02:37Z; band-days 38,393 before and after; `books-2026-09-21-to-2026-09-27.csv.gz`), research 8,383, trades 46,959; probabilities ok with nothing to archive. No guard refused. **The cut day (#259, #261):** 0 of 22,722 `derived_city_day_features` rows differ from `lag()` in `prev_max_c` or `delta_max_c` (82 of them after a gap); the 561 repaired rows hash as `recomputed.json` does (`3e2383fa`, none recomputed since 29 Sep 07:46Z); no row at or before a city's cut day was rewritten after the prune (0), nor at or before the 31 Jul cut by the archive's refresh (0); the 52 first whole days (30 Aug) carry `prev_max_c` from the cached day before (0 null, 0 differ). `cut_days_left_as_cached` is returned per city by the SQL function but the Python summary dropped it; it now reports the sum (test added). **The held trades:** the 6,224 traded before 28 Sep 02:39:11Z and ingested on 28 Sep are gone (0 left); 5,871 ingested on 29 Sep are held for tomorrow. **The caches:** `derived_city_day_hours` and `derived_station_day_sources` cover all 1,641 past city-days (and sources) the readings hold (0 missing); the cut days were last written 02:40:14Z, before the prune. **The readers, recomputed in one snapshot against the 29 Sep 17:18Z reference:** `v_station_day_max` 1,579 `4c337cd2`, `v_forecast_convergence` 5,110 `543308e6`, `v_forecast_convergence_all_live` 5,110 `b956fe78`, `v_hit_forecasts` 3,207 `e21612e0`, `v_trajectory_evidence` 15,974 `683eb0c5` - all equal. `backtest_readiness(25 Jul, 29 Sep)` 1,931 / 1,871 / 1,871 / 1,482, observations from 31 Jul. As anon: `v_city_trajectory_now` (48), `v_trajectory_evidence`, `v_forecast_convergence`, `v_station_day_max`, `v_backtest_window` read. **The climb profile (#264):** the 1,152 cells refreshed tonight (48 active cities) equal the live view's query pinned at 05:03Z, 0 rows either way; the cache also holds 96 cells of 4 retired cities (dc, jakarta, lagos, taipei) from 19 Sep, which the refresh (active cities only) does not touch, so the expected smaller jakarta and lagos did not apply. **The forecast ingest:** no row before 31 Aug in either forecast table (0 written back); the 03:48Z pass was partial (8 model requests unreached), the 03:53Z pass filled 150 rows, the 04:40Z pass found nothing missing; no StaleCheckout, no weather_history error; measure_skill, station correction, trajectory (evidence 20,075, applied 0), hit_tournament ok; the trust refresh step succeeded. **The edge marks (3.1):** `derived_edge_marks` 19,997 = 7,590 (29 Sep 18:22Z) + 11,769 (19:09Z) + 363 (archive, 02:38Z) + 275 (capacity, 05:03Z), none rewritten; 0 marks missing before the last freeze's line; the 55 eve marks cut 00:00-01:00Z (Denver, Mexico City, Los Angeles, San Francisco, Seattle, 30 Sep) are due at the next freeze (6 h lag) and none is prunable. `v_city_hit_history_live` up to 27 Sep, its 30 original columns: 623 rows, 610 head-to-head, `2cfdceee` - equal; `mv_city_hit_history` equals it (0/0). `v_hit_ladders` up to 27 Sep: the 20,339 rows banked before the reference hash `776a17df` - equal; 770 more rows are 70 city-days of 15-16 Apr banked tonight by the settlement sweep, none priced. The edge engine's against-market gate read C 289 days (56 / 118, lo90 -0.2868, on) and F 81 (12 / 39, -0.4658, on). **Research captures (3.3):** 3 ok runs since 19:39Z, 0 convergence copies since, the findings and learning state each cycle; the table 30 MB, 32,081 rows. **The books (3.2):** the reference rows (52 and 62 bands) are all still in `book_snapshots` and no longer cited by an edge (tonight's edges prune took the citing rows), so the 1 Oct prune may take them; `tools/p16_step32_proof.py check`: same = true on both dates, from_archive 0. **Size:** 529 MB (105.8%), from 587 MB at 29 Sep 19:09Z; the largest: trades_observed 48 MB, book_snapshots 47, weather_forecasts 36, band_probabilities 31, research_captures 30, weather_observations 27 MB. |
| **P1.7** | Mirror the proprietary record into the repo every night | **live**: runs nightly in archive_observations (`mirror_to_repo` ok 27 and 28 Sep; 83 tables on 28 Sep); its files are on main | plan/p1-nightly-mirror | pending: the first run (03:00 UTC schedule or a manual dispatch) | `scripts/mirror_to_repo.py`, two steps appended to `archive_observations.yml` (no new schedule).<br>**Coverage:** 63 of the 75 live tables are mirrored (incl. `weather_forecast_models`, P2.8), the other 12 are excluded with reasons. `tests/test_every_table_has_a_home.py` fails on any table in neither list.<br>**Books and edges (Hassan 23 Sep: the most efficient option that keeps the data):** the archive already commits every row it prunes, so the mirror copies only the complement, the rows Postgres keeps forever: `v_mirror_book_kept` (closing book per band-day, or cited by an edge or signal) and `v_mirror_edge_latest` (newest per band and side). Proven live in one snapshot: 83,334 + 131,160 prunable = 214,494 books and 17,730 + 134,570 = 152,300 edges, 0 overlap. The repo holds every row of both, once. Books are copied 16 days after resolution (past the edges' 14-day prune), edges after 9. Closing books are ~1,317 a day against 22,074 captured.<br>**Budget:** archive minutes held at 4.0 until a run with the mirror is timed.<br>**Not verified:** the tuple-comparison paging against real PostgREST. The exact-count check refuses the table if it skips a row, and the mirror deletes nothing either way.<br>**First run, 24 Sep 08:12Z:** `mirror_to_repo` ok, 69 tables, 604,365 rows written, no table failed. |
| **P1.8** | The platform reads back what the repo holds | done (PRs #140, #142); Hassan reported `/api/archive` succeeding with `GITHUB_ARCHIVE_TOKEN` on 24 Sep | plan/p1-archive-reads-the-repo | in the repo: all 29 files in `web/public/archive/index.json` are in `data/archive/<dataset>/` with the row count the index states (`tests/test_the_platform_reads_the_repo_archive.py`) | 23 Sep: 9 observation files in `data/archive/observations`, 6 on the `observations-archive` Release; `/api/archive` read Releases only. The route now reads the repo file through the contents API and falls back to the Release; the dead Release-upload helpers in `archive_observations.py` are gone. Not yet verified: that the deployment's token can read repo contents (the Release fallback keeps the old behaviour if it cannot).<br>**24 Sep, first look at the live route (Vercel connector re-authorised):** every `GET /api/archive` was a 500 with an empty body. Runtime log: `SyntaxError: Unexpected token '<', "<!DOCTYPE "... is not valid JSON`. The route fetched its own `/archive/index.json` over HTTP, and behind Vercel Authentication that returns the sign-in page. Fixed: the index is read from the repo (contents API, the file the archive job commits), with the build-time copy as fallback; the manifest now says which (`manifest_source`).<br>**Checked live by Hassan, 24 Sep ~09:10Z:** the route answers (no more 500); the index comes from the build-time copy (`manifest_source: bundled at build`) because `repo_read` is **403**: the deployment's token (the dispatch token) cannot read contents. Rows cannot be fetched until it can; on a private repo the Release fallback needs the same permission. The archive now prefers its own `GITHUB_ARCHIVE_TOKEN` (fine-grained, Contents: read-only, this repo) over the dispatch token, which stays limited to starting workflows (P6.4). Pending: Hassan adds that token in Vercel and redeploys; acceptance is `repo_read.ok: true`. |
| **P2.1** | Read every METAR | done | [#112](https://github.com/hassansab00/arbdesk4/pull/112) | **A4 = 99.1% (632 of 638)**, live 17:09Z; was 92.2% after P2.2. The 30-day backfill ran 16:13Z (53,494 rows, 48 stations); the hourly P1.6 run went from 255–257 rows to 415 with the specials | Step 1 verified live 23 Sep. IEM `report_type=3` returns one routine report an hour; `3+4` (routine + specials) reproduces the venue's WRH maximum in every case checked: EGLC 17 Sep 24 rows/21 °C → 48/22 °C (WRH 22); EHAM 12 Sep 24/21 °C → 48/22 °C (WRH 22); EHAM 17 Sep 47/17 °C (WRH 17); LGA 20 Sep 24/71 °F → 37/72 °F, with the 01:04Z special (WRH 72); DAL 13 Sep 99 °F both (WRH 99). `report_type=1` returned nothing for EGLC and EHAM. For US stations, 3+4 adds only specials, not the five-minute feed. Step 2 done: `scripts/ingest_observations.py`, the n8n template, and the live n8n P1.6 workflow (published 23 Sep, version 745c623e) all send 3 and 4. Step 3 (WRH fallback) was not needed. |
| **P2.2** | Fix `v_station_day_max` / the agreement view | **done** (verified 5 Oct) | [#110](https://github.com/hassansab00/arbdesk4/pull/110), merged 23 Sep | **Verified 5 Oct (WXPredict build, wave 0.1, live database):** `sql/ad4_82` is live (`v_station_day_max` reads `obs_primary_source()`); A4 re-run: average agreement 99.0% (target 97%), 8 read below, 6 above, 53 rows of `v_settlement_agreement`. Was: pending: merge, apply `sql/ad4_82`, re-run A4 | Finding confirmed (Dallas 13 Sep: NWS KDAL 100.4 °F at :55 leaked past the ±4-minute window; the routine report was 99.0 °F). The hourly columns now read the primary source (`obs_primary_source()`, `'IEM'` until P2.1) with no minute window; `venue_round(value_c, unit)` rounds to whole degrees in the canonical unit. Live, 23 Sep, 638 settled ladders with a reading: 579 agree today → 587 with this change; the 51 left are 46 below and 5 above (P2.1's missing reports). New PGlite harness `settlement-agreement.cjs` with the Dallas, NYC and London fixtures, mutation-checked. |
| **P2.3** | Rebuild `observation_trust` from venue evidence | done (live); merged (its migration is on main; `refresh_observation_trust` ran ok 28 Sep) | plan/p2-trust-from-venue | live 17:14Z: 48 active cities, trust 0.964–1.000 (avg 0.9912), 0 below the 0.80 s5/s7 gate (was 11) | On the corrected source (P2.1 + P2.2) the station names the venue's band on 632 of 638 settled ladders (99.06%, 51 cities); of the 6 misses 4 are one bucket with the venue BELOW our reading, 0 above, 2 further. The stored trust was still fitted on the old source (Beijing, Singapore 0.69; Guangzhou 0.77). `sql/ad4_82` appends `one_bucket_up` / `one_bucket_down` to `v_settlement_agreement` (existing columns proven identical: 51 rows, EXCEPT ALL 0 both ways). `20260923170000_trust_shrunk_toward_the_pool.sql`: `refresh_observation_trust()` fits trust, `q_up`, `q_down` per city shrunk toward the pooled rate (Beta, k = 20), with rule 11: pooled prior, bounds [0,1] / [0,0.5], a 0.10 per-night step within a version, re-baseline on a new version, `observation_trust_version` + `_at` + `_n` on the row. New PGlite contract `observation-trust.cjs`. **For P3.1:** `q_up` is 0 for every city because the pooled rate is 0 (no ladder has settled one bucket above our reading), so a k = 20 prior cannot lift it; P3.1 should decide whether it needs a floor. |
| **P2.4** | Keep market state current | done (live); merged (its migration is on main) | plan/p2-close-ended-days | **A5 = 0** (was 380), live 23 Sep 16:03Z | **Hassan decided (23 Sep):** a market whose local day has ended is closed; if its temperature was not settled, that is a real issue. `20260923140000_a_market_whose_day_ended_is_closed.sql`: `market_day_ended(city, date)` (resolution_date < the city's local today); a BEFORE INSERT/UPDATE trigger on `markets` that closes an ended day and stamps new `closed_time` / `closed_reason`, so a P0.2 re-poll (which posts Gamma's `closed=false` until UMA rules) can no longer reopen it; `refresh_market_state()` closes the rest and copies the venue's confirmed winner into `winning_band_id` / `resolved_band_id` / `resolution_verified_at` / `resolution_source_used` where all are null. It runs hourly inside the existing `ad4_refresh_venue_band_resolution` pg_cron job (no new schedule). `sql/ad4_87` `v_market_settlement_gaps`: ended markets in active cities with no temperature in any of `v_station_day_max` / `fact_band_outcome` / `fact_forecast_outcome` (3 h grace, from the city's collection start), a disputed venue settlement, or a stored winner the venue disagrees with. Before, 16:02Z: 1,855 markets, 1,350 closed, 425 open with an ended day, A5 380, 0 with a winner, 851 venue-confirmed. After, 16:03Z: 1,775 closed (425 by the rule), open with an ended day 0, A5 0, 851 with a winner, 0 disagreeing with the venue, 80 open (all not ended), gaps view 0 rows (444 ms). The 34 no-temperature markets found are all in retired cities (Jinan, Hong Kong, Taipei), so the view leaves them out. First hourly cron run verified: 17:07Z `succeeded`; after it A5 = 0 and `v_market_settlement_gaps` = 0 rows (17:09Z). The plan's Gamma re-poll was not needed: the venue evidence `paper_settlement.py` already collects (Gamma + CLOB, both closed and resolved) is the source. Re-checked 24 Sep 04:45Z: A5 = 0, `v_market_settlement_gaps` empty. |
| **P2.5** | One bucket convention everywhere | done | [#114](https://github.com/hassansab00/arbdesk4/pull/114), plan/p2-canonical-for-the-browser | live 16:38Z: the three browser views read the canonical bucket; anon reads all of them and still cannot read `v_canonical_*` or the corrections | Measured 23 Sep: raw bounds differ from canonical on 9,183 of 20,161 bands and the raw unit on 667 of 1,855 markets, all dated 2025-01-20 to 2026-09-05 (every band since 6 Sep is already half-open with the right unit). Live pg_depend: 5 views read raw bucket columns (`v_band_price_history`, `v_opportunities`, `v_prediction_ladder_bands`, `v_city_day_readiness`, and `v_opportunities_candidate`, which is in no repo file and read by nothing); 0 functions. **Scripts switched:** `databank.py` (freezes `fact_band_outcome` from `v_canonical_bands`), `paper_exits.py` (bands and unit), `weather_outcomes.py` (the rule's unit from `v_canonical_markets`); checked as `service_role` live. `tests/test_one_bucket_convention.py` lists every raw read in `scripts/` and every raw bucket statement in `sql/`, mutation-checked. **Incident, 23 Sep 16:23:22–16:26:05Z:** the three owner-rights views were switched to the canonical views live and every anon read of them (and of `v_band_ladder`, `v_trade_plan`, `v_prediction_ladder`, …) failed with `permission denied for table proprietary_data_corrections`: `v_canonical_*` are `security_invoker`, which checks the base tables as the querying role even through an owner-rights view. The equivalence checks had run as the owner. Reverted in 2 min 43 s; anon reads re-checked (40,781 / 1,760 / 17,611 rows). A test now pins the rule. **Hassan chose (a), 23 Sep:** `20260923150000_the_browser_reads_the_canonical_bucket.sql` sets `security_invoker = false` on `v_canonical_bands`/`_markets` (still granted to `service_role` only), and `v_band_price_history`, `v_opportunities` and `v_prediction_ladder_bands` read them. Rehearsed as anon in a rolled-back transaction, then applied; as anon at 16:38:36Z: 41,154 / 1,760 / 17,611 rows, dependents all readable, `has_table_privilege(anon, …)` false on both views and on the corrections; 7,340 ladder rows (21 Aug–5 Sep) now carry corrected bounds. `paper-contracts.cjs` asserts both halves and fails with the incident's error without the migration. The options were: (a) set `security_invoker = false` on `v_canonical_bands`/`v_canonical_markets` (anon still has no grant on them or on the corrections, but owner-rights views could read through them), or (b) leave the anon views raw. Cost of (b), measured: `v_band_price_history` and everything on `v_opportunities` read only today onward, where raw = canonical (40,781 and 880 rows, EXCEPT ALL 0 both ways); `v_prediction_ladder_bands` (and `v_prediction_hindsight` on it) shows raw bounds on 7,340 of 17,611 rows, 21 Aug–5 Sep. `v_city_day_readiness` is invoker itself and today-onward, so it stays raw either way. |
| **P2.6** | Real forecast issue times | done (live); merged (its migration is on main) | plan/p2-forecast-issue-times | live 16:55Z: `v_forecast_issued` over 77,183 rows; 2 day-ahead rows issued on the local target day now left out of skill | Measured 23 Sep, `run_at` per writer: NWS (2,609 rows) = its `updateTime`, 2.28 h before our fetch; Open-Meteo live (41,744) = our fetch time; previous-runs backfill (32,830) = synthetic midnight UTC of for_date − lead, on 10,920 rows not even the stated lead in local time. `20260923160000_when_was_the_forecast_issued.sql`: a view (not a 77k-row backfill: the DB is at 131% of the tier) giving `issued_at` + `issued_at_source` (`provider_update_time` / `ingest_time` / `ingest_time_true_issue_unverified`), plus `issued_local_date`, `issued_lead_days`, `same_day_issue`, which are null where the issue time is only an ingest bound. As-of reads (`regime._forecasts_for_date`, `_history_disagreement`, `probability_engine._forecast_for`) cut on `issued_at`; live pricing still reads the table unchanged. `measure_skill.py` drops lead ≥ 1 rows issued on the local target day. **Rehearsal caught** a derived same-day flag on all 32,830 backfill rows, which would have emptied day-ahead skill; fixed before applying. **Deliberate consequence:** backtest city-days with a forecast knowable by local midnight drop from 5,076 to 1,164 (first 6 Sep), because the backfill's true issue time is unverified (open-meteo.com unreachable here; P7.2 verifies it and one CASE branch restores them). Backtests run only when queued by hand. Not yet verified: the 04:00 UTC `measure_skill` run on 24 Sep reading the view. |
| **P2.7** | Label live-weather sources | done (live), merged ([#117](https://github.com/hassansab00/arbdesk4/pull/117), 23 Sep; "PR open" corrected 5 Oct) | plan/p2-label-live-weather | live 17:05Z, as anon: 0 of 37 model-fed cities have a floor above their station series (was 10); station cities unchanged (0 of 11) | Measured 23 Sep: `live_weather` is Open-Meteo **model** output for 37 of 48 active cities. `refresh_live_weather_timing()` folded that value into `running_max_c` (and kept it all day), and `v_city_observation_health` fed it into the floor: 10 cities' floors sat above everything their station measured, Seoul 23.2 vs 21.0 °C. Fixed at the source (the timing function folds only `source_kind = 'station'` values; kept extremes too), in the view (`latest_temp_today_c`, `stored_running_max_c`, the basis and the note are station-only; `v_city_running_max` gains `live_source_kind`), and behind both: `probability_engine.measured_floor()` caps any floor at the station series unless the live row is a station, and `signal_engine` falls back to `live_weather.running_max_c` only for a station. Rehearsed live in a rolled-back transaction: 11 station cities 0 changed; 10 model floors fell to the station series (Seoul 23.2→21.0, Toronto 17.9→16, Amsterdam 21.6→20, Tel Aviv 31.2→30, Cape Town 21.2→20, Karachi 36.9→36, Jeddah 36.8→36, Warsaw 15.7→15, São Paulo 16.5→16, Moscow 17.1→17). `observation-health.cjs` gains the model cases (mutation-checked: fails with the Seoul message on the old SQL). `live_weather.py` (manual fallback) sent UTC dates only, an empty window whenever the 3 h fell in one UTC day; now sends sts/ets. **Metadata, evidence from the venue's current rules text:** all 48 active cities' rules cite `weather.gov/wrh/timeseries?site=<own ICAO>`, none Wunderground. 34 stale Wunderground `resolution_url` values set to the cited WRH URL (the old URLs stay rebuildable from `wu_path`, checked in the same transaction); the three wrong `wu_path` values (Toronto `cn/jinan/ZSJN`, Zhengzhou `id/jakarta/WIHH`, Ankara `tr/`) set from each row's own URL; `nws_station_id` = ICAO for the 11 US cities. Root cause of the null station ids: n8n P1.3 never loaded `icao` and PATCHed `nws_station_id = null` every run over what P1.2 wrote; template and live workflow fixed and published (version f80be4ad). Not yet verified: the next P1.3 run leaving the station ids in place. Checked 23 Sep 22:0xZ, after the 21:46Z P1.3 run (`P1.3_nws_forecast` ok): all 11 active US cities still have `nws_station_id = icao`. |
| **P2.8** | Collect every forecast model, not one blend | **live**: table and nightly ingest (`ingest_forecasts` ok 28 Sep; `weather_forecast_models` 4,075 rows mirrored 28 Sep) | plan/p2-every-forecast-model | pending: at least 5 models with a lead-1 forecast for every date of the last 7 days, per active city | 23 Sep: `weather_forecasts` had one Open-Meteo series per city plus `nws` for 12. The previous-runs ingest now also asks, in one extra request per city, for `ecmwf_ifs025`, `gfs_seamless`, `icon_seamless`, `ukmo_seamless`, `jma_seamless`, `gem_seamless` and `meteofrance_seamless`. Rows go to the new `weather_forecast_models` table (live 23 Sep, service role only, mirrored by P1.7, tracked for freshness), never to `weather_forecasts`: `_forecast_for` takes the newest shortest-lead row of any model, and per-model rows would tie with best_match on run_at. A model request's failure is counted apart and cannot fail the job or start a paid continuation. Read timeout 100 → 30 s: on the 23 Sep 08:31Z run five timeouts cost about 17 of 22 minutes (log), while a city that answered took about 2.3 s. `forecasts.yml` minutes held at 22.0 (was 18.5) until timed. **Not verified:** the multi-model response shape (`temperature_2m_previous_day<N>_<model>`) and which models the previous-runs API accepts. open-meteo.com is not reachable from this machine, so the first run's `ingest_log` detail (`model_rows`, `models_without_rows`) is the check.<br>**First runs, 24 Sep:** the multi-model backfill reached back to 20 Aug and took several links to catch up (forecasts.yml 08:46-09:09Z and 09:09-09:28Z; the daily's forecast step 20.5 min). By 09:56Z it had caught up: all 7 models, no chunk unreached, 819 current-run rows, 9 current-run requests unreached. Steady-state minutes are measured on 25 Sep; MEASURED_MINUTES stays held until then. |
| **P2.9** | Honest training record for the desk weather model (v2.2) | **part 1 done** (#194): the record, its measurement, the leaky fit barred from promotion. **part 2 built** (plan/p2-9-station-model): the record extends nightly, the station model fits nightly in shadow, the engine prices from the P3.9/model blend behind `settings.station_mos_pricing` (**on since 27 Sep 08:23:30Z**, at Hassan's request; first run verified, see P3.9) | #194, plan/p2-9-station-model | **The record** (`data/training/previous_runs/`, README there): Open-Meteo Previous Runs, 14 Jul 2025-25 Sep 2026, every active city, leads 1 and 2, every window ending by 17:00 local so a run published within ~7 h is out before the local-midnight cutoff (publication delay assumed, not verified run by run: P2.6/P7.2). best_match heating variables 42,144 rows (48 x 2 x 439); the seven models' maxima 292,655 rows. Fetched 26 Sep through pg_net (the sandbox's shared IP was over Open-Meteo's daily limit), 96 requests (48 cities x (heating variables, seven models)), each 14 hourly series over 439 days, reduced to days in SQL. **The measurement** (`tools/experiments_p29_honest_mos.py`; walk-forward, every test month Nov 2025-Sep 2026 fitted only on days before it; P3.9 replayed with its own `fit`/`combine`, refitted daily on the 45 days before; labels `derived_city_day_features.max_c`; scored on the city-days every method has, bootstrap by date). Lead 1, 15,653 city-days, 329 days, 48 cities: raw best_match MAE 1.325 C / same whole degree (city unit) 23.2%; P3.9 0.938 / 33.5%; honest MOS (ridge per city on the residual from the seven models' mean, shrunk to a pooled fit, recency-weighted; inputs: that mean, spread, 4 model deviations, best_match 08:00 temperature and dewpoint depression, 09-17 dewpoint/cloud/wind, radiation, rain, pressure, last known station max, season) 0.915 / 34.2%; **blend (mean of P3.9 and MOS) 0.902 / 34.7%**. Blend vs P3.9: MAE +0.037 [0.032, 0.042], whole degree +1.2 pts [+0.6, +1.8], better in 11 of 11 months. MOS vs raw: +0.410 [0.392, 0.427]. Lead 2, 15,785: raw 1.445 / 21.8%; P3.9 1.055 / 30.4%; MOS 1.047 / 30.0%; blend 1.029 / 30.9%; blend vs P3.9 +0.026 [0.021, 0.030], +0.5 pts [+0.05, +1.0], 10 of 11 months. Before the 17:00 windows the same run with whole-day rain and radiation gave lead-1 blend 0.901 / 34.8% - the change is noise. An earlier version of the script (37 cities, MOS on best_match alone) measured the heating variables at 0.069 C [0.060, 0.078] over a MOS on the forecast maximum alone. **Acceptance** (forward gain in `derived_model_promotion` before and after, per lead): before = the leaky fit, 0 of 392 promoted, -0.969 C on average (26 Sep). After = part 2, when the honest model writes forward rows. | `weather_model.TRAINS_ONLY_ON_ADVANCE_INFORMATION = False` (the fit reads observed afternoon wind, cloud and rain from `derived_city_day_features`); `model_promotion.decide` adds the rule `trained_only_on_what_was_known_in_advance` to every verdict and turns a would-be `promoted` into `rejected` while the flag is false (its evidence still shown). Live effect: none today (0 promoted). Tests: `test_a_fit_trained_on_the_afternoon_it_predicts_is_never_promoted`; the evidence tests pass `advance_only=True`. **Part 2 design:** a nightly job appends the last days to the record (same windows, ~100 weighted Open-Meteo calls), fits the MOS with Rule 11 guards (prior = pooled fit, bound on the correction, a minimum per-city sample, a bounded nightly step, version on every row), writes forward rows for the open days from the current runs, and scores itself walk-forward; the engine then prices from the P3.9/MOS blend behind a switch, after the same checks P3.9 gets. **Part 2 (26 Sep).** `scripts/honest_record.py`: the record's daily rules in Python (Postgres half-up rounding, every window by 17:00); four real days of Amsterdam's raw answer reduce to the committed rows text for text (8 best_match, 56 model rows, `tests/fixtures/previous_runs_amsterdam_2025-07-18_4days.json`). `archive_observations.yml` appends the last 10 days nightly (2 requests a city) and commits `data/training` with the mirror. `scripts/station_mos.py` in `pipeline_daily` (6a3, after P3.9): per city and lead a ridge on the residual from the seven models' mean, pure Python by sufficient statistics (a fit 3.4 s, measured locally on the full record); the last station max it may see is lead + 1 days before the target, because it runs at ~05Z before the eve has ended (re-measured that way: lead 1 blend vs P3.9 +0.036 [0.031, 0.041], +1.1 pts [+0.5, +1.6], 11 of 11 months; lead 2 +0.027 [0.022, 0.031], +0.6 pts [+0.2, +1.1], 10 of 11); trains only on days before yesterday (yesterday has not ended west of about UTC-5 at 05Z). Rule 11: prior = pooled fit (its prior zero correction), bound |correction| <= 4 C, a city under 90 days uses the pool, a night moves a city's prediction on its own recent average day by at most 0.25 C (else that fraction of the step), version `station-mos:<as_of>:<hash>` on every row; each night scores itself on the last 30 days with a fit that ended before them against P3.9 replayed the same way (locally on 26 Aug-24 Sep, 1,440 city-days: models' mean 1.080, P3.9 0.836, model 0.825, blend 0.8125). Writes `derived_mos_coefficients` and `derived_mos_forecast` (migration `20260926150000`, applied live; service role only; mirrored; freshness spec rebuilt live in the guarded REPEATABLE READ transaction: 62 old rows identical both ways, owner/ACL/options/comments unchanged, 64 now, anon reads 64). Engine: `_blend_station_model` swaps P3.9's centre for the blend only where the model's row was built against the same P3.9 version, both versions in the reasons; all or nothing. Tests: `tests/test_the_honest_station_model.py` (16), `tests/database/station-model.cjs`. **Not yet run on a runner**: the sandbox cannot reach Open-Meteo (429) or the REST key; first real runs 27 Sep 02:36Z (append) and ~05Z (fit). **Wall-clock days (26 Sep, late).** Measured on the 48 saved answers: with `timezone=auto` Open-Meteo returns the whole range at ONE fixed offset, the city's offset at the moment of the request (every series exactly 439 x 24 h, no daylight-saving step anywhere; Wellington +13 for July). So a daylight-saving city's winter days sat an hour off, and a day re-fetched in another season would change. `honest_record` now asks `timezone=GMT`, reaches a day further each side, and groups hours by the city's IANA zone (`local_stamps`); the record was rebuilt from the same answers through that code: 6,336 of 42,144 best_match rows changed, all in daylight-saving cities, mostly Nov-Mar (and Wellington's winter); `tmax_00_17_c` moved 0.042 C on average, 5.3 C at most. Re-measured on the corrected record (lag as the nightly job sees it): lead 1 raw 1.324 / 23.4%, P3.9 0.934 / 33.7%, model 0.912 / 34.2%, blend 0.898 / 34.8%; blend vs P3.9 +0.036 [0.031, 0.041], +1.1 pts [+0.5, +1.7], 11 of 11 months; lead 2 +0.026 [0.021, 0.031], +0.5 pts [-0.0, +0.9], 11 of 11. Tests: wall-clock days in both seasons and hemispheres, the 25-hour autumn day, whole days only at the request's edges. **The same flaw is in `ingest_forecasts.py`** (P3.9's feed, `timezone=auto`); it re-fetches only its last 10 days, so its rows are right except around a daylight-saving change (Wellington's is 27 Sep; Europe 25 Oct; US 1 Nov); fixed next. **Labels whole days only (26 Sep, late):** `station_mos.load_labels` keeps a station maximum only once its local day has ended (see P3.9), both as the label and as the last maximum a forward row starts from; the step runs after "Derived recompute". **Re-measured on whole-day labels (26 Sep, late; the 43 partial rows removed):** lead 1 raw 1.324, P3.9 0.934, model 0.909, blend 0.898 / 34.75%; blend vs P3.9 +0.036 [0.032, 0.041], whole degree +1.0 pts [+0.4, +1.6]; lead 2 blend vs P3.9 +0.026 [0.021, 0.030]. The conclusion stands. **27 Sep check-in (06:30Z).** `P2.9_honest_record` (archive_observations 02:42Z) partial: 7,480 rows, 17-26 Sep, unreached amsterdam, moscow, lucknow, paris; main now holds best_match 42,234 rows and models 293,313 through 26 Sep (26 Sep: 45 and 47 cities). `P2.9_station_mos` (05:18Z) partial (unreached moscow, lucknow, paris, houston): 96 cells, 88 forward, 83 with P3.9, stepped 0, pooled_cities 0, version `station-mos:2026-09-27:8ea2d54103`; held out 27 Aug-25 Sep, lead 1 n 1,440: base 1.0756, P3.9 0.8367, model 0.8287, **blend 0.8137**; lead 2: 1.1793, 0.9518, 0.9600, **0.9407**. Rows checked: all 83 blends equal (mos + p39)/2, and every p39_c and p39_version equals the live P3.9 row. **The blend switch stays off until P3.9's own prices are verified** (08:36Z), so the two changes are verified one at a time. **Found 27 Sep, fixed (plan/checkin-2026-09-27b):** the 05:15Z station model had no forward row for moscow, paris, lucknow and houston: their multi-model request to api.open-meteo.com timed out at 60 s twice (log 05:18:12-13Z), so those four priced on P3.9 alone that day; the 02:42Z record append missed amsterdam, moscow, lucknow and paris the same way (those days are re-read by the next nights' 10-day append). `honest_record.fetch_each` now asks every city still missing a part once more after the pass (10 s later), keeping any part the first pass got; both the forward rows and the append use it. Whether the second ask gets an answer is not yet measured. **28 Sep:** the #207 retry reached houston, lucknow, moscow and paris (P2.9_station_mos: unreached []); all four have a lead-1 blend. Lead 2 (30 Sep) has no blend for austin, chicago, dallas, houston and panama_city because P3.9 wrote no corrected forecast for them for 30 Sep (38 of 48 cities); why is not established. **The honest record did not append on 28 Sep:** `honest_record.py` hit archive_observations' 5-minute step timeout (Open-Meteo previous-runs read timeouts of 60 s on 8 cities) and was killed before it writes, so nothing partial was written and its 10-day window asks again tonight. The job is marked failed each time this happens. Proposed fix, not made: stop fetching at a deadline inside the step and write what was fetched. **28 Sep:** the 02:41Z append lost the whole night: eight cities' previous-runs requests read-timed out and the 5-minute step was killed before writing (the record stayed at 26 Sep). [#239](https://github.com/hassansab00/arbdesk4/pull/239) gives the run a 240 s deadline that no request waits past, and writes what arrived (partial); the next night re-asks the last 10 days. **29 Sep:** the honest record finished inside its deadline (the archive job succeeded, 13.3 min): `P2.9_honest_record` partial, 7,360 rows (6,440 model, 920 best-match) for 19-28 Sep, 48 cities asked; unreached toronto, istanbul, moscow, warsaw. `data/training/previous_runs` reaches 28 Sep again (models_daily 644 rows and best_match_daily 92 for that date; committed by the mirror step, 1c1b64f). |
| **P2.10** | The whole Open-Meteo feed, archived runs (v2.2) | **part 1 live** (28 Sep; first night 29 Sep): the ensemble record, nightly in archive_observations | this PR | first night (29 Sep 02:49Z): `P2.10_ensemble_record` partial, 267 rows new and added; runs gfs025 init 28 Sep 18:00Z (available 23:41:48Z) and ecmwf_ifs025 init 28 Sep 12:00Z (available 29 Sep 00:17:46Z); 24 of 48 cities unreached for at least one model (20 both, 4 gfs025 only). `data/training/ensembles/ensemble_daily.csv.gz` committed by the mirror step (1c1b64f, 267 rows). Spot check, 30 Sep: Tokyo ensemble means 22.23 C (ECMWF, 51 members) and 22.36 (GFS, 31) against the corrected combination's 21.04; Seoul 23.85 and 22.55 against 24.57. The P3.10 test, counted 29 Oct: 1,172 / 1,192 city-days, the daily fold 2 / 3 dates, below the first look (section above); first look about 17 Nov | Hassan, 28 Sep: "new information first". Budget measured 28 Sep: 2,058-3,792 weighted Open-Meteo calls a day now (free limit 10,000). Ensemble members are kept ~4 days only (96 of 168 hours of past_days=7), so the record starts now: ECMWF 51 and GFS 31 members, daily maxima per local day with run init and publication times, `data/training/ensembles/`. Single Runs (ECMWF IFS) has runs from between 1 Apr and 1 May 2026 with low cloud and 850 hPa; Previous Runs has radiation but no cloud layers or 850 hPa. The heating variables already collected (P2.9) improve the model by 0.027 log loss but add nothing to the price (P3.10 Q7). |
| **P3.1** | Fix the floor atom (critical) | done | [#119](https://github.com/hassansab00/arbdesk4/pull/119) | **accepted on the 19:39–19:42Z run, 23 Sep** (first after #119): 47 floored ladders of 78. Top pick one bucket below the reading **0** (baseline 17 of 48 at 13:39Z); top pick at the reading's bucket 25. A6: impossible buckets priced over 5% **0**, top pick impossible **0**. The mass on impossible buckets is 0.0001: 0.000001 per bucket, the engine's deliberate storage floor (`PROB_FLOOR = 1e-6`), not assigned mass. baseline 23 Sep, prices of 13:39Z (old engine): in **17 of 48** floored ladders the top pick was the bucket just below the day's venue-read maximum (the London case); under the P3.1 rule impossible mass 0.0002, 0 impossible top picks | `probability_engine`: R = `venue_round(floor)` (Python twin of sql/ad4_82, half away from zero), b_R holds R, final max = max(R, X): b_R gets the atom A = P(X settles at or below b_R), buckets above keep their Normal mass, buckets below get nothing; then q_down·A moves one bucket down and q_up·A one up, from each city's P2.3 fit (`cities.observation_q_*`, read through `common.get_cities`) or the plan's pooled defaults 0.02 / 0.05, named in the reasons. `impossible_band_ids()`: entirely below b_R − 1. `OBSERVED_FLOOR_TOLERANCE_C` deleted. `tests/test_floor_atom_lands_in_the_right_bucket.py` (London, °F 80, above the ladder, venue rounding, 40-seed property test); the tolerance-era tests restated as the measurement layer. `tools/audit_baseline.sql` A6 now uses the P3.1 rule. **Found, for P6:** the intraday pipeline is scheduled 6×/day but `ingest_log` shows 2–3 probability runs a day (23 Sep: 04:xx and 13:xx only). Acceptance: A6 = 0 and top-pick-one-below-reading ≈ 0 on the next intraday run. |
| **P3.2** | Stop pricing after the local day ends | done | plan/p3-priceable-markets | **A7 = 0** on 24 Sep 04:45Z: 0 of the 1,573 `band_probabilities` rows written since the #120 merge (~17:35Z 23 Sep) fell after their market's local day. baseline, 7 days to 23 Sep: **A7 = 5,401** rows priced after the local day ended; 310 market-runs of 10 western cities skipped while their local day was live | `20260923180000_a_priceable_market_is_one_whose_local_day_has_not_ended.sql`: `v_priceable_markets` = active city, not closed, `resolution_date >=` the city's local today (service_role only). Both `_upcoming_markets()` read it, with no UTC bound on top; the divergence and promoted-model caches now start one day behind UTC (the earliest local date any market can be live on) instead of the UTC date. At 17:25Z old and new rules picked the same 80 markets (they differ only between 00:00Z and western local midnight, and in P2.4's up-to-an-hour close window); no retired city had an open market. Live 17:29Z as service_role: 80 priceable, 48 cities. New PGlite contract `priceable-markets.cjs` (Honolulu/Auckland, retired, closed, no timezone). |
| **P3.3** | Gate the trajectory on fresh readings | done | [#121](https://github.com/hassansab00/arbdesk4/pull/121) | rehearsed 23 Sep 17:3xZ: the trajectory would fire for **22** city-hours (fresh, trustworthy, applied) vs **3** before; `local_hour` moved to the reading's hour for 45 of 48 cities | `v_city_observation_health` / `v_city_running_max` append `latest_reading_at` and `latest_reading_c` (the newest reading of today's station series; existing columns proven identical in one transaction, EXCEPT ALL 0 both ways). `v_city_trajectory_now` takes `local_hour` from that reading, not from `now()`, and carries the reading and its time. `_trajectory_for` prices from `latest_reading_c` and requires `timing_trustworthy` and an age ≤ 75 min (`TRAJECTORY_MAX_READING_AGE_MIN`), otherwise falls back to the forecast with reason `trajectory_skipped:stale_reading`. Side effect of P2.7 fixed here: the trajectory read `live_weather.temp_c`, which P2.7 made station-only, so it had gone quiet for the 37 model-fed cities (3 of 26 applied city-hours had a temperature); it now stands on the station series every city has. Measured 17:32Z: series readings a median 63 min old, 35 of 48 within 75 min. Tests: stale falls back with the reason, untrustworthy falls back, fresh applies. |
| **P3.4** | Forward-only fits with a significance gate | **live**: nightly fits ok 27-28 Sep (trajectory 1,152 cells, post-processing 399), applied 0: the gate (>= 20 days, forward lower bound > 0) is not met yet | plan/p3-forward-only-fits | before, 23 Sep 09:25Z fits: post-process **72 of 399** cells applied (320 had no gain), trajectory **459 of 1,176** city-hours; after: pending the next run, whose `ingest_log` detail (`forecast_postprocess`, `trajectory`) carries the applied counts and the applied cells' aggregate forward gain with its 90% interval | New `scripts/walk_forward.py`, shared by both learners and P3.8.<br>**Folds:** expanding-window `walk_forward_folds`. The first block is history only.<br>**Score:** the published buckets, by RPS, through `compute_band_probabilities` (P3.1 atom and q layer included).<br>**Gate:** ≥ 20 forward-scored days and a day-block bootstrap 90% interval above 0, via `model_promotion.bootstrap_interval`.<br>**Post-process:** forward blocks on the desk-wide calendar. K for each block is chosen only on dates before it; the city pool is cut at the block start. `blocked_folds` is gone.<br>**Trajectory:** fits on a climb profile as of the day before. `v_trajectory_evidence` appends `climb_left_asof_c`, `climb_sd_asof_c` and `climb_n_asof`; applied live 23 Sep, with the old 12 columns proven identical (13,557 rows, EXCEPT ALL 0 both ways) and read as anon. All 12,269 verified rows carry an as-of profile, which differs from the all-days profile by 0.058 °C on average.<br>**Trajectory evidence:** verified finals only. The 973 rows where our maximum is above the venue's are now kept and scored through the measurement layer.<br>**Pooled fallback:** an hour that fails alone is tried with its block of hours (0–7, 8–11, 12–15, 16–23), pooled by day. If that fails too, it stays on the public forecast.<br>Earlier finding kept: Hassan asked 23 Sep whether each city learns why it misses. Measured then: priced day-ahead MAE 1.12 °C over 49 cities (raw 1.27); the equal-weight bias correction made 21 of 49 cities worse (Chicago raw −0.6 → priced −1.6 °C); picking each city's best model + bias on older days and scoring the last 20 gave 1.23 vs 1.21 for the plain model mean (no gain, 12 of 35 cities under 1 °C). Two gaps to add here: per-city model weighting (the engine prices whichever of 3 models ran last), and a bounded recent-bias term on the day-ahead path (P7.2 has one only for the same-day model).<br>**First run, 24 Sep 09:34Z:** gate working as designed, nothing applied yet: post-processing 399 cells, trajectory 1,152 cells, `applied 0`, `applied_days 0` (the forward gate needs 20 days and a 90% interval above 0). |
| **P3.5** | Fix the skill sample size | done in code, merged ([#129](https://github.com/hassansab00/arbdesk4/pull/129), 23 Sep; "PR open" corrected 5 Oct); acceptance on the next `pipeline_daily` run (not re-checked) | plan/p3-skill-sample-size | pending: `derived_forecast_skill.n_days` equals distinct scored dates per city and lead | `measure_skill.newest_per_date_lead`: `by_lead` (the number every sigma is priced from) takes one row per (date, lead), the newest run whichever model, which is the row `_forecast_for` prices. `by_model_lead` keeps every model's own row. Measured 23 Sep: the latest skill `n_days` ran **1.61–1.78×** the distinct settled dates in `fact_forecast_outcome` at leads 1–7 (1.08× at lead 0). That is not the plan's 2.4×, and the two sources cover slightly different dates, so the exact reduction is read on the next run. Earlier finding kept: Also measured 23 Sep (for this step, not changed in P2.6): `one_row_per_run_key` keeps the newest run per key, so lead-0 skill is scored on runs fetched at 21.9 h local on average (MAE 0.91 °C over 582 city-days), while runs fetched before 09:00 local miss by 1.20 °C. Lead-0 sigma is therefore measured on forecasts sharper than a morning price sees. Choose the lead-0 run by the time pricing happens.<br>**Accepted 24 Sep 10:12Z:** `derived_forecast_skill.n_days` / distinct scored dates = 1.003 at leads 2-7 (was 1.61-1.78), 0.978 at lead 1, 0.901 at lead 0 (48 cells each). |
| **P3.6** | Re-measure calibration after the fixes | **doing**: 15 of 30 settlement dates (28 Sep). T fitted 1.30 on 10 dates made the 5 held-out dates WORSE (Brier 0.7762 -> 0.7804), so not applied. Cadence change requested 28 Sep: see the row | plan/calibration-learns-frozen-calls | live 26 Sep: `v_calibration_evidence` 6,683 bands, 608 city-days, 13 dates (13-25 Sep), 0 priced at or after the local day's start, not readable by anon. The repo's own `fit_temperature` on that data (607 complete ladders): fitted on 430 ladders (13-21 Sep) T=1.365; on 177 held-out ladders (22-25 Sep) it made things worse, Brier 0.7563 -> 0.7651, log loss 1.5988 -> 1.6475. Reliability of the day-ahead probability (stated vs won, 13-25 Sep): 0-0.1 n=3,506 0.027/0.021; 0.1-0.2 n=1,323 0.145/0.156; 0.2-0.3 n=526 0.242/0.255; 0.3-0.4 n=191 0.341/0.346; 0.4-0.5 n=47 0.427/0.511; above 0.5 n=23, overconfident (e.g. 0.5-0.6 n=16, 0.569/0.188). | **Found (Hassan asked 26 Sep whether calibration must be made solid and adaptive):** `calibration.py` learned from `fact_band_outcome.model_prob`, the latest pricing before settlement: over the last 30 days 0 of 673 city-days priced before the local day, 338 in its afternoon, 335 after it ended. The live map (T=1.999937, applies false, gate unmet at 15 of 30 dates) would have been applied to the desk's forecasts once the gate opened. **Fixed:** migration `20260926100000_calibration_learns_frozen_calls.sql` adds `v_calibration_evidence` (the raw probability of the last pricing before the local day, per verified band). The fitter reads only that. Its map carries `evidence_scope frozen_day_ahead_v1`, and the engine applies only that scope (`CALIBRATION_EVIDENCE_SCOPE`), so the old hindsight map is refused even if marked applies. Rule 11: prior T=1, bounds [0.5, 2.0] (this module's priors), the existing gate as minimum sample, at most 25% change per night from the applied map (the plan's P5.8 guard), `calibration_version` on every band row, held-out dates only. The old market 'context' Brier (same late cutoff) is removed; the like-for-like market comparison is `v_checkpoint_scoreboard`. **What the numbers say:** on frozen forecasts the day-ahead ladder is calibrated below 0.5 and a temperature does not help out of sample. Its weakness is skill, not confidence: the same days' market favourite won 148/284 against the engine's 105/284 (`v_prediction_hindsight_summary`). Intraday calibration per checkpoint is the belief layer's job (P5.3, learning from `prediction_checkpoints`), run nightly by P5.8. **27 Sep check-in (06:30Z).** **The nightly re-fit failed** (05:12Z, `calibration` attention): `rest_all() missing 1 required keyword-only argument: 'order'` - the `settings` read added on 26 Sep (4c7afa4) has no `order`, and nothing in the suite executed that line. The map was not in use (gate: 15 settlement dates of 30), so no price changed. Fixed (plan/checkin-2026-09-27) with `tests/test_rest_all_calls_are_ordered.py`, which parses every `rest_all` call in scripts/ and tools/ - it fails on the old line and passes on the fix; it was the only such call. **Cadence (28 Sep, Hassan's decision, #238).** `scripts/calibration.py` now: below `WEEKLY_MIN_DATES` (7) settlement dates nothing can apply and the inactive fit is written nightly, as before. From 7 dates the map is updated every `UPDATE_EVERY_DAYS` (7) days (`schedule`): fitted on every complete ladder, moved from the T in force by the evidence weight `dates / 30` (`step_toward`, then the 25% step and the [0.5, 2.0] bounds), and applied only if it beats the raw ladder on the later dates it never saw (Brier gain >= 0.001 and a lower log loss, unchanged). When the evidence first reaches 30 dates, a full recalibration at full weight runs that night whatever the weekly clock says; the weekly updates after it are full-weight. On a night that is not due, `settings.calibration_map` is not written; the night's fit is logged as a diagnostic, with what is actually in force, so `v_calibration_status` and the Predictive page stay true (their wording updated). A same-night re-run repeats the night's update (P5.14). **Measured before shipping (28 Sep evidence, held-out dates 24-27 Sep, 179 ladders):** Brier 0.7726 raw, 0.7758 at T=1.15 (the first weekly update's weighted move), 0.7781 at 1.25, 0.7792 at 1.30; log loss 1.7111 raw, 1.7152, 1.7210, 1.7246. Every flattening makes the held-out days worse, so the first weekly update (29 Sep) should not apply: the day-ahead ladder lacks skill against the market (state block above), and temperature does not supply skill. Tests: `tests/test_calibration.py` (+7). **First weekly update (29 Sep 04:59Z, `calibration` log and `settings.calibration_map`):** update_kind weekly; 16 settlement dates, evidence_weight 0.5333 (16/30); T_fitted 1.2644, T = 1 + 0.5333 x 0.2644 = 1.1410, inside max_step 0.25 and bounds [0.5, 2.0]; updated_on 29 Sep, next_update_on 6 Oct; **applies false**: on the 5 held-out dates (226 ladders) Brier 0.7683 -> 0.7716 and log loss 1.6822 -> 1.6901, both worse. v_calibration_status as anon: state fitted_not_applied, validation_improves false. |
| **P3.7** | Small engine fixes | done in code, merged ([#130](https://github.com/hassansab00/arbdesk4/pull/130), 23 Sep; "PR open" corrected 5 Oct) | plan/p3-small-engine-fixes | tests only; nothing to apply live (the ad4_58 change is a header comment) | (1) A post-processed width is floored at 0.25 °C (`POSTPROCESS_SIGMA_FLOOR_C`, pinned equal to `forecast_postprocess.SIGMA_FLOOR_C`) as the fit itself does. (2) `forecast_provenance()` decides the forecast label from what the engine did. Before, it compared the centre to the model's prediction, so a trajectory firing on a promoted model filed the price under the public forecast. Now the label is the model, with `trajectory:<hour>h:` on top. (3) The ad4_58 header no longer says skill starts at lead 1: lead-0 rows exist since 18 Sep, 48 cities in the 23 Sep run (measured), and the view's `lead_days` join already uses them. |
| **P3.8** | The hit tournament: nightly per-city learning loop on the winning bucket | v1 live in shadow, runs nightly (`hit_tournament` ok 27-28 Sep); **part 2 todo** | plan/p3-hit-tournament | pending: the first run writes `derived_hit_summary` (per unit and lane: forward champion vs live engine vs market, hit rate and log loss, with 90% intervals) | `scripts/hit_tournament.py`, step 7c of `pipeline_daily.yml` (no new schedule).<br>**Recipes:** centre (each model / mean / median / inverse-error weights shrunk to equal) × bias (none / long shrunk / recent EWMA, half-life 5 days, ±1.5 °C) × width (0.8–1.6 × the recipe's own training RMSE). Priced by `compute_band_probabilities` on the canonical ladder.<br>**Scoring:** forward twice. Each day is priced from days before it, and the champion for each day is chosen from days before it (the city's own best only after 20 days and a bootstrap gate over the pooled choice). So the tournament's own selection is graded out of sample. Measured against the live engine's price and the market's at 18:00 local the evening before (`d1_eve`).<br>**Lanes:** `asof` (issue time known) may one day promote; `research` (Open-Meteo previous-runs at nominal lead 1, issue time unverified) never does.<br>**Rule 11:** bounded parameters; max step per night (bias ±0.3 °C, width ±10%, weight ±0.10) against `prev_params`; `recipe_version` on every recipe row.<br>**State:** `shadow`. The engine does not read recipes yet; that is part 2, together with `recipe_version` on `band_probabilities`, once a recipe can pass (20 settled days minimum).<br>**Evidence live 23 Sep:** `v_hit_ladders` 8,753 buckets / 798 settled city-days (656 with a verified maximum, 450 with a live price and 401 with a market price by the cutoff); `v_hit_forecasts` 759 as-of rows (`open_meteo_forecast` 611 in 51 cities, `nws` 148 in 11) and 793 research rows. Read as service_role; anon refused.<br>**P2.8 extension:** the forecast job also captures each model's CURRENT run for the next 3 local days (`open-meteo-models-current`, stamped with the fetch time). Previous-runs values reach the table on their own target day, after the cutoff, so without this no per-model forecast would ever count as known the evening before.<br>**Synthetic night:** 48 cities × 60 days × 3 models took 16.7 s a lane. Minutes held: `pipeline_daily` 30.0, `forecasts` 24.0; scheduled total 2,992 of 3,000.<br>Baseline: Baseline, `v_city_hit_history` 13–22 Sep day-ahead: top pick hit °C 31.3% (294 city-days) vs market 43.8% (283); °F 27.0% (89) vs market 47.1% (87). Settled city-days with a venue winner: 758, 26 Aug–22 Sep, 48 cities.<br>**First run, 24 Sep 09:37Z** (`derived_hit_summary`, d1_eve, forward): as-of lane, C 213 days: champion log loss 1.691 vs live 1.719 (gain vs live +0.030, 90% [+0.004, +0.080]) vs market 1.649 (gain vs market -0.003 [-0.305, +0.057]); hit rate champion 28.6%, live 33.2%, market 44.3%. As-of F 64 days: champion 1.641 vs live 1.908 (+0.282 [+0.159, +0.353]) vs market 1.473 (-0.162 [-0.291, -0.136]). The research lane (issue time unverified, never promotable) shows larger gains. Reading: a forward recipe beats the live engine in both units; nothing beats the market yet, and in F the market is ahead by a clear interval.<br>**24 Sep, Hassan's review of the city cards (San Francisco favoured 81 F at 2c while NWS said 73.4 F):** the engine prices from Open-Meteo alone. On 24 Sep for SF that model said 80-83 F against NWS's 73.4 F, and the engine's sigma of ~1 C put 0.1% on the 74-75 F bucket the market favoured. On 23 Sep Open-Meteo had been right (a floor of 78.8 F), so the flaw is overconfidence, not the one model. Measured on settled days (`v_city_hit_history`, 13-23 Sep, day-ahead, head to head): when the engine's favourite and the market's differed, the market's won C 62 of 155 and F 18 of 41, the engine's C 34 and F 8. On `v_verified_fact_band_outcome` (12-23 Sep, price 2-98c, gross per share): the side where the engine was above the market (YES) lost in every size band (-0.5 to -10.8 pp, 149 buckets); the side where it was below (NO) was positive in 4 of 5 bands (161 buckets). 159 `implausible_edge` anomalies in 24h across 30 cities are the same disagreement. Done now: the cards show the market's favourite beside the engine's, flag a dead favourite, forecasts that disagree by 1.5 C or more, and a centre outside every public forecast, and mark and sort after any trade against the market's favourite, quoting the live 30-day record. Next, in this step: the engine's width has to include the disagreement between forecasts, scored forward in the tournament before it goes live.<br>**The against-market gate, 24 Sep (all cities, `edge_engine`):** measured live across all 48 cities' soonest open ladders, the engine's favourite differed from the market's in 25, 6 favourites were under 5c, and 18 of 41 best trades backed the engine against the market's favourite. A trade backing the engine against the market's favourite (YES on a bucket the market does not favour, NO on the one it does, while the two favourites differ) is now `block_reason = against_market`. Rule 11: prior on; it lifts per unit only with 30 or more disagreement days in the last 30 and the lower 90% bound of (engine wins - market wins) per day above 0. It is recomputed each run from settled days, and its inputs are logged in the `edge_engine` ingest_log detail. Backtest on `v_verified_fact_band_outcome` (12-23 Sep, price 2-98c, disagreement of 3pp or more, gross per share): the blocked trades were 122 at -4.98 pp (se 2.64); the kept trades were 125 at -0.01 pp (se 2.55). The gate removes the losing half, and what is left breaks even.<br>**Width that grows with disagreement (24 Sep, shadow):** new tournament widths `1.0+spread` and `1.25+spread`, sigma = sqrt((w x rmse)^2 + spread^2), where spread is today's population SD across the lane's forecasts, capped at 3 C (Rule 11). They are offered where a city has 2 or more models. Tonight's `pipeline_daily` scores them forward in both lanes; the engine reads nothing until a recipe passes the gate (20 settled days per city; the as-of lane had 3-7 per city on 24 Sep). |
| **P3.9** | Per-source station error correction, then combine (v2.2) | **part 1 live** (27 Sep 06:32Z): prices day-ahead from the corrected combination; first nightly fit verified. **Blend with P2.9's station model live 08:23:30Z**; first priced run (08:37Z) verified | plan/p3-9-station-correction | **Before building** (scratch experiment, morning cutoff, fitted 2-19 Sep, scored 317 city-days 20-26 Sep): raw public forecast issued before 08:00 local MAE 1.390 C, same whole C 27.8%; + shrunk city bias 1.237 / 34.7%; 7 models each corrected, combined 1.077 / 35.6%; averaged with the city-bias line 1.068 / 40.1%. Gain over the city-bias line 0.168 C, 95% by date bootstrap [0.126, 0.230]; same whole C +5.3 pts [+2.7, +7.9]; 7 test dates. A pooled ridge on morning discrepancies added nothing (1.220 / 30.3%). **The module on live data** (exported 26 Sep; 24,766 lead-1/2 pairs, 48 cities, 7 models, 20 Aug-25 Sep; walk-forward, each scored day fitted only on the 45 days before it), raw equal-weight mean vs corrected combination, day-before runs: last 7 days n=335 MAE 1.008 -> 0.762, same whole C 31.3% -> 44.8%; last 14 n=671 1.070 -> 0.820, 29.4% -> 41.4%; last 21 n=1,007 1.043 -> 0.797, 29.8% -> 43.0%. Every model runs cold at the stations: pooled bias (station - model) +0.17 to +0.64 C, and JMA +1.67 C. **Not yet measured:** against the engine's own input (`best_match` minus `forecast_postprocess` bias); by the venue's bucket rule ("same whole C" is a proxy; F buckets are 2 F). Both come from the replay (P7.3) before the engine reads it. **11-month replay (26 Sep, P2.9's record):** P3.9 as coded, refitted daily on the 45 days before, lead 1 over 15,653 city-days Nov 2025-Sep 2026: MAE 1.325 (raw best_match) -> 0.938, same whole degree 23.2% -> 33.5%; lead 2 1.445 -> 1.055, 21.8% -> 30.4%. Days-ahead only, the model's whole-day maximum (as live), station max as truth, not the venue's buckets. | `scripts/station_correction.py`, `pipeline_daily` step 6a2. Error = station max (`derived_city_day_features.max_c`, which agrees with the venue-verified max within 0.068 C on average over 1,113 days) minus model max (Previous Runs, leads 1-3, 45-day window). Per source and lead a pool; per city the pool plus sum(error - pool)/(n + K). Rule 11: prior 0 / the pool, K = 10, MIN_N = 5, bound +/-3 C, MAX_STEP 0.25 C per night from the stored cell, version on every row. These numbers are this module's priors. Equal-weight combination, at least 4 sources; lead 0 uses the lead-1 cell. Writes `derived_station_correction` (cells) and `derived_corrected_forecast` (open days, from each model's current run), and logs `P3.9_station_correction` with its own 14-day walk-forward score. **Shadow:** nothing prices from it. Mirrored nightly; tracked for freshness (the live view rebuilt in the guarded transaction: 60 old rows identical, 62 now). Tests: `tests/test_station_correction.py` (9: recovery and shrinkage, pool below MIN_N, bounds and step, equal weights, lead 0, walk-forward beats raw, no lookahead (poisoned later days change nothing), version, run). **Go-live test (Hassan 26 Sep: "if all checks out, push to live after testing diligently"):** replay on 582 settled city-days, 13-25 Sep. Day-ahead, the venue's own ladders, the engine's own sigma, only the centre changed. Engine centre = its last pricing before the local day began. Scored with the engine's `compute_band_probabilities`. Right bucket 30.2% -> 37.1% (+6.9 pts, 95% by date bootstrap [+2.3, +11.1]); log loss 1.847 -> 1.657 (gain [0.132, 0.257]); Brier 0.811 -> 0.763; centre error 1.124 -> 0.820 C; C cities 32.0% -> 39.6% (n=450), F 24.2% -> 28.8% (n=132). `tools/replay_p39_station_correction.py`. **Wired into pricing (plan/p3-9-station-correction-prices):** `probability_engine._station_corrected_for` replaces the centre only, only at lead >= 1, never over a promoted model, only from rows younger than 36 h. The version goes into the reasons and `forecast_version` (`priced_from:station_correction:<version>:...`). The switch is `settings.station_correction_pricing`, live 26 Sep with **enabled false**: it is turned on after the first nightly rows (27 Sep ~05:15Z) are checked. **Feed on wall-clock days (26 Sep, late).** `ingest_forecasts.py` asked `timezone=auto`, which Open-Meteo answers at one fixed offset for the whole range (the offset at request time; measured on 48 cities x 439 days). Its 10-day window made rows right except around a clock change (Wellington 27 Sep, Europe 25 Oct, US 1 Nov), when the days before it shifted an hour. It now asks UTC, a day either side, and groups with `common.city_local_date`; current runs ask `past_days=1, forecast_days=4` and keep only whole local days 0-2. n8n P1.5 still asks `timezone=auto` for the next days (right except when a change falls inside its horizon) - noted, not changed. **Truth is whole days only (26 Sep, late).** `derived_city_day_features` is recomputed once a night (`capacity.py`, ~05:18Z) and writes "today" with the readings so far: the 35 rows for 26 Sep computed at 05:18Z were 4.1 C below the day's maximum on average (17 C at most; measured 22:45Z). The fit read `obs_date < as_of` and ran BEFORE the derived recompute, so the first nightly fit would have learned yesterday's partial row as truth. Fixed: `common.day_had_ended` (the row's `computed_at` is at or after the local midnight ending its day), used by `station_correction.load_pairs` and `station_mos.load_labels`, and both steps moved after "Derived recompute" in `pipeline_daily.yml`. Live, 22:50Z: 22,484 of 22,527 rows pass; the 43 dropped are 35 for 26 Sep, 5 for 25 Sep in American zones (recomputed before their day ended) and 3 never recomputed (dc and jakarta 19 Sep, taipei 20 Sep; jakarta's has 5 readings). `model_promotion.py` also reads that table - not checked, noted. **27 Sep check-in (06:30Z).** First nightly fit, pipeline_daily run 36294779899: `P3.9_station_correction` ok at 05:15:50Z, AFTER "Derived recompute" (steps: recompute 05:14:08-05:15:27, correction 05:15:27-05:15:51, station model 05:15:51-05:18:27). Version `station-correction:2026-09-27:295aca3989`; pairs 37,884, cells 1,008, cities 48, forward_days 181; logged walk-forward n 658, 14 days, mae_raw_mean 1.0651, mae_corrected 0.8139, same_integer_raw_mean 0.2994, same_integer_corrected 0.4149. Checked in SQL: the whole-day filter gives exactly 37,884 pairs (37,989 without it; the 8 excluded feature rows are dc and jakarta 19 Sep, taipei 20 Sep, and denver, los_angeles, mexico_city, seattle, san_francisco 26 Sep - their day had not ended at 05:15Z); an independent SQL recomputation of all 1,008 cells (45-day window, pool mean, shrinkage K 10, MIN_N 5, bound 3) matches every stored bias_c to rounding. Forward rows for 28 Sep: 48 cities, all 7 sources, computed 05:15:50Z. **Went live 06:32:40Z** (`settings.station_correction_pricing.enabled = true`, with the evidence in `enabled_note`); the prices are verified on the 08:36Z run. **Finding - RETRACTED 27 Sep, it was wrong (measurement below):** the forward rows label lead by the city's local calendar date at fetch time, while the fitted cells' lead is the Previous Runs `_previous_dayN` (a run's age). A fetch late in a western city's evening therefore uses the lead-2 cell for a run that is effectively lead 1: 11 rows for 28 Sep (austin, chicago, dallas, houston, panama_city, jeddah - stale runs - and others), centre shift if the lead-1 cell were used 0.130 C mean, 0.420 C max; per source the lead-1 and lead-2 cells differ by 0.177 C on average (0.255 C in the Americas). Proposed fix: derive the forward lead from the hours between the run and the target day's local peak, as the record does. **Retraction (measured 27 Sep 07:58Z, 20-26 Sep):** mean absolute gap between the current-run model maxima and the Previous Runs values: rows labelled lead 2 outside the Americas (n 189) are closest to Previous Runs lead 2 (0.346 C, vs 0.677 to lead 1); in the Americas (n 91) closest to lead 3 then lead 2 (0.604 / 0.673, vs 0.858 to lead 1); rows labelled lead 1 are closest to lead 1 (0.319 rest n 399, 0.449 Americas n 203). The calendar label is not younger than the run, so the lead-2 cell is the right one; no fix. **Blend live (27 Sep):** `settings.station_mos_pricing` on 08:23:30Z at Hassan's request (held out lead 1 on the 06:40Z rows: mae_blend 0.8137 < mae_p39 0.8367). Checked on the 08:37:06Z probability_engine run, newest row per market after 08:23:30Z: 46 of 46 day-ahead markets with a `derived_mos_forecast` blend priced at centre_c = blend_c exactly, label `station_correction:...:295aca3989+station-mos:2026-09-27:8ea2d54103:...`; 4 day-ahead markets without a blend row (houston, lucknow, moscow, paris) priced on P3.9 alone at centre_c = `derived_corrected_forecast.combined_c` exactly (7 sources each; houston's cell is lead 2, as above); 45 same-day markets carry neither (raw `open_meteo_forecast`), including denver and mexico_city whose lead-0 blend rows exist and are correctly unused. Mismatches 0. Why those 4 cities have no blend row: not checked. **Still on the blend at the 12:36Z run (27 Sep):** of 48 next-day (28 Sep) markets, newest row each: 39 priced at the lead-1 `blend_c` exactly. 5 (denver, los_angeles, mexico_city, san_francisco, seattle) were priced at their `blend_c` too, labelled lead 2 by the 05:15Z station model because it was still 26 Sep on their clocks. The last 4 (houston, lucknow, moscow, paris) have no station-model row and are priced at the P3.9 `combined_c`: their Open-Meteo requests hung at 05:15Z, and the retry (#207) first runs tonight. 0 mismatches. **Fix, 27 Sep evening: re-fitted rows never refreshed `computed_at`.** `station_correction.py` sent no `computed_at`, and merge-duplicates updates only the columns a row carries (the column default fires on INSERT only; measured on `derived_forecast_postprocess` 22 Sep). Tonight's fit would have updated the open days' rows and left them stamped 27 Sep 05:15:50Z, and the engine reads rows younger than 36 h by that column. Of the 37 rows for 29 Sep, 21 are cities whose local midnight falls after the cutoff (28 Sep 17:15:50Z), so their day-ahead evening would have priced from the public forecast (queried 27 Sep between 17:20 and 17:34Z). Every cell and forward row now carries the run's `computed_at` (test fails on the old code). `station_mos.py` already stamps its rows. **28 Sep 18:05Z check-in, part 3 live.** After the 05:02Z width fit (`station-width:2026-09-28:6a6b2c7117`, 30 days, 144 cells), the 08:36, 12:36 and 16:36Z pricing runs wrote `station_width_c` on every station-corrected row (550, 528, 484; mean width 1.05 C) and on none of the 1,408 plain rows; `sigma_c` never equals it (served mean 1.53-1.57 C), and no `model_versions.label` (the column `v_prediction_ladder.priced_from` reads) carries `+station-width`: the switch being off held. As anon, 29 Sep's prices at 16:36Z: 44 cities from `station_correction` (968 buckets); Busan, Seoul, Tokyo and Wellington from the public forecast because their 29 Sep had begun (lead 0; `min_lead_days` 1), by design. No run had priced after 17:15Z yet (the next is 20:36Z), so #229's own check is left to the 29 Sep 05:30Z check-in. **29 Sep 05:03Z (`P3.9_station_correction`):** labels.source venue (3,575 venue days, 3,870 station days). Scored on the venue's truth on the same 643 city-days: venue labels MAE 0.8096 C, bias +0.1178; station labels MAE 0.8076, bias +0.1294. The venue set scores worse by 0.0020 C MAE (not tested for significance) and is less warm-biased by 0.0116 C, far less than the 0.21 C F-city gap measured on the labels themselves. The check-in's pre-set rule (venue worse -> `truth_labels` station) was not applied. Asked, Hassan (29 Sep): "arent we suposed to settle on te resolution station set by polymarket for eac city ... te settlement only appens trou te set station from polymarket." Both label sets are that station: the venue labels are Polymarket's own verified reading of it (or its winning bucket, `scripts/venue_truth.py`), the station labels the desk's own read of it from IEM. The venue labels are what settles, so they stay (`truth_labels` absent = venue). 1,008 cells; none moved more than 0.25 C from the previous night (the largest move is exactly 0.25). `derived_corrected_forecast` written at 05:03:23Z (182 rows this night). **#229's check (as anon):** v_prediction_ladder shows only the newest pricing (04:36Z on 29 Sep), so the runs between 17:15Z and 04:36Z cannot be read there. In the 04:36Z run every city at lead 1 was priced from station_correction (29 Sep: 14 cities; 30 Sep: 33); lead 0 kept the public forecast (34 cities on 29 Sep), by design. At lead 2 (30 Sep) 4 cities used the correction and 10 the public forecast (austin, chicago, dallas, denver, houston, los_angeles, mexico_city, panama_city, san_francisco, seattle); why is not investigated. |
| **P3.9 part 3** | The width of the distribution actually served (v2.3) | **research done** (#228): `docs/P39_SERVED_WIDTH_2026-09-27.md`, generated by `tools/p39_served_width.py` from committed inputs (reproduces byte for byte). **Build part 1 in shadow** (#230, migration applied live 27 Sep 18:29:26Z): the nightly fit stores the W2 width, and every price records it. The switch `settings.station_width_pricing` starts off. **Part 2** (this PR): the nightly forward score that decides the switch | #228; #230; part 2: this PR | Day-ahead lead 1, the corrected combination as the centre, each width scored on the venue's ladder. 583 city-days / 13 dates (13-25 Sep): served width (W0) mean 2.059 C, 80% coverage 0.928; fitted widths about 1.05 C, coverage 0.80-0.83; log-loss gain vs W0 +0.21 to +0.27, every 90% day-block interval above zero. **On the 9 dates when the served width was at today's level (17-25 Sep, 1.48-1.64 C; 28 Sep live mean 1.531 C):** W1 pooled +0.102 [+0.055, +0.146], W2 per-city shrunk +0.138 [+0.105, +0.171], W3 EMOS +0.154 [+0.115, +0.193]; top-1 hit 0.397 -> 0.421-0.425; CRPS gains positive. | Candidates fixed before scoring (the tool's header). Caveats in the report: the dates overlap the P3.9 go-live replay; Previous Runs, not live runs; the P2.9 blend's own width not measured; by the v2.3 contract a width is promoted on dates after its design froze, which these are not - hence shadow first. Checked 27 Sep: P3.9 kept the width fitted to the raw forecast's errors (the go-live replay changed only the centre; centre MAE 1.124 -> 0.820 C). **Build part 1 (27 Sep evening).** `station_correction.py` fits the width from the same pairs each night. For each of the last `WIDTH_DAYS` (30) days it fits the combination on the 45 days before that day, and takes its error against the whole-day station max, per city and lead. Width = 1.2533 x (the city's summed absolute errors + 10 x pool MAE) / (n + 10); a city with fewer than `MIN_N` (5) days gets the pool. Rule 11: the pool is the prior; bounds are 0.5-3.0 C; a lead with fewer than 200 pooled errors gets no width; the width steps at most 10% a night from the width in force before that night (`prev_sigma_c`, P5.14); the version is `station-width:<as_of>:<hash>`. These are priors, and every run logs them. Rows go to `derived_station_width` (city, lead). Each open day's `derived_corrected_forecast` row carries `width_c` and `width_version`. A night whose width step fails keeps the correction, writes no widths and logs status `attention`. **Parity with the study:** on committed data as of 26 Sep, the module's widths equal the study's W2 formula for every city at leads 1 and 2 (max difference 0). Lead 1: pool 1.0426 C, MAE 0.8319, n 1,435. Lead 2: pool 1.1867 C. Committed data has no lead 3. At lead 1 cities range 0.640-1.578 C, so the bounds do not bind. The module adds `MIN_N` and the bounds to the study's formula; no city had fewer than 29 days. **Engine:** `probability_engine` records `band_probabilities.station_width_c` on every station-corrected price that has a stored width, whether or not it priced; `sigma_c` says what priced. It prices from the width only while the switch is on, at the forward row's lead <= `max_lead_days` (1). The label then joins `+station-width:<version>` to the station version, as the blend does, and the card adds "with the width fitted to their own errors". The width is fitted on P3.9's combination. Since 27 Sep 08:23Z the centre served is the blend with P2.9, and the blend's own width was not measured. The forward score is taken around the centre actually served, and that score decides. **Before the switch goes on, still to check:** ad4_45's calibration feedback reads `sigma_c`; how it treats a width fitted around another centre was not checked. **Part 2 (27 Sep evening): the forward score.** `scripts/station_width_score.py`, pipeline_daily step 7a3, runs after the station model. For each market the venue has confirmed since `FORWARD_FROM` (28 Sep, the first night the width was fitted) it takes the engine's last pricing before the city's local day, at lead >= 1, exactly as served. It compares that ladder with the same ladder re-priced with `station_width_c` around the same `centre_c`. The row proves that only the width differs: re-priced with its own `sigma_c`, the ladder must reproduce the stored `raw_prob` to 1e-4. Measured on all 134 markets confirmed for 24-26 Sep, every ladder reproduced (median 4e-6, largest 3.6e-5). A market is skipped and named when: there is no stored width; the width priced (the switch was on); there is a floor or a calibration map; the ladder is incomplete; or the winner is not on the ladder. The scores are log loss (floor 1e-6), Brier, top pick (ties by band id), and CRPS and 80% coverage where a whole-day station maximum exists. Each market gets one immutable row in `fact_station_width_score`. The verdict, logged as `P3.9_width_score`, is the mean log-loss gain per city-day with a 90% date-block bootstrap interval (2,000 resamples, seed 11). It reads "ready" once there are 7 or more dates and the lower bound is above zero. The script turns nothing on. A market is scorable once its last day-ahead pricing came after the first fit (28 Sep ~05:15Z) and the venue has confirmed it. At about 19:00Z on 27 Sep the newest confirmed date was 26 Sep. The first verdict with 7 dates therefore comes roughly a week after the first scorable date; not measured yet. **Check-in 28 Sep 05:45Z:** the first nightly width wrote `station-width:2026-09-28:6a6b2c7117` (no error): 144 rows (48 cities x 3 leads), sigma 0.63-1.64 at lead 1, 0.74-1.93 at lead 2, 0.82-2.34 at lead 3, all equal to the fitted sigma (first night, prev null); the pooled lead-1 width is 1.0194 C over 1,422 pairs (the study: 1.04 C). Every one of tonight's 229 corrected-forecast rows carries its city's width at the lead clamped to 1-3 (lead 0 uses lead 1, `width_for`). No pricing has run since the 05:02Z fit (the next is 08:36Z), so `band_probabilities.station_width_c` is not checked yet. **v_data_freshness rebuilt live** from sql/ad4_39_freshness.sql in one REPEATABLE READ transaction that raised on any difference: the 64 old rows identical by EXCEPT ALL both ways, exactly two new rows (derived_station_width ok 144, fact_station_width_score empty), v_data_health and v_provisional_settings unchanged but for the count, grants and options unchanged; both read as anon (66 rows; 2 empty: backtest_trades as before, and the width score). The width score logged ok with 0 scored: it scores markets from 28 Sep on, and none is confirmed yet. |
| **P3.10** | The venue's record: every model judged against the market on every listed day (v2.4) | **parts 1 and 2 done** (28 Sep): the record (`data/training/market_history/`, README there), the day-ahead study and the S10 replay against it. **Part 3.1 live** ([#241](https://github.com/hassansab00/arbdesk4/pull/241), migration applied 28 Sep as 20260928120040): P3.9's correction learns from the venue's truth (`v_venue_truth`, `scripts/venue_truth.py`), the station labels scored beside it nightly; applied live before the merge. **Part 3.2 done: no edge after costs; Part 2's post-peak result was a leak, corrected.** **Part 4 done: no latency edge** (the market reacts within minutes; buying the entered bucket 2 min after a new maximum loses after costs). **Part 3.3 done 28 Sep: not shown after costs** (`docs/RECAL_BELIEF_2026-09-28.md`): the market's recalibrated ladder as a belief, both sides, walk-forward: +0.0626 per share [+0.0242, +0.1015] at 00:00 at quoted prices plus the half-spread, but at the books' real asks -0.0665 [-0.1181, -0.0259] at M = 0 and 9 trades at M = 0.02. Re-run when its real-ask table at 00:00 covers 45+ dates (16 now); shadow only if the real asks carry it. **Part 7 done 28 Sep: the stations around the settlement airport add nothing to the price** (`docs/NEIGHBOUR_STATIONS_2026-09-28.md`, 32 cities, 4 neighbours each within 150 km, IEM METARs): gain over recal at 10:00 -0.0007 [-0.0011, -0.0003], 12:00 -0.0002 [-0.0006, +0.0001], 14:00 +0.0006 [-0.0006, +0.0019]; placebo about 0. The features do predict the station's remaining rise (10:00 slope +0.709 [+0.600, +0.821], partly mechanical), so the market already prices them. | plan/p3-10-venue-record | `docs/MODEL_VS_MARKET_2026-09-28.md` (its verdict table), `docs/S10_VS_MARKET_RECORD_2026-09-28.md` | Hassan, 28 Sep: "we need our predictive model to be superior ... scientific and quant methods". **The record:** 9,977 events (30 Dec 2025 - 30 Sep 2026), 108,841 buckets, 6,230,133 hourly prices; fetched 4,920 s, 0 failures. **Day-ahead, 00:00 local (8,406 city-days, 220 dates):** market better, log loss 1.460 vs 1.291 (+0.169 [+0.156, +0.181]); the model adds nothing to the price (pooled over recal +0.0006 [-0.0014, +0.0026]; at 08:00 -0.0015 [-0.0025, -0.0004]); the market's under-confidence is real at 00:00 (recal +0.0031 [+0.0011, +0.0050]). **Labels:** the station maxima the model learns from name a lower bucket than the venue on 10.3% of C city-days before Sep, and whole-C labels name a higher F bucket on 19.2% of F days in Sep; venue-truth labels remove the model's low bias (+0.112 -> +0.010 buckets) and help at 08:00 (+0.0079 [+0.0013, +0.0140]), still 0.163 behind the market at 00:00. **Intraday (S10 replay, 6,397-7,130 city-days per checkpoint):** market better at every checkpoint before the peak; S10 better 1 h after it, log loss 0.663 vs 0.679 (+0.085 [+0.047, +0.131]), top pick 74.3% vs 70.5%. S10's design overlaps these months; the price is quoted, not executable. **Part 3.1 (28 Sep):** live, 24 Aug-27 Sep, the station labels P3.9 learns from differ from the venue's own reading on 132 of 311 F city-days (0.21 C high on average, 141 whole Celsius) and on 5 of 1,068 C city-days; the venue's reading lies in its winning bucket on 308 of 308 F and 1,078 of 1,091 C city-days (the other 13 read one bucket high: the bucket wins). `v_venue_truth` (dry-run 28 Sep): 1,389 city-days from the venue's reading (24 Aug-27 Sep) and 350 from the winning bucket (22 Aug-22 Sep); the committed record fills earlier days. `settings.truth_labels` absent = venue; "station" puts the old labels back. P2.9's station model still learns from the station labels: it trains on the whole year and the database's venue truth starts 22 Aug, so it is tested before it changes. **Correction (28 Sep, same day):** the S10 replay priced the market at its newest hourly price before the decision (a median 59 min old) while the model reads up to the decision hour; priced at the first price after it, the market is better at every checkpoint, post-peak included: log loss 0.667 vs 0.406 (-0.192 [-0.242, -0.142], 5,744 city-days), top pick 74.6% vs 80.9% (`docs/S10_VS_MARKET_RECORD_AFTER_2026-09-28.md`). **Part 3.2** (`docs/S10_AFTER_COSTS_2026-09-28.md`): at the archived books' real asks S10's post-peak trades make +0.0257 per share [-0.0539, +0.0993] (53 trades, 8 days); the record's price shows +0.1269 over 2,641 trades, but where both exist the real ask is 0.077 above it and the profit goes: a stale quote. No checkpoint has a demonstrated edge over the market. **Part 4** (`docs/MARKET_REACTION_2026-09-28.md`, one-minute prices around 2,968 new daily maxima sampled from 28,079): half of the entered bucket's rise comes a median 11.2 min after the observation time; buying it 2 min after loses -0.0110 per share [-0.0203, -0.0015] after spread and fee; the random-minute control +0.0049 [-0.0023, +0.0121]. **Q7 (28 Sep):** the served blend (P3.9 + P2.9's station model with the heating variables) beats P3.9 alone by 0.027 log loss [0.023, 0.032] at 00:00, is still 0.142 behind the market, and adds nothing to the price (pooled over recal +0.0015 [-0.0011, +0.0041]). **Part 5 (28 Sep, US one-minute readings, `docs/ONE_MINUTE_READINGS_2026-09-28.md`):** a five-minute mean of the station's minutes entering a higher bucket precedes the report by a median 32 min (confirmed within the hour 75.9%, 3,000 of 5,555 signals, 10 US cities), but the market already prices it: buying the signalled bucket 2 min after makes +0.0034 per share [-0.0042, +0.0111] (cost 0.231, won 23.4%). No edge; the archive is not real time. **Part 6 (28 Sep, `docs/MIDNIGHT_FAVOURITE_2026-09-28.md`):** buying the market's favourite after 00:00 local, band chosen walk-forward: +0.0067 per share [-0.0158, +0.0304] (1,435 trades); at the books' real ask every favourite loses -0.0864 [-0.1296, -0.0379] (297). The midnight under-confidence is a thin-book quote. **Six tests, no tradeable edge over the market.** **Q8 (28 Sep, city by city, winner-first):** per-city weights, shrunk and walk-forward, pick the winner 46.5% vs the market's 46.3% at 00:00 (+0.0022 [-0.0019, +0.0062], not shown) and worse at 08:00; 3 of 48 cities above 0 (~2.4 by chance); cities chosen to July do not hold in Aug-Sep. Watch live: Tel Aviv, the Chinese cities. **Q8 follow-up (28 Sep, [#248](https://github.com/hassansab00/arbdesk4/pull/248)):** the nightly market-weight fit learns per-city weights in shadow (P5.8 row; plan P5.3, v2.4 note). |
| **P4.1** | `prediction_checkpoints` table | **live**: filled hourly by the tick | plan/p4-prediction-checkpoints | live 24 Sep ~04:50Z; a rolled-back insert as service_role was accepted and an edit refused (row unchanged) | Migration `20260924000000`. One immutable row per (city, target date, checkpoint, engine version). The `arbdesk_private.immutable_record()` trigger refuses UPDATE, DELETE and TRUNCATE. Checks: the ladder sums to 1 (±1e-4), the top pick is on the ladder, the checkpoint label is one of P4.2's six, and a blocked call must say why. Grants: service_role select+insert only; anon and authenticated have none. Mirrored nightly by `decided_at`. PGlite contract `tests/database/prediction-checkpoints.cjs`. |
| **P4.2** | Checkpoints on the city's local clock | **live**: the hourly tick writes the checkpoints (48 tick runs in the 48 h to 28 Sep 08:36Z) | plan/p6-hourly-tick | **first rows 24 Sep 08:15Z:** Hassan dispatched a dry run (job 35 s, cold venv cache) and a real run (job 21 s, script 11.8 s): 7 checkpoints due, 7 written, 77 books in one request, 0 failed, 0 deferred. 6 of the 7 have the market's favourite on a different bucket from the engine's top pick (not a verdict: 7 rows). Worst hour of 25 Sep, counted from the live cities and peaks: 25 city-days due (27 checkpoints), mean 11.4 | `scripts/tick.py`. Due = a decision time in the last 75 min on the city's clock (zoneinfo, so DST is followed), for a market in `v_priceable_markets`, not already held by this engine version. d1_eve 18:00 the day before, morning 09:00, noon 12:00; prepeak_2h / prepeak_1h / postpeak_1h from `derived_weather_peak.peak_hour_local` for the target month (636 rows, 53 cities x 12 months on 24 Sep). A city without a measured peak skips those three with a note instead of assuming 15:00. Prices only the due city-days, with the engine's own `process_city_day`, floors, caches and thread pool. Reads every due band's book in one `POST clob.polymarket.com/books` (checked from here on 24 Sep: one call, matched by `asset_id` because the response is not in request order). Each row is checked against the table's constraints before the write, because one refused row would sink its batch. Written with ignore-duplicates: the table refuses an edit. The engine now tags its reasons with `priced_from:<label>` so the row records the path (forecast / model / trajectory) and the forecast model.<br>**Hourly from 24 Sep** (tick.yml at :35). Acceptance A8 (7 days, >= 98% of each eligible city's six checkpoints) starts counting now. |
| **P4.3** | Freeze facts at a declared cutoff | table and function live, merged ([#138](https://github.com/hassansab00/arbdesk4/pull/138), 24 Sep; "PR open" corrected 5 Oct) | plan/p4-checkpoint-outcomes | live 24 Sep ~08:40Z; a rolled-back call banked 0, correctly: none of the 7 checkpoints' markets (24 Sep) is confirmed yet | `fact_checkpoint_outcome` (migration `20260924020000`): one immutable row per checkpoint once the venue has confirmed exactly one winner for the city-day (601 confirmed city-days live, none with two). hit, market_hit, and multiclass Brier and log loss for the engine, the market (each band's mid, else its last trade, normalised; scored only when every band had a price) and a uniform guess. Log loss floored at 1e-6 (the engine's PROB_FLOOR); a winner missing from the ladder adds its (0 - 1)^2. `bank_checkpoint_outcomes()` only adds; `databank` calls it after the band and signal outcomes. PGlite contract `checkpoint-outcomes.cjs` checks every score against hand-worked numbers. Mirrored nightly; freshness 30 h. **Not done on purpose:** repointing `v_city_hit_history` to this table, which the plan asks for. With 7 checkpoint rows it would empty the Hit and miss page (383 rows today); it moves once a week of checkpoints has settled, with P4.6. `fact_band_outcome` stays for continuity, as the plan says. **27 Sep check-in:** the 291 rows banked after 26 Sep 17:00Z all name the same market pick as `v_checkpoint_calls` (compared through the band label; the view shows labels, the table band ids). |
| **P4.4** | Quarantine pre-9 Sep facts | live 24 Sep ~07:50Z; merged (its migration is on main) | plan/p4-quarantine-early-facts | proven before applying, in rolled-back REPEATABLE READ snapshots: every row of the eight repointed views whose band / city-day was banked on or after 13 Sep is identical, EXCEPT ALL both ways (0/0 each), and each new definition deparses to the live one with only `fact_band_outcome` swapped (grants and `security_invoker` kept). Applied with a guard that re-checked the deparse and rolled back on any difference. Read as anon afterwards: `v_fact_band_outcome_clean` 9,474, `v_verified_fact_band_outcome` 5,861, `v_calibration` 10, `v_prediction_ladder_bands` 18,128, `v_city_hit_history` 383, `v_probability_reliability` 10, `v_synthesis_findings` 8 | Migration `20260924010000`. Nothing deleted or edited: `fact_band_outcome` (13,052 rows) is still what the desk believed. `v_fact_band_outcome_clean` is what learners and scorers read. Rows banked on or after 13 Sep appear as banked. A row banked before 13 Sep appears only where the venue confirmed both the band and its market, with the venue's answer and no observed maximum (that came from the faulty reader). Anything listed in `fact_band_outcome_exclusions` (append-only, empty today) is absent.<br>**Rebuild:** the venue's answers are stored once in `fact_band_outcome_venue_rebuilt` (append-only) by `rebuild_early_band_outcomes()`: 2,027 of 5,605 early bands. The other 3,578 (3,358 in unverified markets, 220 partial) can still be proved by the settlement sweep, so `pipeline_daily` step 4c calls it, before databank. (A first design that unioned the venue views inside the clean view hit the statement timeout in rehearsal: `v_signal_mark` looks up one band per leg.)<br>**Repointed:** `v_verified_fact_band_outcome` (so `v_calibration` and `refresh_calibration_adjustment`), `v_signal_outcome`, `v_signal_mark`, `v_hit_ladders`, `v_prediction_ladder_bands`, `v_city_hit_history`, `v_probability_reliability`, `v_synthesis_findings`, plus `databank.bank_signals`, which freezes signal outcomes and would otherwise have frozen the faulty answers for good on P4.5's `--days 30` run. Left on the raw record on purpose: the integrity and health views (coherence, freshness, databank coverage, settlement gaps, evidence health, prunable evidence, synthesis inventory) and `v_settlement_agreement`, which reads only band bounds through `v_coherent_band_outcome`.<br>**What moved (early rows only):** `v_verified_fact_band_outcome` early rows 370 → 438 (they now agree with the venue by construction). `v_hit_ladders` early city-days 121 → 185, no partial ladders. `v_prediction_ladder_bands`: 3,496 early bands lose the reader's `weather` answer and read unsettled, 1,991 keep the venue's. `v_signal_outcome`: 78 early signals (all 3 Sep, no venue row at all) go from settled to 'not settled yet'. Unchanged: `v_signal_mark` (3,624 marks), `v_city_hit_history` (it never showed an early day), `v_probability_reliability` and `v_calibration` (every bucket), `v_synthesis_findings` (all 8). PGlite contract `tests/database/early-record-quarantine.cjs`; both new tables mirrored nightly. |
| **P4.5** | Bank what was missed, keep proof on the row | ledger live; merged (its migration is on main) | plan/p4-verdicts-are-kept | proven before applying, one REPEATABLE READ snapshot: with the ledger holding the 6,804 live proofs, `v_venue_band_resolution` returns the same 6,804 rows, EXCEPT ALL 0/0 both ways; definition identical but for the source; read as anon (6,804) and `v_verified_fact_band_outcome` as anon. Live after apply: ledger 6,804 = evidence 6,804, 0 missing, trigger on. Pending: the archive restore (10,690 archived verdicts, checked locally: all valid, counts match the index) and the late-proof catch-up. **Verified 5 Oct (WXPredict build, wave 0.1, live database):** the restore is whole: `resolution_verdicts` holds 7,355 + 679 + 2,656 = 10,690 rows sourced from the three archive files, and 29,847 in all; `restore_verdicts` logged on every archive night. The late-proof catch-up: not verified. | **Found 24 Sep, worse than the plan said:** the prune (ad4_74) archives a proof once its band outcome is frozen, and `v_venue_band_resolution` was built from the evidence table, so every prune erased the venue's answer for those bands. Of 7,447 outcomes banked since 13 Sep, 2,948 had left `v_verified_fact_band_outcome`, which calibration, the reliability haircut and the sigma multiplier learn from. The anon count fell again from 5,861 (07:50Z) to 4,519 (08:50Z) when that morning's archive run pruned the 19-20 Sep proofs. The settlement sweep also read the evidence table to decide what it had already proven, so it re-fetched pruned proofs.<br>**Fix at the root:** `resolution_verdicts`, a slim append-only ledger (condition, tokens, winning token, time; 5.3 MB for 6,804) filled by trigger from every new proof and backfilled from the live ones; `v_venue_band_resolution` reads it; `scripts/restore_verdicts.py` (nightly, before the prune, idempotent) puts back the archived ones; the sweep reads the ledger. Browser access mirrors the evidence table: the six verdict columns, nothing else. Mirrored nightly.<br>**Banking what was missed:** databank also banks ladders whose venue proof arrived in the last `--proof-days` (30) however old their date. 165 confirmed market-days (27 Aug - 9 Sep) had never been banked, proofs captured 16-21 Sep; none has an unbanked signal on it, so the signal window is unchanged. Observations are read far enough back to give late ladders their observed maximum. Replaces the plan's one-off `--days 30` run: it catches every late proof, every night. `proof_id` on the fact row itself (the plan's wording) is not needed: the ledger keeps the proof for every band.<br>**Catch-up, 24 Sep 09:33Z:** databank banked 2,375 band outcomes and 360 signal outcomes; 382 late-proof markets considered; 1,869 bands over 174 city-days older than 17 Sep, 1,737 of them with an observed maximum. `v_verified_fact_band_outcome` 8,987 at 10:40Z (4,519 at 08:50Z). Ledger 9,372 = evidence 9,372. The archive restore runs at the next archive job. |
| **P4.6** | Decision-time scoreboard view | **part 1 done**, live 26 Sep | plan/honest-hit-miss | as `anon`, 26 Sep: `v_checkpoint_calls` 98 rows, 0 without a band label; `v_checkpoint_scoreboard` (all cities), engine / market top-pick hits: d1_eve 4/6 vs 5/6, morning 1/4 vs 3/4, noon 11/19 vs 18/19, prepeak_2h 13/21 vs 18/21, prepeak_1h 14/23 vs 20/23, postpeak_1h 13/25 vs 22/25; Brier engine vs market at noon 0.4944 vs 0.3035, uniform 0.9091. `v_prediction_hindsight_summary` day_ahead: 511 city-days (13-25 Sep), engine 165 hits (32.3%) claiming 28.52%, market 148/284 on the days it had a favourite vs the engine's 105/284 on those days. | Migration `20260926090000_hit_and_miss_scores_frozen_calls.sql`. **Why (Hassan, 26 Sep: "it hit most temps yesterday"):** the Predictive page's "Was it right?" graded `v_prediction_hindsight`, which took each band's LATEST `band_probabilities` row with no time limit. Measured over its last 30 days: 647 city-days, 41.4% hits; 627 last priced after 15:00 local, 306 after the local day ended; it showed 25 Sep as 32/35. **Now:** `v_prediction_hindsight` holds only calls frozen before the answer, one row per city-day per `called_when`: `day_ahead` (the rows of `v_city_hit_history`, the last pricing before the local day began; the same 511 rows) and each checkpoint (`v_checkpoint_calls`). `after_peak` marks postpeak_1h, which the panel shows apart and never as the headline. The leaky definition is removed from `sql/ad4_68` so a reinstall cannot bring it back. The panel reads its totals from `v_prediction_hindsight_summary` (PostgREST returns at most 1,000 rows) and shows the market beside the engine. **Found and fixed on the way (P4.2/P4.3):** the market's favourite at a checkpoint was a dead bucket. `tick.market_price` and `bank_checkpoint_outcomes()` priced a one-sided book at its last trade; over all 429 checkpoints 2,493 of 4,719 books were ask-only and 970 of those had a last above their own ask (typically ask 0.001, last 0.999), so `fact_checkpoint_outcome` recorded the market right 5 times in 98. `public.book_mark()` (the mid, else the last held inside the quoted side) is now the rule in both, and `v_checkpoint_calls` recomputes the market side of every row from the stored books, so the 98 immutable rows banked earlier are graded like later ones (the rows themselves are unchanged). `book_mark` needed EXECUTE for anon: a function inside a view is checked as the reader (the first anon read failed until granted). The city cards' market numbers come from `edges.market_price`, an executable ask, and are not affected. **Not done yet:** the plan's public-forecast-argmax hit rate and reliability bins per checkpoint. Contract: `tests/database/frozen-calls.cjs`; tests in `test_prediction_hindsight.py` and `test_tick.py`. |
| **P4.7** | US city-days scored a day late (v2.2) | **done, accepted 3 Oct** on three consecutive days (30 Sep, 1 Oct, 2 Oct: every ended market on the page, 0 pending; US median 4.7 h from the local day end, was 24.0 h; see the 30 Sep handoff block above for the measurement). Built 30 Sep (PR plan/p4-7-queue): the hit/miss half. `scripts/confirm_queue.py` asks the venue one Gamma request per LADDER (repeated `condition_ids`; tested live 30 Sep: 11 of 11 bands in 0.66 s, the comma form returns nothing), oldest local day end first, eligibility on each city's own clock, a backoff (0/20/40/80/160 min) kept in `market_confirmation_attempts`; the tick runs it every hour inside its minute, and `pipeline_intraday` runs it (60 s) then `databank.py --bands-only` then the page refresh. Measured before building (30 Sep): the venue's own `closedTime` for US ladders came a median 1.2-1.4 h after the local day ended (25-29 Sep, max 4.6 h; Atlanta 29 Sep 05:13-05:21Z) while `resolution_verified_at` came 22.8-24.1 h after it. Dry run against the venue at ~10:30Z 30 Sep on the 13 unconfirmed 29 Sep ladders (11 US, mexico_city, panama_city; table reads fed from SQL, nothing written): tick budget 12 s completed 5 (52 proofs, 10.9 s); intraday budget completed 13 of 13 (137 proofs, 150 venue calls, 26.2 s, 0 failed). Earlier state: **not accepted; the hit/miss half was never built** (30 Sep): the checkpoint half is in the tick (6e314cb, 26 Sep), but the day-ahead record (`fact_band_outcome`, which /predictive's hit/miss view reads) still banks US days on the next `pipeline_daily`, which n8n has dispatched at 04:36Z since 25 Sep. Measured 22-29 Sep: US days banked a median of 4.4-6.2 h after their day ended before 25 Sep, 24.0 h every day from 25 Sep; C days 10-13 h. Fix: `docs/handoff-2026-09-30/02_FIX_SPECS.md` F1 | plan/p4-7-us-days-same-morning | before, 26 Sep: 25 Sep had 32/32 C markets confirmed at 04:58-05:04Z on 26 Sep and 0/11 F; 55 US checkpoints unbanked; at 17:45Z 169 bands of 25 Sep unproven (118 F, 51 C). To measure: per day, local-day end to checkpoint banked, C and F. | Checked 26 Sep: venue proofs came from `pipeline_daily` (~05:00Z, all ended days) and the 4-hourly intraday sweep, which checks only held positions (`--holdings-only`). A US day ends 04:00-07:00Z, after the daily run. **Change:** `scripts/confirm_recent.py` runs inside the hourly tick at 06-17Z. It runs `paper_settlement.cycle(days_back=2)` with a budget cut from `TICK_DEADLINE` (at most 12 s, 8 s reserve, 5 s per venue call, and a 20 s shell `timeout` backstop), so the job stays inside its one billed minute. Then it calls `bank_checkpoint_outcomes()`. Logged as `P4.7_confirm_recent`. Also: `cycle()` read all 20,062 verdicts before asking the venue anything, spending its own budget; it now asks `resolution_verdicts` only about its candidates' conditions (50 per request, on the PK index), dropping exactly the same bands. **Capacity (not measured, an estimate from the ~1 band a second in `pipeline_intraday.yml`'s comment):** about 12 bands an hour, about 144 a day, against 118 US bands a day, finishing market by market. The day-ahead record (`fact_band_outcome`, databank) still banks US days on the next daily run; this step does the checkpoints. **27 Sep check-in (06:30Z).** First run inside the 06:36Z tick: ok, budget 12 s, 179 candidates, 2 evidence captured, 0 banked, 167 unreached in the budget. 26 Sep F markets: 0 of 11 confirmed at 06:40Z (their days ended 04-07Z). Before (25 Sep F): confirmed a median 24.1 h after the local day ended, banked 24.2 h; C cities 13.0 h / 8.3 h. Acceptance over the next three days. **Found 27 Sep ~08:50Z, fixed (plan/checkin-2026-09-27b):** the 07:36Z and 08:36Z runs asked the venue about nothing: candidates 177, unreached 177, evidence 0 (06:36Z: 179, 167 unreached, 12 checked). `cycle()` counts its budget from its first line, and before the first venue call it read every band of two days (1,056) and asked `resolution_verdicts` about each 50 at a time, ~30 reads, which spent the 12 s. 26 Sep F: 0 of 11 confirmed at 08:50Z. Every unproven band of 20-26 Sep was in a market with no `resolution_verified_at` (133 of 133: 21 C, 112 F, all 26 Sep), so the tick's call now reads those markets alone (`unconfirmed_only`); the daily sweep is unchanged. The sweep logs `prep_s`, the seconds read before the first venue call. Not yet measured on a live tick. **27 Sep 12:45Z check-in (the `unconfirmed_only` fix, #207, live from 09:36Z).** `P4.7_confirm_recent` per tick: 09:36Z prep 3.8 s, candidates 171, unreached 130, evidence 3; 10:36Z 2.5 s, 168, 119, 11, banked 6 checkpoints; 11:36Z 4.1 s, 157, 117, 3; 12:36Z 5.1 s, 154, 116, 1 (budget 9.2 s). So the step now reaches the venue, where before the fix every candidate was unreached. 37-38 per tick are skipped as `venue_has_no_record`: the venue has not recorded those yet. 26 Sep F at 12:50Z: 1 of 11 markets confirmed (austin, 11 of 11 bands with a verdict), with verdicts for miami 8, los_angeles 4, dallas 2 and chicago 1 of 11 bands, and none yet for atlanta, denver, houston, nyc, san_francisco or seattle. C: 35 of 37. The limit is mostly the venue's own lag, not the step's budget; the daily sweep follows up. |
| **P4.8** | The card shows what was priced (v2.3) | **done** ([#225](https://github.com/hassansab00/arbdesk4/pull/225), merged 27 Sep); migration applied live ~16:44Z as `the_card_shows_what_was_priced`, before the merge | #225 | **Applied, before -> after:** `v_prediction_ladder` 30,271 -> 30,271 rows; md5 of the 30 existing columns over all rows ordered by (band_id, side) `0820e939e63115c5073334f96a2fde64` -> the same; open YES rows with `centre_c`/`prob_at`/`priced_from` 880 of 880; as anon 2,112 ladder rows, all with `centre_c`, and 96 confidence rows; the stored copy keeps `mv_prediction_ladder_key`, anon false, service_role true; `refresh_page_cache()` on the rebuilt copy 4,213 ms (5,575 ms at 16:12Z). As anon after the 16:36Z pricing, 28 Sep: wuhan centre 26.005 (raw 28.7), paris 25.640 (25.9), london 19.058 (19.1). **Probe before applying, 27 Sep ~16:10Z (DO block that always raises):** the 30 existing ladder columns identical (EXCEPT ALL 0 / 0 over 30,271 rows of `v_prediction_ladder_live`); the rebuilt stored copy equals the live view (0 / 0); every open YES row carries `centre_c`, `prob_at` and `priced_from` (880 of 880); the stored copy keeps its unique key and grants (anon false, service_role true); anon reads 2,112 ladder rows, all with `centre_c`, and 96 confidence rows; `refresh_page_cache()` works after the swap; `v_city_prediction_confidence` keeps 96 rows, 7 modal buckets change, and it disagrees with the card's rule on 0. | Findings in the plan (v2.3 P4.8). Migration `20260927170000_the_card_shows_what_was_priced.sql` (guarded, re-runnable; the wrapper reads the live view while the stored copy is rebuilt under its own name, one transaction); `sql/ad4_68` and `sql/ad4_58` match it. Card: `web/lib/cityCards.ts` (`centre_c`, `raw_forecast_c`, `priced_at` from `prob_at`, `priced_from` in words, `stale` by `pickStanding`, `venueRead` = `venue.venue_read`), `web/components/CityCards.tsx` (Hassan's labels kept: "Forecast centre" now shows the priced centre, the raw input under it; an "Out of date" box when the station has passed the pick since it was priced). Tests: `web/tests/city-cards.test.cjs` (Wuhan/Paris/London provenance, an open-tail pick, F staleness one bucket and two buckets below, the floor the price already knew, a model-fed reading, local midnight, venue_read parity), `tests/test_the_card_shows_what_was_priced.py`, `tests/test_prediction_confidence.py` (the closed-bucket rule reversed, with the reason). |
| **P4.9** | The current prediction between pricing runs (v2.3) | **built and applied live** (29 Sep; migration `20260929213509`, repo file `20260929234500_the_current_prediction_between_pricing_runs.sql`); merged as #278 at 22:20Z; the first tick with it (22:36Z) checked live, below | | Before merge: the view as anon, 144 open markets, 1,584 rows, 1.7 s; its pick equals the stored ladder's on 144 of 144 city-days (same pricing instant, same band, same probability). **First tick with it, 29 Sep 22:36Z** (`ingest_log` job tick, `current_ladders`, the view as anon, the Actions job): 144 picks, 48 same-day, no pick passed by the station since its price (re-priced 0), 11 ladders from due checkpoints (d1_eve 4, postpeak_1h 5, prepeak_1h 2), published 11 written, 0 not newer, 0 refused, each summing to 1 within 1e-4. As anon the view serves 11 city-days from those ladders and 133 from the pricing run. The job ran 55 s (22:36:06-22:37:01), inside its billed minute; it went red on the trade step's 401 (audit repair 7), not on this. tick.py took 37.0 s against a 25.0 s maximum over the 10 earlier ticks with the same 11 due checkpoints (26-29 Sep); the engine step alone took 7.9 s against 3.0-4.7 s in the three ticks before, and S10's input fetch ran (2.3 s). This step's own share was not recorded; the detail now carries `current.select_s` (reading the picks, choosing re-prices) and `current.publish_s` (building and publishing the ladders). A re-priced city-day is priced in the tick's pool beside the checkpoints, so its cost stays inside the tick's seconds. **Not verified yet:** a re-price live (none was needed at 22:36Z), this step's own seconds, rows added per day. | **First measurements, 27 Sep ~16:25Z:** (1) cities reaching a new whole-degree daily maximum (in their own unit, from `weather_observations`, last 72 h): 8.8 per hour on average, at most 17 in one hour - every rise counts, including early-morning ones far below any pick, so this is the upper end of a reprice-on-new-maximum rule. (2) The tick's internal `seconds` over the last 30 h: 10.6-24.6 s for 5-29 due city-days (`ingest_log` job `tick`); the cost of one more priced city-day was not measured directly. Still to measure: the job's wall time against its billed minute with the extra pricing. Measure first: tick seconds per re-priced city-day, same-day city-days with a new station maximum per hour, rows added. No hourly appends to `band_probabilities` while the database is over its cap (650 MB, 130% of the 500 MB tier, `storage_pressure()` 27 Sep ~15:50Z). <br>**Built 29 Sep (Hassan: "go ahead with 4.9").** **Measured first** (72 tick hours to 21:36Z, the card's rule on each city's primary station series): 48 same-day city-days an hour; a pick passed since its pricing 2.31 times an hour on average, 4 at the 90th percentile, 8 in the worst hour; 56 of 186 city-days had one. The tick (71 runs over 72 h): 21.3 s on average, 33.1 s at most, 12.8 city-days priced on average (30 at most); about 0.30 s more per priced city-day (regression, r² 0.14). The GitHub job around it took 50-79 s on the runs checked (09:36, 14:36, 15:36, 16:36Z), its pricing step 23-28 s of that. **Built:** `current_ladders`, one row per city-day, written only by `publish_current_ladders` (service role): every canonical band of the market once, each probability a number in [0, 1], the sum within 1e-4 of 1 (`prediction_checkpoints`' own tolerance: 672 of the tick's 907 ladders of 26-29 Sep miss 1 by more than 1e-6, at most by 9e-6), a reason (`checkpoint` with its name, or `station_max`), its time and path. The newest wins, a resend writes nothing, and one bad row is refused alone with its reason. `v_current_prediction` (anon-readable) serves per open city-day the newer of the newest pricing and that row. `scripts/current_ladder.py` picks the same-day city-days whose current pick the station has passed since it was priced (the card's `pickStanding` on `probability_engine.floor_bucket`), worst first, at most 12. The tick prices them after its due checkpoints, with the same floors, and publishes every ladder it priced. A re-price that runs out of time waits for the next hour and is not a deferred checkpoint. A failure anywhere in this step marks the tick attention and never costs its checkpoints. Nothing is appended to `band_probabilities`. The city card shows a newer tick ladder's pick, centre, floor, time and path, with "Re-priced HH:MM because the station passed the earlier pick" (or "at the noon checkpoint"). Its edges and market prices stay the pricing run's, and "Out of date" is judged against the ladder shown. The table is mirrored once each day closes, and tracked for freshness (2 h). **Tests:** `tests/database/current-ladder.cjs` (9 broken versions of the migration, 9 caught, including a 1e-6 tolerance); `tests/test_current_ladder.py` (7); `tests/test_tick.py` (8 whole-tick cases); `web/tests/city-cards.test.cjs`. The `paper-contracts` fixture's `model_versions` now matches live (the view reads `label`). |
| **P5.0** | Prerequisite fixes | **done** 24 Sep: all seven items merged (#145, #147, #148, #150, #151, #152, #153) and every migration applied live | plan/p5-floor-gate, plan/p5-one-buy-per-band, plan/p5-exits-first | item 5: the next intraday run's `edges` rows with `block_reason = 'floor_impossible'`. Item 1: after the migration is applied, no (desk, band, side) key gets a second BUY while it holds shares or has a live order | **Item 1 (24 Sep):** measured live, 14 of 53 (desk, band, side) keys that ever got a BUY got more than one (35 orders, up to 5 on one key), all `automatic`. `20260924050000_one_buy_per_band.sql` redefines `arbdesk_private.queue_plan` (the live body's md5 matched `20260923100000` before the change) with one added check per leg. It refuses when the desk holds shares on (band, side) or has a `queued`/`working` order there, and the account row is already locked FOR UPDATE, so two plans cannot both pass. An automatic plan refused here is marked `blocked` with the message by `publish_paper_plan`, which already catches this. Contract in `paper-contracts.cjs` ("ONE BUY PER BAND AND SIDE"); it fails without the migration. Two existing contracts had stacked a buy on a held side and were adjusted: approval now buys NO, and the single desk sells before its two-leg plan. **Item 2 (24 Sep):** measured live, every SELL the desk ever queued (5 of 5, 17-19 Sep) expired unfilled, each with a 5-minute life. `pipeline_intraday` ran exits after the fill step, so an exit waited four hours for the next worker. Exits now run before the signals, and so before the fill, and `20260924060000_exits_live_thirty_minutes.sql` gives an automatic exit order 30 minutes (live body md5 matched `20260912083740` before the change). Tests: `tests/test_exits_come_before_fills.py` and a contract assertion, which fails without the migration. **Found, not fixed (outside item 2):** `paper_exits.py` queues an `outcome_decided` exit for a certain loser whatever the thresholds say, but `queue_automatic_paper_exit` raises 'Exit threshold not reached' unless gain passes take-profit or stop-loss. So a certain loser inside the stop-loss is never sold, and the raise stops the rest of that exit cycle. It needs a decision on what the database may trust as proof of a decided outcome. **Item 2 live 24 Sep:** `20260924060000` applied; the live `queue_automatic_paper_exit` carries the 30-minute life, and `queue_plan` carries the one-buy refusal. **Item 3 (24 Sep):** `paper_plans.prepare()` now sizes an order as the smallest of the engine's `suggested_shares` (Kelly, ladder allocation and risk caps in `signal_engine`), what the desk's budget affords and what the book holds. Before, it ignored the engine and spent `min(max_plan_usd, free cash)` on every plan. A signal with no size, or a size of zero or less, is refused (2,610 of 2,610 ENTER signals in the 7 days to 24 Sep carried a size). An engine size under the venue floor is refused naming the engine. The plan evidence records `engine_shares` and `budget_shares`. Tests in `test_paper_plans.py`; 5 of the new 6 fail without the change. Noted, not changed: no ENTER signal has fired since 23 Sep 13:40Z (live query). **Item 6 (24 Sep):** buckets are half-open `[lo, hi)` on whole degrees (checked live on London C and Atlanta F ladders), and the venue settles on the reading rounded half away from zero. s5, s7 (contains, above, reachable), s8, s9 and `paper_exits.certainly_lost` compared the RAW value, so a running max of 23.6 C sat in the 23 C bucket while the venue pays 24 C. All of them now read through `scripts/venue.py` (`venue_read` / `venue_round`), and `probability_engine.venue_round` delegates to it, so there is one definition (a test pins the two equal). Three test fixtures had placed an implied max of 29.5 inside a [29, 30) bucket; they now use 29.4. Five new tests fail without the change. **Item 7 (24 Sep):** (a) s7's NO signal recorded the YES probability as `prob_at_fire`; it is now 1 - p, as s1 and s4 record it. (b) s6 `size()` returned the full target-profit size whenever the base Kelly size was 0 (no edge at the price, or no bankroll), because `min(...) if cap else target` read 0 as 'no cap'. It now returns 0. (c) cost_version: live, 66 of 70 `paper_trades` carry none, all from before the 19 Sep lineage fix, and 0 of 4,069 ENTER signals in the 14 days to 24 Sep lack it. The path still open was `_cost_version()` returning None when `cost_params` cannot be read. `signal_engine` now holds that run's ENTER signals (exits still go out) and logs `attention`. The 66 historical nulls are left as they are: the version they ran under was not recorded, and inventing one would be worse. Four new tests fail without the change. **Item 4 (24 Sep):** `20260924070000_positions_carry_their_lineage.sql` adds to `paper_positions`: `strategy_id`, `ledger_id` (the account; P5.1 makes each account a ledger), `entry_order_id`, `group_id` (the plan, linking the legs of one basket), `p_at_entry` (the signal's `prob_at_fire`) and `entered_at`, all written by a trigger when a BUY fills. `entry_decision_id` (P5.11), `p_cons_at_entry` (P5.3) and `params_version` (P5.5) exist and stay NULL until those steps create what they point at. A position that is exactly the new fill is a new entry, whether opened or re-bought from flat, and takes that order's lineage; a fill adding to held shares keeps the first entry's. Checked live first: `complete_paper_order` writes the position before the order status, so the trigger sees the finished position. Historical positions keep NULLs (0 open positions live on 24 Sep). The contract fails without the migration. **Item 5 accepted (live, intraday run 24 Sep 13:32Z):** 122 edges rows blocked `floor_impossible`, all YES, over 36 markets, none `floor_unknown`; the largest net edge among them was -0.001, so the gate removed no positive trade. It is a guard, and the P3.1 engine already priced those buckets at about zero. **Item 4 live:** `20260924070000` applied (9 columns and the trigger present; anon cannot execute the trigger function). **Item 5:** `edge_engine.floor_impossible_ids` blocks YES on every band `probability_engine.impossible_band_ids` marks (two or more buckets under the venue-read floor), for markets settling on the city's local today, using the engine's own `_observed_floors()` - which never takes a model value (`measured_floor`, P2.7). Applied last, so `floor_impossible` is the reason shown. If the floors cannot be read, YES fails closed on local-today markets (`floor_unknown`). Before this only the generic `prob_at_floor` check stood in the way, and the P3.1 measurement layer can leave such a band a small non-floor probability. Items 1-4, 6, 7 todo. |
| **P5.1** | Account model: shadow ledgers and a portfolio account | **done** (#159, merged on Hassan's word 24 Sep; migration applied live) | #159, plan/p5-1-ledgers | **accepted live 24 Sep:** 9 active shadow ledgers, s1-s9 (automatic, unpaused, $1,000 cash and caps, each `policy.strategies` = its own strategy, `system` excluded); 1 `Portfolio` account, `suspended`, manual, paused, bankroll NULL; the 4 old desks still retired with kind NULL; 10 `account_opened` activity rows; `v_paper_desk_integrity` ok on all 10; an `update ... set status='active'` on the Portfolio was refused by `paper_accounts_portfolio_needs_a_bankroll`; anon and authenticated cannot execute `open_shadow_ledger`; anon reads 14 rows from `v_paper_desks`. The md5 of all six live function bodies matches the migration file. | **Built 24 Sep.** `20260924090000_every_strategy_has_its_own_ledger.sql` adds `kind` (`shadow`/`portfolio`; NULL for the four retired desks and for a plain `paper_desk_create` desk), `strategy_id` (a foreign key, shadow only, fixed once opened) and `bankroll_usd` to `paper_accounts` (`status` already existed, from P0.3). The standard notional is the setting `shadow_ledger` (`notional_usd` 1000, plus the policy every existing automatic desk ran with). `arbdesk_private.open_shadow_ledger()` opens a ledger: automatic, unpaused, cash = caps = the notional, `policy.strategies` = its strategy alone. A trigger on `strategies` runs it on every registration, and the migration backfills the strategies that already exist. The portfolio account opens suspended, manual and paused, with a NULL bankroll. Its cash holds the notional only because `starting_cash` must be above zero. A constraint refuses to make it active until `bankroll_usd` is written, which is Hassan's P5.10 decision (rule 6). On the order path: `queue_plan` refuses a suspended desk ('Desk suspended') and refuses a shadow ledger any strategy but its own, even if its policy is edited to list one. An order trigger refuses any BUY on a suspended desk from any writer, while exits still go through. `queue_plan` and the order trigger were the live bodies (md5 matched) with only those lines added. `create_single_paper_account` now skips engine ledgers (`kind is null`). Live it still answers the retired 'Main paper account', so nothing changes there; on a fresh database it would have handed out the s1 ledger. Engine: `signal_engine` sizes each strategy against its own ledger's free cash, not the summed cash of every desk. The conflict rules, the ladder solve, the risk budget and the drawdown scale each run inside one strategy's book, so another strategy no longer blocks or zeroes it. The earned weight is still computed and logged but no longer applied: on a shadow ledger it would starve a weak strategy of evidence, and P5.2 is what suspends a losing strategy. The backtest keeps the shared-book path. `paper_plans` offers signals to active desks only. Tests: `tests/test_every_strategy_has_its_own_ledger.py` (10 of its 11 fail on the old code; the eleventh pins the backtest path as unchanged). New contract block 'EVERY STRATEGY HAS ITS OWN LEDGER' in `paper-contracts.cjs`, which fails without the migration. Harness: nine unscoped `select ... from paper_accounts` reads in the contracts assumed one account and now name it. The migration drops `one_single_paper_desk`, as ad4_60 already did live. Noted, not changed: all nine strategies are `enabled=false`, so no ledger trades until one is switched on (P5.2 lifecycle). The desk pages will list the nine ledgers and the suspended Portfolio beside the retired desks; they have no kind label yet. |
| **P5.2** | Strategy lifecycle states | **done** (#165; migration applied live 24 Sep) | #165, plan/p5-2-lifecycle | **accepted live 24 Sep:** 9 `strategy_state` rows (s1-s9, all `research`, matching `enabled`=false; 0 mismatches), `system` has none, 9 history rows, anon reads 9 states, anon cannot execute `set_strategy_state` or `promote_strategy_to_portfolio`. | `20260924100000_strategy_lifecycle.sql`: `strategy_state` (research / shadow / portfolio / suspended / retired) and an append-only `strategy_state_history`. `strategies.enabled` stays, derived both ways: a state change sets it, and the old switches (`set_strategy_enabled`, `set_strategies_enabled`, a direct UPDATE) move the state (on to shadow, off to research) through the same rules, with their reason. Allowed moves are enforced by trigger; retired is terminal. Entering the portfolio is refused except through `promote_strategy_to_portfolio(strategy, approved_by, reason)`, which records who approved it (Hassan's decision, rule 6). `set_strategy_state` is for everything else; both are service_role only. A newly registered strategy gets a state from its switch; the backfill does the same, so nothing changes behaviour. `scripts/strategy_lifecycle.py`, nightly in `pipeline_daily` after settlement, makes the two automatic moves. shadow -> suspended when the strategy's own shadow ledger has at least 40 settled decisions and the upper one-sided 90% bound of mean log-growth per decision (log E_after/E_before, compounding on the ledger) is below 0. suspended -> shadow after 14 days. The plan's third trigger, a fixed-rail breach, waits for the P5.9 rails. Both tables are mirrored nightly (P1.7). Tests: `tests/test_strategy_lifecycle.py` (13), and the contract block 'STRATEGY LIFECYCLE STATES', which fails without the migration. Not changed: the Strategies page still shows on/off; it does not yet name the state. |
| **P5.3** | Belief layer | **done** (#160); learns nothing yet: no checkpoint has settled | #160, plan/p5-3-belief | the tests below. Live 24 Sep 18:20Z: `fact_checkpoint_outcome` holds 0 rows and `prediction_checkpoints` 20 (target dates 24 and 25 Sep, none settled), so today's fit is the prior for every bin. | `scripts/belief.py`: a Beta-binomial reliability map per 0.05 bin of `p_model`, half-open like the venue's buckets (0.60 is in [0.60, 0.65); float noise had put it in the bin below, and a test pins it). Partial pooling runs pooled -> city cluster (when P5.9 supplies clusters) -> checkpoint class. The six P4.2 checkpoints fold into the plan's five classes (d1_eve pre_day, morning, noon midday, prepeak_2h and prepeak_1h pre_peak, postpeak_1h post_peak). Each level is a prior of strength K0 = 30 centred on the level above; at the pooled level that centre is `p_model`. `ladder_posterior` renormalises the means to 1 and scales each sd with its mean. Learns from `prediction_checkpoints.probs` joined to `fact_checkpoint_outcome.winner_band_id`, target dates strictly before `as_of`, and only from ladders that hold the venue winner. Rule 11: prior K0 = 30 and max step 25% are the plan's numbers. The minimum sample N_MIN = 20 per scope-bin and the bounds [0.001, 0.999] are this module's priors, not measurements, and are written into every fitted table. The step is held by moving a bin's wins, never its n. Versions are deterministic (`belief:<as_of>:<sha>`) and returned with every posterior. `load()` reads `strategy_params` (param `belief`, created by P5.8) and falls back to the prior while that table does not exist. Nothing reads beliefs yet; the P5.5 solver will. Tests: `tests/test_belief.py`, 17 (the maths, prior with no data, convergence on 2,000 settled days, bounds, pooling, walk-forward, max step, version, loader). **Blocking the data, not the code:** GitHub's scheduler ran the hourly tick once in its first seven slots (11:35-17:35Z on 24 Sep), so checkpoints are not being written hourly; see P6.1. **Part 2, market-anchored (27 Sep, Hassan's decision in the gates table; plan/p5-3-market-anchor):** `scripts/market_anchor.py`: p_market = the book's mids normalised (none unless every bucket is quoted: then no view); p = p_market + w (p_model - p_market). Rule 11: prior 0 (the market), bounds [0, 1], a scope (view source x checkpoint class: `engine:pre_day`, `s10:post_peak`, ...) moves only with >= 20 settled days (the replay contract's floor) and a day-block bootstrap lower 90% bound of the log-loss gain over w = 0 above zero, at most 0.05 a night (this module's prior), version on every decision (`versions.market_anchor`); fit() reads only dates before `as_of`; `load()` returns the prior while `strategy_learning` is off. Applied in `strategies/engine_views.engine_input`, the one door the tick and the replay both use, for every model view (S10, S11, S12; S2 is prices only). **Measured before building it** (the replay's own inputs, 12-25 Sep: 3,019 checkpoints on 13 days with a complete engine ladder and a fully priced book, scored on the venue winner): log loss 1.006 at w = 0 against 1.847 at w = 1; every w on a 0.1 grid above 0 was worse than 0 in every group - day-ahead (d1_eve) n 491 1.225 vs 1.835, same day n 2,528 0.964 vs 1.849, C n 2,280 0.985 vs 1.882, F n 739 1.072 vs 1.740. So at the prior, S11 and S12 do not trade (on the 10 real 26 Sep ladders tested: no-trade band or nothing tradeable, every time) until a model earns weight. **Also ported into the engine:** the platform's against-market gate (`edge_engine.against_market_rows`, Hassan 24 Sep "never favour losing bets"): while it is on - its default, and live on for both units - no YES on a bucket the market does not favour and no NO on its favourite when the view's favourite differs from the market's; a lock is exempt (it cannot lose). `decision_engine.against_market_assets`, reason `against_market`. **Part 3, the nightly fit (27 Sep; plan/p5-3-market-weight-fit).** Until now nothing fitted the weight, so every scope would stay at 0 forever. `strategy_learn.py` now fits `market_anchor.fit` each night into `strategy_params` (param `market_weight`, one immutable row, written only when the evidence changed). The rows (`market_rows`): each engine checkpoint (`prediction_checkpoints.probs`) against the book the tick stored beside it (`.market`, read by `market_anchor.market_probs`, the function the engine uses at a decision), scored on the venue winner (`fact_checkpoint_outcome`), scope `engine:<class>`. S10's remaining-day ladder for the same city, date and checkpoint (`s10_shadow_checkpoints`) is scored against that same book and winner, scope `s10:<class>`. A checkpoint with an unquoted bucket, or a ladder without the winner, is left out; target dates are strictly before the night it runs. Live on 27 Sep: 395 engine checkpoints were settled, over at most 4 target dates per class (24-27 Sep). So every scope is held at the prior until it has 20 settled days. S10 has no rows yet: its shadow rows were not being written (P7.4, fixed in #216). Tests: `tests/test_strategy_learn.py` (+2). **Noticed, not changed:** the platform has two definitions of the market's price for a one-sided book. The tick's `market_price` (and `public.book_mark()`) uses the last trade clamped to the quoted side; `market_anchor.market_probs` uses half the ask, or halfway from the bid to 1. The fit and the engine both use the second, so they agree with each other. **S10's weight, measured on the P7.3 replay (27 Sep; plan/s10-market-weight):** `docs/S10_MARKET_WEIGHT_2026-09-27.md`, `tools/s10_market_weight.py`. S10's walk-forward ladders from the replay (its model fitted only on days before each target's week) were scored against the market the engine would have read at each checkpoint: every band's newest top of book within 3 h, via `market_anchor.market_probs` (`data/replay/inputs_s10_market_2026-09-27`, README there). Of 7,341 checkpoints, 3,001 had a complete market ladder, on 21 days between 27 Aug and 25 Sep. Log loss at w = 0 (the market) against the best w: post_peak 0.620 vs 0.559 at w = 0.6 (591 rows, 18 days); midday 1.049 vs 1.040 at 0.2 (609, 21); pre_peak 1.007 vs 1.005 at 0.1 (1,207, 21); morning 1.139, best at 0 (594, 16). Day-block bootstrap of the gain per row at w = 0.6: post_peak +0.061, lower 90% +0.031 (18 days); midday -0.031 (lower -0.067); pre_peak -0.057 (lower -0.082). So S10 beats the market after the peak and not before it. `market_anchor.fit`, walk-forward weekly, moves no scope: post_peak has 18 days, under MIN_DAYS 20, and midday and pre_peak have no positive lower bound. **Not changed:** the nightly fit learns only from live shadow checkpoints. Using the replay's evidence in it is a decision for Hassan (it would let post_peak move once it has 20 days). Even then, each night moves at most 0.05, so reaching 0.6 takes 12 nights. |
| **P5.4** | Execution cost model | **done** (#161) | #161, plan/p5-4-execution-cost | fixture tests on two real YES books from `book_snapshots` (snapshots 293949 and 292972, 24 Sep): buying exactly the shares within 5c of the touch spends exactly the `ask_usd_5c` the pipeline stored beside each book (20.3684 and 12.66). | `scripts/execution_cost.py`. **Taker:** `taker_curve` (one segment per ask level: cost per share = price + the venue fee rate*p*(1-p), rising with quantity) and `taker_cost` (price, fee, total, average, marginal and limit, and `fully_filled` false when the ladder is too thin). It agrees with `paper_plans.ladder_cost` (the order path) and `cost_model.walk_ladder` on the same book. **Exit:** `exit_proceeds` walks the bids dearest first and deducts the fee. **Maker:** the plan's priors. P_fill is 0.2 at the touch for 1 h as a constant hazard (1 - 0.8^t), stopping at the close. Adverse selection is 0.5 x spread; makers pay no fee. A bid below the touch gets P_fill 0 under the prior (no evidence yet of how often it fills, and 0 never invents an edge). A bid at or above the best ask is not a maker order, so it returns None. Rule 11: the bounds [0.01, 0.9] for P_fill at the touch and [0, 1] for the adverse fraction are this module's priors. `load()` reads learned values from `strategy_params` (P5.8), clips them and records their versions, and falls back to the priors while the table does not exist. `band_liquidity` is accepted for the learned model and unused by the prior. Tests: `tests/test_execution_cost.py`, 15. Fixture: `tests/fixtures/book_snapshots_24sep.json`. |
| **P5.5** | Holdings solver | **part 1 done** (#162); the objective decided and built (#164); **part 2 merged** (#166; the "PR open" here was stale until 27 Sep) | #162, plan/p5-5-solver-part1, plan/p5-5-robust-objective | the plan's tests: the closed form equals the numeric optimum on 12 random ladders (every fraction within 2e-4, growth within 1e-7); no trade when every bucket costs at least its probability; a book passing the lock never loses; S10 picks the growth bucket, not the likely one. | `scripts/holdings_solver.py`, pure Python. Adding scipy to `requirements.runtime.txt` would install it on every scheduled workflow (Rule 7), and it is not needed for this part. `horse_race()` is Kelly's closed form (YES only, fee-inclusive, no caps). `solve()` is Cover's multiplicative update for the log-optimal portfolio over cash, YES and NO assets, restricted to the strategy's allowed sides; it is monotone to the optimum for any payoff matrix. Also: `fractional()` (lambda: prior 0.25, bounds [0.05, 0.5]), `worth_trading()` (h: prior 0.002, bounds [0.0005, 0.01]; fees are already in the prices, so they are not subtracted twice), `lock_holds()`, and `best_single_bucket()` (S10). A 20% bucket at 10c beats a 50% bucket at 45c: growth pays for edge relative to price. **Finding, and the decision:** the plan's objective, expected log-growth averaged over posterior draws, equals the growth at the mean ladder exactly (mean_d sum_k pi_dk log W_k = sum_k mean(pi_k) log W_k). The draws cancel, so p_sd could not shrink a bet as the plan intends; `test_the_draw_average_ignores_p_sd` proves it. Hassan, 24 Sep: "do the effective, efficient, smart and logical way". So `solve_robust()` maximises mean growth over the worst ALPHA of 200 seeded Dirichlet draws (a CVaR, still concave). It is solved by mirror ascent: a Cover step on the worst-draws ladder, with the running mean of the second half of the iterates. ALPHA: prior 0.25, bounds [0.05, 1.0]; this module's prior, not a measurement, to be learned in P5.8. ALPHA = 1 is the plan's mean objective. Measured on a two-edge ladder (p 0.5/0.3/0.2 at 40c/20c/45c): the mean book stakes 47.4% of the ledger; the robust book stakes 46.0% at sd 0.005, 38.9% at 0.03, 24.1% at 0.08 and 3.7% at 0.15, in about 0.4 s a ladder. Six new tests: stake shrinks as sd grows; a sure belief is staked like the mean book (within 5%); ALPHA 1 equals solve() on the sample-mean ladder; never worse than the mean book on the worst draws; no edge, no trade; ALPHA bounded and the answer reproducible by seed. **Part 2:** caps (depth, risk layer, rails) as upper bounds, existing holdings and the bid ladder for sells, the lock inside the optimiser, the output record of binding constraints. **Part 2 (24 Sep):** `solve_book()` buys the growth-optimal NEW positions under caps (depth, the risk layer and the rails, as a maximum share of wealth per asset), around what the ledger already holds, and with the lock. Objective: the mean ladder, or the worst ALPHA of draws when sds are given. Method: Cover steps projected onto the capped simplex (the KL projection: cap, rescale the free coordinates, repeat), averaged over the second half of the iterates. The lock: the book, holdings plus purchases, may not end below the ledger's wealth in any outcome. When the growth-optimal book breaks it, the best mix on the segment from the equal-shares insurance book (all YES, or all NO) to it is taken; with no equal-shares book costing less than it surely pays, nothing is bought. Found while testing: on a ladder costing under $1 a set, Kelly bets by p rather than equal shares and can still lose (W = 0.64 if the 20% bucket wins), so the first version's plain veto refused a sure profit. Binding caps and the lock are returned in `binding`, for the decision log (P5.11). Selling what is held is left to the no-trade band and timing (P5.6), against the bid ladder. Tests: 13 new (51 in the file): no constraints = the exact optimum; a binding cap holds and beats a brute-force grid; a loose cap changes nothing; a held position is not bought twice (holdings plus purchases = the unconstrained optimum); the lock never loses on 6 random ladders and takes the sure profit on an under-$1 ladder; robust with caps; the projection keeps free ratios. |
| **P5.6** | Timing: act now or wait | **part 1 merged** (#174; the "PR open" here was stale until 27 Sep): the rule and the prior; wired into the tick at P5.12 | plan/p5-6-timing | the tests below; no live effect until P5.12 calls it. | `scripts/timing.py`: act if G_now >= E[max(G_next, 0)] - c_wait, G_next simulated from a transition model of observed one-hour changes of (p_post, best ask, depth) per cell (hours to peak, model-market gap, regime, liquidity). Pairs are consecutive observations 50-70 min apart. Below 500 pairs in a cell (the plan's number) the prior rule decides - act when G_now > 0 and the gap is not shrinking - and the record says so. c_wait prior 0, bounded [0, 0.01]; the cell edges are this module's priors and part of TIMING_VERSION on every decision. Fitting the model is P5.8. Tests: `tests/test_timing.py` (14). |
| **P5.7** | Order manager and fill simulator | **part 1 merged** (#175; the "PR open" here was stale until 27 Sep): order-type choice, the conservative maker fill simulator, adverse marks, leg order; wired into the tick at P5.12 | plan/p5-7-fill-sim | the tests below, on recorded prints; no live effect until P5.12. | `scripts/paper_fill_sim.py`. choose_order_type: IOC vs a resting LIMIT by expected growth; resting is considered only with >= 3 h to the close and a spread >= 4c (the plan's numbers), and a tie goes to the maker. simulate_bid: a resting bid at b fills only from prints on its own token at or below b, after placement and before expiry, once they have used up the queue ahead (depth at b or better at placement); fill price b; partials allowed. Prints with no token are not used (22,800 of 87,446 trades_observed rows on 25 Sep have none); prints are timed by traded_at (observed_at is null on every row). adverse_marks: the mid from the first book snapshot 15-75 min after each fill, or no mark. leg_order: least liquid leg first; re-solving after a failed later leg is P5.12's. Not built yet: the tick pulling CLOB trades since the last tick for bands with resting orders or holdings (needs the working clock, P6.1). Tests: `tests/test_paper_fill_sim.py` (16), on `tests/fixtures/trade_prints_23sep.json` (22 real prints of one token, 23 Sep 12:29-13:52Z). |
| **P5.8** | Nightly learning loop | **part 1 live**: nightly fits 27-28 Sep; the first `market_weight` and `city_clusters` rows 28 Sep; learned values NOT used (`strategy_learning` off) | plan/p5-8-learning-loop | live 26 Sep: `strategy_params` exists, service role only (anon cannot read it); `settings.strategy_learning.enabled` = false. Freshness: `v_data_freshness` tracks it (as anon, 60 rows). Tests below. **Still to verify:** the first nightly row (after databank on the next `pipeline_daily` run), and its n against the settled checkpoints before that day. | `supabase/migrations/20260926110000_strategy_params.sql`: one immutable row per (param, scope, version) with value, n, prior, bounds, as_of, fitted_at (the plan's columns). Update, delete and truncate are refused. `scripts/strategy_learn.py` runs in `pipeline_daily` after databank (step 6a). It fits the P5.3 belief map from `prediction_checkpoints` and `fact_checkpoint_outcome`, only for target dates before the day it runs, and passes the last written version so belief's 25% step is taken from it. A night with the same settled buckets writes nothing. Each run logs `P5.8_strategy_learn`, naming what it does not fit yet and why: P_fill and adverse selection (no maker path until P5.12), the timing transition model (P5.6 part 2), lambda and h (need settled engine decisions, P5.12), clusters (P5.9 part 2). **Priors frozen, as the plan says**, until the replay (P7.3) shows the learned values beat the priors out of sample. `belief.load` and `execution_cost.load` return the priors unless `settings.strategy_learning.enabled` is true (`scripts/learned.py`). A missing row or a failed read means the priors. Tests: `tests/test_strategy_learn.py` (7: row, prior and bounds; walk-forward; nothing new, nothing written; the step taken from the last version; dry run; write-once and flag off; after databank). Loader tests for the flag are in `test_belief.py` and `test_execution_cost.py`. PGlite contract `strategy-params.cjs`. **Found on the way:** the live `v_data_freshness` had 51 rows while its spec had 59. `sql/ad4_39` builds the view from the spec and had not been re-run since `decisions`, `prediction_checkpoints`, `fact_checkpoint_outcome`, `resolution_verdicts`, `weather_forecast_models` and the three `derived_hit_*` tables were added, so none of them was tracked. Re-run live 26 Sep in one REPEATABLE READ transaction that would abort unless the 51 old rows were identical both ways (EXCEPT ALL), and the spec, owner, options and ACL of both views were unchanged. It committed: 60 rows. **27 Sep check-in (06:30Z).** `P5.8_strategy_learn` ok 05:12Z: belief `belief:2026-09-27:c8af32b763`, n 4,279 from 389 settled checkpoint outcomes (473 checkpoints read); recomputed in SQL: 389 `fact_checkpoint_outcome` rows with target_date < 27 Sep banked before the fit, all with the winner on the ladder, 11 bands each = 4,279. `settings.strategy_learning.enabled` still false. **Per-city market weights ([#248](https://github.com/hassansab00/arbdesk4/pull/248), 28 Sep, after P3.10 Q8, in shadow):** `market_anchor.fit` also learns a weight per city under each scope (`city_weights`, `city_evidence` in the `market_weight` table; `strategy_learn.market_rows` carries the city). A city carries its difference from the scope's pooled fit, shrunk by n / (n + 60) days, only after 20 days of its own and two walk-forward tests: the family (all cities' shrunk differences against the pooled fit, on later days) and then the city alone; 0.05 a night at most, back to the scope's weight when a test stops passing. Decisions record the scope used (`engine_views.anchored` -> `market_anchor.weight_for`; `engine_shadow` passes the city). The pooled fit gives the same weights and evidence as before on 24 random comparisons (12 datasets, with and without a previous table). Simulated (`docs/CITY_WEIGHTS_SIMULATION_2026-09-28.md`): no city moved in either null world (0 of 1,440 city-nights each); with 5 informed of 48, the 5 moved on 44 of 50 city-nights and the others on 0 of 430. Live 28 Sep: every scope has 1-4 settled days, so no city has an estimate yet; the earliest a city can move is after about 40 settled days in its scope. Tests in `test_market_anchor.py` (7 new), `test_strategy_learn.py`, `test_engine_strategies.py`. **To verify on the next nightly run:** `P5.8_strategy_learn` ok, with `market_weight.cities` in its log. **29 Sep 04:59Z:** `P5.8_strategy_learn` ok; `market_weight.cities` present: 9 scopes, 47-48 cities each, eligible 0, family held ("fewer than 20 days scored forward", 0 days), own_weights 0. A new market_weight row (market-anchor:2026-09-29:46903217ff) with city_weights {} and a prior carrying city_min_days 20 and city_k 60; every pooled weight 0 (2-5 settled days per scope). Not checked: the pooled evidence recomputed in SQL, and the step's duration. |
| **P5.9** | Risk layer | **part 1 (the fixed rails) done** (#168, applied live) plus the plan builder sized inside them (#169); **part 2 built** (plan/p5-9-clusters): clusters, correlated exposure and drawdown scaling in the engine, and the weekly fit in the nightly loop; **part 3 built** (#237): the 8% cluster-day rail in `queue_plan`, and a plan's legs counted once | #168, plan/p5-9-rails, plan/p5-9-rails-sizing, plan/p5-9-clusters | after applying live: settings `risk_rails` holds the defaults and `trading_halt` is off, and the live `queue_plan` carries the rail checks (md5 recorded). | `20260924110000_fixed_risk_rails.sql`: settings `risk_rails` (daily_loss_frac 0.05, city_day_frac 0.03, cluster_day_frac 0.08, max_price 0.97, close_buffer_min 15, decided_by) and `trading_halt` (the kill switch; `set_trading_halt(halted, reason)`, service_role only, and a halt needs a reason). `queue_plan` (the live body, md5 737994a7) gains the checks every automatic or approved entry passes, whoever proposed it: the halt; today's realised loss against 5% of the day's starting equity; the price bound per leg; no entry within 15 min of the market's close; and held plus reserved plus this plan on one city-day at most 3% of equity (at cost). Measured: `markets` has no scheduled close, so the close is the end of the market's local day (`cities.timezone`). Exits are not railed, so a desk can always get out. Clusters are part 2; until then a city is its own cluster, so the 3% rail binds and the 8% one cannot. `scripts/risk_rails.py` reads the same settings row (DEFAULTS only as a fallback; a test holds them equal to the migration's seed). `holdings_solver.solve_book` takes `max_spend` (the ladder's city-day budget, as a floor on cash, via an exact bisection KL projection) and `max_price`. So the solver plans inside the rails instead of being refused. Found while testing: under a tight budget the optimum is NOT Kelly scaled down; the spend goes first to the best edge per dollar, and a grid over every split agrees. Tests: `tests/test_risk_rails.py` (8), plus a contract block 'THE FIXED RAILS'. The harness asserts the migration seeded exactly the defaults, then relaxes them for the older contracts, whose $100-$300 test desks buy far above 3% to test other things; the rails block restores and tests them. **Sizing inside the rails:** `paper_plans.prepare` gets `rail_room()`, the same arithmetic queue_plan enforces (3% of equity at cost, less what the city-day already holds and reserves). A plan is sized down to fit instead of refused, since the shadow ledgers are $1,000 and 3% is $30 a city-day. A plan over the price bound, or while halted, is refused before any read, with the rail named. 3 tests. **Part 2 (27 Sep).** **The measurement first.** The plan names `derived_city_correlation`, but that table is not a sound input. It correlates `weather_forecasts` against UTC-day observation maxima, and it counts every forecast row as a day. On 27 Sep its newest fit had `n_days` from 299 to 2,559, while the rows `recompute_correlation` reads by default (lead 1, last 180 days) cover 62 dates, with up to 14 rows per city-day. It had 360 of 1,326 pairs above 0.5. The fit here uses the honest record instead (P2.9): the day-ahead best_match maximum minus the station's whole local day (`derived_city_day_features.max_c`), for 48 cities. On the raw errors the top pairs were jeddah-shenzhen 0.41 and amsterdam-helsinki 0.36; a pair like jeddah-shenzhen is a shared drift, not shared weather. After removing each city's own mean error over its previous 30 days (the pricing engine removes a trailing station bias, P3.9), 386 complete dates remained. The top pairs became austin-houston 0.32, qingdao-zhengzhou 0.31 and amsterdam-london 0.28; 2 pairs were above 0.3 and none above 0.5. Ledoit-Wolf shrinkage toward constant correlation (intensity 0.56) brought the largest pair down to 0.15. Fitted on the first half of the dates and scored against the second half's sample correlation, the RMSE was 0.117 for the sample matrix, 0.094 shrunk, and 0.096 for the identity. So day-ahead forecast errors are nearly independent across these cities, and the shrunk estimate is no worse than assuming independence. **Built.** `scripts/city_clusters.py`: `residuals`, `detrended` (reads only the past), `matrix` (cities with at least 90 complete dates in the last 365), `ledoit_wolf` (pure Python, 0.1 s on 360 x 48), `clusters` (connected components at a shrunk rho of 0.5 or more), `fit`, `due` (weekly), and `room`. `room` holds a city-day's new spend to two limits: the 8% cluster rail over the cluster's exposure on that date, and 8% over own exposure plus rho-weighted exposure on every other city that date. So the cap shrinks as correlation rises: at rho 1 it is the cluster rail, and at rho 0 only the 3% city-day rail binds. `risk_rails.drawdown_scale` implements the plan's rule, max(0.25, 1 - drawdown/0.20) from the ledger's high-water mark. `decision_engine.decide` takes the tightest of the city-day, cluster and correlated rooms (`reason_code` `cluster_day_full` or `correlated_full`). It applies the drawdown scale after lambda's own bounds, so a learned lambda at its floor is still cut, and records the clusters version on every decision. The ledger gains optional `same_day` and `high_water_usd`; without them the engine decides exactly as before. The engine replay (P5.12 part 2) now passes both: at cost, the strategy's holdings on the other cities of the same date, and the peak of its equity at each settlement (`tests/test_replay_engine.py`, 1 more). **Rule 11.** A pair's rho has a prior of 0.30 (`risk_budget.DEFAULT_CORRELATION`: "a missing pair is not an uncorrelated pair"), bounds [0, 1], a minimum of 90 complete dates per city, a step of at most 0.10 per refit from the previous version (the first from the prior), and a version. The fit reads dates strictly before `as_of`. Because each refit moves at most 0.10 from the 0.30 prior, the first weekly fits sit well above the measured values (first fit: 0.20 or 0.40). While `settings.strategy_learning` is off, `city_clusters.load` returns the prior, so every pair counts at 0.30. The arithmetic: with 3% already on each of k other city-days that date, the correlated room is 8% - 0.3 x 3% x k, which reaches 0 at k = 9 with no own exposure. **Nightly.** `strategy_learn.py` refits when the last `city_clusters` row is 7 days old, from the record in the repository and the whole-day labels, and writes one immutable row. No new workflow or schedule is added. Tests: `tests/test_city_clusters.py` (14), which include the plan's two: the cluster cap binds on correlated fixtures, and a full cluster blocks the order whatever the solver asks. `tests/test_strategy_learn.py` adds 2 (weekly and versioned; nothing written without a measured city). **Not done:** `queue_plan` does not yet enforce the cluster rail in the database (part 3; with every measured cluster a single city it would not bind today). The belief layer's cluster pooling (P5.3) is not fed clusters. The first nightly cluster row is to be verified on the next `pipeline_daily` run. **Part 3 (28 Sep).** Migration `20260928090000_the_cluster_rail.sql` replaces `queue_plan` (the live body's md5 matched the 24 Sep file's, 95f70d71). Every automatic or approved entry now also holds the cost held, the BUY orders reserved and the plan's legs, over every city of a leg's cluster on the same date, to `risk_rails.cluster_day_frac` (0.08) of equity. Membership is the latest `city_clusters` fit, read only while `settings.strategy_learning` is on, as `city_clusters.load` reads it for the engine, so the engine plans inside the rail it is checked against. It is off live (28 Sep), so every city is its own cluster and the 3% rail binds first. The first nightly fit (28 Sep) also put every city in its own cluster. The correlated (rho-weighted) room stays in the engine: a sizing rule, not one of the plan's fixed rails. **Found and fixed on the way:** a plan's legs were counted twice. `queue_plan` inserts each leg's order before it checks the next leg, and the city-day sum counted those orders as well as every leg of the plan. The contract reproduced it on the old body: three $9 legs on one city-day, $27 of a $30 room, refused at the second leg as "Rail: 36.00 on london ... would exceed 0.03". An S11 ladder is such a plan. The step-2 engine contract used a one-leg plan, which is why nothing caught it. The sums now leave out the plan's own orders. Contract (THE FIXED RAILS block): the ladder queues; $31 on the city-day is still refused and $29 passes; three cities at $27 all queue with learning off; with a fitted table naming them one cluster, the third is refused as "Rail: 81.00 on the berlin cluster ... would exceed 0.08"; on another date they pass. |
| **P5.10** | Meta-allocator 🔶 | **done** (#170; migration applied live 25 Sep; decided on Hassan's delegation, row 23 above) | #170, plan/p5-10-portfolio | **applied live 25 Sep:** md5 of both live function bodies equals the migration file (activate_portfolio_account 951065c4..., set_portfolio_allocation 7daba0e4...); service_role can execute both, anon and authenticated cannot; settings `portfolio_gate` holds the decision; the portfolio account is still suspended, manual, paused, bankroll NULL, cash 1000. The first nightly `meta_allocator` run is not yet read. Expected then: settings `portfolio_gate` holds the decision; the portfolio account is still suspended with its placeholder cash (no shadow ledger has a settled trade yet: 0 closed paper_trades on all nine, measured 24 Sep 22:30Z), and the first nightly run logs `meta_allocator` with every strategy's gate failures. | `20260924120000_portfolio_by_evidence.sql`: settings `portfolio_gate` (bankroll $10,000, gate 30 dates / 60 decisions / lower 80% bound > 0 / top city-day <= 25% of the gain, cap 40%, decided_by). `activate_portfolio_account(bankroll, approved_by, reason)`: once, from the suspended account with no history beyond `account_opened`; bankroll, starting cash and cash set together, automatic and unpaused, `policy.strategies` empty until an allocation names them; one `portfolio_activated` activity row carries bankroll minus the placeholder, so the desk integrity identity still holds. `set_portfolio_allocation(weights, version)`: only portfolio-state strategies, each in [0, cap], sum <= 1; writes `policy.strategies` (weights > 0), `allocation` and `allocation_version`, and bumps `policy_version` only when something changed. Both service_role only. `scripts/meta_allocator.py` (nightly, `pipeline_daily` after the lifecycle): the gate on each shadow strategy's own ledger, promotion through `promote_strategy_to_portfolio` with approver 'Hassan (delegated to Claude, 24 Sep)', activation the first time any strategy is in the portfolio, then the allocation. Log-growth per dollar is log(E'/E) / (stake/E) per settled decision, in closing order: the return per dollar for a small stake, and finite on a total loss. Allocation: a Normal-inverse-gamma posterior per regime (`regime_label` on the trade; prior mean 0, kappa 10, alpha 2, beta 1), with regimes under 20 decisions falling back to the strategy's pooled posterior, mixed by the strategy's regime frequencies; one Thompson draw each; weights proportional to max(draw, 0) water-filled under the cap. Rule 11: the cap is hard-bounded at 0.40 whatever the setting says; a weight moves at most 0.10 a night (a strategy that has left the portfolio state drops to 0 at once); nothing is allocated before the gate's sample; every allocation is versioned `thompson-v1:<date>` and seeded by that version, so it can be reproduced; fitted on shadow ledgers and tested by the portfolio's later fills. Order sizing: `signal_engine` stamps each signal with `sized_on_usd`, the ledger bankroll its size was computed on. `paper_plans.allocation_room` gives a portfolio plan at most weight x equity less the strategy's open trades and live BUY reservations on the account, and scales the engine size by allocated capital / `sized_on_usd`. A signal without that base is refused rather than guessed at. The allocation record goes into the plan's evidence. `strategy_lifecycle` now judges portfolio-state strategies on their shadow ledgers too (portfolio -> suspended on the same bound). Tests: `tests/test_meta_allocator.py` (24), 5 in `test_paper_plans.py`, 1 in `test_every_strategy_has_its_own_ledger.py`, 1 in `test_strategy_lifecycle.py`; contract block 'THE PORTFOLIO ACCOUNT, ACTIVATED BY EVIDENCE'. **First settled shadow decisions (daily run 26 Sep 05:20Z):** s3_concentration 2 decisions, s4_tail_fade 1. Neither passes the gate: both are far short of 60 decisions and 30 dates, and one city-day made 79% and 100% of their gain, against the 25% cap. So nothing was promoted, as designed. Ledger totals at 16:00Z (closed and open trades): s1 23 trades (2 closed, +$9.61), s3 14 (3, +$9.88), s4 22 (5, +$0.08); the other six have none. |
| **P5.11** | Decision log | **part 1 done** (#172, applied live 25 Sep); `signals` as a view over it is part 2 | #172, plan/p5-11-decision-log | **applied live 25 Sep:** md5 of the live bodies equals the files (prune_decisions f1b6b3f4..., the append-only guard fbfca9c9..., request_reclaim dccfea4b... - the live request_reclaim before was the same code stored without blank lines, so the only change was 'decisions' in its allow-list); anon cannot read `decisions` or execute `prune_decisions`; service_role can insert, cannot delete; cron `ad4_reclaim_decisions` 55 3 * * *; freshness 8 h. 0 rows: no intraday run has happened since (GitHub's scheduler, P6.1). Next: the table exists and is service-role only; the first intraday run after the merge logs `decisions` in signal_engine's counts and writes one row per enabled strategy per city-day on the board (measured 25 Sep: 9 strategies x 48 city-days = 432 a run). | `20260925090000_decision_log.sql`: `decisions`, one row per (run, strategy, city-day), NONE included: action (BUY/SELL/HOLD/WAIT/NONE), a short `reason_code`, `g_now`/`g_wait`, `binding`, `target_usd`/`held_usd`, `n_signals`, `params_version`, `run_id` (= the signals' `payload.cycle_id`, the join), `tick_id`/`checkpoint_id`. Compact: numbers and codes, no blobs. Append-only by its own trigger. A DELETE passes only inside `prune_decisions()`, which names the table in `arbdesk.archiving` for its own transaction, requires the archive's verified `p_expected_rows`, and refuses a window under 14 days. `scripts/decision_log.py` builds the rows from what the run did with each signal (written, deduped, held for no cost version, blocked by conflict) and what each ledger holds. `signal_engine.write_decisions` writes them after the signals; a failure is counted and turns the run 'attention' without touching the signals. Kept: 30 days live, then archived like `edges` (dataset `decisions`, reclaim cron `ad4_reclaim_decisions` at 03:55 and in the `request_reclaim` allow-list), and mirrored nightly as an append table, so every row is also in the repository. Freshness: 8 h, two intraday cycles. **Left empty, not guessed:** `g_now`, `g_wait` and `binding` stay NULL until the timing rule (P5.6) and the solver in the live engine (P5.12) compute them. **Part 2, deliberately not done here:** `signals` becoming a view over `decisions`. `signals` is a live table with writers, foreign keys from `paper_trades`/`paper_orders` and a board reading it; it moves once the engine writes decisions natively (P5.12), with an EXCEPT ALL proof. Tests: `tests/test_decision_log.py` (14); contract block 'THE DECISION LOG'. **First live run, 25 Sep 08:18Z** (pipeline_intraday, dispatched by the 08:16Z manual clock run): one run_id wrote 855 rows, 9 strategies x 95 city-days (29 BUY, 826 NONE, from 52 signals). The 08:36Z intraday dispatch was gated by that run; the next is 12:36Z. **Every 4 h since:** 8 intraday runs by 26 Sep 12:38Z. Each run's row count is a multiple of the 9 strategies (855, 720, 702, 576, 945), with 10-29 BUY per run. |
| **P5.12** | One engine for live and replay | **part 1 done** (#209, the decision, pure and tested); **part 2 done** (plan/p5-12-replay): the engine replay over 12-25 Sep; **part 3a live** (the tick decides and records); **part 3b** step 1 (#232) and step 2 (#233) merged, step 3 (S10's own exits, #234) merged, and all six engine strategies in shadow since 20:57Z; **acceptance, part 1** (the engine records what it decided on, and a nightly replay compares it: #235); **acceptance passed 29 Sep** on 28 Sep, the first whole day with recorded inputs - on NONE and WAIT rows only (notes) | #209, plan/p5-12-engine, plan/p5-12-replay | tests below. **Acceptance (the plan's) is parts 2-3:** a replay over 12-22 Sep produces decisions for every shadow strategy, and its 22 Sep decisions match the live `decisions` rows on >= 95% for the same params version. **Result (29 Sep, `ingest_log` job `engine_replay` 05:04:39Z, day 28 Sep):** 23 runs replayed, 0 skipped; 1,536 rows: 1,536 same_version, 0 other_version, 0 not_replayed, 1,536 matched; share 1.0, accepted, no mismatch. 256 rows for each of the six strategies, all matched. **What it covers:** every one of the 1,536 rows was NONE or WAIT (28 Sep: s10_lock, s10_growth, s10_winner 247 NONE + 9 WAIT each; s11_lock, s11_ladder, s12_no 256 NONE each). None was BUY, SELL or SWITCH, so the replay is proven on the no-trade path only; the order path stays unproven until the engine trades. | `scripts/decision_engine.py`, `decide(view, book=, ledger=, rails=, halted=, params=, state=, hours_to_close=)`: view (a strategy's probabilities and constraints: `allow`, `only`, `lock`, `sds`) -> `belief.ladder_posterior` -> `holdings_solver.solve_book` (robust on the posterior sds, the strategy's caps, the lock, the 0.97 price rail) -> `fractional` (lambda) -> the city-day rail (`risk_rails.ladder_budget`) -> the no-trade band (`worth_trading`, h) -> `timing.decide` -> IOC legs in `leg_order`. Halted, daily-loss and a full city-day return before any solve; every decision carries the versions used (engine, belief, lambda, h, timing) and each binding constraint. Pure: every input is an argument, so the tick and the replay can differ only by what they pass. **Found building it:** capping at the city-day rail and then multiplying by lambda shrinks a bet twice (a 50% bucket at 35c grew a $1,000 ledger by 0.0012, under h's 0.002, so nothing traded); the plan's order is the Kelly book times lambda, then the caps, and that is what this does (scaling toward cash keeps a lock a lock). **Measured with the plan's priors** (belief prior sd, worst quarter of 200 draws, lambda 0.25, h 0.002, 3% city-day), one bucket alone on a $1,000 ledger trades only at a wide edge: p 0.5 at an ask <= 0.30 (not 0.35), p 0.7 <= 0.50 (not 0.55), p 0.3 <= 0.15 (not 0.20). A multi-bucket horse race clears it more easily (4-bucket test ladder: $30, the whole rail). Whether that bar is right is for the replay (part 2) and P5.8 to show on settled days, not for a prior to be moved here. **Part 1 limits:** orders are IOC takers (the maker option needs the fill simulator in the loop: part 2); selling is the strategies' own rules (S10's certainly-lost and switch), as `solve_book` says. **Part 2:** the replay harness calls this with as-of inputs (raw_book ladders from 12 Sep, trade prints for maker fills) for every shadow strategy's view. **Measured 27 Sep (P8.2 part 1):** one decision costs 0.52-0.78 s on average (max 1.13 s) in pure Python on the real 26 Sep ladders - 4,000 solver iterations over 200 posterior draws. The tick has one billed minute; every open market times seven engine strategies is ~665 decisions, ~400 s. Part 3 needs a faster solver or decisions only for city-days whose inputs moved (the plan's due rules, P7.4), measured before it is wired. **Speed work, 27 Sep (plan/p5-12-solver-speed):** (1) `solve_book`'s inner loop rewritten to add the same terms in the same order without per-element indexing - bit-identical (a golden file of the previous code's outputs on 30 cases, `tests/test_holdings_solver_speed.py`), 1.4x faster (72 random cases 9.72 s -> 6.88 s). (2) Fewer iterations is NOT safe: on the 20 real ladders 1,000 and 4,000 iterations gave the same 73 decisions (max leg difference $0.01), but on 300 random ladders 1 action differed and 8 legs moved by more than $0.50 (max $13.97); so the iteration count stays. (3) A numpy version of the same loop (a prototype, not committed) gave identical decisions on the same 300 (max leg difference $0.0000, growth within 2e-16) at 0.11 s a decision against 0.31 s pure - only 2.7x, the projections still being Python. The worst hour measured so far had 25 city-days due (P4.2), ~150 engine decisions: ~46 s pure, ~17 s with numpy, inside a tick whose job already runs close to its one billed minute, while Actions minutes are over budget (measured ~4,790 a month against 3,000). How the engine runs hourly is therefore a design and minutes decision for part 3 (numpy in the tick's runtime, a faster projection, or fewer due decisions), to be measured and put to Hassan, not squeezed in. **Part 3:** the tick calls it for due city-days, orders go through `queue_plan` into the shadow ledgers, `decisions` rows carry `g_now`/`g_wait`/`binding`, `SWITCH` joins the action check, and SELL/SWITCH get a consumer; the tick's 60 s is measured before and after. **Part 2, the replay (27 Sep).** `scripts/backtest/replay_engine.py` runs S11 (`s11_ladder`, `s11_lock`), S12 and S2 through `decision_engine.decide` via `engine_views.engine_input`, each on its own $1,000 ledger, at the tick's checkpoints over 12-25 Sep: 648 venue-confirmed city-days, 15,336 decisions. Inputs are as of each decision: the engine's own ladder (`band_probabilities`, no older than 6 h) and the book (`book_snapshots` with depth tiers, no older than 3 h). Fills walk the depth tiers at each tier's worse edge plus the taker fee; NO legs draw on the YES bids. Settlement is at the local day's end on the venue's winner. The daily-loss rail is fed realised P&L per UTC day. The inputs are in `data/replay/inputs_engine_2026-09-27/` (README there): the books were trimmed from 287,011 to 35,515 rows, keeping every row a decision can read. A rerun on the trimmed books gave byte-identical decision rows and identical numbers. Report: `docs/ENGINE_REPLAY_2026-09-27.md`; rows: `data/replay/engine_replay_2026-09-27.csv.gz`. Tests: `tests/test_replay_engine.py` (8). **Result:** `s11_ladder` filled $2,488 for -$804.67, ending at $195.33 (max drawdown 0.816). `s12_no` filled $6,633 for -$803.66, ending at $196.34. `s11_lock` made +$4.21 on 3 trades; `s2` made +$16.07 on 1. Per filled leg, S11 bought where the view said 0.281 against an ask of 0.159, and the bucket won 0.142 of the time. S12 bought NO at a view of 0.828 against an ask of 0.647; it won 0.623 of the time. The engine's probabilities are further from the truth than the market exactly where they disagree with it. That led to the market-anchored belief (P5.3 amended, #213). **Also found:** `s12_no` made 1,078 trades on 521 markets over 14 days. Nothing capped its exposure across the city-days of one date, because that cap is P5.9 part 2. `s11_lock` lost $1.47 on one book where tier slippage broke the lock. **Not replayed:** S10 (its remaining-day view needs the P7.3 inputs as of each decision); maker fills; the timing model (the prior rule decided every WAIT). **Not yet measured:** the acceptance match against live `decisions` rows, which needs part 3. **Lock floor fixed (27 Sep; plan/p5-12-lock-floor).** The lock required the ladder's wealth to stay at least 1 in every outcome, but that wealth is only the free cash plus this ladder's holdings; money on other ladders is not in its outcomes. So while the ledger held anything elsewhere, every lock "broke". In the anchored replay all 119 `lock_breaks` of `s11_lock` fell between 10:25Z and 21:00Z on 19 Sep, the life of its one position (tel_aviv, bought 10:20Z, settled at local midnight). The floor is now (cash + this ladder's holdings at cost) / equity: `holdings_solver.solve_book(lock_floor=)`, `_lock_book(floor=)` and decide's own check. It is 1 when nothing is held elsewhere, so every earlier result is unchanged there (the solver's golden file passes). Test: `test_a_lock_is_still_a_lock_while_other_ladders_hold_money` fails on the old code (`lock_breaks`) and passes now. **The anchored replay (27 Sep, main at ce812ea: #213 anchor, #215 rooms, #218 lock floor):** `docs/ENGINE_REPLAY_ANCHORED_2026-09-27.md`, with its rows in `data/replay/engine_replay_anchored_2026-09-27.csv.gz`. Same 648 city-days and 15,336 decisions. `s11_ladder` 1 trade, +$22.42; `s11_lock` 1, +$16.52; `s12_no` 2, -$1.37; `s2` 1, +$16.07. The three winners are the same book, tel_aviv 19 Sep post-peak, whose YES asks summed below 1. Why the rest did not trade, per strategy of 3,834: S11: no-trade band 2,963, no market to anchor on (a bucket unquoted) 168, nothing tradeable 57, against the market 18. Lock: no-trade band 3,038 and no market 168; after #218 there are no `lock_breaks` (119 before). S12: no-trade band 2,984, no market 168, nothing tradeable 35, against the market 18. All four: no pricing within 6 h 627. P5.9's rooms never bound, because nothing else was held on the same date. The per-leg table now shows the model's probability and the probability the engine decided on; the first report's "view's probability" was the model's. **The solve is skipped when nothing can pass the band (P5.12 part 3 prep).** `holdings_solver.no_book_grows`: the mean growth the no-trade band compares is concave in the weights. If moving cash into every buyable asset lowers it at the current book, no book the solver could return passes the band, so `decide` returns NONE / `no_trade_band` without solving. A lock qualifies only while it holds nothing on its ladder. Proved two ways: `tests/test_zero_edge_shortcut.py` (32 random ladders, some with holdings, locks and money elsewhere: action, reason and orders identical with and without it), and the full anchored replay rerun with it. All 15,336 decisions were identical (action, reason, fills, amounts) and the run took 225 s against 1,328 s, 5.9x. The shortcut run overlapped another replay for about 2 min, so 225 s is if anything high. In-process, S12 on 19 Sep: 234 of 294 solves skipped, 189.9 s -> 39.1 s. **Part 3a, the engine decides in the tick, recorded only (27 Sep; plan/p5-12-part3a).** `scripts/engine_shadow.py`, called from `tick.run` after S10's shadow step, within the tick's own budget; it never raises. For each city-day checkpoint the tick wrote (the latest per city-day), each engine strategy decides through `engine_views.engine_input` and `decision_engine.decide`, the code the replay runs: S10's three variants on the remaining-day ladder `s10_shadow` computed in the same tick, and `s11_ladder`, `s11_lock` and `s12_no` on the checkpoint's own ladder. The book is the tick's CLOB top (a NO leg's ask is 1 - the YES bid). The ledger is the strategy's own shadow ledger, read as `queue_plan` reads it: equity at cost, the city-day's positions plus live BUY reservations, same-date exposure for P5.9's rooms, and the realised high-water mark. The learned tables come through their loaders (the priors while `strategy_learning` is off). One `decisions` row per strategy and city-day: the action, a reason code (engine_views' reasons in words are mapped: `no_market_anchor`, `no_ladder`, `no_ledger`, `own_rule_<action>`), g_now/g_wait, binding, target and held dollars, `n_signals` = legs, and every version used (`params_version`). A strategy with no view is a row too. **Nothing is ordered.** `20260927150000_engine_strategies_are_registered.sql` registers the six strategies disabled, in research: signal_engine and paper_plans act only on enabled ones, and the lifecycle trigger opens each its $1,000 shadow ledger. The same migration adds SWITCH to `decisions_action_check`. `s2_combination_arb` stays on the old signal path until that path is retired, so no id is decided by two engines. Tests: `tests/test_engine_shadow.py` (8), plus a contract block (the six are registered, disabled, in research, one ledger each; a re-run changes nothing; it fails if one is registered enabled). **Measured on 39 real checkpoints of the last 4 h (27 Sep ~15:20Z), flat ledgers:** 1.38 s for 234 decisions; 0 rows the table would refuse; S11/S12 no-trade band 108, nothing tradeable 7, against the market 2; no BUY. S10 was `no_ladder` in that test because its ladders come from the tick. **Part 3b next:** the BUY legs to the ledgers (an ENTER signal and `publish_paper_plan` per side, as paper_plans does), then shadow state. **After merge:** apply the migration live before the next tick, then check the first decisions rows and the tick's minute. **Live, 27 Sep 15:36Z (the first tick on #222): 13 city-days decided, 78 rows (NONE 60, WAIT 18), 0 written** (`ingest_log` job `tick`, `detail.engine.error` = HTTP 400 on `decisions`). The Postgres log at 15:36:39Z: `decisions_reason_code_check` refused a row. The check is `^[a-z_]{1,40}$` (no digits) and S10's own WAIT was coded `s10_wait`; one refused row fails the whole insert. The 39-checkpoint measurement above ran S10 without its ladders, so that path never met the constraint. **Fixed (this PR):** S10 declining by its own rule is `own_rule_<action>`; the test reads the pattern from the migration that declares it and runs S10 with a ladder (it fails on the old code with the live error). Checked on the live table in a block that always rolls back: the fixed rows were accepted (6 inserted), `s10_wait` was refused with the same `decisions_reason_code_check` error, and `decisions` still held 11,601 rows afterwards. **Check-in 27 Sep 16:45Z, the first tick on #224 (16:36Z):** 18 city-days x 6 strategies = 108 rows decided and written (`decisions` 11,601 -> 11,709); `detail.engine`: reached 18, out_of_time 0, 4.3 s, no error; actions NONE 78, WAIT 30; by code S10 `own_rule_wait` 30 and `no_ladder` 24, S11/S12 `no_trade_band` 52 and `nothing_tradeable` 2. Every row's `checkpoint_id` joins `prediction_checkpoints`; every S11/S12 `params_version` carries engine, market_anchor (w 0, prior) and clusters; S10 used its shadow ladder wherever `s10_shadow_checkpoints` had one (0 mismatches either way). The tick job ran 50 s (16:36:05-16:36:55Z; its Checkpoints step 24 s). **Found:** (1) S10 rows that decline by their own rule carry no `params_version`, though they read the market anchor: to record in part 3b. (2) The tick's trade prints (P0.4, moved into the tick) read nothing at 14:36, 15:36 and 16:36Z ("no time left before the tick's deadline", budget -2.6 / -3.1 / -3.9 s; last read 13:36Z, 739 trades): during 06-17Z the checkpoints, S10, the engine and the venue confirmations (11 s at 16:36Z) use the whole minute, and 14:36Z had no engine step yet. Part 3b's fills have to fit the same minute. (3) The tick logged "ok" at 15:36Z while the engine's insert failed; a failed engine step is now "attention" (`tick.py`, `tests/test_tick.py`, fails on the old code). **Part 3b, step 1 (27 Sep evening): S10 hears how old the station reading is.** Measured on `decisions`, 16:36-19:36Z: every S10 row with a ladder, 123 of 123, read `own_rule_wait` (and 27 read `no_ladder`). The cause: `engine_shadow` passed `reading_age_min = None`, and S10 waits on a reading it cannot date (`strategies.tradeable.readings_usable`: at most 75 min, the trajectory's own limit). The tick now hands the engine `v_city_running_max.latest_reading_at`, the newest reading of today's station series (ad4_71; the reading the trajectory stands on). The engine uses the reading, the floor and its basis only on the target's own local day, and only a reading taken before the decision. Engine rows 16:36-19:36Z: 0 BUY in 300; S11/S12 all `no_trade_band` / `nothing_tradeable` / `against_market`. **Found for the acceptance:** `backtest/replay_engine.py` also passes no floor and no reading age, so the replay's S10 cannot match live S10 rows until it reads the readings as of each decision (`data/replay/inputs_2026-09-26/obs_utc.csv.gz` has them). **Part 3b, step 2 (27 Sep evening): the BUYs reach the shadow ledgers, filled in the tick.** Mapped from the code and the live definitions first. `publish_paper_plan` needs an ENTER `signals` row, and writing one would also offer the decision to the old plan path (`paper_plans.cycle` takes any fresh ENTER of an enabled strategy in a ledger's policy). So migration `20260927210000` adds `publish_engine_plan(account, decision, legs, evidence)`. It needs a BUY decided in the last 15 min, by the ledger's own strategy, on a shadow ledger, for a switched-on strategy (`strategies.enabled`). There is one plan per decision (the command key is the decision's); `signal_id` is null (both columns nullable, checked), and `evidence.decision_id` names the decision. It calls `arbdesk_private.queue_plan`, so every rail, cap and holding check applies; a refusal leaves the plan `blocked` with the reason. A plan and its orders expire in 5 min, and a fill after that is refused (`complete_paper_order`), so the tick fills its own orders. `claim_account_order(account)` is `claim_paper_order` scoped to one ledger (the global one claims the first account by creation time, so the tick would fill other desks' queues). `paper_worker.fill_order` is extracted unchanged and is the one fill path. `scripts/engine_orders.py` sends the legs at the ask the tick read, with a reserve of shares x limit plus the fee at the worst price it can fill at, plus a cent. Legs under the venue minimum are left out and recorded. Measured for these priors: fee rate 0.05 and minimum order 5 USDC on all 1,729 books the paper engine captured 16-27 Sep; the worker averages 1.51 s per filled order (168 orders over 44 runs, 16-27 Sep). Ledgers fill in parallel, at most 12 fills a tick, none started with less than 2.5 s left. **Also in the migration:** the six engine ledgers were registered with `auto_exit_enabled` (15% stop, 25% gain), and `paper_exits` would have sold what the engine holds. They are now off, versioned and logged. `paper_positions.entry_decision_id` was declared uuid before `decisions` existed; it was empty (0 of 143) with no dependents, and is retyped to bigint. The entry trigger now records an engine fill's decision, its `params_version` and the engine's p at entry; every other order is recorded as before. **Harness:** its `paper_accounts` lacked production's `parent_account_id` during the migration phase (it comes from `sql/ad4_59`, applied after), so the first migration to update `paper_accounts` after the frozen-desk trigger failed there. The fixture now adds it right after the table's migration. **What goes on:** S11 and S12 (`decide` never sells: buy and hold to settlement, as designed). **S10 waits for step 3:** its own rules also SELL (certainly lost) and SWITCH, and this step sends BUYs only, so an S10 ledger now would record a no-switch variant rather than S10. **Part 3b, step 3 (27 Sep evening): S10 exits by its own rules.** S10 SELLs a held bucket the day's maximum has certainly ruled out, at the bid, and SWITCHes when the growth gained beats the exit cost and h_switch. `engine_views.engine_input` hands the engine S10's own decision (a trace), and for a SWITCH the buy half is built as a BUY of the new target is. `engine_shadow.exit_of` sizes that half with `decide` on the ledger as it will stand after the sale (`after_sale`: the proceeds at the net bid, the bucket's cost gone). When `decide` gives it no size (its band, a rail, the timing), the row is HOLD `switch_unsized`: selling would leave the ledger flat on a bucket S10 wanted to hold. Migration `20260927220000` adds `submit_engine_exit(account, decision, band, side, shares, limit)`: a SELL or SWITCH decided in the last 15 min by the ledger's own strategy, on a shadow ledger, for a switched-on strategy, never more than the position less what is already on its way out. It writes an automatic SELL order naming the decision in its context, one per decision, band and side, with 5 min to fill. `publish_engine_plan` also takes a SWITCH (its buy half). `record_paper_trade` closes an engine SELL's trades as `engine_exit`; every other SELL still closes as `auto_exit`. The tick (`engine_orders.send_exits`) sells first, one exit at a time, and fills each at once; a SWITCH's buy half is published only once its sale filled or partly filled, then goes through `queue_plan` like any BUY. Exits below the venue minimum at the bid (5 USDC) are not sent. `send` now expires leftover orders first (`expire_paper_commands`), and one refused exit or plan is counted with the database's reason instead of stopping the tick's other orders. Tests: `tests/test_engine_orders.py`, `tests/test_engine_shadow.py`, and the harness contract (refusals, the order, the claim, the fill, the `engine_exit` close, the SWITCH plan through `queue_plan`, a re-run changing nothing). **Live, 27 Sep:** migration `20260927220000` applied at 20:51:22Z (version 20260927205122); the three function bodies' md5s equal the file's; the `paper_accounts` and `paper_positions` fingerprints and the order, trade and plan counts (190, 164, 1,020) were identical before and after. `s10_growth` and `s10_lock` were switched on at 20:35:40Z through the web app (`set_strategy_enabled`, reason "strategies.enabled switched on"); `s10_winner` at 20:57:03Z (`set_strategy_state`). **Acceptance, part 1 (27 Sep night): the engine records what it decided on.** The plan's acceptance compares the replay with live `decisions` for 22 Sep; the first live engine row is from 27 Sep 16:36Z (measured on `decisions`), so that day cannot be compared, and the handoff (§8.3) restates it as one day. Read before building: the live engine decides on the tick's own `prediction_checkpoints` rows (the ladder and the book it read), S10 on `s10_shadow_checkpoints`, the floor, its basis and the newest reading from `v_city_running_max`, and the ledgers as read. The first two are kept; the floor's basis is not kept anywhere (the checkpoint row has the floor and the reading's time, not its basis, and S10's reading rule and every strategy's ruled-out test read it); the view is of now, and the ledgers change. So the tick now records, in its `ingest_log` detail (`engine.inputs`), each decided city's (date, floor, basis, reading time) and each ledger as read (cash, reserve, high water, today's P&L, positions and live BUY orders with their city-day). Also: an S10 row that declined by its own rule had no `params_version` (33 of 33 at 20:36Z, measured), though its ladder was anchored on the market; every S10 row now records the market anchor and S10's view version and h_switch (`engine_shadow.stamp_s10`). Tests: `tests/test_engine_shadow.py`. **And the comparison, nightly:** `scripts/engine_replay_live.py`, a step of `pipeline_daily` (04:36Z), reads the previous UTC day's ticks: each run's decisions, the checkpoint rows they name, S10's ladders of the model version the tick ran, and the recorded floors and ledgers. It replays each run through the same `engine_shadow.decide_all` and compares each row with live on (action, reason code), among rows decided on the same parameters: no key both rows record disagrees (an S10 row its own rule declined records fewer keys than one that reached `decide`, so a different decision must not read as different parameters; a fixture showed it would have). Learned tables are looked up by the version each row records; "prior" is none, as the loaders return while learning is off. It logs job `engine_replay` with the share matched (the plan's bar: 95%) and the first 30 mismatches; a run without recorded inputs is skipped and counted. Reads only; its minutes are not measured yet. Tests: `tests/test_engine_replay_live.py` (a recorded run replays to the same decisions; a different reading age does not; parameters compared on shared keys; a missing learned version and a run without inputs are skipped). **Missed in step 2, fixed with #235:** the handoff asked that `signal_engine` skip the engine's ids before they went on. It did not: `_enabled_strategies` loads every enabled strategy, and `decision_log` wrote a NONE `no_signal` row per city-day under each engine id (390 rows at 20:38:07Z, 78 for each of the five then on; measured). Those rows ordered nothing, since this engine has no rule for those ids, but once a ledger held something they would have read HOLD `holding`. `_enabled_strategies` now leaves out `engine_shadow.STRATEGIES`. The 390 rows stay: they are the old log's, told apart by `checkpoint_id` null. **Check-in 28 Sep 05:45Z:** nine ticks 21:36-05:36Z, all ok, 17.6-27.7 s (engine 2.4-5.3 s), no engine error, no order: 504 engine rows, every one NONE (S10 67 own_rule_none + 17 no_ladder each; s11_ladder 77 no_trade_band, 5 nothing_tradeable, 2 against_market; s11_lock 84 no_trade_band; s12_no 79 no_trade_band, 5 nothing_tradeable). The six ledgers are untouched (1,000 cash, no positions, orders or plans), so the live order, exit and fill path is still unexercised. Every tick from 22:36Z records engine.inputs; all 189 S10 own-rule rows carry the anchor and S10's versions (the 45 no_ladder rows never reach S10's rule and carry none); signal_engine wrote no row under the engine ids after 20:38:07Z. **The first replay (27 Sep):** 2 runs replayed, 6 skipped without recorded inputs, 102 of 102 rows matched on the same parameters (share 1.0) - all of them NONE, so it says nothing yet about a BUY, SELL or SWITCH. The step took 6 s. Market weight: every scope held at the prior 0 (1-4 settled days of 20); city clusters fitted (358 dates, rbar 0.0297, every city its own cluster). **28 Sep 05:36-17:36Z (18:05Z check-in).** 13 ticks, 12 ok, longest 33.1 s (mean 24.9), 0 engine errors. The 16:36Z tick is `attention`: its observation fetch got HTTP 503 from IEM's `asos.py`, in the same minutes a research download (P3.10 part 7) was sending IEM large requests that also got 503; the tick runs from GitHub's runners, so the cause is not established. 17:36Z recovered (416 rows, 48 cities). The research tool now asks one station at a time and backs off. **No engine order:** the 90 BUY/SELL rows of the day are all the old strategies' (s1 28, s3 33, s4 28, s6 1); S10's own rule said none or wait. **Why S11 and S12 never trade:** all 461 of their `no_trade_band` rows took the `no_book_grows` shortcut with `g_now` = 0 (decision_engine: nothing buyable raises growth). With the market weight at its prior 0 the belief is the book's own mids, so no ask plus fee is ever below it; h is never reached. They can trade only once a market weight moves off 0 (P5.3, P5.8). **Check-in 29 Sep 05:30Z.** The 24th run: the 18:36Z tick on 28 Sep ended `failure` on GitHub after 5 s (run 36466333563; its log can no longer be downloaded, HTTP 404), so the engine did not run in that hour and the replay had 23 runs. Overnight, 19:36Z-05:37Z (11 ticks logged): 16.7-29.7 s, one `attention` (03:36Z: the observation fetch's first request got HTTP 401 from Supabase, 0 readings that tick; the hour still has 201 readings from 48 cities), no engine error, no engine order. All time, the six engine strategies have 0 BUY/SELL/SWITCH decisions and 0 orders. **The 04:36Z and 06:36Z ticks on 29 Sep ended `failure`:** the background trade step's first request (`settings`) got HTTP 401 (job logs). The Supabase edge log, 28 Sep 08:00Z to 29 Sep 07:30Z, holds 3 refused requests (03:36:10Z, 04:36:15Z, 06:36:14Z) against 18,326 answered 2xx with the same service key (same key hash); each was the first request of a new process. Cause not established; nothing on our side changed. Nothing is lost: the next tick resumes the trade cycle from its mark. Minutes on 29 Sep: pipeline_daily 31.1 min (28 Sep 29.7), forecasts.yml 12.1 + 4.8 min (03:36Z and 03:48Z runs), archive 13.3 min (below). |
| **P5.13** | Archive what research needs | **built, migration applied live** (27 Sep ~09:25Z): a trading book's ladder is archived before the hourly prune may null it | plan/p5-13-ladders | **Applied live, checked 27 Sep:** `ladder_archived_at` added; `v_unarchived_ladders` holds 7,940 tradeable ladders (oldest 12 Sep 17:38Z), 4,058 of them older than a day; `mark_ladders_archived(1, dry run)` agrees on 4,058; 0 marked; anon can read neither the view nor run `mark_ladders_archived` / `prune_dead_book_detail`; the pg_cron job is unchanged. Contract `tests/database/ladder-archive.cjs`: an unarchived tradeable ladder survives the prune at any age; the mark refuses without the verified count, on a count that moved, and under the one-day floor; it deletes nothing; after it the prune nulls exactly the stamped ones, never the newest per band; closed to the browser. | **Found 27 Sep:** `prune_dead_book_detail` (pg_cron hourly) nulled `raw_book`/`no_book` at 6 h (decided books) or 48 h (trading) without asking whether they were kept, and the `books` archive (7 days) always ran after: its 7 files hold 0 `raw_book` values. Of the LIVE snapshots of 12-24 Sep, 19 still carried a ladder; full ladders exist only from 25 Sep (2,294 of 5,043 LIVE that day, all 3,493 on 26 Sep). The plan's "taker fills use raw_book ladders, available from 12 Sep" (P5.12) is therefore no longer true: the replay of 12-24 Sep has the depth tiers (1/2/5/10/25c, `ad4_synth_levels`) and best bid/ask, not exact ladders. **Change:** archive dataset `ladders` (`scripts/archive_observations.py`, nightly with the others, no new schedule) exports `v_unarchived_ladders` older than a day, including `snapshot_id` (the edges archive's `book_snapshot_id` joins to it), commits and re-reads the file, then `mark_ladders_archived` stamps exactly those rows - a stamp, not a delete; the hourly prune now nulls a trading book's ladder only once stamped (migration `20260927100000_a_ladder_is_archived_before_it_is_pruned.sql`, and the same guard in `sql/ad4_prune_dead_book_detail.sql`). **Decided books** (DEAD_LOSER / DEAD_WINNER) keep the 6-hour prune and are not archived: ~500 an hour on 27 Sep (1,948 in four hours, 2.2 MB), a wall at 0.001 / 0.999, and held for a day they would add tens of MB to a database at 132% of its tier; their best bid/ask and tiers stay. Size: ~2-4 MB of ladder JSON a day before gzip (26 Sep: 3.8 MB LIVE, 0.4 MB WIDE and ONE_SIDED); gzipped size not measured until the first run. `web/public/archive/index.json` has no schema-version field, so there was none to bump; `edge_id` is not added to the edges archive (it pages on it and does not export it; `book_snapshot_id` is what joins a pricing to its ladder). **First run:** the 02:36Z archive of 28 Sep, which must run the merged code. |
| **P5.14** | A rerun cannot step twice (v2.3) | **part 1 done** ([#226](https://github.com/hassansab00/arbdesk4/pull/226); migration `a_rerun_cannot_step_twice` applied live 27 Sep ~16:52Z, both tables' existing columns md5-identical before and after): the two learners that price. **Part 2 built** (this PR, no migration): the four with the same mechanics that are inert today - `strategy_learn` (belief, market_weight, and city_clusters' read) takes the last `strategy_params` row dated before tonight, so a re-run writes the same version, which the table ignores; `calibration.anchor_T` steps from a same-night map's own `T_previous`; `hit_tournament.previous_recipes` steps from a same-night row's `prev_params`; `meta_allocator` leaves an allocation made tonight as it is (the night before is not kept; the date seeds the same draws). Each has a test that fails on the old code; `strategy_learn`'s shows the old double step (a third row on a same-night re-run). Acceptance: tonight's run (28 Sep ~05:15Z) writes anchors. | #226 | **Old code, demonstrated (same night, same data, three runs):** a held-back cell 0.25 -> 0.50 -> 0.75 -> 1.00. **Fixed:** 0.25 -> 0.50 -> 0.50, and the next night 0.75 (`tests/test_station_correction.py`; the station model's twin in `tests/test_the_honest_station_model.py`; both fail on the old code). **Probe, 27 Sep ~16:20Z (rolled back):** `derived_station_correction` 1,008 rows and `derived_mos_coefficients` 96, all as_of 2026-09-27, kept; the new columns empty on them (tonight's run anchors on them); both checks accepted; anon cannot read either, service_role can update both. | Migration `20260927180000_a_rerun_cannot_step_twice.sql`: `prev_bias_c` / `prev_coef` and `prev_as_of`, and a check that the anchor is dated before its row (`tests/database/rerun-anchor.cjs`). Each run steps from the newest value dated before its own night (`station_correction.anchor_before`). The read of the previous values no longer falls back to "none" on an error, which would have fitted every cell with no step bound. Audit 27 Sep (code read, and `ingest_log`): `station_correction` and `station_mos` step from their own stored output, so a same-night rerun moves a held-back cell 0.50 C instead of 0.25 and both price live; `calibration`, `belief`, `market_weight`, `hit_tournament` and `meta_allocator` have the same mechanics but are inert today; `city_clusters` is safe (7-day `due()`). Reruns are real: calibration 3 runs on 22 Sep, 2 on 24 Sep; hit_tournament 2 on 24 Sep. The first fits of `belief`, `station_correction` and `station_mos` had no stored value, so no step bound applied to them. **Verified 28 Sep:** tonight's `derived_station_correction` (1,008 rows) and `derived_mos_coefficients` (96) carry prev_as_of 2026-09-27, and their prev_bias_c / prev_coef equal 27 Sep's stored values exactly (hashed against the 02:39Z mirror snapshot, which holds 27 Sep's rows). The largest correction step was 0.17 C (bound 0.25); one MOS cell was held back (paris lead 2, step fraction 0.9142); the reference day's correction is not stored, so its 0.25 C bound is shown by the code and the step fractions, not recomputed. #229: every corrected-forecast row tonight's fit wrote, 27-30 Sep, carries tonight's computed_at. |
| **P6.1** | Hourly tick on Actions, minimum billed minutes | **live**: `tick.yml` hourly on the Supabase clock (48 runs in 48 h to 28 Sep); step 3 merged (#134); minutes measured 28 Sep: 2,926 of the 3,000 budget | plan/p6-hourly-tick | (b) done: dispatched tick jobs 35 s (cold) and 21 s (warm), one billed minute each. Pending (a): the next `pipeline_intraday` run's "Band probabilities" time with #134's pool (was **231 s** for 65 city-days, 24 Sep 04:43Z). **Why the tick is not scheduled yet (Rule 7):** hourly on top of intraday adds ~720 min to a scheduled total of 2,992 of 3,000; it is budget-positive only as intraday's replacement. Intraday's other stages took ~66 s at 04:43Z (edges 35, settlement 10, model 9, research capture 7, rest 5), so the swap needs work selection (price and edge only what changed) and is measured stage by stage first | `tick.yml`: one job, no matrix, `timeout-minutes: 3`, `concurrency: tick`, shallow sparse checkout of `scripts/` and `requirements.runtime.txt`, a venv cached on the exact Python version and the requirements hash. **Not scheduled yet, on purpose:** each job is billed in whole minutes, so it earns an hourly cron only after a measured run under 60 s. The cron, the new `SCHEDULED_*` budgets and retiring intraday land together in the next PR. Dispatch inputs go through env, never the shell line. `tick.py` keeps a 45 s budget: a city-day not priced in time is logged `deferred` and left for the next tick, never dropped. Earlier (#134): keep-alive Session, engine thread pool (`ENGINE_WORKERS` 8), caches warmed before the pool, serialised `model_version_id`.<br>**24 Sep, GitHub schedules:** the 04:00Z daily started 08:54Z and ran 46.3 min (forecast catch-up 20.5, settlement 15.0, backtests 3.6); the 03:00Z archive started ~08:03Z; the 08:15Z intraday did not run at all (last 04:43Z). The engine's parallel timing is still unmeasured, and prices went more than 6 h without a run: GitHub's cron is not a clock this desk can rely on.<br>**Step 3 accepted, 24 Sep 10:37Z** (intraday dispatched by Hassan, first run on #134): "Band probabilities" **34 s for 96 city-days** (was 231 s for 65), whole run **1 min 48 s** (was 5 min 7 s); 1,056 rows, 0 without forecast_version or calibration_version, 0 ladders not summing to 1. **Step 1 scheduled:** `tick.yml` hourly at :35 (checkpoints). Paid for by that speed-up: MEASURED_MINUTES intraday 6.2 -> 2.0 (billed), tick 1.0; scheduled total 2,956 of the unchanged 3,000; SCHEDULED_RUN_BUDGET 430 -> 1,060 with the reason in the constant (plan target 800 after the fold). Intraday keeps pricing every 4 h; its stages move into the tick next (measured stage times 10:37Z: model 8 s, probabilities 34 s, edges 21 s, research capture 14 s, signals+plans+fill+settlement+exits 11 s, page refresh 11 s). Open risk: GitHub's cron dropped the 08:15Z intraday and ran the daily ~5 h late on 24 Sep; a tick delayed past the 75-minute grace loses its checkpoints (visible in A8 coverage). **The clock moves to n8n (24 Sep, Hassan: yes).** Measured: since the hourly cron merged at 11:02Z, GitHub started the tick once in 7 slots (15:53Z, 18 min late), and started none of intraday's 00:15, 08:15 and 16:15 runs (the only intraday runs on 24 Sep were 04:43Z and 13:31Z). n8n's schedule triggers fired within a second of their minute across 612 executions from 17-24 Sep. New `n8n/P6.1_clock.template.json`: every hour at :36 UTC it dispatches `tick.yml`, and at 00/04/08/12/16/20 UTC also `pipeline_intraday.yml`, through the schedule gate and with the credential `AD4 GitHub Actions`; it logs job `P6.1_clock`. :36, not :35: P0.4 starts at :34 and P0.5 at 22:38, and the stagger test needs each one's runtime plus a minute. `tick.yml` and `pipeline_intraday.yml` lose their GitHub crons, so nothing runs twice. `tests/test_github_actions.py` now counts the clock's runs from its CLOCK table (same 720 + 180 runs a month, so the budgets are unchanged) and refuses a workflow that is on both clocks. Registered in `settings.workflow_schedules` (`sql/ad4_20_schedules.sql` for fresh installs, `sql/ad4_90_clock.sql` for this database) and on the Workflows page. **Live 24 Sep ~20:55Z (Hassan: "you may create the n8n clock workflow"):** n8n workflow `AD4 P6.1 - Clock` (id uzrfOy27RZcvoGaw, folder ArbDesk4) created from the template and published, with credentials `AD4 Github Actions` and `Supabase account` bound on all three HTTP nodes. The `settings.workflow_schedules` row P6.1_clock (auto, 55 min) is applied live. This PR removes GitHub's crons, and was merged right after the publish. First scheduled run due 21:36Z; its runtime is not yet measured and is held at 20 s in the stagger test until the first runs are read. **Measured 24 Sep:** the clock fired at 21:36:40Z (2.9 s) and 22:36:40Z (2.7 s), n8n executions 8576 and 8584. GitHub refused both dispatches with 403 "Resource not accessible by personal access token": the token behind `AD4 Github Actions` lacks Actions: Read and write, and my own dispatch through the GitHub connector got the same 403. Each run logged `P6.1_clock` status error. **Fallback (plan/p6-1-cron-fallback):** `tick.yml` (`36 * * * *`) and `pipeline_intraday.yml` (`36 0,4,8,12,16,20 * * *`) get GitHub crons back at the clock's own times, listed in `GITHUB_CRON_FALLBACK` in `tests/test_github_actions.py`. A refused dispatch runs and bills nothing, so the budget counts one clock for these files, and the test holds each cron's cadence equal to the clock's. **When a clock dispatch succeeds, empty `GITHUB_CRON_FALLBACK` and delete the two crons**, or both jobs run twice. **One clock (plan/p6-1-one-clock, 25 Sep).** GitHub's scheduler started NO scheduled workflow from 24 Sep 20:04Z (last: tick 20:04, intraday 19:58) to at least 07:50Z 25 Sep: the 03:00 archive, 04:00 daily pipeline, forecasts and observations did not run (`list_workflow_runs event=schedule`; ingest_log has only n8n jobs in that window). The n8n clock fired every hour on the minute; every dispatch was refused, including a test run at 07:56Z after Hassan confirmed the token has Actions: Read and write and Metadata: Read - so the token stored in the n8n credential is not that token, or that token does not include this repository. The branch puts every scheduled workflow on the CLOCK table (archive 02:36, forecasts 03:36, daily 04:36, observations and trade log 05:36, weather model Mondays 08:36, tick hourly, intraday every 4 h), with per-entry `weekdays_utc` and `inputs` (the archive is dispatched with commit=true, table=all, so it still prunes), and removes every GitHub cron. The budget counts the same 1,054 runs and 2,956 minutes a month. Clock runtime measured 2.66-2.85 s (executions 8576, 8584, 8628). **Merges only after one dispatch succeeds**; then the live n8n workflow is updated from the template. **Dispatch works (25 Sep 08:16Z):** Hassan made a new fine-grained token (Actions read and write on this repository) and saved it in the `AD4 Github Actions` credential; clock execution 8630 dispatched tick.yml and pipeline_intraday.yml and GitHub accepted both (tick run 36112072402 succeeded: 8 checkpoints, 416 observations). **Actions minutes, 26 Sep (Hassan: the plan is 3,000 a month and it was reached):** measured the 26 Sep runs. forecasts.yml ran three chained jobs 03:36-04:44Z (~68 min), and pipeline_daily 44 min, of which 'Ingest forecasts' was 19 min and the venue sweep 15. At the clock's cadence that is about 4,700 scheduled minutes a month against the budget file's ~2,950 (forecasts held at 24, daily at 30), before PR test runs. Cause: `ingest_forecasts` fetched a whole 36-day chunk whenever any date in it was missing, and the newest date always is, although 19-26 Sep were complete for all 48 cities. Fix (plan/p6-1-actions-minutes): fetch only the missing span. The first real measurement is the 27 Sep 03:36Z run; `MEASURED_MINUTES` is updated from it. **27 Sep check-in (06:30Z).** **Measured 27 Sep** (GitHub job timestamps, billed = whole minutes per job): forecasts.yml chained three runs 03:36-04:41Z, 23 + 23 + 21 = **67 min** (26 Sep: 69) - the fetch-only-missing change (4ce4c20) was in them and did not cut the time, because each link runs to its 20-minute deadline on requests Open-Meteo never answers (first link: 10 unreached chunks, 44 current requests at the deadline); pipeline_daily **45 min** (26 Sep 44), its "Ingest forecasts" step 1,063 s - the same `ingest_forecasts.py` a fourth time, overlapping the chain's last link; archive_observations **7 min** (the honest-record append 140 s); tick.yml 7 runs to 06:36Z, all 1 billed minute. At these numbers the scheduled month is ~4,790 minutes (daily 1,350, forecasts 2,010, tick 720, intraday 360, archive 210, observations 75, paper_trade_log 45, weather_model 16) against the 3,000 budget: **~1,790 over**. `MEASURED_MINUTES` still says daily 30, forecasts 24, archive 4 - not changed here, because writing the measured values fails the budget test and the cuts that would pass it trade away data the live P3.9 prices use (the later links raised the current-run rows 63 -> 819 this morning). Decision for Hassan; options in the check-in report. **Why the forecast minutes did not fall, and the fix (27 Sep, plan/p6-1-forecasts-wait-in-parallel).** The 03:36Z job log: ranking the 48 cities' coverage took 26 s of sequential reads; a city that answered took ~4 s for its two requests; 13 of the 36 cities reached hung (read timeout), each costing 2 x 30 s + 4 s one after another - about 14 of the 21 minutes; the run stopped at city 37 of 48 at its deadline, before any of the 44 current-run requests, so a second and third link and pipeline_daily's ingest step repeated the job. `ingest_forecasts.py` now waits in parallel: the coverage reads, the cities and the current runs go through a pool of `FORECAST_WORKERS` (4); a hang costs at most 2 x 20 s + 2 s; a city (or current run) that hung is asked once more at the end of the same run instead of in a new 23-minute job. What is fetched and every counter that decides `incomplete` (and so a paid continuation) are unchanged - `tests/test_ingest_forecasts_waits_in_parallel.py` drives the real `main()` with a simulated source: a city that hangs once is finished in the same run, one that never answers still leaves the run incomplete (asked twice, not forever), a refusal still counts as a missing chunk, and hangs overlap (4 workers under 0.6 x the time of 1). Not measurable from the sandbox (its address is over Open-Meteo's limit); the first real measurement is the 28 Sep 03:36Z run, after which `MEASURED_MINUTES` is set from it. |
| **P6.2** | n8n under 2,000 executions a month | **doing**: the tick reads the stations (#167); **live 25 Sep ~08:20Z: n8n P1.6 unpublished, P0.3 every 2 h, settings applied**; P2.2/P4.1 in pg_cron (#176); P0.4 trade prints into the tick (plan/p6-2-trades-in-tick); further cuts next | #167, #176, plan/p6-2-trades-in-tick | instance total under 1,800 a month. Not met yet (see notes). | **25 Sep, by execution id (ids are instance-wide and sequential, so a range is every execution):** 108 executions 22 Sep 08:10Z-23 Sep 08:10Z, 93 the next 24 h, 114 the 24 h to 25 Sep 08:17Z (3 of them manual clock tests). No spike; a steady ~115 a day (~3,450 a month). By workflow in the last 24 h: P1.6 27, P0.3 24, clock 14 (hourly since 21:36Z, so 24 a day from now), P1.2 12, P1.5 8, P4.1 6, P0.2/P0.4/P1.3/P1.4/P2.2 4 each, P0.5 1, three webhooks 1 each. The first dispatched tick after the token fix (25 Sep 08:17Z) read 416 observations from 47 of 48 stations in 1.8 s - the same 47 P1.6 reached (LFPB, Paris, silent in both) - so P1.6 was unpublished (3iiwALFvsGdSI9JM) and `settings.workflow_schedules` P1.6 set off. P0.3 (e0HiTavIzilGmBPo) now fires every 2 h at :24 (published version f2bed84d), gate 110 min. Expected: ~81 a day, ~2,430 a month - to be measured over the next 24 h. **Target set by Hassan 25 Sep:** his n8n plan is 2,500 executions a month and this project may use 1,000-1,400 (about 33-46 a day). **Database jobs (plan/p6-2-database-jobs):** P2.2 Paper Maintenance and P4.1 Health Watchdog only read and write this database, so `sql/ad4_91_database_jobs.sql` runs them as pg_cron jobs at the UTC minutes n8n ran them (03/09/15/21 at :31 and :58), behind the same should_run gate, logging the same job names and status rules; their n8n Schedule Triggers are disabled and the webhooks kept for the Run button. -8 a day. One deliberate change: stale_book at 150 min, not 60, because P0.3 is 2-hourly. Tested live inside a rolled-back transaction 25 Sep ~08:45Z: maintenance released 5 expired commands, 14 desks balance, status ok; watchdog attention on 12 failed P6.1_clock rows (the refused dispatches) and 126 anomalies, book age 71 min. **Trade prints (plan/p6-2-trades-in-tick):** n8n P0.4 had been storing nothing new. Its band query had no ORDER BY and kept the first 120 markets, so every run read the same resolved markets: measured 25 Sep, the newest row in trades_observed was 24 Sep 09:42:45Z (87,446 rows), and the last three runs each logged "5000 trades ($119846.2) written from 120 markets". `scripts/ingest_trades.py` replaces it as a step of the hourly tick (-4 n8n executions a day). It covers every open market resolving yesterday or later (1,045 condition ids on 25 Sep), 100 per request. That was verified first: one request for 100 returned the same 992 trades as two requests for 50 over a shared 2.6 h window. It fetches newest first down to the stored high-water mark less 1 h, and inserts with ignore-duplicates on P0.4's key, counting only the rows PostgREST says were new. It runs within a 15 s budget. Measured from this container, a steady-state pass over all 1,045 markets took 11 requests and 7.5 s (21 requests and 14.5 s at 50 per request). A run that stops early or fails a batch logs `complete: false` and where it stopped, and the next run resumes there from the older mark. The API refuses an offset over 10,000 (HTTP 400), so a batch that fills 10 pages without reaching the mark is logged as `truncated` (status attention). It obeys the Workflows page's P0.4 mode (off/manual skip) but not its 300-min interval, which was n8n's cadence. **Cursor, first run (tick 25 Sep 10:36Z, #178):** the cursor advanced two batches, re-reading batch 0 once as the pre-cursor restart. It stored 6,873 new trades with no errors, and the cycle is still incomplete. The tick job ran 58 s wall clock (tick.py 16.5 s, trade step 27.6 s): the second batch started at about 14 s of the 15 s budget and ran about 13 s. **Fix (plan/p6-2-trades-fit):** a batch starts only if one as slow as the slowest so far still ends inside the budget. **NWS P1.3/P1.4 into the tick (plan/p6-2-nws-in-tick):** `scripts/ingest_nws.py` ports both n8n workflows line for line (the same kept and skipped days, units, JavaScript toFixed rounding, summation order) and runs in the ticks of 03, 09, 15 and 21 UTC, the hours n8n ran them (-8 n8n executions a day). Measured 25 Sep: all 33 NWS requests for the 11 US cities took 4.4 s on 6 threads. P1.3 and P1.4 had run 27 of 27 ok over 7 days, about 71 and 85 rows a run. **Held to the original two ways.** (1) `tests/test_ingest_nws.py` runs the templates' own Code nodes under Node and the port on NWS responses saved 25 Sep (4 US cities in 4 time zones, plus a real non-US 404) and requires identical rows as JSON text. (2) Live, 25 Sep ~09:55Z: the port recomputed rows from live NWS for the same issuances n8n's 09:46Z/09:50Z runs had written, and per-city fingerprints (row count, dates, and the exact decimal sum and non-null count of every column) matched on all 11 cities: 66 cells in weather_forecasts and 209 in weather_forecast_features, 0 mismatches. Deliberate differences: responses pair with cities by key, not position; a run that writes nothing logs `error` (n8n threw before its log node, leaving no row). After merge, n8n P1.3 and P1.4's Schedule Triggers are disabled (webhooks kept). **25 Sep 11:50Z check (catch-up after the dispatch outage):** the live clock's `Due this hour` code is again identical to the template (1,911 characters compared; published 7bfbb255), and the date-guarded 25 Sep catch-up block is gone. The catch-ups all ran. At 09:36Z: the archive (every table, the release pull, and the mirror at 09:44Z) and forecasts (the self-continuing chain: partial x3, then ok at 10:55Z). At 10:36Z: the daily pipeline (weather_outcomes 48 rows, paper_settlement 991, measure_skill, model_promotion, databank, calibration, forecast_postprocess, trajectory, capacity, hit_tournament 1,471, strategy_lifecycle, meta_allocator, 10:56-11:19Z). At 11:36Z: observations and the paper trade log. **24 Sep markets:** 48 closed, 47 with a resolved band; los_angeles has none yet (closed local_day_ended 25 Sep 07:07Z), to be checked on the next daily run. **Shadow record:** strategy_lifecycle and meta_allocator saw 0 settled decisions on every one of the 9 ledgers. That is correct, not a fault: the ledgers were opened 24 Sep 20:30Z and hold 8 trades (s3 2, s4 6), all still open. **n8n by execution id, 08:20-11:50Z:** 12 executions. Clock 4 (the 08:36Z run was gated by the 08:16Z manual run), P1.2 2, P0.3 2, P1.3 1, P1.4 1, P1.5 1, P0.2 1; none from P0.4, P1.6, P2.2 or P4.1. With P1.3 and P1.4 off since 10:02Z, the schedules that remain in n8n make 61 a day: clock 24, P0.3 12, P1.2 12, P1.5 8, P0.2 4, P0.5 1. That is counted from the triggers, not yet measured over a day. **First full day, measured 26 Sep ~16:00Z.** n8n ran 65 executions from 25 Sep 15:30Z to 26 Sep 15:30Z, counted from the execution list. 61 were AD4's: clock 24, P0.3 12, P1.2 12, P1.5 8, P0.2 4, P0.5 1. The other 4 were cancelled runs of two non-AD4 workflows on the shared instance. So AD4 is at ~61 a day (~1,830 a month). Hassan's share is 1,000-1,400 a month. The clock (24 a day) moves to pg_cron + pg_net once the Vault secret `github_actions_token` exists; checked 26 Sep 16:00Z, it does not yet. **NWS in the tick:** 5 runs (25 Sep 15:36Z to 26 Sep 15:36Z), all ok, 11/11 cities each, 0 failed, 0.9-6.6 s. **Trades:** the 24 Sep backlog finished at 25 Sep 18:37Z. Since then each cycle covers every open market in one or two hourly runs, with 0 errors; the newest trade was 26 Sep 15:36:32Z when checked. **Tick job:** all 30 runs from 25 Sep 10:36Z succeeded, at 32-62 s wall clock. The two over 60 s (25 Sep 12:36Z and 15:36Z) were during the backlog. The longest since, 26 Sep 10:36Z, was 52 s of billed job time: checkpoints 22 s, trades 24 s, NWS under 1 s. **DB 599 MB** after the 25 Sep archive (681 MB before). **NWS monitor P1.2 into the tick (plan/p6-2-nws-monitor-in-tick):** `scripts/ingest_nws_monitor.py` ports n8n P1.2 line for line: the observation series, `live_weather` (merge, stamped station), heat-alert events on change only, and the NWS ids on cities. It runs in the even-hour ticks, never beside the NWS forecast step (-12 n8n executions a day). **Held to the original two ways.** (1) `tests/test_ingest_nws_monitor.py` runs the template's own Code nodes under Node and the port on responses saved 26 Sep: 4 US stations and London's real empty answer, plus a synthetic heat-alert variant, because no heat alert was active (the live alerts were a Coastal Flood Warning, a Wind Advisory and a Beach Hazards Statement, which the filter drops). It requires identical rows. (2) Live, 26 Sep ~16:25Z: the port recomputed the readings of all 11 US stations from live NWS. Of its 588 rows, 551 are in the table from n8n's runs, and 548 of those hash identically field for field. The 3 that differ are NYC's newest readings in n8n's 15:42Z fetch (15:10, 15:15 and 15:25Z): n8n stored them without wind, and NWS now serves them with wind filled in (18 kt at 20 degrees at 15:10Z, as at 15:00Z). That is NWS revising fresh readings, not the code; the merge key means the next run overwrites them. **The tick keeps a deadline:** tick.yml records TICK_DEADLINE, 52 s after the job's first step. The fixed steps run first, and the trade step runs last and never past the deadline, less RESERVE_S 6 s (a light run took 5.6 s in all, 26 Sep 01:37Z). A slow NWS moment (measured 26 Sep: the same 33 requests took 10.8 s once and 3.1 s on the next try) therefore shortens that hour's trade cycle instead of billing a second minute. Known, not fixed here: `v_execution_budget` counts every `auto` row as n8n executions, including P2.2 and P4.1 (now pg_cron) and P0.4 (now the tick). Merged (#177); n8n P0.4's Schedule Trigger disabled 25 Sep 09:12Z (published 52a17707; webhook kept). **First live run, the 09:36Z tick:** the job ran 52 s wall clock (tick.py 19.7 s, 13 checkpoints; trade step 20 s). It stored 5,689 new trades, the first since 24 Sep 09:42Z; the newest stored trade is now 09:37:06Z. It was incomplete after 1 of 11 batches: a day's backlog took 20 s for one batch of 100 markets. That exposed a bug: a cycle could only finish inside one run, so a backlog read one batch per hour would never have completed. **Fix (plan/p6-2-trades-cycle):** the saved position is a cursor (the last condition id done), and a cycle runs from the start of the sorted market list to its end across as many runs as it takes, keeping the older mark until it reaches the end. The batch number also shifted whenever a market opened: 1,045 markets at 09:05Z, 1,056 at 09:37Z. The 09:37Z row has no cursor, so its cycle restarts from the top with its mark; that is one batch read twice, with the duplicates ignored. **Next:** the clock into pg_cron + pg_net (-24 a day, needs the GitHub token in Supabase Vault as `github_actions_token` - asked of Hassan 25 Sep) and NWS P1.3/P1.4 into the tick (-8). Then ~41 a day, ~1,230 a month. **Earlier, 24 Sep (n8n keeps about 7 days of executions):** 101 executions in the last 24 h and 302 in the last 72 h, all workflows on the shared instance. That is about 100 a day, ~3,000 a month, before the P6.1 clock (+24 a day). This PR: `tick.py` reads every active station in ONE IEM request over the last 6 h (P1.6's window), with a 12 s timeout, before pricing. It uses `ingest_observations.fetch_station`/`parse`, the same table and key, and runs even when no checkpoint is due. A failed read marks the tick `attention` and never stops the checkpoints. P1.6 seeds `off` (`sql/ad4_20`; `sql/ad4_90` updates this database). P0.3's template fires every 2 h, with its gate at 110 min. After merge and a live tick that writes observations, P1.6 is unpublished in n8n (-720 a month) and P0.3's trigger goes to 2 h (-360). Projected from the measured rate: ~3,000 + 720 (clock) - 720 - 360 = **~2,640 a month, still over the 1,800 target.** Further levers, in the plan's direction (fold into the tick what the tick can do): P0.3 books into the tick (-360 more), and P1.2 NWS monitor (360 a month) and P1.5 Open-Meteo (240). Not done in this PR. **Clock into Supabase, 26 Sep 18:15Z:** Hassan stored the GitHub token in Vault (`github_actions_token`; fine-grained, checked by prefix and length, value never printed). A read-only pg_net call to the tick workflow with it answered 200. Migration `20260926130000_the_clock_moves_into_supabase.sql`: `clock_schedule` (the same 8 entries as the n8n CLOCK, tested entry for entry), `clock_tick()` at :36 (`should_run('P6.1_clock')` gate, token read inside the function, dispatch through pg_net, request ids logged as P6.1_clock) and `clock_check()` at :39 (GitHub's answers; not 204 or no answer is logged as P6.1_clock_check error). pg_net enabled. The n8n clock (uzrfOy27RZcvoGaw) was unpublished at ~18:16Z, before its 18:36 slot. The Actions budget test now counts the clock from the migration's literal. **Verified live 26 Sep:** P6.1_clock at 18:36:00Z (clock supabase, dispatched tick.yml, request 3); P6.1_clock_check at 18:39:00Z ok (refused [], no_answer 0); GitHub tick run 36263116213, workflow_dispatch, 18:36:01-18:36:49Z, success; the n8n clock made 0 executions after 18:00Z. A one-off dispatch of forecasts.yml on a branch through the same pg_net path answered 204. **Still to measure:** n8n executions per day over a full day without the clock. **P1.2 in the tick, first runs checked 26 Sep:** `P1.2_nws_monitor` logged ok at 16:37, 18:36 and 20:36 (every other tick): 11 cities requested, 0 failed, 0 alerts, 640 NWS observations each, 7.5 / 5.2 / 8.2 s. `weather_observations` source NWS newest valid_at 20:25Z (501 readings after 16:30Z); `live_weather` NWS rows updated 20:36:28Z (12 rows). n8n P1.2 (tahTg5bLzFyeByqB) last ran 15:42Z - none at 17:42 or 19:42. Tick job 20:36:06-20:37:00 (54 s, one billed minute; NWS step 8 s). The trade-print step used 20.0 s: 3,039 prints fetched, 2,139 new, 8 of 9 batches, cursor saved. **27 Sep check-in:** since 26 Sep 18:36Z every `P6.1_clock` row is clock=supabase and ok (13 of 13, to 06:36Z), every `P6.1_clock_check` ok (12 of 12), and every tick ran once an hour and ok (12 to 05:36Z, plus 06:36Z); tick.yml's 7 runs on 27 Sep to 06:36Z each billed 1 minute (35-52 s). The n8n clock workflow was not queried for executions here - not verified. **28 Sep: the trade prints were starved by the tick's deadline, and now run beside it.** tick.yml ran `ingest_trades.py` last, on what the other steps left before TICK_DEADLINE (48 s). `ingest_log` 27 Sep 16:36Z-28 Sep 19:36Z: tick.py took 17.6-33.1 s, the NWS readings 5.5-8.7 s on even hours, and the venue confirmations run 06-17Z with a 20 s backstop, so the trade step's budget was <= 0 in 9 of 27 ticks and under 5 s in 6 more. On 28 Sep 11 of its 19 runs wrote 0 trades, the cycle stood at its 04:36Z mark all day, and 28 Sep held 11,238 trades at 19:19Z against 37,759 on 27 Sep and 56,510 on 26 Sep. Nothing was lost: the mark held (plan()), 0 of 83 runs since 25 Sep truncated a batch and 0 had an error, so the next runs read the gap. **Fix:** tick.yml starts the step in the background before the checkpoints with `--budget 30`, and the last step collects its log and exit code; `budget()` still ends it before the same deadline, so the job stays one billed minute (the step waits on the API, not the CPU). Tests: the order and the backgrounding in tick.yml, 30 s inside the 48 s deadline, and the two steps run under the runner's own `bash -eo pipefail` with a fake run that exits 3 (the start returns at once, the last step fails with 3). **Acceptance, pending the first ticks after merge:** the trade step's budget_s near 30 in every tick, the cycle completing (complete: true) within a few hours, 28 Sep's count rising, and tick.yml still billing 1 minute a run. **Measured on the 20:36Z tick, the first on #253 (merged as 294a78d):** the job ran 38 s (20:36:06-20:36:44, one billed minute); the start step took under a second and the collect step waited 5 s and passed the exit code; the trade step had budget 30.0 s, used 29.8 s, read 3 of the 6 batches left in its cycle and wrote 11,907 new trades; tick.py took 18.8 s (17.6-33.1 s the day before). 28 Sep rose from 15,344 trades (~19:55Z) to 27,251. The cycle, still on its 04:36Z mark, finishes on the next ticks. **29 Sep:** the trade step beside the tick had budget 30 s on every tick from 20:36Z; the cycle completed at 21:36Z (3 of 3 batches) and on every tick after, through 03:36Z and 05:37Z. At 04:36Z and 06:36Z its first request got HTTP 401 from Supabase and the job ended `failure` (P5.12 notes); the next tick resumed from the mark. |
| **P6.3** | Watchdog | todo | | | |
| **P6.4** | Secure webhooks and the dispatch token | **done** 24 Sep: all 12 webhooks keyed; Relearn dispatches with the credential; Run button proven end to end | plan/p6-webhook-key | a call without `X-AD4-Key` gets 403 from each of the 11 live AD4 webhooks and starts nothing; one Run button goes through; Relearn dispatches with the credential | 24 Sep. **Live before the change:** the 11 webhooks in `settings.n8n_webhooks` had no auth and `allowedOrigins: *`. Relearn read its token from `Config.github_token`, which was empty, so it could not dispatch. **Repo side (this PR):** every template webhook requires Header Auth with the credential `AD4 Webhook Key` (`X-AD4-Key`), and `allowedOrigins` is gone because the platform calls n8n from its server (`web/app/api/operator`). The route sends the key from the server-only `N8N_WEBHOOK_KEY` (`web/lib/n8nWebhook.ts`) and names the fix on a 401/403 without echoing the key. Relearn's Dispatch authenticates with the credential `AD4 GitHub Actions`, and Check config refuses a token left in Config. Tests: `test_every_webhook_needs_a_header_key`, `test_p21_*`, and `web/tests/operator-auth.test.cjs` section 3. **Found while checking Vercel (names only, 24 Sep):** the project has 5 variables and `SUPABASE_SERVICE_KEY` is not among them. `serviceClient()` returns null without it, so every write route on the live site answers 503: settings, strategies, backtests and every Run button. **Pending, Hassan:** the GitHub token and credential `AD4 GitHub Actions`, the key and credential `AD4 Webhook Key`, and in Vercel `N8N_WEBHOOK_KEY` and `SUPABASE_SERVICE_KEY` (both server-only). **Then me:** switch the live webhooks and Relearn, and prove the acceptance. No n8n scheduler for the tick: it would add 720 executions a month against P6.2. **Live, 24 Sep ~16:05Z:** Hassan created the credentials `AD4 Github Actions` (id kWvZydobfbWDIJPh; the live name has a lower-case h, and nodes bind it by id) and `AD4 Webhook Key` (r6i1vDPV5nqjTPYC), plus the Vercel variables `N8N_WEBHOOK_KEY` and `SUPABASE_SERVICE_KEY` (Production). Relearn now dispatches with the credential and has no token field, and its webhook requires the key; published. The webhooks of P0.2, P0.3, P0.4, P0.5, P1.2, P1.3, P1.6, P2.2 maintenance and P4.1 require the key with no allowedOrigins; published. P1.1 and P3.1 are inactive and were saved, not published, so they stay off. **Not switched:** P1.4 and P1.5 carry unpublished drafts with other code (wind-direction vectors, sea-level pressure, new live_weather fields). Publishing the webhook change would ship those as well, so they wait for Hassan's decision. **Not yet verified:** that a call without the key gets 403 (this sandbox's proxy refuses the n8n host), and that a Run button goes through. Both need the deploy that carries the new Vercel variables; the production deploy at the time predated them.<br>**24 Sep ~17:15Z, done:** Hassan pressed Run on P4.1 from the platform, and it answered with the workflow's own result, so the site's server reached n8n with the key end to end. P1.4: the pending draft only added `wind_u_mean`/`wind_v_mean` (columns present), so it was published with the key. P1.5: the draft was NOT published. Its live_weather row writes `running_max_c=null`, `day_decided=false` and more with merge-duplicates, and 31 cities without an NWS feed carry a running max in live_weather (25 series, 6 floor-only), which every run would have blanked. The live version was restored, the key added (diff: webhook node only), and published; the draft stays in n8n history. All 12 AD4 webhooks now require X-AD4-Key. |
| **P6.5** | Slow and broken board views | first cut live 24 Sep ~09:00Z, merged ([#141](https://github.com/hassansab00/arbdesk4/pull/141), 24 Sep; "PR open" corrected 5 Oct) | plan/p6-pages-read-stored-rows | proven before applying, one REPEATABLE READ snapshot: each wrapper returns exactly its live view's rows, EXCEPT ALL 0/0 both ways (ladder 27,081, convergence 24,793, hit history 383), and so do the dependents v_city_hit_summary and v_city_prediction_confidence; read as anon; the three page reads went from ~6.9 s to 77 ms together. First refresh live: 4.7 s in the background (ladder 3,784 ms, convergence 673, hit history 204). Pending: the acceptance, 0 statement timeouts in 24 h, read from the gateway log on 25 Sep | **Measured 24 Sep (gateway log, 24 h):** 300 browser reads died at the 8 s timeout (the red 'query failed' panels): v_data_freshness 164, v_opportunities 29, v_city_hit_history/summary 30, v_prediction_hindsight 13, v_prediction_ladder 11, v_forecast_convergence_all 8. All 8.5-13.7 s. Alone every view answers in 0.1-2.6 s; they fail together.<br>**Two causes, both fixed:** (1) a page fires its panels at once and three cost 1.9-2.6 s each, so a page load pushed itself and every light panel past 8 s: `v_prediction_ladder`, `v_forecast_convergence_all` and `v_city_hit_history` are now wrappers over materialized copies of their own definitions (`v_X_live` -> `mv_X` -> `v_X`, replaced in place so grants and dependents stay bound), refreshed CONCURRENTLY by `refresh_page_cache()` at :12/:42 and after each pipeline. (2) `request_reclaim` ran VACUUM FULL two minutes after each prune; with GitHub running the 03:00 archive at 08:07, eight tables were rewritten at 08:08-08:09 under 9-24 s ACCESS EXCLUSIVE locks. It now runs inside 00:00-06:00 UTC only, staggered two minutes a table.<br>Not done yet from the plan's list: `v_opportunities`, `v_strategy_board`, `v_trade_plan`, `v_city_reasoning`, `v_data_freshness` (each 0.3 s alone; they failed beside the heavy ones), and the frontend items. Re-measured after 24 h before touching them. |
| **P6.6** | Docs clean-up | todo | | | |
| **P7.1** | S10 contract and eligibility | **done** (plan/p7-1-s10-contract): `docs/S10_MAX_TEMP_WINNER.md`, version `s10-contract-v1`, frozen 26 Sep before any S10 evaluation | plan/p7-1-s10-contract | Measured 26 Sep 22:58Z, the inputs it names: 48 of 48 active cities pass the station-agreement rule (`observation_trust >= 0.95`, n >= 10); `fact_checkpoint_outcome` holds 98 scored checkpoints (24-25 Sep: d1_eve 6, morning 4, noon 19, prepeak_2h 21, prepeak_1h 23, postpeak_1h 25), every one with the winner on its ladder and a complete market - far under the contract's 20 scored days per checkpoint, so the P7.3 replay is where S10 is first judged. | Eligibility, checkpoints (the tick's six, on the city's clock; anchors, not trading times), what a prediction may know (valid_at / issued_at at or before the decision time; fits on earlier target dates only), truth (the venue winner only; station max only as a flagged training label), metrics per checkpoint (top-1 with Wilson CI, selective accuracy at 0.4/0.5/0.6, reliability, Brier, log loss; per city, date and disagreement tercile), comparators (market, engine as priced, public forecast, uniform) and 'better' (the P3.4 rule: moving-block bootstrap 90% interval above 0 over >= 20 scored days). `tests/test_s10_contract.py` holds the file to `tick.CHECKPOINTS`, `tick.FIXED_LOCAL`, `tick.PEAK_OFFSETS_H`, `model_promotion.BOOT_INTERVAL` and `walk_forward.MIN_GATE_DAYS`. |
| **P7.2** | Remaining-day model | **stage 1 built and calibrated, research only** (plan/p7-2-stage-1): `scripts/remaining_day.py`, not wired to any price; its 80% interval now covers 81-84% in every disagreement tercile at 09-15h; the P7.3 replay judges it next | plan/p7-2-remaining-day-evidence, plan/p7-2-stage-1 | **First measurement (26 Sep, `tools/experiments_p72_remaining_day.py`)**, walk-forward Nov 2025-Sep 2026, 48 cities, ~15,700 city-days per hour, the station max as truth, only what was known at the decision hour (readings up to H:00; the day-before best_match run, hourly, `data/training/previous_runs/best_match_hourly_day1_utc.csv.gz`). MAE C / same whole degree: 09h floor+forecast max 1.255 / 25.8%, floor + rest-of-day forecast shifted by its current error 1.343 / 25.3%, pooled ridge on the remaining rise (city intercepts shrunk) 1.007 / 31.3%; 11h 1.148 / 28.6%, 1.063 / 31.8%, **0.863 / 36.0%**; 13h 0.888 / 41.1%, 0.726 / 46.0%, **0.626 / 48.0%**; 15h 0.628 / 60.3%, **0.289 / 75.8%**, 0.313 / 74.7%. Model vs floor+forecast: +0.248 to +0.314 C, every 95% interval above +0.23. Already set at the hour: 7% (09h), 14%, 41%, 77% (15h). At 15h the error-shifted forecast beats the ridge: the two-part model (P(set) and the rise) must keep it as an input. **Not yet compared with the engine's own same-day prices** (only ~2 weeks of frozen checkpoints) nor scored as bucket probabilities; both are the stage 1 acceptance. **Stage 1, first cut (`tools/experiments_p72_stage1.py`)**, as a distribution on the whole-degree bucket (P(max already set) logistic + the rise lognormal with a state-dependent scale) against a floor-atom Gaussian around floor+forecast: log loss 09h 1.999 vs 2.016 (+0.017 [-0.001, 0.032]), 11h 1.713 vs 1.898 (+0.184 [0.171, 0.197]), 13h 1.262 vs 1.608 (+0.346 [0.328, 0.364]), 15h 0.641 vs 1.357 (+0.716 [0.690, 0.746]); most-likely-bucket hit 25.2/24.7%, 32.3/26.5%, 49.1/41.6%, 77.6/61.8%. The 09h distribution needs work (its hit is below the point ridge's 31.3%). **Stage 1 (26 Sep, late), `scripts/remaining_day.py`, scored through the module itself by `tools/experiments_p72_stage1.py`** (walk-forward by month, Nov 2025-Sep 2026, each month fitted only on days before it, 48 cities, 329 days, 11 fits per hour; labels are WHOLE days only - the first measurements' labels held 43 partial rows, and re-running them without those rows moved no number by more than 0.002). The form: an equal mix of A (P(max already set) logistic + a lognormal rise) and B (the floor atom around a ridge's expected rise), each with a day-dependent scale, per decision hour, pooled across cities with each city's coefficients shrunk to the pool (MIN_CITY_ROWS 60), plus the seven models' day-ahead spread as a feature. Chosen on the same months among four forms (scratch, numpy; bucket log loss 09/11/13/15h): A 1.924/1.669/1.290/0.700, B 1.805/1.644/1.298/0.741, mix 1.801/1.616/1.257/0.684; without city effects B was 1.882 at 09h - so the mix's edge over the better single form is not a confirmed result. **Against the floor-atom Gaussian around max(R, forecast day max)** (log loss on the whole degree in the city's unit / most-likely-degree hit / CRPS C): 09h 1.801 vs 2.048, gain +0.247 [0.230, 0.260], hit 32.0% vs 25.3%, CRPS 0.741 vs 0.899; 11h 1.616 vs 1.945, +0.329 [0.314, 0.345], 37.0% vs 26.8%, 0.616 vs 0.812; 13h 1.255 vs 1.720, +0.464 [0.442, 0.493], 51.1% vs 41.7%, 0.449 vs 0.661; 15h 0.680 vs 1.604, +0.924 [0.885, 0.962], 78.3% vs 61.6%, 0.250 vs 0.538 (n 15,717-15,731 per hour). The numpy scratch model gave 1.801/1.616/1.257/0.684: the pure-Python module is the same model. **Heteroscedastic, but under-covering at midday.** Width of the 80% interval by tercile of the models' disagreement (low/mid/high): 09h 2.74/3.14/3.86 C, 11h 2.15/2.49/3.03, 13h 1.56/1.72/1.92, 15h 0.77/0.79/0.81 - wider when the models disagree, as the plan requires. Coverage before calibration: 09h 80.3/78.4/77.6%, 15h 79.4/79.9/80.0%, but 11h 75.7/75.5/75.3% and 13h 71.3/70.8/71.9% - the plan's 80%-coverage test was not met there. Diagnosed on Jun-Aug at 13h (fit on the days before): 17.3% of maxima fall below the 10th percentile and 11.4% above the 90th; labels below R are only 2.3%, so the model puts too little mass near R at midday. Tests (`tests/test_remaining_day.py`): no feature reads a reading after the decision hour, features are pure, the ladder sums to 1 with the P3.1 atom (nothing below b_R, q_down only one bucket down), F edges on the whole-degree lattice, a CDF that is zero below R and monotone, the forecast dominating an uninformative morning, a city leaving the pool only with enough days, every output bounded, a version on every fit.  **Calibrated width (`choose_widen`)**: both scales times the smallest factor in 1.0-1.6 whose 80% interval covers >= 80% of the training window's last fifth, fitted on the days before it (Rule 11: prior 1.0, MIN_INNER_ROWS 400). Chosen per month: 09h 1.05-1.2, 11h 1.15-1.4, 13h 1.3-1.6, 15h 1.0-1.2. Same walk-forward after: coverage low/mid/high 09h 83.5/81.7/81.1%, 11h 83.1/82.2/82.3%, 13h 84.0/82.9/83.1%, 15h 81.4/82.0/82.3% - **met at every hour and tercile**; width 09h 2.98/3.42/4.25 C, 13h 1.94/2.15/2.42 C. Cost in bucket log loss: 09h 1.804 (+0.003), 11h 1.627 (+0.011), 13h 1.269 (+0.014), 15h 0.678 (-0.002); against the baseline +0.244 [0.229, 0.258], +0.318 [0.304, 0.333], +0.451 [0.430, 0.478], +0.926 [0.888, 0.964]; hit 31.8/36.6/50.7/78.2%. The factor's grid was set after a scratch run of fixed factors on the test months (1.0/1.15/1.3/1.5); the factor itself is chosen on training days only.  | The P7.3 replay against the venue: see P7.3. HOURS is 7-17 (from 18:00 fewer than six forecast hours remain; found by the replay); the walk-forward measured 09/11/13/15, the replay the checkpoint hours. The weekly refit and the nightly bounded update (city effects, recent bias) are not built. **30 Sep (audit repair 6):** `current.json` refitted by hand on the repaired labels (`rd1:2026-09-25:f5372ebb05`) and the walk-forward rerun on them; numbers in the audit table, row 6. A scheduled refit needs, before it is built: the labels and readings built from the database and the repo archive by code rather than by hand (today `labels_whole*.json.gz` and `obs_utc.csv.gz` are one-off exports); a Rule 11 maximum step from the previous file (the fit has hard bounds, a prior and minimum samples - `bounds` in the file, MIN_CITY_ROWS, MIN_INNER_ROWS - but nothing caps how far one refit moves); and its minutes measured inside the nightly job (Rule 7: no new schedule). |
| **P7.3** | Replay harness | **part 1 done** (plan/p7-3-replay): stage 1 replayed at the tick's checkpoints against the venue; `docs/S10_REPLAY_2026-09-26.md` | plan/p7-3-replay | **First replay (26 Sep, `scripts/backtest/replay_checkpoints.py`, `s10-contract-v1`)**: the 1,561 venue-confirmed city-days of 24 Aug-25 Sep (51 cities, 33 days), at morning, noon, prepeak_2h, prepeak_1h and postpeak_1h (d1_eve needs the day's readings: not stage 1's); 7,341 checkpoints scored, truth the venue winner only. Each row knows only readings to its decision hour, the day-before forecast run and a model fitted on days before the Monday of its week; measurement layer at the engine's pooled defaults (the cities' own were fitted on these settlements). **Stage 1 vs the proxy** (a floor-atom Gaussian around max(R, forecast day max) - not the engine as priced, whose frozen rows start 24 Sep): log loss 1.534 vs 1.798 (morning), 1.235 vs 1.536 (noon), 1.296 vs 1.666 (prepeak_2h), 1.128 vs 1.531 (prepeak_1h), 0.599 vs 1.269 (postpeak_1h); mean per-day gain +0.274 [+0.248, +0.291] to +0.668 [+0.610, +0.737], **better at every checkpoint** by the contract's rule (33 days). Top-1: 37.0% [34.6, 39.5], 46.8%, 45.0%, 51.0%, 80.1% [78.0, 82.1] against the proxy's 27.5/36.1/28.3/35.2/62.9% and the day-before forecast's ~27%. **Against the market, top-1 on the same rows** (the book priced part of the ladder on 18-23 days per checkpoint): morning 38.1% vs 49.1%, per-day difference -10.2 pts [-14.8, -3.8] - **the market is better in the morning**; noon +0.8 [-7.2, +9.3] and prepeak_2h +7.5 [-0.2, +20.6] not shown; prepeak_1h not judged (18 days); **postpeak_1h the model is better**, 80.4% vs 68.1%, +14.8 [+9.6, +22.8]. Log loss against the market cannot be judged: a whole ladder was priced at a decision time on 1-4 rows. Not scored: 52 city-days per peak checkpoint with no measured peak hour; 30 postpeak rows at 18:xx (no stage 1 model after 17:00); 32-88 per checkpoint with too few readings or no forecast run. **Not independent of the model's design**: stage 1's form and width grid were chosen on a walk-forward whose test months include these dates (station labels); this changes the truth and the ladder, not the period - the shadow days (P7.6) are the clean test. Inputs kept in `data/replay/inputs_2026-09-26/` (the report reproduces from them byte for byte); rows in `data/replay/s10_replay_2026-09-26.csv.gz`. | **Second run (30 Sep, audit repair 6):** the same inputs with the repaired labels, `docs/S10_REPLAY_2026-09-30.md` and `data/replay/s10_replay_2026-09-30.csv.gz`; the morning is still the market's, prepeak_2h now "model better" on a lower bound of +0.6 pts (audit table, row 6). Next: the morning gap to the market (same-day forecast runs and the market's own prior are not inputs yet); the engine's frozen checkpoints once they reach 20 days; a thicker market record (P0.3 books every 2 h, most bands unquoted); the full decision engine per S10 variant (P5.12, P7.5). |
| **P7.4** | S10 inside the tick | **live**: the tick records S10's ladder at every checkpoint, and S10 decides on it in shadow (P5.12 part 3b, #232-#234) | plan/p7-4-s10-shadow-observe | 27 Sep: `scripts/s10_shadow.py`, called from `tick.run` inside its 45 s budget and never raising into it. **fetch**: once per city-day, in the tick whose local time is 07:00-09:00, the day-before run for that local day - Open-Meteo Previous Runs `_previous_day1` hourly temperature, cloud and radiation (the series the model was trained on) and the seven models' `_previous_day1` maxima (the spread feature) - into `s10_day1_inputs` (at most 12 cities and 8 s a tick). **shadow**: for each due checkpoint except d1_eve, the city's IEM readings of that local day up to the decision hour, that inputs row and the committed parameters -> `remaining_day.distribution` -> the venue ladder with the engine's P3.1 atom and pooled q, into `s10_shadow_checkpoints` (probs, top, median, 10th/90th percentile, running max, the feature vector). Parameters: `data/models/remaining_day/current.json`, `rd1:2026-09-25:389620c0d9`, fitted by `tools/fit_remaining_day.py` on the committed inputs (hours 07-17, ~20,600 rows each; width factor 1.0-1.15). Migration `20260927090000_s10_shadow_observe.sql` applied live 27 Sep ~08:32Z (both tables: RLS on, anon cannot read, service role insert/select only, update/delete/truncate refused). Both mirrored nightly (`mirror_to_repo`). Checked on a real answer: the two requests for London 27 Sep sent through pg_net returned 200, and `day1_row` gives 24 local hours (09:00 local = 16.8 C, 100% cloud, 133 W/m2 - the 08:00Z values) and the seven models' maxima 20.5-23.7 C, spread 1.00 C. Tests: `tests/test_s10_shadow.py` (the row is the city's own day; fetched once, 07-09 local; a ladder that sums to 1 with the top on it; the afternoon's readings change nothing at noon; every skip counted, not raised; the committed parameters serve 07-17; I/O never raises into the tick) and `tests/database/s10-shadow.cjs`. | Not yet: the grading view against the venue winner and the daily report (P7.6); the weekly refit (the training record's hourly file is not extended nightly yet); the P7.4 acceptance (7 days of every eligible city's checkpoints). **Found 27 Sep ~11:50Z: no shadow row had been written.** `s10_shadow_checkpoints` held 0 rows. The tick logs for 09:36Z, 10:36Z and 11:36Z each read `shadow: {due: 0, written: 0, error: "no fitted parameters at data/models/remaining_day/current.json"}` (08:36Z and earlier have no `s10` detail). The file is committed, but `tick.yml`'s sparse checkout held only `scripts/` and `requirements.runtime.txt`. The day-1 inputs were stored (4 at 11:36Z, 2 at 10:36Z), because they need no model file. Fixed (plan/s10-shadow-checkout): the file joins the sparse checkout, and `tests/test_tick.py::test_every_repo_file_the_tick_reads_is_checked_out` fails on the old workflow. It was the only repo file outside `scripts/` read by anything the tick imports (checked by walking its imports). To verify on the next ticks: shadow rows written, and the tick still inside its minute. **12:36Z, the first tick after #216:** no error. `shadow: due 9, written 2, skipped 7` ("no day-before inputs for the day": the inputs are fetched in each city's 07-09 local window, and none were fetched before 09:36Z today). The 2 rows (sao_paulo, buenos_aires, morning): probs sum 1.000000 and 0.999999, the top band is on the 11-band ladder, q10 <= median <= q90, model version `rd1:2026-09-25:389620c0d9`, and running max equal to the engine's checkpoint (22.0, 17.0). Medians against the engine's centre: 30.47 vs 29.16 and 23.33 vs 22.28; the top bands differ in both. `remaining_day.features` reads only readings at or before the decision hour; the row's `readings` count (10 and 11) is every reading of the day so far, so it can include one after the hour that was not used. `s10_day1_inputs`: 11 city-days, each with 24 hourly keys and 7 models. **The tick's minute:** the 12:36Z job ran 62 s (11:36Z: 47 s). The trade-prints step began 2 s before the deadline and still ran 4 s of reads before finding no time for a batch. Fixed on plan/checkin-2026-09-27c: `ingest_trades.main` now returns before those reads when no time is left, carrying the last run's resume point and logging `attention`. The deadline also moves from 52 s to 48 s after its step, because that step began 2-4 s into the job and completion took 2-6 s more. |
| **P7.5** | S10 view and variants | **live in shadow**: s10_winner, s10_growth, s10_lock registered 27 Sep, deciding in the tick since 16:36Z, in shadow since 20:35-20:57Z 27 Sep | plan/p7-5-s10-view | the plan's tests on the real frozen checkpoint ladders and books of 26 Sep (`tests/fixtures/s10_checkpoints_26sep.json`, 20 rows, 10 cities, noon and postpeak_1h; frozen checkpoints start 24 Sep, so the plan's 22 Sep ladders do not exist): no buy on a ruled-out bucket; no buy on stale or non-station readings; a switch only across the hysteresis (both sides exercised); `s10_lock` never has a negative outcome; the variants give the same `p_post`. | `scripts/strategies/s10_max_temp_winner.py`, `decide(variant, ...)`: view = the ladder through `belief.ladder_posterior` (the prior while `strategy_learning` is off); candidates = buckets not ruled out by a station floor (`impossible_band_ids`, P3.1) and tradeable by the platform's own YES rule (`edge_engine.classify_tradeability`: not a dead book, ask >= 0.07 from `settings.tradeability_yes`'s fallback); `s10_winner` the most probable possible bucket or nothing, `s10_growth` `holdings_solver.best_single_bucket` over the tradeable ones, `s10_lock` a `solve_book(lock=True)` book over the whole ladder holding the top bucket, or nothing. Readings: station floor (`series`/`station`) and newest reading <= 75 min (the engine's `TRAJECTORY_MAX_READING_AGE_MIN`), else WAIT. Switching: gain (growth, fee-inclusive, so entry cost is inside it) > exit cost (shares x (p_held - net bid) / ledger) + `h_switch` (prior 0.005, bounds [0.001, 0.02], the plan's). A held bucket ruled out is SELL at once. Every decision records `predicted_top` and `traded_is_top`. **Found on the real ladders:** at 26 Sep noon Tokyo's book had 23-24 C at 0.998 (it won) and 24-25 C at 0.003 with no bid while the engine gave 24-25 C 0.34: without the tradeability rule `s10_growth` bought it at a growth of 1.295. With it, on the 20 fixture rows: `s10_winner` BUY 6, `s10_growth` BUY 7, `s10_lock` BUY 0 (no real book's asks sum below one). These are the engine's day-of ladders, not S10's own, so they say nothing about S10's accuracy. **Part 1 limits:** `s10_lock` does not move a held lock book (P5.12 re-solves the whole book); sizing is not decided here (the solver and rails, P5.12). **Needed before shadow (P7.6):** P5.12 wiring in the tick; a consumer for SELL and SWITCH (paper_plans reads ENTER only); `SWITCH` in the `decisions` action check; strategies rows (their ledgers and states come from the P5.1/P5.2 triggers); REGISTRY and the StrategyExplainer walkthroughs. **Noted, not changed:** `prediction_checkpoints.reading_source` stores the newest live row's kind (`model` for 37 of 48 cities), not what the floor rests on - every floor is `series`-based (`v_city_running_max`, 27 Sep) and capped at the station's measured maximum by `measured_floor`. |
| **P7.6** | Shadow mode | todo | | | |
| **P7.7** | S10 into the portfolio 🔶 | todo | | | |
| **P7.8** | Board changes for S10 | todo | | | |
| **P7.9** | End-to-end chain | todo | | | |
| **P8.1** | Consolidate the strategies 🔶 | **done** (decided 27 Sep, gate above) | plan/p8-1-consolidate | Hassan's approval in chat, 27 Sep, after the 09:30Z update | S10 (3 variants, replaces S5 and S7), S11 ladder optimiser + `s11_lock` (replaces S3, S8, S9; S6's no-loss book as the lock), S12 overpriced-bucket NO (replaces S4), S2 structural arbitrage (kept, rebuilt on the engine), S13 price drift (research only; replaces S1). |
| **P8.2** | Implementation per strategy | **part 1 live**: S10, S11 and S12 decide in the tick on their own shadow ledgers since 27 Sep; S2 not moved (all-legs execution not built); S13 research only; retiring s1, s3-s9 waits on Hassan (28 Sep: wait until the engine has traded and P5.12's replay passes) | plan/p8-1-consolidate | `tests/test_engine_strategies.py` on the real 26 Sep ladders and on constructed ones: every strategy decides or says why; none but S2 and the locks buys a dead or ruled-out bucket; S11's set shrinks as the posterior concentrates (4 buckets on a flat ladder, 3 on a sharp one, same asks); S11 is empty when no bucket beats its price; `s11_lock` never pays out less than it paid; S12 buys NO only, never on a bucket already lost, and spends less as p_sd rises; S2 needs every leg and a basket below 1 - buffer; S13 never decides. `tests/test_strategies_have_no_magic_numbers.py`: no numeric literal but 0 and 1 in any new-shape strategy file (a planted 0.23 fails it); the old files are listed LEGACY until they move to `scripts/strategies/legacy/`, and the list may only shrink. | `scripts/strategies/engine_views.py` (`engine_input(strategy_id, ctx)` -> the engine's view and book, or why not), `s11_ladder_optimiser.py`, `s12_overpriced_no.py` (NO price = its ask, else 1 - the YES bid), `s2_structural_arb.py` (every leg, dead ones too; fee-inclusive basket < 1 - `s2_buffer`; the lock; costs normalised as the probabilities, so the book is the arbitrage and nothing else), `strategies/tradeable.py` (the shared station floor and the platform's own tradeability rule), `scripts/strategy_params.py` (every strategy parameter's prior, bounds and version: `h_switch` 0.005 [0.001, 0.02], `s2_buffer` 0.01 [0.002, 0.05], the plan's); S10 now takes `h_switch` from there. S13 is registered research-only. **On the 20 real ladders of 26 Sep** (the engine's day-of probabilities, not the strategies' own views, so no verdict): S2 finds no arbitrage (cheapest complete basket 1.0107); `s11_lock` never trades (no real book cheap enough for a no-loss book); S12 would buy NO on 12 of 20. **Step 5 done (29 Sep, Hassan: "Retire all of s1, s3-s9"):** `20260929080000_the_old_strategies_retire.sql`, applied live as `20260929082107`, moved the eight to `retired` through `set_strategy_state` (8 history rows with his words; enabled false; retired is terminal). Checked live: s2 and the six engine strategies still shadow and enabled; the board (as anon) says `retired 2026-09-29 - 43 marked, -23.2c on the dollar, 25.6% right` for s5 and the 2-marked line for s7 (the others keep their 22 Sep stamps). The eight shadow ledgers stay active with auto-exit on, so the open positions (s1 6, s3 11, s4 8) still exit and settle; they are retired once flat (`paper_desk_retire` refuses a desk holding shares). The code moved to `scripts/strategies/legacy/` (`LEGACY_REGISTRY`); `REGISTRY` holds s2 only; the backtest replays the retired ids beside the live ones (`REPLAY_REGISTRY`). Contract `old-strategies-retire.cjs` (fails without the migration). **Not yet:** retiring the eight ledgers once flat, the strategies rows and ledgers of the new ids, P8.3's replay acceptance. **29 Sep:** retirement of s1 and s3-s9 put to Hassan again; **Hassan (29 Sep): "Retire all of s1, s3-s9"**. Evidence given: 0 engine orders ever; the replay is accepted on NONE/WAIT rows only; on 28 Sep the old strategies decided 92 BUY and 87 SELL. Open positions: s1 6 ($42.13 cost), s3 12 ($79.36), s4 8 ($236.37). Closed, all time: s1 101 (net -$783.04, 9 won), s3 29 (-$64.46, 8 won), s4 41 (+$120.71, 33 won); 171 in all, -$726.79 (`paper_trades`, 29 Sep ~07:30Z). **30 Sep 05:30Z check-in, the retirement (#262, from 29 Sep 08:21Z):** 0 decisions, 0 signals and 0 orders of any kind under s1 and s3-s9 since; their ledgers settle: s1 0 open (6 settled, -$42.13), s3 3 (8 settled, -$32.82), s4 5 (3 settled, +$24.17); `paper_settlement` ok on all 14 runs (0 failed); `paper_exits` logged nothing until audit repair 1 (every intraday run crashed on a Fahrenheit position) and ok twice since 00:37Z. The six engine strategies decided in all 23 hours with a tick (259 decisions each), s2 in its 6 intraday hours (517). **WXPredict build P.2 (Hassan, 5 Oct, D5: "retire the eight flat ledgers (s1, s3-s9), export first, through the targeted mode in wave P.2. Never retire the desks of s2, s10, s11, s12 or the Portfolio desk"):** `tools/retire_desks.py retire --strategies ...` retires only the listed strategies' desks, refuses (by name, retiring nothing) a listed strategy that is switched on, unknown, or without a desk, never calls `set_strategies_enabled`, and fails its acceptance if any other desk's status moved; `retire_desks.yml` takes `strategies` and `reason` (through the environment). The export stage is unchanged. **The whole-desk mode is unchanged and must not be run today:** it would retire every desk and switch off s2 (`s2_` matches the old `s[1-9]_` pattern; pinned by a test). Live 5 Oct 17:58Z: the eight are switched off, 0 open positions, 0 queued or working orders. The run follows the merge. |
| **P8.3** | Suite-level acceptance | todo | | | |
| **P8.4** | Conflict and interaction rules | todo | | | |

## Measured minutes (Actions)

`MEASURED_MINUTES` in `tests/test_github_actions.py` holds the per-workflow
figures. Record the A11 projection here after P6.1.

| Date | 7-day billable minutes | Monthly projection | Command |
|---|---|---|---|
| — | not measured yet | | A11 |

## Session log

### 23 Sep 2026 — session 1 (kickoff)
- **Access checked:**
  - Supabase: the MCP SQL tool connects as `postgres` to `jittmxhzgqpifitwupss`.
  - GitHub: the MCP tools and the REST API work as `hassansab00`. `GET /repos/hassansab00/arbdesk4` returns `private: true`, and the Actions runs API answers. There is no `gh` CLI in the container, so A11 is run with `curl` against the same endpoints.
  - n8n: the MCP tools work (55 workflows visible).
  - Supabase service-role key: **not** in the container environment. Scripts that talk to PostgREST with the service key can't be run locally, so those steps go through the MCP SQL tool or a `workflow_dispatch`.
  - Vercel: the MCP tools are listed; not exercised yet.
- **Live DB:** `select storage_pressure()` at 08:56Z returned `db_mb 622.4`, `tier_mb 500`, `pct_of_tier 124.5`.
- **`main` has moved** past the plan's base: `908427c` → `9fcb411` (PRs #102 and #103). #102 already fixed the P1.3 floors.
- **End of session 1 — state for the next session:**
  - Open PRs, none merged. Each needs Hassan's merge (the auto-mode guard blocked Claude's merges after #104). *(5 Oct: none of these is open; GitHub lists only #314 and #315 open.)*
    - [#105](https://github.com/hassansab00/arbdesk4/pull/105) P0.1/P0.2 docs;
    - [#106](https://github.com/hassansab00/arbdesk4/pull/106) P0.3 retire desks (stacked on #105);
    - [#107](https://github.com/hassansab00/arbdesk4/pull/107) P1.3–P1.5;
    - [#108](https://github.com/hassansab00/arbdesk4/pull/108) P1.1;
    - [#109](https://github.com/hassansab00/arbdesk4/pull/109) P1.2;
    - [#110](https://github.com/hassansab00/arbdesk4/pull/110) P2.2.
  - Several PRs append a block before `await db.close()` in `tests/database/paper-contracts.cjs` and edit its PASS line. Expect merge conflicts there once the first lands. Resolve by keeping every block.
  - Nothing has been applied to the live database yet. Each PR says what to apply after merge and how to check it.
  - Blocked: P2.1 and P2.3 on network access (see P2.1). P2.4 on the decision above. P1.2 on Vercel/Supabase Auth settings (see P1.2).
  - Live DB still over the cap: 622.4 MB at 08:56Z. The 03:00 UTC archive run on 24 Sep is the first with #102's floors.


### 23 Sep 2026 — session 1, continued
- **Merged (Hassan authorised the order #105 → #106 → #107 → #108 → #110 → #109):** #105–#110, then [#111](https://github.com/hassansab00/arbdesk4/pull/111) (sign-in off: Hassan is the only user; writes still go only through the server) and [#112](https://github.com/hassansab00/arbdesk4/pull/112) (P2.1).
- **Applied live:** P0.3, P1.1, P1.2, P1.4, P2.2, and P2.4 (this PR). Their acceptance results are in the rows above.
- **Needs Hassan (this session's token cannot dispatch workflows, 403):**
  - `observations.yml` with `days=30`, which is the P2.1 backfill. Then re-run A4.
  - The 03:00 UTC archive run on 24 Sep. It is the first with the P1.3/P1.5 guards; P1.6 is checked after it.
- **To check next session:** the first hourly `refresh_market_state()` run (cron job `ad4_refresh_venue_band_resolution`, :07). Check it in `cron.job_run_details`, and check that A5 is still 0.

### 23 Sep 2026 — outside the plan: one temperature per Celsius bucket
- **Hassan:** Predictive → a city → "Hit and miss, day by day" showed Celsius calls as a range ("22-23"). It should show one temperature. Only °F buckets are ranges ("70-71°F").
- **Cause:** `v_city_hit_history` built its label from the stored edges. A band is half-open [lo, hi), so the single degree 22 has the edges 22 and 23.
- **Fix:** the view takes the venue's own `band_label` from `v_canonical_bands`, with a half-open fallback. Applied live on 23 Sep in one transaction:
  - 383 rows before and after;
  - hit flags, Brier scores, p on the winner and errors are identical (EXCEPT ALL, 0 rows both ways);
  - 0 Celsius ranges are left;
  - anon reads 294 °C rows (e.g. "28°C / 27°C") and 89 °F rows (e.g. "68-69°F / 64-65°F"), and `v_city_hit_summary` still returns 49 cities.
- **Canonical ladder (measured the same day):** closed °C buckets are 1 wide with single-degree labels (12,582 bands). Closed °F buckets are 2 wide with range labels (3,869 bands).
- **Test:** `tests/test_a_celsius_bucket_is_one_degree.py`.

### 31 Oct 2026 — intraday deadlines and learning recovery

- Enforce the optional primary predictor's existing preparation allowance on its actual database transport, reuse the canonical request context, and propagate the stage deadline into pricing threads. Prefetch shared skill rows before those threads.
- Bound intraday pricing, edges, evidence, signals and scoring with explicit outcome receipts. Require successful current-cycle producers before edges/signals/proposals, while independent fills, settlement and evidence recovery continue.
- Refresh complete city-local forward feature days from the existing weather provider: directional wind, pressure change, humidity and other fitted drivers. Preserve missing values, observed units and original forecasts; no historical call is rewritten.
- Reuse loaded original checkpoint/outcome evidence for learning, recover older originals from hash-verified mirrors, and report exact compatibility/chronology exclusions. Calibration sample and later-date validation requirements are unchanged.
- Fit one fixed five-seed remaining-day research challenger when no challenger exists and training has advanced. Publish verified weights under an explicitly unvalidated research lineage; only the existing future original-call evaluation can validate it. Serving files and portfolio settings remain unchanged.
- The 31 Oct daily candidate job failed at `arrival_dataset.build` with `live and labeled venue ladders differ` (run 41169234571, job 124448795270). Keep mismatched contracts out of evaluation and count the exclusions in the unchanged coverage denominator instead of aborting the entire evaluation. Never reshape a ladder to make it match.
- UI distinguishes raw-weight training cutoff, challenger state, forecast refresh, and per-city calibration eligibility.
- Validation: full Python 3.11 suite passed (4,884 passed, 9 skipped; 393.26 s), as did the database transaction/contracts suite, web TypeScript, route tests and production build. Production workflow results follow after merge. Production predictive accuracy improvement is not yet measured.

### 31 Oct 2026 — verified archive outcome types

The first repaired live learning run (41183653389) exposed `ValueError: invalid literal for int() with base 10: 'False'` in `collect()`: the newly recovered archive facts are CSV strings while live outcome responses carry booleans/numbers. Decode the mirror's complete/hit flags, proper-score numbers and nullable timestamps before reusing the original scorer. Reject invalid boolean encodings; retain original predictions, outcome values and eligibility gates. Regression fixtures pass actual archive-shaped strings through the original scorer, including an incomplete market that must stay excluded from market comparison.

Validation: 4,886 Python 3.11 tests passed, 9 skipped (364.31 s); database contracts passed. The corrected reader/scorer also processed the real hash-verified local mirror: 1,680 original calls and outcome rows, 1,607 scored original calls, 1,193 market comparisons. The first repaired intraday run (41183598544) passed all stages, with primary preparation 22.03 s inside its 40 s allowance; its durable page-cache refresh completed successfully. The learning rerun follows this correction's merge.


### Direct shared temperature candidate engineering

Added a separate received-hourly temperature location/scale model, immutable
three-horizon research capture, private staged fitting and fixed future
evaluation gates. Engineering validation and live deployment receipts belong in
the private recovery checkpoint. No fitted weights/research exports are part of
this source change; no city-card model, paper configuration or existing shared
experiment is replaced. See docs/TEMPERATURE_CANDIDATE.md.

### Archive recovery without model enrichment (16 Nov 2026)

P1.6 remains open: a committed archive is not evidence of recovered physical
headroom. Add manual `archive_only=true` to the existing workflow so archive,
push, guarded live-copy retirement, headroom measurement and mirror can run
without the independent training/settlement enrichment steps. The clock's
default behavior, per-dataset retirement guards, retention floors and station
chronology rejection remain unchanged. Correct the maintenance receipt's
stale promise of a scheduled full rewrite; routine autovacuum acknowledges
reusable space only. No new cron, private evidence publication or schema
change. Live recovery and final database size must be verified separately.

### Private snapshot preparation (16 Nov 2026)

P1.6 remains open. `scripts/private_archive_snapshot.py` adds a separate private
destination check and one-time export-only recovery snapshot. It rejects public
or inaccessible destinations and mismatched fetch/push origins, verifies the
committed seed catalogs and new exports, then checks exact remote blobs after
push. Private data never enters the public source worktree. The existing
archiver's opt-in private root refuses every retirement mode until private
read-through is implemented and verified. No new schedule, public workflow,
SQL migration or app configuration change. Destination provisioning/access,
private app/job readers, guarded retirement and physical headroom acceptance
remain unverified/open; a successful source test is not a live offload.

The mirror writer also preserves changed same-day snapshots under timestamped,
content-addressed filenames while retaining the first daily filename. Atomic
publication refuses different bytes at any existing immutable mirror path;
catalog updates are atomic. The city-snapshot research reader sorts filenames
to select the latest same-day version deterministically. Private snapshot
preparation can consume an offline recovery packet only when historical bytes
match the committed catalog's original SHA-256 and row count. It retains the
current files and original catalog and writes recovery references privately.
The cold-archive writer shares the immutable publication guard: a conflicting
payload cannot replace an existing archive file or proceed to retirement.

### Served call against the price at the same instant (11 Dec 2026)

`tools/wxpredict/market_information.py` replays saved first calls per
checkpoint and asks whether the call adds anything to the book's mid at the
same instant: for each date it fits, on earlier dates only, a tempered call
(p^t), a tempered price (q^a) and a fusion (q^a p^b), then scores that date,
with a bootstrap interval over dates. It separates "the spread is off" from
"the call knows nothing the price did not", which decides whether a
calibration change can help a checkpoint at all. It reads only the private
mirror (`--root`) and refuses to write inside this repository; its figures are
derived from private calls and quotes, so they stay in the private archive.
Report only: no setting, model, schedule or row changes.

### Paper desk original-side tables leave Postgres (18 Dec 2026)

Stage D of Hassan's "Move all five" (17 Dec). Sealed calls that never traded
are removed from the live original-side tables a night after their part is
registered; traded calls stay. Details and checks in
`docs/private_original_side_sealed_parts.md` ("Retiring sealed calls' live
rows"). The space this frees is not measured; it will be read after the first
nights it runs.

### Measure what fills the city validation reports (18 Dec 2026)

`derived_city_prediction_validation` is rebuilt every night, so in "Move all
five" it is trimmed rather than archived. Which parts of a report are large is
not measured, and a trim cannot be planned without it. The nightly storage
receipt (`scripts/storage_acceptance.py`) now also prints
`city_validation_report_weight`: one bounded read of the `noon` reports (48
cities, 3 scopes), with the compact JSON size of each top-level report key and
of each scope. Sizes are before Postgres compression, so they rank the parts
rather than give stored bytes. It reads only and, like the other breakdowns,
an unreadable read never changes the capacity verdict.

Read from the code, not measured: `learning` and `model_selection` do not
depend on the scope, so each is written three times per city and checkpoint;
the site shows them for every scope and `predictive_primary.py` reads
`model_selection` from the served scope only.

Resolution verdicts (the next of the five): 63,192 rows in the archive mirror
of 18 Dec, all unique, at most two per band and no band with two winners, so
compacting frees little. The calibration and settlement views read every
verdict and join each to its band, which is whole-history too, so verdicts
move with bands and their readers, not alone.

### Four forecast-history tables keep a recent window; older rows read from the private archive (19 Dec 2026)

Hassan, 15 Dec: "Supabase keeps recent data only, full history in the private
archive, the platform reads history from the archive"; 18 Dec: all history out
of Supabase before 28 Dec. Four more tables become archive datasets
(`scripts/archive_observations.py`, run nightly by `archive_observations.yml`
through `scripts/private_retirement.py`), each with a service-role
`v_prunable_<x>` view carrying every column and a guarded
`prune_<x>(p_keep_days, p_dry_run, p_before, p_expected_rows)`
(`sql/ad4_forecast_history_easy.sql`, migration
`20261219100000_forecast_history_easy.sql`). Every prune refuses under its
floor, without an explicit dry run, without the archive's exact count for a
commit, while a signed manifest names it, and while a doomed row may not be in
the mirror yet; it locks the table and rolls back if it deletes another count.

| Dataset | Table | Keep (floor) | Readers checked, and the table's own guard |
| --- | --- | --- | --- |
| `band_day_volume` | `derived_band_day_volume` | 16 days by `trade_date` | No page or job reads it; `refresh_derived` writes it from `trades_observed` (kept 1 day). The trade backfill reaches a band-day 14 days old (7 days before first sight, carried 7 after), and a pruned band-day would be re-created short, so 16, and the prune refuses while `trades_observed` holds a trade dated before the cutoff or a doomed band-day was recomputed since yesterday's UTC midnight. |
| `resolution_attempts` | `weather_resolution_attempts` | 15 days by `for_date` | `weather_outcomes` reads the attempts of its `--days` window (14 by default, 3 intraday). Append-only: the delete runs under the archive exemption. |
| `forecast_latest` | `derived_forecast_latest` | 46 days by `for_date` | The convergence views read `v_forecast_latest` from `current_date-45`; `freeze_forecast_latest` rewrites only the days `weather_forecasts` holds (3), and the prune refuses while it holds a day before the cutoff. `backtest_readiness` asks whether any older day has a frozen forecast: the new `derived_forecast_latest_days` keeps every (city, day) that left, and the redefined function reads it, so its answer is unchanged (proven in `tests/database/forecast-history-easy.cjs`). |
| `forecast_skill` | `derived_forecast_skill` | 14 days by `computed_at`, and the newest row per city, lead and evidence scope always | Every database reader takes the newest row per city and lead; `signal_engine` reads 14 days. The backtest's row standing at an instant now comes through `scripts/skill_history.py`: the database first, the private archive's `forecast_skill` files below the cut, refusing if the cut's file is not mounted or the cut moved mid-run. `backtest.yml` and `pipeline_daily.yml` mount it (`--with-history ...,forecast_skill`). |

The two date-closed mirrors (`derived_band_day_volume` after 9 days,
`derived_forecast_latest` after 40) record `through` as a date; the archive now
reads that as the midnight after it and requires the day before the cutoff
(`mirrored_by_date`). `request_reclaim` and `sql/ad4_66_reclaim_archived_tables.sql`
allow the four tables; `job_sla` has `archive_band_day_volume`,
`archive_resolution_attempts`, `archive_forecast_latest`, `archive_forecast_skill`.

What shows less after this: the `/databank` inventory's "Forecast skill" row
count counts the rows the database still holds (as "City correlation" already
does); the proprietary export and `v_weather_resolution_collection_health`
count only the attempts the database holds; a manual `pipeline_daily` run with
`outcome_days` above 15 sees only the attempts still in the database.

Not applied live: the migration waits for its own approval. Sizes freed: not
measured.

### Three rewrite rounds before 28 Dec (19 Dec 2026)
Hassan, 18 Dec: all history to the private archive and the database under 425 MiB before 28 Dec. Removal deletes rows only after their verified archive copy, and autovacuum makes that space reusable, but the free plan counts the files, which shrink only when a table is rewritten (`20261215090000`: 2,366.8 MiB on 15 Dec to 1,353.0 MiB on 16 Dec, both storage receipts). `20261219110000_rewrite_rounds_before_28_dec.sql` schedules one-off `VACUUM (FULL, ANALYZE)` jobs for every table of 1 MiB or more in `public` and `arbdesk_private` when it applies, biggest first, in three rounds after nightly removal runs: 20, 24 and 27 Dec from 04:50 UTC. Slots are three minutes apart and never in minutes 30-49. A round already past or within the hour is skipped, so a late apply keeps the rounds left. Each round logs `storage_pressure()` to `ingest_log` as `rewrite_rounds`, and a cleanup at 27 Dec 23:50 UTC unschedules every job, itself included. It deletes no row and changes no value; while a table is rewritten its reads and writes wait for it. Routine maintenance stays autovacuum only. Space freed: not measured until the first round's receipt. Not applied live.

### Settlement history to the archive (20 Dec 2026)

`sql/ad4_settlement_history.sql` (migration `20261220100000`) moves old rows
of the venue's verdict ledger (`resolution_verdicts`) to the private archive
while every reader keeps the same answers.

Who reads the ledger: the band and market settlement views
(`v_venue_band_resolution`, `v_venue_market_resolution`, and through them the
calibration, scorecard and settlement views), the stored copy of the band view
(`mv_venue_band_resolution`), `paper_settlement._proven` and the confirmation
queue through it, the evidence prune (only for proofs still in
`paper_resolution_evidence`), the nightly restore of verdicts, and the mirror.
No page or script reads a single old verdict row; they read what each band and
market settled to and how many verdicts said so.

So before a verdict leaves, `prune_resolution_verdicts` writes it into
`resolution_verdict_tallies`: one row per condition, token pair and winner,
with every capture time it stood for. The two settlement views read the ledger
and the tallies together and give the same rows as before; a test runs them
against a copy that keeps every row. `v_proven_conditions` (ledger plus
tallies) replaces the ledger in `_proven`. A trigger drops a re-offered
verdict that is already tallied, so the nightly restore cannot count it twice.

The prune keeps 14 days (it refuses fewer than 7), takes only rows some band
carries, never one whose proof is still in `paper_resolution_evidence`, never
the newest verdict (the freshness check reads it), and it refuses to run
while a row the mirror has not copied would go. It has the usual guards: an explicit dry run, the exact row
count, refusal of a signed dataset, one run at a time, and a rollback if the
rows deleted or tallied differ from the count. The archive job's `verdicts`
dataset exports through `v_prunable_resolution_verdicts` first.

`mv_venue_band_resolution` now stores only bands of markets that resolved in
the last 50 days. Its one reader, the prediction ladder, reads 45.

Left whole, on purpose: `bands` (most of the platform joins to it, and the
tallies point at it), `markets` with its rules text (old rules are read again
by the rule checks, the sealed original-side packets and the settlement
agreement), and `fact_band_outcome` (already the compact settled record, with
many readers). How much space this frees is not measured; it will be read
after the first nights it runs.

### Order book, price and edge history to the archive (21 Dec 2026)

Hassan, 18 Dec: everything to the archive repositories before 28 Dec, with no
shorter keep that loses history. Until now two tables kept one row per band
in Postgres for ever: `book_snapshots` kept each band-day's closing book, and
`edges` kept the newest price of every band and side. Both sets are already
in the private archive repository (the nightly mirror copies them, and the
raw-book mirror copies every book).

What changes (`sql/ad4_books_prices_edges_history.sql`):

- **Books** (keep 3 days, as before). Older books now leave too, closing books
  included, after the archive has exported and counted them. Books that stay:
  a book an edge or a signal points at, the first book of every market (so
  "has a book" and "first book seen" answer as before for the backtest window,
  the backtest readiness check and the archive inventory), a band's newest
  book while its market's date is less than two days past (the live pages), and
  a ladder the ladders archive does not hold yet. The archive now also exports
  each book's `snapshot_id` and `ladder_archived_at`. The backtest's book
  reader (`scripts/book_history.py`) now asks the archive for any band whose
  database answer is older than the newest cut, at any instant, and puts a
  stripped ladder back from the ladders archive for archived rows too.
- **Edges** (keep 2 days, as before). The newest price of a band now leaves
  once its market's date is two days past and the databank has banked the
  band. An eve or day price not yet frozen into `derived_edge_marks` stays, as
  before, and so does the newest price of a band the databank has not banked
  (it reads it up to 30 days late).
- **Guards**, as for S10's calls: the floor, an explicit dry run, the
  archive's exact count, no signed manifest, nothing written since the start
  of yesterday (UTC), a two-second lock limit, and a count that must match the
  delete or nothing is deleted. The books dataset also waits until the
  raw-book mirror has reached last midnight.
- **The mirror** copies exactly the rows the archive does not take, as before
  (the two mirror views are now the complement of the new ones). The raw-book
  mirror keeps a retired day at the copy it made before the prune took its
  rows, instead of refusing when a whole day disappears; a day after the cut
  that disappears still refuses, and a retired day may not gain rows.

Not changed: `band_probabilities`. The rows it keeps (the prices standing at
each band's eve, day start, settlement and publication) are read across all of
history by the calibration evidence, the probability reliability check, the
city hit record, the hit ladders, the trajectory evidence and the databank,
and none of these reads the archive yet. It needs frozen copies of those
readers' inputs, or archive reads, first.

How much space this frees is not measured; it will be read from the storage
receipt after the first nights it runs. The backtest's market-state check
reads the newest book anywhere before each instant from the database; on days
already pruned it was already reading a book many hours old, and that is
unchanged.

### Forecast history part 2 to the archive (22 Dec 2026)

Part of moving all history out of Supabase before 28 Dec (Hassan, 18 Dec).
Two forecast tables now keep a recent window; older rows leave only through
the verified archive (exported, pushed to the private archive repo, checked,
then pruned), and every reader still sees every row.
`sql/ad4_forecast_history_2.sql` (migration `20261222100000`).

* **The weather model's forward predictions** (`derived_model_forecast`,
  archive dataset `model_predictions`) keep 3 days by forecast date. Readers,
  one by one: the current-prediction and disagreement views and the
  probability engine read from yesterday on; the weather model writes today
  and later only; the freshness and learning views read the newest run. Two
  read every row. The promotion gate (`scripts/model_promotion.py`) now reads
  the database's rows plus the archive's files through
  `scripts/forecast_history.py`. The forward-skill view keeps every row
  through a small new table, `derived_model_forecast_scored`: the prune copies
  the five columns the view reads of each row it removes, in the same
  transaction, and the view reads both and joins the outcome as it stands, so
  a repaired outcome reaches old days too. The page reads the stored copy as
  before (`v_model_forecast_skill_live` is the redefined view). One count shows
  less: the learning-state view's prediction count counts the rows the
  database holds; only the synthesis research capture reads it, no page.
  Rows older than 2 days already had their payload columns moved to the
  `model_payloads` files; the rest of each row now goes to `model_predictions`.
* **The hit tournament's frozen forecasts** (`derived_hit_forecasts`, dataset
  `hit_forecasts`) keep 41 days: the mirror copies a day once it is 40 days
  old. The tournament reads 120 days of `v_hit_forecasts`; it now reads them
  through `scripts/forecast_history.py`, so the days the table no longer holds
  come from the archive files. The prune also refuses while either forecast
  table still holds a day before the cutoff, since the nightly freeze would
  write it back.

Both prunes have the usual guards: a floor in the database, an explicit dry
run, the archive's exact row count for a commit, refusal under a signed
manifest, refusal of a row written since yesterday's UTC midnight (the mirror
may not have it), a lock, and a count check that rolls back. Both tables get
routine autovacuum and a reclaim receipt, and both datasets get a job_sla row.
The daily pipeline mounts both datasets from the private archive; before a
dataset's first prune the mount skips it and the reader reads the database
alone. A read that would need a file the checkout lacks, or that a prune
crosses, stops with an error rather than leave days out.

Space freed: not measured; it will be read after the first nights it runs.

Left out of this part, and why:

* `derived_edge_marks`: the hit ladders view and the city hit history read
  every mark, and the tournament's market price depends on them (and the
  book/edge history work relies on marks staying before edges leave).
  Moving it needs those readers rewritten first.
* `fact_forecast_outcome`: many readers (predictive and synthesis pages, the
  databank's rewrite of the trailing week, data integrity, weather outcomes,
  outcome health, research capture, the proprietary export); not done safely
  in this part.
* `archive_daily_city_presence`: not mirrored, and the by-city archive view
  counts days over its whole history; two different definitions of that view
  exist in the repository, so which one is live is not known without reading
  the database. Its size is not measured.

### Paper desk and call record history to the archive (23 Dec 2026)

Part of moving all history out of Supabase before 28 Dec (Hassan, 18 Dec).
Of the four tables looked at for this part, one moves: the checkpoint call
record. The other three are left out, for the reasons below.
`sql/ad4_call_record_history.sql` (migration `20261223100000`).

**The call record** (`checkpoint_call_record`, 37.1 MiB on 18 Dec with its
indexes) kept every call whole for good, ladder and book included. Its
readers, one by one:

* the scoreboard, hit record and city status (through `v_checkpoint_calls`)
  read every banked call's keys, clocks and scores, and of the book only the
  quote of the market's favourite;
* the forward calibration view reads every call's keys, `inputs_ok` and
  `priced_from`, no ladder or book;
* the outcome banking reads the ladder and book of calls not yet banked;
* the three checkpoint prunes compare a call still in
  `prediction_checkpoints` with its record row before the full row may go;
* `fact_checkpoint_outcome` has a foreign key on the call;
* the nightly learner (`scripts/strategy_learn.py`) and the belief report
  read every call's ladder (and the learner its book).

What changes:

* A new table, `checkpoint_call_summary`, holds every call without its ladder
  and book. The migration fills it from the record (and refuses unless every
  call is copied exactly), and the copy trigger now writes both tables in the
  call's own transaction. It is never pruned. The outcome table's key moves to
  it.
* Both views read the summary. The scoreboard view takes the favourite's quote
  from the record while the record holds the call, and from
  `checkpoint_call_market_top` after: the prune writes there, in the same
  transaction as the delete, the favourite as `v_checkpoint_outcome` gives it
  (corrections included) and that band's quote from the call's book. Both
  views are checked at install to return exactly what they returned before,
  row for row, and the database test checks they still do after a prune.
* The archive dataset `call_record` exports and `prune_call_record` removes a
  record row only when nothing in the database needs it whole: the call was
  banked before today's UTC midnight (so the export and the prune count the
  same calls) and its full row has left `prediction_checkpoints`. Calls still
  waiting for their market, and calls whose full row is still there, stay.
  Keep 7 days by target date (the prune refuses fewer), the same window as
  `prediction_checkpoints`.
* The usual guards: an explicit dry run, the archive's exact count for a
  commit, refusal under a signed manifest, refusal of a call decided since
  yesterday's UTC midnight (the mirror may not have it), refusal of a call
  whose summary row is missing or differs, a two-second lock limit and a
  lock, the append-only guard's archive exemption around the delete alone,
  and a count check that rolls back.
* The mirror now copies the record by `decided_at`. The record joins
  `request_reclaim`'s list and gets routine autovacuum and a job_sla row
  (`archive_call_record`).
* The learner reads every ladder through `scripts/call_record_history.py`:
  the database's rows plus the archive's `call_record` files for the calls it
  no longer holds, refusing if the cut's file is not mounted or a prune runs
  during the read. `pipeline_daily` mounts the dataset. The belief report
  moved from `scripts/belief.py` to `tools/belief_report.py` and reads the
  same way: the hourly tick imports `belief`, and a module that reads the
  archive would make the tick a reader that has to mount it.

Space freed: not measured; it will be read after the first nights it runs.
The record's first prune waits until the mirror has copied the table once.

Left out of this part, and why:

* **The paper desk's orders, plans and activity** (`paper_orders`,
  `paper_trade_plans`, `paper_activity`). The desk integrity view
  (`sql/ad4_81_paper_desk_integrity.sql`) checks each desk's cash against the
  sum of its whole activity ledger and its reserved cash against its live
  orders; the strategy desk board and the paper desk page read plans and
  orders; orders change status in place (leases, fills, expiry) and point at
  plans, accounts and bands; the activity log points at orders. Moving old
  rows out needs a frozen per-desk ledger rollup that the integrity check
  reads, and every reader rewritten onto it, proven equal. Not done safely in
  this part. Sizes not measured here.
* **`temperature_calls`**. Immutable research evidence with
  `temperature_scores` keyed on it; `temperature_export` reads every call of
  a model with its score, and `temperature_snapshot` counts every call. Its
  size is not measured.
* **`weather_resolution_evidence.raw_payload`**. The table is append-only, and
  the guard's archive exemption allows a whole-row delete only, never an
  update, so nulling the payload would loosen the guard on every evidence
  table. Removing whole rows instead needs a narrow twin for
  `v_verified_weather_outcomes` and its readers, the table's
  self-reference (`supersedes_evidence_id`), and `temperature_export`, which
  returns the evidence rows whole. Its size is not measured.
### Paper desk ledger payloads to the archive (26 Dec 2026)

Part of moving all history out of Supabase before 28 Dec (Hassan, 18 Dec).
The paper desk's orders, plans and activity were left out on 23 Dec (above):
their rows cannot leave. This part moves what makes them wide and keeps every
row. `sql/ad4_paper_ledger_history.sql` (migration `20261226150000`; the
version `20261226100000` is taken on main by
`the_tick_has_room_for_all_city_no`).

**Sizes.** On the 19 Dec storage receipt `paper_orders` took 15.3 MiB (about
1,367 rows), `paper_trade_plans` 12.0 MiB (about 2,236) and `paper_activity`
10.7 MiB (about 3,867). What makes the rows wide was read from the newest
mirror snapshots in this repository (`data/mirror`, orders and plans of
16 Nov, activity of 19 Nov), as JSON text bytes, not Postgres storage:

| column and key | text bytes | of the table's text |
|---|---|---|
| `paper_orders.result->'venue_metadata'` | 15,329,111 | 24,349,607 |
| `paper_orders.context->'quotes'` | 4,961,788 | |
| `paper_orders.context->'signal'` | 1,856,236 | |
| `paper_trade_plans.evidence->'signal'` | 12,194,136 | 20,621,553 |
| `paper_trade_plans.evidence->'quotes'` | 6,725,771 | |
| `paper_activity.payload->'venue_metadata'` | 15,329,111 | 16,952,557 |

What those keys take in Postgres today is not measured here;
`paper_ledger_receipt()` reads it, and the migration logs it once
(`ingest_log`, job `paper_ledger_receipt`).

**What moves** (datasets `paper_order_payloads` and `paper_plan_payloads`):
an order's `result` `venue_metadata` and `context` `quotes` and `signal`, and
a plan's `evidence` `quotes` and `signal`, for a row that is final (orders:
filled, partial, rejected, expired or canceled; plans: not pending approval or
queued and no live order), expired and made before today's UTC midnight, a
week old at least (30 days asked for), not a Day Max order, and with 100 or
more rows of its desk made after it. Each moved part goes to the archive as
Postgres's own text of the jsonb object of those keys, with its sha256 and the
sha256 of the whole column. `paper_ledger_payloads_archived` (append-only,
service role only) keeps per row and column the keys, both sha256s and the
length. The column comes back exactly as `column || part::jsonb`; the prune
checks that by sha256 for every row it changed and rolls back otherwise.
Every row and every other key stays.

**Who reads these columns**, one by one, and why each answer is unchanged
(file and line in the SQL file's header):

* The desk page (`/api/paper-desk` and the edge function) reads `select *` of
  a desk's newest 100 orders, plans and activity; the plan panel shows legs
  and evidence. A row is offered only when 100 or more of its desk's rows were
  made after it before tonight, so no row in a desk's newest 100 is ever
  stripped (rows are only added, and their clocks never change).
* The Day Max panel reads its orders' `result` notional and fee, and the Day
  Max guard refuses any change to a Day Max order but its status, lease or
  result: Day Max orders are never offered.
* The paper worker reads `result` `fills`, `snapshot_id` and `depth_hash` of
  earlier orders on the same book: kept.
* The position, trade, plan-status and ledger triggers read `result` shares,
  notional and fee and `context` `decision_id` and `legs_p`, and fire only on
  `update of status`, which the strip does not do.
* `queue_plan` reads a plan's evidence only while it waits for approval.
* The original-side readers read `result` shares, notional, fee,
  `simulated_at`, `snapshot_id` and `reason`: kept.
* The integrity view reads live orders' `cash_ceiling` and the activity log,
  which is not touched. The strategy desk board, the plan, exit and shadow
  scripts and the maintenance workflow read no payload.
* The mirror's snapshots, the private recovery packets and
  `tools/retire_desks.py` copy the current rows: the copies made before a
  strip hold the moved keys, the later ones do not, and the archive's files
  hold them.

The prunes have what the other archive prunes have: the 7-day floor, an
explicit dry run, the archive's exact count for a commit, no signed dataset,
a refusal of a row that became final since yesterday's UTC midnight (the
mirror snapshots the tables nightly and a snapshot has no `through`, so the
dataset is not `mirror_first`), a two-second lock limit and a lock, and a
count check that rolls back. They delete no row. `request_reclaim`,
autovacuum and `job_sla` know both tables; its list is the one on main plus
`archive_daily_city_presence` and `markets` (added by the open #597-#599, applied before this) plus these two.

Space freed: not measured. Stripped keys free TOAST space for reuse;
the files shrink only when the table is rewritten (the 27 Dec round of
`20261219110000` rewrites every table of 1 MiB or more).

Left out, and why:

* **`paper_activity.payload->'venue_metadata'`** (the same text as the
  orders'). The table is append-only and the guard's archive exemption allows
  a whole-row delete only, never an update
  (`sql/ad4_70_archive_exemption.sql`); and its rows cannot go whole: the
  integrity view sums every row's `cash_delta` and payload
  (`sql/ad4_81_paper_desk_integrity.sql:97-152`) and the desk page reads the
  newest 100. Stripping the key needs the guard loosened for an update on
  every append-only table; that is Hassan's decision.
* **Ledger rows of any table.** The desk's record is never deleted
  (`tests/test_nothing_can_delete_a_desks_record.py`), the integrity view sums
  whole histories, and `paper_activity.order_id` and `paper_orders.plan_id`
  point at orders and plans.
* **`paper_positions`, `paper_position_settlements`, `paper_trades`,
  `ledger`**: no wide column (under 0.7 MB of text each in the same
  snapshots).

### Five tables' bulky columns to the archive (26 Dec 2026)

Part of moving all history out of Supabase before 28 Dec (Hassan, 18 Dec).
Like the paper ledger part above, every row stays and only a column no
reader reads at that age leaves. `sql/ad4_payload_strips.sql` (migration
`20261227120000`).

**Sizes.** On the 21 Dec storage receipt (whole tables with their indexes):
`ingest_log` 16.7 MiB, `signals` 7.4, `model_versions` 13.0,
`derived_mos_forecast` 6.5, `derived_day_review` 5.4. What the stripped
columns take is not measured here; `payload_strips_receipt()` reads it and
the migration logs it once (`ingest_log`, job `payload_strips_receipt`).
Space freed: not measured. Nothing is deleted, so `request_reclaim` is not
asked; the files shrink only when a table is rewritten (`20261219110000`).

**What moves**, each part as Postgres's own text with its sha256 and the
whole column's sha256; `archived_payload_parts` (append-only, service role
only) keeps per row and column the keys (signals only), both sha256s and the
length. A stripped column is left as the empty value of its JSON type, so it
comes back exactly as `column || part::jsonb`; every prune checks that by
sha256 for every row it changed and rolls back otherwise.

| dataset | column | when | floor |
|---|---|---|---|
| `job_log_details` | `ingest_log.detail` (to `{}`) | 7 days after `logged_at` | 7 |
| `signal_payloads` | `signals.payload`, every key but `band_ids`, `basket_group`, `decision_inputs_in_repo` | 7 days after `fired_at` | 7 |
| `model_configs` | `model_versions.config` (to `{}`) | 2 days after `created_at` | 2 |
| `mos_payloads` | `derived_mos_forecast.calibration`, `inputs` (to `{}`) | 2 days after `computed_at`, date before yesterday | 2 |
| `day_review_payloads` | `derived_day_review.calls`, `afternoon`, `models`; `surprises` | 10 days after `target_date`; 31 | 10 |

**Who reads these columns**, one by one (file and line in the SQL file's
header), and what keeps each answer unchanged:

* Job log. Readers read the newest row of a job and status (the workflow
  page, calibration status, page cache receipts, the trade ingest's previous
  run, the Day Max panel, the paper pipeline panel's newest tick), a row with
  `since`, `archived_through` or `asset` (the trade prune, the archive
  boundary readers, `prune_was_recorded`), or a recent window (the clock: 30
  and 15 minutes; `v_run_arrivals`: 7 days; the paper pipeline panel: 3 days;
  the engine replay: yesterday). A row is offered only when
  `v_prunable_ingest_log` offers it with every superseding row logged before
  tonight, its detail holds none of those three keys, and, for the pipeline
  panel's jobs, 400 or more of those jobs' rows came after it (the panel reads
  the newest 400). The detail becomes `{}`, not null, which leaves
  `v_prunable_ingest_log`'s set and cutoffs unchanged. Rows the `job_log`
  dataset deletes whole (prunable 15 or more days before tonight; its cutoff
  is 16 days at least) are never offered, so neither prune moves the other's
  set.
* Signals. The strategy board (`v_signal_mark`) reads `band_ids` and
  `basket_group`: kept. The databank reads `decision_snapshot` once, when it
  banks a signal, never again: a signal is offered only once banked (or when
  it names no band, which the databank never banks). `paper_plans` reads 15
  minutes; `decision_snapshot()` on a fill, minutes after the signal. A signal
  still holding `decision_inputs` is not offered: `signal_inputs` takes it
  first, and `private_retirement.PRUNE_BEFORE` runs this prune before that one
  so its count does not move between export and prune. Research capture is
  off for the strip, as for `signal_inputs`.
* Model versions. Nothing reads `config`; the lookup reads `version_id` by
  `kind` and `label`, and the views read `label`: kept. Research capture is
  off for the strip.
* Station MOS. The engine reads rows computed within
  `settings.station_mos_pricing.max_age_hours` (36); the prune refuses while
  that is above 48. It reads `calibration` as `or {}`, so `{}` and null read
  alike.
* Day reviews. The city popup reads each city's newest 7 (calls among them):
  a review is offered only when 7 or more later reviews of its city were
  computed before tonight. The predictive validation reads 30 days of
  `surprises` (kept 31) and only non-jsonb columns otherwise.

Every prune has the 2-, 7- or 10-day floor, an explicit dry run, the
archive's exact count for a commit, a refusal of a signed dataset of its
table, a refusal of a row the mirror may not have (`ingest_log`, `signals`,
`model_versions` copied by time the night after; `derived_day_review` by
date at 9 days; `derived_mos_forecast` snapshotted nightly), a two-second
lock limit and a lock (`share update exclusive` on `ingest_log`, which every
job writes to; its new rows cannot enter the set), and the restore check.
`job_sla` knows the five jobs. A rewritten row can leave again later, so
`archived_payload_parts` is keyed with its time.

Not verified here: the sizes above are the receipt's, not measured by this
change; how many rows each dataset offers on the live database is not
measured (the receipt and the nightly dry runs will say). The legacy
in-repo archive job (`archive_observations.py` run whole, disabled) prunes in
name order, which would put `signal_inputs` before `signal_payloads`; the
live path is `private_retirement.py`, which orders them.

### Three append-only tables' bulky jsonb to the archive (26 Dec 2026)

Part of moving all history out of Supabase before 28 Dec (Hassan, 18 Dec).
Hassan, 21 Dec, about the paper desk activity rows' bulky detail: "Yes, move
it too", knowing it means those rows are no longer locked against every
change. `sql/ad4_guarded_payload_strips.sql` (migration `20261227130000`).
Every row stays; only jsonb no reader reads leaves through the archive.

**Sizes.** On the 21 Dec storage receipt `paper_activity` took 10.3 MiB,
`paper_resolution_evidence` 23.8 MiB and `s10_day1_inputs` 5.5 MiB (each
table with its indexes). What the moved parts take, and so what this frees,
is not measured; `guarded_payload_receipt()` reads it and the migration logs
it once (`ingest_log`, job `guarded_payload_receipt`).

**The guard.** All three tables carry `arbdesk_private.immutable_record()`,
which refused every UPDATE; its one exemption was a DELETE under
`arbdesk.archiving`. It gets a second exemption, restated byte for byte in
`sql/ad4_70_archive_exemption.sql` and the new file: an UPDATE passes only
while the transaction-local `arbdesk.stripping` names that exact table, and
only when it removes jsonb content: every non-jsonb column exactly as it was
(compared as text, so even a numeric's scale), every jsonb column of the same
type, contained in the old value, and, as an object, only top-level keys gone
with every kept key holding exactly its old text. Containment alone was not
enough: Postgres says `'[1]' @> '[1,1]'` and `'{"a":[1,2]}' @> '{"a":[2,1]}'`
(checked in PGlite), so it would let an update duplicate or reorder array
elements. Only the three prunes set the setting, around their own update and
after every refusal (`tests/test_archive_exemption.py` checks every
`set_config` of it in `sql/` and the migrations). DELETE stays the only thing
`arbdesk.archiving` allows; TRUNCATE stays forbidden. The function is shared
by every append-only table, so the exemption reaches any table only when a
transaction names it; the service role holds SELECT and INSERT only on these
three, and the prunes are SECURITY DEFINER for the service role alone.

**What moves** (each part as Postgres's own text, with its sha256 and the
whole column's sha256; `archived_guarded_payload_parts`, append-only and
service role only, keeps per row and column the keys or none for a whole
column, both sha256s and the length; the column comes back exactly as
`column || part::jsonb`, which each prune checks by sha256 before it commits):

| dataset | table and columns | offered | floor |
|---|---|---|---|
| `paper_activity_payloads` | `paper_activity.payload` minus `venue_metadata` | made before today's UTC midnight with 100 or more of its desk's rows made after it (by `event_id`) | 7 days (30 asked for) |
| `resolution_payloads` | `paper_resolution_evidence.gamma`, `clob` to `'{}'` | a proof a settlement cites, with no position holding shares and no queued or working order on its band | 1 day |
| `s10_inputs_payloads` | `s10_day1_inputs.hourly`, `models` to `'{}'` | a local date before the UTC date two days ago | 2 days |

**Who reads these columns**, one by one (file and line in the SQL header):

* `paper_activity.payload`: the integrity view sums every row's `cash_delta`
  and reads `realized_pnl`, `basis_written_off` and `positions_cleared` of
  `trades_archived` and `account_reset` rows; the control and board views read
  `by_strategy`, `trades` and `realized_pnl` of `trades_archived` rows; the
  portfolio activation counts rows; the desk page and the edge function read a
  desk's newest 100 by `event_id`, never offered. `venue_metadata` is written
  by `complete_paper_order` from the worker's fill result and read nowhere.
  The mirror snapshots the table whole nightly and has no `through`, so the
  prune refuses a row made since yesterday's UTC midnight instead of
  `mirror_first`.
* `paper_resolution_evidence.gamma` and `clob`: `settle_paper_inventory`
  reads the proof it is given, and the settlement sweep gives it the newest
  stored proof of a band it holds (shares above 0) or a fresh one; a proof is
  offered only while nothing on its band is open (no shares, no live order).
  `v_venue_band_resolution` reads identity and winner only. The `resolution`
  dataset already deletes uncited proofs whole, so the two never overlap. The
  table is not mirrored: the archive's file is the only copy of a stripped
  payload.
* `s10_day1_inputs.hourly` and `models`: the tick reads each city's local
  today and the dates of checkpoints due within 75 minutes, all on the
  target day; the oldest is a city's local yesterday, which can be the UTC
  date two days ago and is never offered. The mirror appends the table by
  `fetched_at`; the dataset is `mirror_first` and the prune refuses a row
  fetched since yesterday's UTC midnight.

The prunes have the 7-, 1- and 2-day floors, an explicit dry run, the
archive's exact count for a commit, no signed dataset (by dataset or table
name), a two-second lock limit and a lock, and a count and sha256 check that
rolls back. They delete no row. `request_reclaim` is not restated: nothing is
deleted, so the three datasets declare `reclaim: False` with a note, and
`tests/test_every_pruned_table_is_reclaimed.py` now asks the receipt list
only of datasets that request one. Autovacuum is tuned on the three tables
and `job_sla` has a row per dataset.

Space freed: not measured. The emptied jsonb frees TOAST space for reuse;
the files shrink when the tables are rewritten.

Not verified:

* A position opened on a band after its proof was stripped (a new order on a
  market resolved a day before) would make the settlement sweep raise on the
  stripped proof (`scripts/paper_settlement.py:297-298`) instead of capturing
  a new one. Nothing in the code opens one; the failure would show as
  `attention` in its job log.
* Another BEFORE UPDATE trigger on these tables that ran after the guard and
  changed NEW would not be seen by it; none exists in `sql/` or
  `supabase/migrations` today.
* Live sizes, row counts and how many rows each dataset offers: not measured
  (no live database was touched).
### Forecast outcomes to the archive, whole-history readers on a compact copy (26 Dec 2026)

Part of moving all history out of Supabase before 28 Dec (Hassan, 15 Dec:
"Supabase keeps recent data only, full history in the private archive, the
platform reads history from the archive"; 18 Dec). `sql/ad4_forecast_outcome_totals.sql`
(migration `20261227160000`).

**Part 1: `fact_forecast_outcome`** (17.8 MiB with its indexes on the 21 Dec
receipt; row count not read here) keeps 46 days by `for_date`. Older rows
leave through the verified archive (dataset `forecast_outcomes`, every column,
the numbers as Postgres's own text). In the same transaction the prune copies
what the whole-history readers read of each removed row (city, date, model,
lead, forecast, observed, `captured_at`) into the append-only
`fact_forecast_outcome_compact`. A key the copy holds is never written again:
an insert of it is skipped, as databank's ignore-duplicates upsert skipped a
key the table held.

A per-row copy, not monthly or daily totals: `v_prediction_scorecard_all` and
`v_prediction_scorecard` cut at `current_date - 365` and `v_synthesis_findings`
at 180, so the grain must be the day; at the day the table's key is
(city, date, model, lead), one row each. The verification (`verified`,
`n_verified`, `fully_verified`, `v_verified_fact_forecast_outcome`) is the
live join to `v_verified_weather_outcomes` on each row's own observed maximum,
which a later weather record can change; a frozen count would not follow it.
So the copy keeps `observed_max_c` per row and the readers join it as before.

**Every reader**, read one by one (grep of `sql/`, `supabase/migrations/`,
`scripts/`, `tools/`, `web/`, `n8n/`), and how each stays the same:

| reader | reads | after |
|---|---|---|
| `v_prediction_scorecard_all` (ad4_62) -> /predictive | 365 days, per city/model/lead | rebuilt over `v_fact_forecast_outcome_whole` |
| `v_prediction_scorecard` (20260913100000; ad4_31 body over the table) | 365 days of the verified view | rebuilt over `v_verified_fact_forecast_outcome_whole` (or the whole view) |
| `v_synthesis_findings` (ad4_40) -> /synthesis | 180 days, lead <= 1 | rebuilt over the whole view |
| `v_learning_state` (ad4_40) | count, newest `captured_at`, first and last date | rebuilt over the whole view |
| `v_databank_coverage` (ad4_18) -> Data Bank | count, dates, cities | rebuilt over the whole view |
| `v_outcome_evidence_health` (20261113103335) -> Data Bank and its page sample | every row and every verified row counted | rebuilt over both whole views |
| `v_market_settlement_gaps` (ad4_87) | each city's first observed day, any ended market's banked maximum | rebuilt over the whole view |
| `v_synthesis_inventory` (ad4_35) -> Data Bank | count and newest `captured_at` | rebuilt over the whole view |
| `v_verified_fact_forecast_outcome` -> `scripts/forecast_postprocess.py` | 365 days, row by row, with `run_at` and `obs_source` | the view holds the kept days; the script reads the older ones through `scripts/forecast_outcome_history.py` (the database's rows plus the archive's files, kept on the view's own join, compared as exact decimals); `pipeline_daily` mounts the dataset |
| `v_forecast_convergence`, `v_forecast_convergence_all(_live)` | 45 days | inside the keep, unchanged |
| `scripts/databank.py` `_already_banked` | 7 days | inside the keep, unchanged |
| `v_data_freshness` | the table's own row count and newest `captured_at` | the table's own rows, as for every table the archive prunes |
| `web/lib/proprietaryExport.ts` | a manual export of the table by `captured_at` range | exports the rows the table holds; older rows are in the archive's files |

Each rebuilt reader is its own live definition (`pg_get_viewdef`) with the
table read as `v_fact_forecast_outcome_whole` and the verified view as
`v_verified_fact_forecast_outcome_whole`. `run_at`, `obs_source` and `n_obs`
are not in the whole views; where a stored `f.*` names them as a select-list
item they are dropped, anywhere else the install fails on the missing column.
The install refuses unless each view returns exactly what its old body
returns over the whole history (the table plus the compact rows in the
table's twelve columns: `run_at`, `obs_source` and `n_obs` null, `error_c`
and `abs_error_c` by the table's own generated-column expressions; the
verified view's own body over that), EXCEPT ALL both ways, with the same
options. So the file can be re-run after a prune: a reader re-created from
its `sql/` body (re-running `INSTALL_ORDER.txt`, or a later migration) reads
the 46-day table again, and the re-run rebuilds it over the whole views
(the earlier check compared with the old body over the pruned table, and
refused).
`tests/database/forecast-outcome-totals.cjs` builds all eight from their
bodies in the repository and checks them against those bodies over a copy of
every row ever banked that nothing prunes, EXCEPT ALL both ways: before and
after the install, after the prune, after an archived day's verified weather
outcome appears or is superseded, after a removed key is written again
(skipped), after a never-banked key is banked for an old day and pruned, and
as anon. Removing the compact rows from the whole view, or tightening the
verified join to `< 0.01`, fails it.
It also re-creates `v_prediction_scorecard_all` and `v_databank_coverage`
from their `sql/` bodies after a prune: the prune refuses (dry run and
commit), names both and changes nothing; re-running the file makes both whole
again and the prune runs. With the earlier step 1d the re-run raised
"differs from its old body: 36 rows" there. A fresh install of `sql/` in
`INSTALL_ORDER.txt` in PGlite (the files PGlite cannot run stop, as in
`sql-parses.cjs`) leaves `v_data_freshness` and `v_forecast_convergence`
reading the table, both on the list, and the prune's dry run passes. Views
the live database may hold outside the repository were not read (no live
query in this change): the first dry run names any.

`prune_forecast_outcomes`: the 46-day floor (the convergence views read 45),
an explicit dry run, the archive's exact count for a commit, no signed
dataset, no view reading the table or the verified view but the listed
46-day and whole-history readers (`v_fact_forecast_outcome_whole`,
`v_verified_fact_forecast_outcome_whole`, `v_prunable_forecast_outcomes`,
`v_verified_fact_forecast_outcome`, the three convergence views at 45 days,
and `v_data_freshness`, the table's own size; the refusal names the readers),
no row captured since yesterday's UTC midnight (the mirror closes a
day by `for_date` and would not have it), no removed key back in the table, a
two-second lock limit and locks on both tables, the DELETE-only archive
exemption, and count checks that roll back. `request_reclaim` is not
re-stated (`"reclaim": False`); the file sets the table's routine autovacuum
and seeds `job_sla` (`archive_forecast_outcomes`).

**Part 2: `mv_venue_band_resolution`** (9.3 MiB on the 21 Dec receipt).
Its one reader is `v_prediction_ladder_bands` (45 days, anon-readable), whose
one reader is `v_prediction_ladder_live` (service role), whose one reader is
`mv_prediction_ladder`, which stores `for_date >= current_date - 1`
(20261007150000); the pages read `v_prediction_ladder` over that.
`mv_city_ladder_edges` reads the canonical markets and bands, not these. No
script, tool, web page or n8n workflow reads any of the three views. So the
copy is rebuilt to hold bands whose market resolves from `current_date - 3`
(two days of margin for the hourly refresh and a session time zone), only when
the live dependents are exactly that chain and the stored ladder's bound is
`current_date - 1`; the install refuses (and leaves the copy as it is, with a
warning) unless every band the stored ladder can show has the same verdict row
in the new copy as in `v_venue_band_resolution`. The harness proves the stored
ladder unchanged row for row, and that another reader of the copy or of the
bands view leaves it whole. A direct read of `v_prediction_ladder_bands` for a
market older than three days no longer carries the venue's verdict from the
copy (it falls back to `fact_band_outcome`, as for an unresolved band); nothing
in the repository reads it so. Whether the live copy was already bounded at 50
days cannot be read from the repository.

Space freed: not measured. The 27 Dec rewrite round of `20261219110000`
rewrites every table of 1 MiB or more.

Not verified: whether any signed manifest names `fact_forecast_outcome` live
(the prune refuses every night if one does); the live bodies of the eight
readers (the install checks whichever body is live).

### PolyTherm fitted weather inside ArbDesk4, part 1 of the FreezeLedger work (19 Dec 2026)

Outside the plan, at Hassan's request (19 Dec): PolyTherm's fitted weather
model rebuilt inside ArbDesk4 with its runner and record, ahead of the
FreezeLedger daily YES/NO picks. Spec, run commands and the verified/blocked
list: `docs/PTW_FITTED_WEATHER.md`.

- **The engine** is in the private archive repository. It is loaded only
  through a hash-pinned manifest (`scripts/ptw/engine.py`).
- **The runner** is public (`scripts/ptw/`, `scripts/ptw_run.py`). It fits once
  a day from verified venue winners available before the cutoff (D−32 to D−2),
  and freezes each city at its own `d1_eve` from the cycles available then.
- **The record** is three append-only, service-only tables
  (`20261224100000_ptw_fitted_weather.sql`). The forecast row is refused
  outside the city's 75-minute window.
- **Tests:**
  - `tests/test_ptw.py`: 49 pass and 1 skips without the engine; 50 pass with
    the real engine mounted.
  - `tests/database/ptw-fitted-weather.cjs` and `ptw-accuracy.cjs`: pass.
  - Full Python suite under 3.11: 6,457 passed, 21 skipped.
- **Accuracy against settlement** (`20261224110000_ptw_accuracy.sql`):
  - `ptw_score()` scores each made forecast once its venue winner is
    confirmed, exactly as `fact_checkpoint_outcome` scores ArbDesk4's calls.
  - Each score sits beside ArbDesk4's `d1_eve` call and the market favourite
    for the same city-day.
  - `v_ptw_accuracy` reports hit rate with its Wilson interval, within one
    bucket, bucket distance, log loss and Brier, over 7 days, 30 days and
    all time, split by city, unit and model.
  - `v_ptw_reliability` and `v_ptw_coverage` complete the record. There are
    no numbers until forecasts run.
- **Not done:**
  - Fitted μ/σ parity needs PolyTherm's raw training files.
  - Historical cycle availability for a backfill is unverified.
  - The migration is not applied.
  - The runner is not in the tick.
  - The PTW tables are not mirrored yet; each table's `NOT_MIRRORED` entry
    says why.

  The model is not running until a scheduled run has a verified save.

### FreezeLedger daily paper YES/NO picks, part 2 (19 Dec 2026)

Outside the plan, at Hassan's request (19 Dec). Spec, the replay, the 19 Dec
audit, a sample card, the run commands and the verified/blocked list:
`docs/FREEZE_LEDGER.md`.

- **The strategy** is `scripts/freeze_ledger/` and
  `scripts/freeze_ledger_run.py`. It decides each city once at its `d1_eve`
  freeze, from both direct books, on two ledgers (qualified and fallback),
  then settles from the venue's winning token and writes the 23:00 and 08:00
  Beirut reports. Paper only.
- **The record** (`20261224120000_freeze_ledger.sql`) enforces the window,
  the slots, the $5 day, the $30 bankroll and the settlement arithmetic in the
  database as well.
- **The page** is `/freeze-ledger`: daily trade cards with potential and
  settled P&L, and every trade date listed. The route needs an owner session.
- **Calibration:** `fl-cal-v1` is a candidate and promotion stays blocked.
  - The archive replay covered 3,433 first `d1_eve` calls, 25 Sep - 18 Dec.
  - v0's cold-start prior was not conservative. Of the 102 calls in the
    0.7-0.8 P(NO) bin, 95 used it; that bin settled NO 0.686 against a mean of
    0.784. So v1 blocks a cold start.
  - On the 3,332 remaining calls: YES 0.286 → 0.397, NO 0.515 → 0.603.
- **Quote coverage:** only 12 of 3,433 archived calls have both direct books
  inside the window, so replay P&L is blocked. The All-City NO comparison is
  blocked too: there is no archived record to compare with.
- **Not running:** the migration is not applied and the runner is not in the
  tick (needs Hassan's approval). It is not running until a scheduled paper
  dry run has a verified save and delivery receipt.

### FreezeLedger and PolyTherm fitted weather in the tick, part 3 (19 Dec 2026)

Hassan approved the migrations and the tick wiring, and asked for reports in
the app only.

- **Migrations applied to production (19 Dec):** `ptw_fitted_weather`,
  `ptw_accuracy` and `freeze_ledger` (`list_migrations`: versions
  20261219195358, 20261219195605 and 20261219195706).
- **The tick** runs, after `Checkpoints`:
  - PTW `fit` and `infer`;
  - FreezeLedger `decide`;
  - PTW `score`;
  - FreezeLedger `settle` and `report`.

  Each step is bounded and `continue-on-error`, and its failure is reported.
  The job timeout went from 10 to 20 minutes; the steps' run time is not
  measured.
- **The engine mount:** `private_capture_prepare.py --with-ptw-engine` offers
  `AD4_PTW_ENGINE_ROOT` only when the archive's default branch has the
  engine's manifest.
- **Arrival windows:** the tick's three `clock_expected_jobs` windows went
  from 20 to 30 minutes, so each still covers the job timeout with ten minutes
  to spare (`20261224130000_the_tick_has_room_for_freeze_ledger.sql`, applied
  19 Dec).
- **Mirror:** the eight tables moved from `NOT_MIRRORED` to `TABLES` and
  `web/lib/mirrorSpecs.json`.
- **History-reader analysis** (`private_retirement.py`): it now knows the
  `ptw` and `freeze_ledger` packages by their qualified names.
  - Before, `from ptw import engine` matched `scripts/backtest/engine.py`. That
    made the tick look like a reader of `weather_history` and
    `skill_history`.
  - A test pins the fix.
- **Pre-existing, not from this change:** in this container (Python 3.13),
  `test_s12_sizing_falls_as_the_posterior_widens` and
  `test_the_rewrite_is_bit_identical_to_the_code_before_it` fail on clean
  `main` too, on the last digits of floats. CI runs Python 3.11.
- **Not yet verified:**
  - a scheduled run's saved decisions and report rows;
  - the engine's load in a scheduled tick (archive PR #1 merged 19 Dec,
    4e5e831a; its manifest SHA-256 matches the pin);
  - the PTW fit (it needs 7 dates of inputs).

### PolyTherm fitted weather catches up its training days, part 4 (19 Dec 2026)

- `ptw_run.py catchup`: the tick's fit step first backfills up to 2 of the
  newest missing days of tomorrow's training window, starting no new day after
  40 s, then fits.
  - A day the single-runs API does not serve is saved incomplete and never
    asked for again.
  - The fit step's 3 minutes now hold both backstops (70 s and 100 s). No
    timeout or schedule changes.
- **Not verified:** how many past days the API serves. This container is over
  Open-Meteo's daily limit; the tick's runners are not.
- **The first scheduled tick on #600 (21:36Z, run 50542726149) worked:**
  - It saved 49 decisions, including one Fallback paper entry (Buenos Aires,
    NO 33°C, $4.997), and the two in-app reports.
  - The six steps took 90 s of a 3 min 30 s job.
  - The fit refused, with no training history yet.

  Details are in `docs/FREEZE_LEDGER.md`.

### The catch-up is bounded per request, part 5 (19 Dec 2026)

- **The 22:36Z tick failed** (run 50548717463, on 8b3ffb62). The catch-up was
  killed by its 70 s backstop (exit 124) and saved nothing.
  - Its 40 s budget was checked only between days, and one day is up to 9
    batched requests at 25 s each.
  - The rest of the tick succeeded, and the failure was reported as designed.
- **Fix:**
  - The budget (35 s) is checked before every request, and each request has
    15 s.
  - Stations go 10 to a chunk, and each chunk is saved when fetched. A cut
    chunk is not saved, so it is asked for again.
  - Each run prints its request count and time, so the next tick measures a
    day's cost.
  - A test pins the backstop at no less than the budget plus one request plus
    15 s.
- **The 23:36Z tick on the fix succeeded** (run 50554564401).
  - The catch-up stopped at its budget. Its three 10-station requests for a
    past run each took the full 15 s, so nothing was saved.
  - FreezeLedger made its first Qualified entry: NYC, 20 Dec, NO 44-45°F,
    edge 0.2152, $2.50 in slot 1.
- **Part 6:**
  - A failed multi-station request is now a recorded refusal for each station
    (it was dropped).
  - The catch-up asks one station per request, to measure whether past runs
    are answered at all.
- **The 00:36Z tick of 20 Dec answered it** (run 50560182970):
  - 98 one-station requests, the longest 4.95 s.
  - 31 station-days of 18 Dec saved, 30 of them complete.
  - The fit for 21 Dec refused with 30 rows over 1 date.
  - The first fit is expected for 22 Dec, at 00:36Z on 21 Dec. That is not
    yet verified.

### A refused request or fit is asked again, part 7 (20 Dec 2026)

- **What the ticks showed** (01:36Z to 09:36Z, 20 Dec, from their logs):
  - Finishing 17 Dec took 8 runs. Most runs made 3 to 9 requests, most taking
    the full 15 s (`ReadTimeout`).
  - The 07:36Z run (50597227520) was refused 144 times by Open-Meteo, "Daily
    API request limit exceeded". Its 18 station-days were saved incomplete
    and then counted as done, so they were never asked again.
  - The fit for 21 Dec, refused at 00:36Z, held all day: `ptw_fits` allowed
    one row per target.
- **Fix** (`20261225090000_ptw_retry_after_refusal.sql`, `ptw_run.py`):
  - `ptw_inputs` and `ptw_fits` gain `attempt`. Rows stay immutable; a retry
    is a new row. Triggers allow an input retry only after an incomplete
    attempt (at most 4, training backfill only) and a fit retry only after a
    refused one, with a later cutoff (at most 24, never after a fitted state).
  - The catch-up asks again only refusals `cycles.transient` names: a timeout,
    a connection error, HTTP 429 or 5xx, a request limit. A cycle the API
    answered but could not serve stays final.
  - Station-days are asked 6 at a time (`--workers 6`), at most 3 days a run,
    within the same 35 s budget and 70 s backstop.
  - A refused fit is retried on a later tick only when more usable rows exist
    than it had; otherwise nothing is written (`unchanged`).
  - Training takes a complete attempt over an incomplete one.
- **Not verified:** the first tick on this change, and whether the runner's
  daily request limit still holds the catch-up back.
- **The first tick on it** (10:36Z, run 50614177974): 365 requests in 36.3 s,
  87 station-days saved (74 complete), 18 refusals asked again, and the
  21 Dec fit retried as attempt 2 (156 rows, 4 dates; it needs 7).
  - 81 requests were refused "Too many concurrent requests". In the catch-up
    such a refusal now stops the station's family instead of falling back to
    an older cycle, and the tick asks 4 at a time. The 10:36Z rows that may
    have fallen back are kept; their count is not measured.

### The d1_eve forecast is saved even when the weather API is slow, part 8 (20 Dec 2026)

- **What the ticks showed** (from their logs):
  - 15:36Z (run 50644772255): the first fitted PolyTherm state, for 21 Dec,
    attempt 7, with 294 rows over 7 dates.
  - The next step, `ptw_run.py infer`, was killed at its 100 s backstop
    (exit 124) and printed nothing. It was also killed at 12:38Z. It took
    87 s at 10:38Z and 57 s at 13:38Z.
  - The catch-up in the same 15:36Z run saw 7 ReadTimeouts.
- **Cause:** infer asked the three model families one after another, up to
  8 requests per day of up to 25 s each. Its rows are saved only after
  every request returns, so a killed run saved nothing. The hour's freeze
  window is 75 minutes, so that city-day's forecast is lost: no later run
  may ask it again.
- **Fix:**
  - `cycles.fetch_day_by_family` asks the families side by side, each with
    `fetch_day`'s own cycle order and acceptance. A test proves it selects
    and records the same as one after another.
  - It stops at a deadline rather than raising. A family still pending gets
    one "out of time" refusal, so the row is saved incomplete and the
    forecast blocked, with the reason.
  - `ptw_run.py infer` starts no request after 45 s, and each request takes
    25 s at most. The tick's backstop for the step goes from 100 s to 115 s,
    inside its unchanged 2-minute step timeout and the job's unchanged
    20 minutes.
- **Not verified:** the first tick on this change. Also not measured: how long
  infer's training load takes. The fit's took 31 s at 15:36Z.

### FreezeLedger v2: priced against calls the market priced alike, part 9 (20 Dec 2026)

- **Asked:** Hassan, 20 Dec: "Some bets in freezeledger are illogical ... like
  chicago dec20", then "yes build the price aware v2".
- **Cause:** v1 priced the city's top-bucket record at any price. In the
  archive's 3,433 first d1_eve calls, a top bucket asked at 15-20c won 12.9% of
  the time (139 calls).
- **Built:**
  - `fl-cal-v2`: v1's Beta quantile over only the calls whose top bucket's
    recorded YES ask fell in the same band.
  - `freeze-ledger-v2`: its own ledger. v1 is retired, but its open entries
    settle and its record stays readable.
  - The page has a "Rules" switch, v2 by default.
  - `price_replay` in `scripts/freeze_ledger_replay.py`.
  - No migration.
- **Replay:** YES picks at the recorded ask:
  - v1: 442 picks, won 10.2%, -6.8c a share.
  - v2: 26 picks, won 26.9%, -23.9c a share.
  - So v2 still has no winning YES rule. The details are in
    `docs/FREEZE_LEDGER.md` ("v2").
- **Not verified:** the first v2 decisions on a live tick.


### All-City NO Price Filter port, batch 1 (20 Dec 2026)

- **Asked:** Hassan, 20 Dec: "Can u implement the all city no strategy inside
  the freezeledger section too?", with the build handoff.
- **Built:**
  - `scripts/all_city_no/` (policy, pure evaluator) and
    `scripts/all_city_no_replay.py` (archive replay).
  - `tests/test_all_city_no.py`: 32 tests. The Istanbul parity test runs only
    where the private archive is mounted; the archive's receipts are not copied
    into this public repository.
- **Parity:** Istanbul 19 Dec matches the handoff from the archived receipts:
  NO 14°C, 11.14 shares, $4.99663 all-in, P&L +$6.14337 if NO won.
- **Not done:**
  - Tokyo 20 Dec: its receipts are only in the live tables.
  - Operations receipts: none are in either repository.
  - Batch 2: stored decisions, the shadow step, the panel.
- Details: `docs/ALL_CITY_NO.md`.

### All-City NO Price Filter port, batch 2 (20 Dec 2026)

- **Approved:** Hassan, 20 Dec: "Yes proceed".
- **Live database:** migrations `20261226090000_all_city_no` and
  `20261226100000_the_tick_has_room_for_all_city_no` are applied. They add the
  read-only input lookup, the immutable decisions and settlements, and the book
  view.
- **Hourly step:** `acn_run` (`scripts/all_city_no_run.py`). The tick's timeout
  goes from 20 to 21 minutes.
- **Panel:** All-City NO on the FreezeLedger page.
- **Settlement writes:** on since 21 Dec (Hassan). The repository variable
  `ACN_SETTLEMENT_WRITES` turns them off.
- **First live runs:** 19 Dec Istanbul and 20 Dec Tokyo match the replay, and
  21 Dec is Busan. Details: `docs/ALL_CITY_NO.md`.

### All-City NO Price Filter port, batch 3 (21 Dec 2026)

- **Asked:** Hassan, 21 Dec: "turn on all city no writes and proceed to build
  what's left".
- **The 08:00 Beirut card:** `scripts/all_city_no/card.py` and table
  `all_city_no_cards` (migration `20261227100000_all_city_no_cards`). One card
  a day for that day's target, from the stored decision. It is append-only and
  kept in the app only; nothing is sent.
- **Panel:** each day adds its city-time freeze, the saved NO ask, the reject
  breakdown and the card.
- **Still off:** native publishing. The Dot report remains the official sender.
- **Not done:** parity against the Operations receipts, which were never found.


### Forecast history part 3: the Data Bank's city presence to the archive (24 Dec 2026)

Part of moving all history out of Supabase before 28 Dec (Hassan, 18 Dec).
Three tables were looked at for this part; one moves, two are left out for
the reasons below. `sql/ad4_forecast_history_3.sql` (migration
`20261226120000`).

**The Data Bank's per-day city presence** (`archive_daily_city_presence`,
archive dataset `city_presence`) keeps 91 days by `day`. It holds one row per
dataset, UTC day and city that a station observation, forecast, order book or
trade arrived for, written by the insert triggers on those four tables, and was
never pruned. Its readers, one by one (every script, tool, page, n8n template,
`sql/` file and migration that names it):

* `v_archive_daily` (the body in `20260912213000`) reads the last 90 days;
  the body in `sql/ad4_35` does not read the table at all. 91 keeps every day
  either reads.
* `v_archive_by_city` (the body in `20260913091000`; the Data Bank page reads
  it as anon) counts every observed day per city (`obs_days`, and from it
  `readings_per_day` and the verdict). A new table,
  `archive_city_presence_pruned`, holds per dataset and city every day whose
  presence row the archive removed (`pruned_days`, sorted and distinct) and
  their number (`days`, held equal to the array's size by a check); the prune
  writes it in the same transaction as the delete. Where the live body reads
  the presence table, the migration rebuilds it to count the rows held for
  days not in `pruned_days` plus the removed days, and refuses unless it
  returns exactly what the old body returned (EXCEPT ALL both ways) with the
  same options.
  `sql/ad4_35`'s body counts days from the readings themselves and is left as
  it is. Which of the two bodies is live is not read from here; the migration
  handles both. The trigger writes a row for whatever day the inserted
  reading carries, so a late or backfilled insert can add a row older than
  the cutoff. A row written again for a day already removed is not counted
  twice, and the next prune takes it without adding a day; a row for an old
  day the city was never seen on is counted at once, and the next prune adds
  that day as it removes the row. A review found that the first draft (a
  count and a boundary day) treated such a new old day as already counted and
  lost it for good; the days are kept one by one for that reason.
* `prune_trades` reads the presence rows of the trade city-days it deletes
  (trades keep one day). `prune_city_presence` refuses while
  `trades_observed` holds a trade dated before its cutoff.

The prune has the usual guards: a floor of 91, an explicit dry run, the
archive's exact count for a commit, refusal under a signed manifest, a
two-second lock limit and a lock, and a count check that rolls back. The table
is not mirrored (the archive's file is its copy) and carries no append-only
guard, so there is no mirror refusal and no archive exemption. It joins
`request_reclaim`'s list (and `ad4_66`'s), gets routine autovacuum and a
job_sla row (`archive_city_presence`). No Python job reads it, so no reader
mounts the dataset. Space freed: not measured.

Left out of this part, and why:

* **`fact_forecast_outcome`**. The browser and the database read it in SQL
  over long windows: `v_prediction_scorecard_all` (the Predictive page's
  scorecard) and `v_prediction_scorecard` aggregate every row of the last 365
  days per city, model and lead (count, mean, standard deviation, maximum,
  first and last day); `v_synthesis_findings` reads 180 days; the
  convergence views read 45; `v_databank_coverage`, `v_learning_state`, the
  outcome-evidence health views and the market settlement gaps read every
  row; the Python readers (`forecast_postprocess` over 365 days of
  `v_verified_fact_forecast_outcome`, `databank`, `weather_outcomes`,
  `data_integrity`, the proprietary export) could read the archive, the views
  cannot. A rolling 365-day window needs the table's own grain (one row per
  city, day, model and lead), so no smaller summary serves it. Moving it needs
  those pages to read a stored result that a nightly job computes from the
  database plus the archive. Not done in this part.
* **`derived_edge_marks`**. Each band's frozen eve and day YES price, read by
  `v_hit_ladders` (the hit tournament's market prices, 120 days) and by
  `v_city_hit_history_live`, whose stored copy `mv_city_hit_history`
  is rebuilt whole twice an hour (`refresh_page_cache`) and read by the
  Predictive page (a city's record, up to 400 days) and `web/lib/frozenCalls.ts`
  over all history, and by the edge engine over 30 days. A
  removed mark falls back to `edges`, which no longer holds old bands, so
  every old day's market side would change at the next refresh. The marks
  table is already the smallest input those views need (a narrower copy keeps
  the same key and price). Moving it needs the hit history's past days kept
  as stored rows that are no longer recomputed, which stops later corrections
  to an old day's outcome or labels from reaching the page. That is a decision
  for Hassan, not done in this part.

### City validation reports store repeated parts once (24 Dec 2026)

Hassan, 18 Dec: the database under 425 MiB before 28 Dec without losing
history. `derived_city_prediction_validation` holds no history (one current
report per city, checkpoint and scope, rebuilt by
`scripts/predictive_validation.py`); it was 30.1 MiB with about 1,128 rows on
19 Dec, and the noon reports' weight (141 rows, 7,103.3 KiB of compact JSON)
is in the section of 18 Dec above.

A non-served report (`wxrd3`, `wxrd3_raw`) now stores only the top-level parts
that differ from the served report of the same city and checkpoint. A part
that is a non-empty object or array with exactly the served report's JSON
text is left out and named in `_shared_with_served`
(`scripts/city_validation_share.py`); the served report is stored whole.
`v_city_prediction_validation` puts the named parts back from the served row
(`sql/ad4_city_validation_trim.sql`, migration
`20261226130000_city_validation_trim.sql`), so every reader of the view (the
city accuracy table, the frozen learning status, the city guide) gets the same
text as before. The table's direct readers read served rows only
(`predictive_validation.py`'s fingerprints and model selection,
`predictive_primary.py`, `predictive_regression_audit()`), so they are
unchanged. JSON text decides, not value equality: `1` and `1.0` are not shared.

The migration trims the rows already in the table, in place, with writers
locked out (5 s lock limit), and refuses unless the view returns exactly the
text it returned before, row for row (`EXCEPT ALL` both ways on
`report::text`); it prints the stored report bytes before and after. The
writer trims only once `city_validation_trim_ready()` answers, so code and
database can arrive in either order. A city and checkpoint's rows are written
together in one request, a group whose served row in the table is newer is
left alone, and a group too big for one request is written whole, non-served
rows first. The run log's `report_payload_bytes` (sent) and
`report_unshared_row_bytes` (the same rows whole) show the saving per run, and
the storage receipt's `city_validation_report_weight` now reads the stored
rows, not the view.

Saving, an estimate from the 18 Dec noon weights, not measured: `learning`
(929.9 KiB) and `model_selection` (250.1) are built from the city's fitted
state, not the scope's calls, so storing them once saves at least 786.7 KiB
of the 7,103.3 (11.1%). Where every served call of a city is a WXPredict call
the whole `wxrd3` report repeats served; if that held for every city, the
saving would be up to 2,753.3 KiB in all (38.8%). Which cities it holds for, the other seven
checkpoints and the size on disk after the 24 and 27 Dec rewrites are not
measured; the next nightly receipt and the rewrite rounds' receipts say.

### Settlement identity tables: old markets' rules text to the archive (25 Dec 2026)

Part of moving all history out of Supabase before 28 Dec (Hassan, 18 Dec).
`sql/ad4_bands_markets_history.sql` (migration `20261226140000`). Three tables
were looked at: `bands` (44.0 MiB with its indexes, 19 Dec receipt),
`markets` (13.5 MiB) and `fact_band_outcome` (14.8 MiB). No row of any of them
can leave, so one column moves and nothing else is removed.

**`markets.rules_text`** (each market's rules from the venue; 12.55 of
`markets`' 14.3 MiB of mirror text on 18 Dec). A closed market's text leaves
through the verified archive (dataset `market_rules`: key, city, date, slug,
the text, its two timestamps and its sha256) once no database reader will read
it again; the market row stays, and `market_rules_archived` keeps the text's
sha256 and length. The mirror already copies every market whole 9 days after
its date. Who reads the column, one by one:

* `scripts/weather_outcomes.py` reads the markets in its window (14 days
  nightly, 3 in the tick, any number by hand) but skips a city-day whose
  newest evidence is verified before it reads the rules. Only such city-days
  are offered.
* `temperature_score()` scores every unscored call, at any age, against the
  sha256 of its market's current text. No market with an unscored call is
  offered.
* `original_side_source()` (and `register_original_side_call()` and the source
  parts, which call it) reads the newest rule receipt received by the call's
  freeze, and the market's text only when there is none. It is reached by a
  `prediction_checkpoints` or `day_max_day_ahead_calls` call (the second is
  never pruned) on the market's band. No market with such a call and no
  receipt by its freeze is offered.
* `record_missing_market_rules()` treats a blank text as never received. It is
  re-stated to refuse a market whose text is in the archive; its one caller
  (the tick's rule recovery) asks only for due city-days.
* `v_city_running_max` reads today's markets; the probability engine's
  `contract_inputs.annotate` reads open markets; n8n P0.5 reads open markets
  (a market whose day has ended stays closed); the paper desks read the
  venue's current rules; the research tools read the mirror's files.

Each condition is taken as of today's UTC midnight, so the export and the
prune see the same markets; a market can leave the set only through a newer
evidence row, which makes the prune refuse. `prune_market_rules`: 30-day
floor (the weather outcomes revisit 14 days; the mirror copies a market 9
days after its date), an explicit dry run, the archive's exact count for a
commit, refusal under a signed markets manifest, refusal of a market the
mirror may not have copied yet, a two-second lock limit and a lock, the sha256
and length recorded first, and a count check that rolls back (a text that
changed between the record and the update is not cleared, and nothing is).
`markets` joins `request_reclaim`'s list with routine autovacuum and a job_sla
row (`archive_market_rules`). The rewrite round on 27 Dec (20261219110000)
rewrites every table of 1 MiB or more, `markets` included.

**Exact duplicate indexes** on the three tables, if any, are dropped: same
method, columns, operator classes, collations, order, INCLUDE, predicate and
uniqueness on the same table. The tables' indexes were made by hand (only
`fact_band_city` and `fact_band_prob` are in `sql/ad4_18`), so which exist is
read from the catalog when the migration runs; it keeps the first of each
group (one behind a constraint first, then the oldest) and never drops one
behind a constraint, clustered, the replica identity or not valid. What was
dropped goes to `ingest_log` (job `identity_indexes`). Whether any duplicate
exists in production is not known here.

**`identity_tables_receipt()`** (service role, read-only) reads what the
three tables hold: heap, toast, each index with its size, scans, constraint
and definition, live and dead rows, what `rules_text` takes and what the
archive may take at a 30-day keep. The migration logs it once (job
`identity_tables_receipt`). Space freed: not measured.

Left out, and why:

* **`bands` rows**: foreign keys from `paper_trades`, `signals`, `ledger`,
  `markets.winning_band_id`, `resolution_verdict_tallies`, the paper desk's
  orders, positions and settlements, `book_capture_attempts`,
  `strategy_conflicts`, and `edges` (on delete cascade).
* **`bands`' tokens and condition ids**: `v_venue_band_resolution` joins every
  tallied verdict back to its band by its tokens, the tally trigger reads them
  for every re-offered verdict, and the original-side record copies them into
  every ladder for any day-max call. Settlement, the scoreboards and the
  original-side record would change.
* **`fact_band_outcome`**: already the compact settled record. It is signed by
  `scripts/data_integrity.py`, read whole by calibration, the databank and
  paper settlement, and by whole-history browser pages (the reliability view
  on the opportunities page, the city hit history on the predictive page).

### Shorter windows where no reader needs more (26 Dec 2026)

Hassan, 15 Dec: "Supabase keeps recent data only, full history in the private
archive"; 18 Dec: the database under 425 MiB before 28 Dec. Four windows were
examined (`sql/ad4_short_windows.sql`, migration `20261227140000`). Rows still
leave only through the verified archive. Two change; two are left as they are.

**Order books keep two days, not three.** `prune_books` now refuses under 2
(was 3) and the archive's `books` dataset keeps 2 days (wanted and floor). The
cut is an instant, now() minus the keep (`cutoff_for` in
`scripts/archive_observations.py`; `prune_books` clamps it to its own now()),
not a date, so a book leaves only once it is more than 48 hours old at the
prune, whatever hour the run starts. The two readers older than a day read
`observed_at > now() - 48 hours` and nothing older: `v_band_price_history`
(`sql/ad4_26_temp_trend.sql:345`) and the four probes of
`v_opportunity_context` (`sql/ad4_22_opportunity_context.sql:108-130`). Every
other book a reader needs is held by `v_prunable_books`, which is unchanged
(a cited book, each market's first, a live band's newest, an unarchived
ladder). Two outputs follow what the table holds rather than a window, and move
one night earlier, as they did when the keep became 3 on 21 Dec:
`recompute_capacity_city` sums every band's newest remaining book, and
`book_ladder_cache`'s install-time backfill reads three days of books.
Proven in PGlite (`tests/database/short-windows.cjs`): the floor, every guard,
a book five minutes past 48 hours offered and one five minutes inside kept, and
both readers' rows identical before and after the prune (EXCEPT ALL both ways).

**Superseded capacity computations leave through the archive (new dataset
`capacity`).** `recompute_capacity_city` appends one row per city and UTC hour
a day; nothing removed the old ones. Every reader takes a city's newest
computation (`v_city_stats`, distinct on city by computed_at), the 500 newest
rows (`signal_engine._context`) or max(computed_at) (`v_data_freshness`); the
Analytics page reads `v_city_stats`. `v_prunable_capacity` offers a row only
when its city has a newer computation and it is older than the table's
500th-newest row, so neither set can change; `prune_capacity` has the standard
guards (floor 2, explicit dry run, the archive's exact count, signed manifest,
nothing computed since yesterday's UTC midnight, a two-second lock wait) and
rolls back unless every city's newest computation and every row at or after the
500th-newest are exactly as before. Keep 2 days. It asks for no reclaim receipt
(`"reclaim": False`): other open changes re-state `request_reclaim`'s live
list; autovacuum is set by the migration, and the table is on `ad4_66`'s lists
for a fresh install. `archive_capacity` is on the watchdog (job_sla, daily).

**Left as they are:**

* **`live_capture`**: no database code reads the `books` or `focus_book` kinds
  (`live_capture_asof` reads report, hourly, hourly2, models1, models2,
  hourly0, models0 and awc_metar; the other readers read awc_metar, wx_features,
  models0, hourly0 or rows by capture_id; the tools that read books read the
  mirror's CSVs). But `prune_live_capture` already cuts every kind at yesterday's
  UTC midnight, and that midnight is also the mirror guard: the mirror copies a
  day only after the prune. No kind can leave sooner without changing when the
  mirror copies, which writers and the workflow order decide; not changed here.
* **`mv_forecast_convergence_all`, 45 -> 30 days**: the Predictive page's
  "Actual against predicted" panel reads every settled lead-1 row of the
  selected cities up to 1,000 and computes its error, bias and within-a-bucket
  figures over all of them; the funnel reads one city's newest 1,000. For a
  selection with fewer than 1,000 rows in the window, days 31-45 are on the page
  now and a 30-day view would drop them. How many rows each selection has is
  not measured, so 30 is not shown to serve every reader. `derived_forecast_latest`
  keeps its 46 days.

Sizes (21 Dec storage receipt, whole tables with indexes): `book_snapshots`
51.2 MiB before that night's prune, `derived_capacity` 5.8 MiB. What this frees
is not measured; it will be read from the storage receipts after the first
nights it runs.
### Daily rewrite rounds, 22 to 26 Dec (21 Dec 2026)
Hassan, 21 Dec: "we only ve 7 days left". Round A of `20261219110000` took the database from 1,360.8 MiB (20 Dec 02:36 UTC) to 994.7 MiB (21 Dec 02:36 UTC), both storage receipts; its rounds B and C run only on 24 and 27 Dec, over the tables listed when it applied. `20261227115000_daily_rewrite_rounds.sql` adds rounds on 22, 23, 25 and 26 Dec. At 04:40 UTC a one-off job calls `arbdesk_private.schedule_rewrite_round`, which reads the tables of 1 MiB or more in `public` and `arbdesk_private` then (and `cron.job_run_details`, 22.8 MiB on 21 Dec and never rewritten, only when the job's role owns it) and schedules one `VACUUM (FULL, ANALYZE)` per table from 04:50, three minutes apart and never in minutes 30-49, then a `storage_pressure()` receipt in `ingest_log` (`rewrite_rounds`). Every job is named `ad4_rewrite_dec_...`, so the 27 Dec 23:50 UTC cleanup removes them. A day already past or within the hour is skipped. It deletes no row and changes no value. Space freed: not measured until each round's receipt and the next nightly receipt.

### Two more append-only tables' bulky jsonb to the archive; market rules keep 16 days (27 Dec 2026)

Part of moving all history out of Supabase before 28 Dec (Hassan, 15 Dec:
"Supabase keeps recent data only, full history in the private archive, the
platform reads history from the archive"; 18 Dec: all history out of Supabase
before 28 Dec). `sql/ad4_more_payload_strips.sql` (migration
`20261227180000`), stacked on the payload strips of 26 Dec. Every row stays.

**Sizes.** Not measured: no live database was read for this change.
`more_payload_receipt()` reads what `weather_resolution_evidence` and
`prediction_checkpoints` hold and what each dataset may take, and the
migration logs it once (`ingest_log`, job `more_payload_receipt`).

**The guard.** Both tables carry `arbdesk_private.immutable_record()`. The
strip exemption added on 26 Dec is used unchanged: each prune names its table
in the transaction-local `arbdesk.stripping` around its own update, after
every refusal, and gives it back (`tests/test_archive_exemption.py` now lists
the two new claims). Neither table has another trigger on UPDATE.

**What moves** (each part as Postgres's own text with its sha256 and the
whole column's; `archived_more_payload_parts`, append-only and service role
only, keeps per row the keys or none for a whole column, the row's date, both
sha256s and the length; `column || part::jsonb` is the column as it was, which
each prune checks by sha256 before it commits):

| dataset | table and column | offered | keep / floor |
|---|---|---|---|
| `evidence_raw_payloads` | `weather_resolution_evidence.raw_payload` to `'{}'` | dated before the UTC date 15 days ago, the city-day's newest evidence verified and captured before today's UTC midnight, no temperature call on the city-day | 16 / 15 days |
| `checkpoint_context_payloads` | `prediction_checkpoints.predictive_context` minus `early_forecast_audit`, `ensemble_early`, `forecast_input` | decided before yesterday's UTC midnight, never the first call of its slot without an `original_side_calls` row | 1 / 1 day (whole UTC days) |

Both are `mirror_first` (the mirror appends the tables by `captured_at` and
`decided_at`) and each prune refuses a row the mirror may not have. The
contexts prune runs before `checkpoint_rows` (`PRUNE_BEFORE`), whose prune
of a week-old call would otherwise move its count; `checkpoint_rows` itself is
unchanged, and its file of a stripped call holds the row without the three
keys (they are in this dataset's file and the mirror).

**Who reads `raw_payload`**, one by one (file and line in the SQL header):
`weather_evidence_review` (review, dispute) and `weather_evidence_recovery`
read a stored reply, and no script, tool or workflow calls them (a test pins
that); `weather_outcomes` reads 14 days of evidence without the column and
skips a verified city-day; `temperature_export` returns whole evidence rows of
every city-day a temperature call is on, which `temperature_points` reads, so
the view never offers such a city-day and those rows keep the column;
`v_verified_weather_outcomes` returns twelve columns without it. A manual
dispute of a reply older than 15 days would read it from the archive or the
mirror, not the database.

**Who reads the three context keys:** the tick writes them on the call it
freezes; `ensemble_early.capture`, the Day Max desk (calls frozen within 90
minutes), the forward trials (5 minutes) and `publish_day_max_prediction` read
fresh calls; `original_side_source` reads `forecast_input` of a first call it
rebuilds from the live row, so an unregistered first call is never offered (a
registered call is read from its stored row, a later one raises first);
predictive validation reads 30 days of them through
`scripts/checkpoint_history.py`. That read now asks `archived_more_payload_parts`
which of the database's rows were stripped and puts exactly those keys back
from the mirror's copy of the same call, in jsonb's key order; the rest of the
context must equal the mirror's or the read refuses, as it does when the
mirror is not mounted or lacks the call. `tests/test_more_payload_strips.py`
proves the read after the strip equals the read before it, as values and as
JSON text with its key order, with and without the week's prune, and when the
strip commits between the rows and the record.

**Market rules keep 16 days.** `prune_market_rules` is restated with its floor
16 (was 30) and nothing else changed (a test compares the bodies); the
dataset keeps 16 (wanted and floor). Its one reader with a window is
`weather_outcomes` (14 days daily, and it skips a verified city-day before it
reads the rules; the view offers only those); the mirror copies a market 9
days after its date and the prune still refuses a younger one.

**Paper ledger payloads keep 7 days**, their floor (30 asked for before): no
reader reads the moved keys at any age, each desk's newest 100 are never
offered, and a plan's evidence is read only while it waits for approval,
which the view never offers. `paper_ledger_receipt()` still reports what is
archivable at 30 days; it was not restated.

Space freed: not measured. Nothing is deleted, so no reclaim is requested;
the files shrink when the tables are rewritten.

Not verified:

* How many rows each dataset offers, and how many first calls are
  unregistered (those keep their context): not measured.
* A manual `weather_evidence_review` or recovery of a city-day older than 15
  days, finalized, would find `raw_payload` empty and refuse; it would need
  the archive's or the mirror's copy.
* `checkpoint_history` asks the record for every stripped call from the
  read's first date; how long that read takes on the live record is not
  measured.

### The calibration refresh no longer runs past 120 s (21 Dec 2026)

`pipeline_daily` failed on 20 and 21 Dec (it passed 15-19 Dec): the capacity
step's call to `refresh_calibration_adjustment()` passed the 120 s read
timeout, so `derived_calibration_adjustment` stayed at its 19 Dec values. The
first failure was the first run after `settlement_history` went live (19 Dec
16:40 UTC). The live plan of the function's read (EXPLAIN, 21 Dec 10:45 UTC)
estimates one confirmed band, from the 4,904-row ledger and 55,189 tallies, and
so puts the whole `v_venue_market_resolution` aggregate (cost 539,490, a
lateral over 66,230 bands) inside a nested loop with no Materialize, re-run for
every fact row. Migration `20261227110000` sets `enable_nestloop = off` on that
one function (and `sql/ad4_45` carries the same setting): it changes the plan,
not the answer, and no view or other reader. Checked in PGlite: the setting is
off inside the function, on outside, and the migration re-runs. Not measured
live yet: the run time with the setting, and the next `pipeline_daily` run.

### Band prices: a banked band's marks frozen, its other rows to the archive (26 Dec 2026)

Part of moving all history out of Supabase before 28 Dec (Hassan, 18 Dec).
`band_probabilities` was 46.7 MiB on the 21 Dec storage receipt.
`v_prunable_band_probabilities` never offered, for any band, its newest row,
its newest before the local day, its newest by 18:00 local on the eve, the
row `fact_band_outcome.priced_at` names, the rows at its city-day's newest
published instant, or a row an edge cites; those stayed for ever (the 21 Dec
books/edges migration left the table alone for this reason).
`sql/ad4_band_price_marks.sql` (migration `20261227150000`).

**The readers, one by one** (file and line in the SQL file's header):

| row | reader | what it takes |
|---|---|---|
| newest | `v_latest_prob` (every column), `v_prediction_ladder_bands`, the readiness views, `databank.py` (unbanked bands), `calc_recommendation`, `build_morning_brief` | **stays in the table**: a mark of every column is the row itself |
| newest before the local day | `v_calibration_evidence` -> `calibration.py`; `v_city_hit_history_live` -> `mv_city_hit_history` -> `v_city_hit_history`, `v_prediction_hindsight` | raw and calibrated prob, forecast_max_c, sigma_c, confidence, regime_label, centre_c, computed_at |
| newest by 18:00 local on the eve | `v_hit_ladders` -> `hit_tournament.py` | coalesce(calibrated, raw) |
| every row at `priced_at` | `v_probability_reliability` -> the opportunities page (anon) | raw_prob of each row (a join: two rows at one instant count twice) |
| the city-day's newest published instant | `v_trajectory_evidence` -> `trajectory.py` | forecast_max_c - coalesce(bias_applied_c, 0) and forecast_sigma_c of any row there |

Every other reader takes the pricing being made now, the last 36 hours, or
reads the archive below the prune's cut (`station_width_score.py`).

**What changes.** `derived_band_price_marks` (one row per banked band, frozen
once its local day began more than six hours ago) and `derived_city_day_price`
(one row per city and market date two days past whose rows at the newest
published instant all agree on centre and width) are append-only, never
pruned, mirrored the night after they are frozen. `freeze_band_price_marks()`
writes them; `prune_band_probabilities` calls it inside its own transaction
after the lock and the count and before the delete, and rolls everything back
if a due band or city-day is left without its mark. The archive also calls it
once before the export (`freeze_rpc`, `scripts/archive_observations.py`), so
the prune has little left to copy; a failure there only leaves it to the prune.
The view offers what it offered, plus, for a due band, its pre-day, eve and
priced rows, and for a due city-day, its published ladder. "Due" does not read
the marks tables, so the export and the prune count the same rows. The five
readers take a band's mark by `band_id` (at the cutoff that held when it was
frozen) and the table for anything not frozen; each keeps its columns and its
options. A cutoff comes from today's `cities.timezone`, which can be set or
corrected later (`sql/ad4_55_city_coordinates.sql` once set Hong Kong's after
it was NULL): a reader matched on the cutoff would then fall back to rows the
prune took. A band is due only where its city has a timezone (`v_hit_ladders`
reads a NULL one as no cutoff). Supabase's default privileges give
`service_role` every privilege on a new table and the immutable triggers do not
stop an insert, so both marks tables are select-only for every role,
`service_role` included; only the SECURITY DEFINER freeze writes them. Each
superseded reader body in `sql/ad4_75`, `sql/ad4_86` and `sql/ad4_88` carries a
note to re-run `sql/ad4_band_price_marks.sql` after it.

**Proof.** `tests/database/band-price-marks.cjs`: on a fixture with banked and
unbanked bands, three cities (one with no timezone), six city-days, a
city-day priced by two markets whose published rows disagree, ties in
computed_at at the eve, the pre-day row, `priced_at` and the published instant,
an edge-cited row and a band banked late, each new reader returns exactly the
old view's rows (EXCEPT ALL both ways) before any freeze, once the marks are
frozen with nothing deleted, after the prune (against the old view's rows read
just before it) and after the late band's prune, whose marks the prune froze in
its own transaction; the old views, reading the table, differ after the prune, so the check
has teeth. After the prune London's timezone is changed: every reader still
returns the frozen history (all columns but the cutoff ones it computes), the
old views do not, and a second freeze rewrites nothing; matching the mark on
the cutoff again makes this fail. The city with no timezone is not frozen until
one is set, then is frozen at it by `service_role` through the freeze, and
reads as the old view does; `service_role` cannot insert into either table. Mutating the migration (the eve's coalesce, the priced rows'
multiplicity, the tie order, the centre column, the agreement rule, the
newest rule) makes it fail. `tools/band_price_marks_proof.py` writes the same
proof as REPEATABLE READ SQL against the live database on temp copies; it has
been run only on the PGlite fixture (0 differences each way for all five), not
on the live database.

**Not changed, and why.**

* **The newest row of every band.** `v_latest_prob` is `bp.*` and
  `build_morning_brief` and `calc_recommendation` read it for any band, so a
  mark would be a full copy of the row; it stays where it is.
* **A city-day whose newest published rows disagree.** `v_trajectory_evidence`
  takes any one of them (no tie-break), so there is no exact answer to freeze;
  those rows stay and the reader behaves as before.
* **A band not banked.** Its pre-day and eve rows stay until
  `fact_band_outcome` holds it.
* **A band of a city with no timezone.** Its pre-day and eve rows stay until
  the timezone is set.
* `keep_days` stays 3.

Space freed: not measured. Rows offered on the first night: not measured
(the dry run's `would_delete` and `marks_to_freeze` say).

### Receipts, the paper desk's venue details and the paired records leave sooner (25 Dec 2026)
Hassan, 25 Dec: "Yes move them, get it under 500 by 31 Dec".

- `payload_receipts` and `guarded_payload_receipts` (new archive datasets) move `archived_payload_parts` (13.3 MiB) and
  `archived_guarded_payload_parts` (3.2 MiB) out once a receipt is a whole UTC day old. The archived payload files
  already hold the same sha256s; `archived_more_payload_parts` stays because `scripts/checkpoint_history.py` reads it.
- `paper_order_payloads` and `paper_activity_payloads` no longer hold back a desk's newest 100 rows: the page never
  shows the keys that move. Plans keep the rule, because the page prints their evidence. Day Max orders stay whole.
- Settled paired YES/NO records are sealed by day (at least 9 days old) instead of by whole ISO week; every other
  sealing and retirement check is unchanged. `sealed_before` records the day bound.
- Sizes are from the live size query of 25 Dec. What each step frees is not measured until the archive run of 26 Dec.

### All-City NO books its position the evening before (25 Dec 2026)
Hassan, 25 Dec: the late 25 Dec Tokyo position "must be treated as a retrospective simulation ... This is a discrepancy
we need to fix".

- The entry is booked in the hour its first city qualifies; prices are captured straight after the checkpoints.
- Positions booked after the city's own day began are marked and counted apart; stored rows are unchanged.
- Details: `docs/ALL_CITY_NO.md`, "Booked before the day". First live booking under it: not yet seen.

### The weak picks read today's price (25 Dec 2026)
Hassan, 25 Dec: "Apply smarter where necessary".

- All-City NO's main pick is unchanged. Its second and third picks and FreezeLedger's daily, secondary and tertiary
  picks use `market-bar-v1` from trade date 27 Dec.
- Replay on 23 settled dates: 2nd and 3rd 17 of 46 before, 34 of 43 with it; the daily pick 7 of 23 before, 20 of 23 with
  it. Profit is not proven: both ranges include zero. Details: `docs/ALL_CITY_NO.md`.
- First live picks under it: not yet seen.

### The two trade pages retry a failed read (25 Dec 2026)
`/api/all-city-no` failed on the first read after a quiet spell twice on 25 Dec (11:48Z and 18:45Z), then answered; 36
reads straight after all worked. The database's message was dropped, so the cause is **not known**. Both pages now
retry once and log that message (`web/lib/readAgain.ts`). A second failure is still an error, with nothing substituted.

### Smaller files without removing a row (25 Dec 2026)
Hassan, 25 Dec: the migration "needs to be done before dec 28 so keep moving". Live size that evening: 619.1 MiB; the
last rewrite round's receipt read 589.2 (25 Dec 10:27Z). The free plan's 500 MB is about 477 MiB.

- `sql/ad4_shrink_without_removing.sql` (migration `20261231080000`): the settlement tallies drop their second copy of the
  condition id, `bands`' token index becomes a hash, two unused indexes go, the validation table is vacuumed after each
  run, and `pg_catalog` (35.5 MiB, in no earlier round) is rewritten twice.
- The migration compares the three settlement views before and after, both ways, and rolls back on one row.
- Space freed: not measured until the rewrite receipts of 26 Dec.

## The last price of a long-settled band leaves (26 Dec 2026)

`sql/ad4_old_prices_leave.sql` (migration `20261231100000`). `v_prunable_band_probabilities`
never offered a band's newest row, so 36,562 of 61,301 `band_probabilities` rows
(24 Dec) were of markets more than 30 days old. A market dated more than 35 days
ago whose band `fact_band_outcome` holds may now let them go; an unbanked band, a
price an edge cites and a published ladder without a mark stay. The archive
dataset (`probabilities`), its count check and its floor are unchanged. Rows
and bytes freed: not measured until the archive run of 27 Dec 02:36 UTC.

**Settled paired YES/NO records leave from 5 days old instead of 9**
(`20261231110000_original_sides_seal_from_four_days.sql`; `SEAL_WAIT_DAYS` 4,
`SEAL_PARTS_PER_RUN` 4). Nothing is collected less. A call still needs a
verified venue payout more than a day old, terminal and paid orders, and a
retirement at least 12 hours after its part was registered. The daily
re-check of days 5 to 7 stops for observation-only calls both venues had
resolved. Space freed: not measured yet.

**The 30-day views and the two stopped learners.** `scripts/calibration.py` reads
`v_calibration_evidence` and `scripts/hit_tournament.py` asks `v_hit_ladders` for
120 days; both views return 31 days since #633. Both steps have been switched
off in `pipeline_daily.yml` since the WXPredict build (`if: false`), so no price
was affected. Before either is turned back on it must read the older marks
from the archive (`data/archive/band_price_marks`, 49,236 rows, 15 Apr to
20 Nov), as `scripts/forecast_history.py` does for forecasts.

Measured 26 Dec: 574.4 MiB at 06:10 UTC, 549.0 at 06:29, 547.7 at about 08:05
(the free plan's 500 MB is about 477 MiB). The archive run of 26 Dec 02:36 UTC
(run 51884870258) finished with every prune's count matching its verified file,
`payload_receipts` 43,608, `guarded_payload_receipts` 10,248,
`paper_order_payloads` 555 and `paper_activity_payloads` 240 among them.

## Every city gets a day-ahead call, and PolyTherm's daily calls are on Predictive (26 Dec 2026)

- **32 of 47 cities.** City accuracy opened on Day ahead, where 15 Asia-Pacific cities have had no call on any date from 12 Nov to 25 Dec (counted in the private archive's `fact_checkpoint_outcome`). That call is made at 09:00 city time the day before, 01:00 UTC or earlier for them, and P0.2 first stored the market at 04:20 UTC. Evening before had 47 of 47 on every settled date 17 to 23 Dec.
- `n8n/P0.2_market_discovery.template.json`: from the 15:00 UTC runs on, discovery also asks for the day after tomorrow for cities whose 09:00 comes before the morning run. Polymarket listed 27 Dec at 05:12 UTC on 25 Dec. The live n8n workflow needs the same change; it was not changed by this PR. No missed call is written afterwards.
- Predictive opens on Evening before, and City accuracy names the cities with no call and why.
- **PolyTherm stuck at 3 Dec.** The panel read a file exported from an outside runner whose last scheduled call was for 3 Dec. The model ArbDesk4 runs itself (`ad4-ptw-d1eve-v1`, since 20 Dec) was scored but only shown inside FreezeLedger. `/api/polytherm-daily` and `PolythermDaily` now show its calls, winners and reasons for no call, beside ArbDesk4 and the market favourite on the same city-days. The old runner's record stays under History.

### Old plan quotes and job-log details leave sooner; labels prune first (26 Dec 2026)

- **First run after #641** (archive run 51922325803, 26 Dec 08:32 to 08:50 UTC, started by hand).
  `probabilities` 36,562 rows and `focus_polls` 34,783 rows archived and deleted, counts equal.
  Paired YES/NO records: three more parts sealed (500, 81 and 47 calls); they can retire from the
  27 Dec 02:36 UTC run. The database read 542.1 MiB at its start; the space comes back at the rewrites.
- **It ended red on one dataset.** `model_labels` exported 14,733 rows, then the `probabilities`
  prune freed 203 more labels, and its prune refused (14,936). No label was deleted. Every such night
  would have refused, so `model_labels` now prunes before everything else (`PRUNE_FIRST`). The next
  run re-queues the committed file and exports only the rest (`resume_stranded_by_key`).
- `sql/ad4_old_details_leave_sooner.sql` (migration `20261231120000`): a finished paper plan's
  quotes and signal leave at 7 days whatever its rank in its desk (the 100-newest rule kept every
  plan; the desk page now says where they went), and `ingest_log.detail` leaves at 3 days, not 7
  (the clock's own rows stay 8 days for `v_run_arrivals`). No row is deleted. Live before:
  `paper_trade_plans` 6.6 MiB, 4.06 of it out of line; `ingest_log` 13.1 MiB, 5.57 out of line.
  Space freed: not measured yet.

### Old model labels and the station-poll log leave (26 Dec 2026)
Hassan, 25 Dec: "it needs to be done before dec 28 so keep moving".

- The migration above ran live on 26 Dec. Database size: 574.4 MiB at 06:10Z before it, 549.0 at 06:29Z (receipt `cat1`).
  The last-round receipts read 589.2 (25 Dec) and 631.4 (24 Dec). Largest parts: `pg_catalog` 35.5 to 23.5 MiB,
  `bands` 36.1 to 31.6, the tallies 15.0 to 11.0.
- `model_labels` (new archive dataset): `forecast` rows of `model_versions` older than 7 days that no price, trade or
  score names. What names a version is read from the live foreign keys and version columns when the migration runs.
- `focus_polls` (new archive dataset): `focus_obs_polls` older than 2 days. The reports themselves stay. The study is
  set to manual on its own switch; set `P2.11_focus_obs` to auto to resume it.
- Sizes before: 7.1 and 5.6 MiB. Space freed: not measured until the archive run and rewrites of 27 Dec.

## PolyTherm makes a call for every city (26 Dec 2026)

Outside the plan, at Hassan's request (26 Dec: "fix polyterm skipping cities, it should cover all 47").

- **Measured cause 1, unanswered requests.** From the archived receipts of 20 to 25 Dec: 156 of 474 forecast requests to Open-Meteo's single-runs API were never answered. Of all 5,439 answered requests, half took 0.15 s and 99% under 4.6 s. `infer` waited 25 s for each and started nothing after 45 s, so two hangs used up the hour and the city had no forecast.
- **Measured cause 2, Lucknow.** Its clock is UTC+5:30. The engine looked for weather stamped 18:30Z and the API stamps whole hours only, so all 43 of Lucknow's saved inputs were refused.
- **Fix:**
  - A request is given 6 s and asked again, up to 3 times, before an older cycle is asked. Nothing starts after 45 s, as before, so the step now ends sooner and cannot age the quotes All-City NO reads after it.
  - `ptw_run.py ahead` (each tick, after All-City NO) saves the cycles of the cities freezing in the next 190 minutes as purpose `forecast_ahead` (`20270101090000_ptw_cycles_before_the_freeze.sql`). `infer` uses them only when its own request lacks a family. `captured_at` and the forecast's `input_id` say which was used.
  - The engine's local day is the whole UTC hours inside it (private archive; new manifest pin). Zones on the hour are unchanged.
  - The catch-up refills training days whose freeze missed a family, and asks Lucknow's days again. Training takes a complete input before an incomplete one.
- Past missed calls stay missed: a freeze is never backdated.
- **Not verified yet:** coverage on the next scheduled runs.

### 29 Dec, evening: freed space comes back every day (`sql/ad4_daily_compaction.sql`)

- Archive run 52525787697 (dispatched 12:59 UTC on `b2d4f421`): `original_side_evidence` and sealing succeeded (the fix of
  PR 650) and `hit_forecasts` removed 14,972 rows (PR 651). It ended red: `ladders`, `observations`, `research`,
  `resolution` and `scheduler_runs` refused to overwrite a file an earlier run had written for the same dates. Nothing was
  lost; those five were not pruned. Their file names now carry the content, as the other datasets' do.
- `plan_daily_compaction()` runs at 05:20 UTC (first at 20:52 on 29 Dec), rewrites each table with 1 MiB or more of
  empty space, and logs every rewrite that failed. `derived_city_prediction_validation` was 24.2 MiB with 11.1 MiB of rows
  after the round of 29 Dec; why is not known until the first receipt.
- `more_payload_receipts` (new dataset) moves the receipts nothing reads. `forecast_latest` keeps 31 days (46), because the
  forecast-against-actual history keeps 30 (Hassan, 24 Dec). What these free is not measured until they have run.

### 29 Dec, night: a shorter job log and smaller indexes (`sql/ad4_shorter_log_smaller_indexes.sql`)

- `ingest_log` keeps 9 days instead of 16; the page-refresh rows `v_outcome_pipeline` reads keep 16. Measured before: 11.5 MiB.
- `uq_bands_condition` (6.15 MiB) becomes a hash constraint that refuses the same duplicates. Two indexes nothing needs go
  (1.0 and 0.9 MiB). Sizes are from `pg_stat_user_indexes` on 29 Dec; what is saved is not measured until it has run.
- Database size at 19:02 UTC on 29 Dec, before any of this evening's cuts ran: 528.7 MiB. The free plan's limit is 500 MB (477 MiB).
- Archive run 52591895948 (19:02 UTC, on `bdb173fb`): the five datasets went through; `books`, `book_evidence`, `decisions` and `edges`
  met the same refusal. Every dataset's file name now carries its content. `weather_history.archive_files` skipped such a
  name without a word, so 26 Dec's 1,430 archived observations were unread from 19:17 until this merged; it now reads both
  forms and refuses a name without dates. A day exported twice counts once in every reader.
- **Paired YES/NO prices are recorded at the evening call only** (Hassan, 29 Dec: "Yes evening only, keep going until its under 477"). A call is registered
  and quoted when it is `d1_eve`, or when a running original-side desk has a slot on it. All-City NO reads only `d1_eve`; FreezeLedger
  captures its own books. Every other call keeps its prediction and reaches the private archive as a source part before the checkpoint
  prune. Given up: new direct quote pairs at the other times of day. `sql/ad4_paired_prices_evening_only.sql` = `20270107090000`.
- **"Was it right?" stores 30 days, and old market rule texts leave through the archive.** `mv_prediction_hindsight` was 7.1 MiB for
  every call since 24 Sep; the stored copy now follows `v_prediction_hindsight_live` for 30 days, and that view still answers for every
  day. The Seasonal Focus comparison is hidden once its window opens before those 30 days: a part of a window is not the comparison.
  `market_rule_receipts` (6.9 MiB, 2,304 texts) becomes an archive dataset at 14 days; a receipt a saved call still reaches stays. Two
  part indexes go (2.6 MiB). Sizes read on 29 Dec, 21:38 UTC; what is saved is not measured until it has run.
- **The rule texts and price ladders of retired private calls leave too** (`sql/ad4_original_side_texts_archive.sql` = `20270108100000`).
  They stayed behind when their calls moved to the archive: 1,855 and 1,873 rows, 9.9 MiB with the texts live calls still name. The
  nightly archive reads itself back at the pushed commit and hands over each text's hash; the database checks it, keeps the key and
  hash, and refuses any text a live call names. The archive's membership and hashes are the same before and after.
- **The other calls' bulky context still leaves after a day** (`sql/ad4_call_contexts_leave_in_two_days.sql` = `20270108110000`).
  Found while looking for the next cut: the context strip offered only calls the private record holds, and since the evening-only rule
  that is one call in eight. An unregistered first call is now frozen in its private source part two days after its date instead of
  eight, and the strip offers a call in a registered part. Row, guards and restore check unchanged.

**30 Dec: the city accuracy reports store only what is read.** `derived_city_prediction_validation` was 21.6 MiB with about 11 MiB of current rows (30 Dec): its 1,128 reports are replaced several times a day (870 at 08:36 UTC). `predictive_validation.stored_fields` leaves out what no page, `predictive_primary` or `predictive_regression_audit` reads: metrics inside the reviewed-peak split, receipt duplicates in the recent captures, unread daily fields. Scores and every shown field are unchanged; the original calls are untouched. A synthetic noon report fell from 24.8 KB to 14.8 KB of JSON; the live saving is not measured until the next run.

**30 Dec: freed space goes back three times a day** (`sql/ad4_compaction_three_times_a_day.sql` = `20270108120000`). The first run with the rule texts took 2,648 private texts and 1,651 market receipts out (verified at the pushed commit), and the file still read 508.6 MiB at noon because only a rewrite returns the space. The same plan now also runs at 03:10, between the archive and the daily pipeline, and at 15:50 UTC. The saving is not measured until it has run.

**30 Dec: the Day Max orders' unread snapshots leave too** (`sql/ad4_day_max_snapshots_leave.sql` = `20270108130000`). 192 paper orders from 30 Oct to 10 Nov held 6.0 MB of the table's JSON text (29 Dec mirror file) in three keys no reader reads; `paper_order_payloads` had skipped them because the Day Max guard refuses a context change. The guard now lets exactly those keys go during that prune and refuses everything else as before. Every order row stays. The space it frees in Postgres is not measured yet.

**30 Dec: no two picks oppose each other, and the daily pick goes back** (`one-side-v1`, from trade date 1 Jan). The night pick took Manila YES 33°C while All-City NO held the NO. FreezeLedger and the night pick now give way to All-City NO, which is unchanged; the daily pick is `market-bar-v1` again and the secondary and tertiary stay on `model-market-agree-v1`. Replay and limits: `docs/FREEZE_LEDGER.md`. Not checked on a live run yet.

**31 Dec: SmartPicks, the one daily method, in shadow** (`one-method-v1`, `20270108140000`, from trade date 1 Jan). A list of its own on the FreezeLedger page, YES or NO, from our model's correction to the market's price, learning each settled date once. Up to ten a date, strong and extra marked. Replay of the live code: strong 104 of 139 won, +3.6¢ a share (90% -2.4¢ to +9.5¢); extras 107 of 145, -1.5¢. The page now has a sub-tab for each list. Details and limits: `docs/FREEZE_LEDGER.md`. Not checked on a live run yet.

**31 Dec: freed space goes back six times a day** (`sql/ad4_compaction_six_times_a_day.sql` = `20270108150000`). The night peaked at 509.7 MiB (03:10 receipt) with 53 MiB of it empty space, and stood at 447.6 MiB at 08:20 after the clean-ups. The same plan now also runs at 00:50, 09:50 and 21:50 UTC. No row changes. Whether a whole day stays under 477 MiB is not measured yet: the receipts of 31 Dec 09:50 to 1 Jan 09:50 will say.

**31 Dec: the jobs count what Supabase sends them.** The free plan also caps egress. The API log cannot say how much is used (24 h: 28,458 requests, no response sizes). `scripts/common.py` now adds up the compressed bytes each process receives and prints one `[supabase-received]` line when it ends; `tools/supabase_received.py` totals them per workflow from the job logs. It does not see what the site or n8n read. Egress is not measured yet: the first live run (31 Dec 09:36Z) counted bodies sent in chunks as 0, so it is corrected the same day and the first full day ends 1 Jan. It matters before any downgrade: egress over quota is what stopped the platform on 19 Nov.

**31 Dec: the first real egress figure, and the first cut.** The 10:36Z tick received 7.3 MB (883 requests), 5.27 GB in 30 days at that hour's rate, against the free plan's 5 GB, before any nightly job. 5.2 MB of it was three reads of the fitted-weather step: the catch-up read a month of inputs with their request receipts every hour even with nothing missing, and training read receipts and token ids it does not use. They now ask only for the columns they use (`scripts/ptw/store.py`); training rows and labels are identical in test. The saving is not measured yet.
