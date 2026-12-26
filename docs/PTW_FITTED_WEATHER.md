# PolyTherm fitted weather inside ArbDesk4 (`ad4-ptw-d1eve-v1`)

Hassan, 19 Dec: rebuild PolyTherm's fitted weather model inside ArbDesk4 with
its runners and automation, and record its predictions against settlement.
This covers the model, its runner, its record and its accuracy against
settlement. The FreezeLedger daily YES/NO picks that use it come later.

## What it is

The model is PolyTherm's `polytherm-weather-v1.1-station-weights`, source pin
`296ee12e130a413f9b80a32375c24ab7de18cb59`, ported unchanged in behaviour:

- A pooled, regularised Gaussian over the ECMWF IFS, GFS and ICON local-day
  maxima, plus 11 IFS physical features and a per-city offset.
- σ = exp(g0) + exp(g1)·spread across the three families.
- A family-weight calibration per station once it has 7 rows.
- Fitted by L-BFGS-B, `maxiter` 450.
- It refuses to fit on fewer than 60 rows or fewer than 7 dates.
- An integer bucket k covers [k−0.5, k+0.5) in the contract's unit; °F
  boundaries are converted with (F−32)/1.8.
- The fitted pick is the modal bucket. The raw 0.8 pick is kept alongside it
  as a comparator.
- When a family's cycle is missing, the subset model
  (`available-sources-temperature-only`) is used and labelled as such.

What changes from PolyTherm is **when** it runs. PolyTherm issued around
21:35-22:00 UTC, which is after the 18:00-local freeze for most cities, so it
could not be compared at `d1_eve` (archive `data/polytherm`, 24 Nov - 5 Dec).
Here it forecasts at each city's own `d1_eve` freeze (18:00 local on D−1, the
same clock as `scripts/tick.py`). It uses the cycles available at that moment:

| Family | Cycles of D−1, newest first |
|---|---|
| IFS | 12Z, 06Z, 00Z |
| GFS | 06Z, 00Z |
| ICON | 12Z, 06Z, 00Z |

It never reads a price, a quote or a market favourite.

## Where the code is

- **The engine** is in the private repository `Arbdesk4-archive-001`, under
  `engines/polytherm_weather/`: the `ptw_engine` package, its tests and
  `MANIFEST.json`. It is private because `docs/polytherm-predictive.md` keeps
  PolyTherm's engine source, fitted coefficients and forecasts out of this
  public repository.
- **The engine gate** is `scripts/ptw/engine.py`. It loads the engine only
  if the mounted `MANIFEST.json` hashes to `MANIFEST_SHA256` and every file
  matches its listed hash. There may be no extra or missing file.
  Otherwise every command refuses and says why.
- **The runner** is public: `scripts/ptw/`. It holds the contract ladder
  (`contract.py`), the cycle fetch with a receipt for every attempt
  (`cycles.py`), the freeze, training, fit and forecast rules (`runner.py`)
  and storage (`store.py`). The command line is `scripts/ptw_run.py`.
- **The record** is `supabase/migrations/20261224100000_ptw_fitted_weather.sql`:
  - `ptw_inputs`: the cycles used, the per-family maxima, the features and
    the packet hashes.
  - `ptw_fits`: the fitted state, its training keys, its cutoff and the latest
    label time.
  - `ptw_forecasts`: the full ladder keyed by `band_id`, the pick, the raw 0.8
    comparator, μ and σ, or the reason there is no forecast.

  All three are append-only: no update, delete or truncate. They are readable
  by the service role only. A forecast row is refused unless it is written
  inside the city's own 75-minute `d1_eve` window, before the target local day
  starts, with a cutoff that is neither backdated nor in the future, and from
  a fit older than the forecast.

## Rules that keep it honest

- **Training labels** are verified venue winners only: `v_venue_market_resolution`
  confirmed with one winning band, and the ladder must parse and agree with
  its stored bounds. A label counts as available from the later of
  `markets.resolution_verified_at` and the venue's latest verdict time. A fit
  uses only labels available before its cutoff, from target dates D−32 to D−2.
- **Inputs:** a forward input (`available-at-freeze`) beats a backfilled one
  (`polytherm-d1-latest`) for the same city-day. Backfilled inputs are for
  training only and can never become a forecast.
- **Ladder:** a ladder that does not parse is refused rather than guessed,
  including the archived legacy rows "<29°F" and "16°F or lower" stored with
  the wrong bound. So is a ladder with a gap, an overlap, a missing tail or
  mixed units. Both Fahrenheit forms parse: "52-53°F" and "52°F to 53°F".
- **Wake timing:** a late wake does not write the evening row. Nothing moves
  the freeze, and nothing is backdated.

## Accuracy, defined

A forecast is scored once the venue confirms its market: `ptw_score()` writes
one immutable row to `ptw_scores` per made forecast
(`supabase/migrations/20261224110000_ptw_accuracy.sql`). Only a confirmed
winner in `v_venue_market_resolution` counts. A disputed or unconfirmed market
is not scored, and a blocked forecast is never scored. It is counted under
coverage instead.

It is scored exactly as `fact_checkpoint_outcome` scores ArbDesk4's own calls,
so the numbers are comparable:

| Measure | Definition |
|---|---|
| Hit | The fitted pick is the winning bucket. The headline is the hit rate with its 95% Wilson interval. |
| Within one bucket | The winner is the pick or a bucket next to it. Counted only when the winner is on the frozen ladder. |
| Bucket distance | How many buckets lie between the pick and the winner. |
| Probability on the winner | The probability the ladder put on the bucket that won. |
| Log loss | −ln of the probability on the winner, floored at 1e-6. |
| Brier | Σ(p − outcome)² over the ladder, plus 1 when the winner is off the ladder. |
| Uniform baseline | Brier and log loss of an equal guess over the same ladder. |
| Raw 0.8 | PolyTherm's raw 0.8 pick, scored as its own hit. |
| ArbDesk4 `d1_eve` and the market favourite | Copied from the first `d1_eve` row in `fact_checkpoint_outcome` for the same city-day. A forecast waits up to three days after settlement for that row, then is scored without it. Both are compared only on the days they share with the PTW forecast. |

`v_ptw_accuracy` reports these over three windows (7 days, 30 days, all time).
Each window is split four ways: all, by city, by unit and by model.

`v_ptw_reliability` puts every bucket of every scored ladder into a
forecast-probability decile and compares the mean forecast with how often
those buckets won.

`v_ptw_coverage` counts, per window:
- the city-days of active cities that had a market;
- how many forecasts were made, blocked (with reasons) or never written;
- how many were scored, and how many are waiting for settlement.

All three views are service-only.

## Run commands

```bash
export AD4_PTW_ENGINE_ROOT=/path/to/Arbdesk4-archive-001/engines/polytherm_weather
PYTHONPATH=scripts python scripts/ptw_run.py fit --dry-run
```

```bash
PYTHONPATH=scripts python scripts/ptw_run.py infer --dry-run
```

```bash
PYTHONPATH=scripts python scripts/ptw_run.py backfill --first 2026-11-17 --last 2026-12-17 --dry-run
```

- `fit` trains for tomorrow's target. Pass `--target` to name another
  target date. A fitted state is final for its target. A refusal is tried
  again on a later run, as the next `attempt`, only when more usable training
  rows exist than it had, at most 24 attempts
  (`20261225090000_ptw_retry_after_refusal.sql`).
- `infer` freezes every city whose 18:00-local freeze fell in the last 75
  minutes.
  - Its three model families are asked side by side
    (`cycles.fetch_day_by_family`), each in the engine's own cycle order.
  - No request starts after 45 s (`INFER_BUDGET_S`). Each request is given 6 s,
    and one that goes unanswered is asked again, up to 3 times, before an
    older cycle is (26 Dec; before, 25 s each). A family still pending
    then gets one refused receipt, "out of time", and the city's row is saved
    incomplete with a blocked forecast. The miss is recorded, not lost.
  - The tick's backstop for this step goes from 100 s to 115 s, inside its 2-minute step timeout. The job's 20 minutes are unchanged.
  - On 20 Dec, at 12:38Z and 15:38Z, the families were asked one after
    another (up to 8 requests of up to 25 s). The step was killed at its 100 s
    backstop and saved nothing for that hour's freeze, which cannot be asked
    again later.
- `ahead` runs after All-City NO in each tick (26 Dec).
  - It saves the cycles already published for every city that freezes in the
    next 190 minutes, as purpose `forecast_ahead`, until one complete input is
    held.
  - `infer` uses that row only when its own request lacks a model family and
    the earlier row has more. The forecast's `input_id` names the row used.
- `backfill` fetches past days' cycles for training only.
- `catchup` is the bounded backfill the hourly tick runs before `fit`.
  - It takes at most `--days` (the tick passes 3) of the newest days in
    tomorrow's training window (D-32..D-2, cut to settled days) that still
    lack a row.
  - It fetches one station-day per call, `--workers` (the tick passes 6) at
    once.
  - It starts no request after `--budget` (35 s), and each request times out
    after 15 s.
  - A station-day is saved when it is fetched. One the budget cut is not
    saved, and the next run asks for it again.
  - A station-day the API answered but could not serve is saved incomplete and
    never asked for again.
  - One refused only for a transient reason (`cycles.transient`: a timeout, a
    connection error, HTTP 429 or 5xx, a request limit) is asked again as a new
    row with the next `attempt`, at most 4 attempts. Training takes a complete
    attempt over an incomplete one.
  - It prints its request count, its longest request and any refusals.

  The first version checked its budget only between whole days. On the 22:36Z
  tick of 19 Dec it ran past the step's 70 s backstop and saved nothing.

  The 23:36Z tick (run 50554564401) stopped cleanly at its budget, but saved
  nothing either:
  - It made 3 requests for one 10-station chunk of the 17 Dec run. Each took
    the full 15 s (45.52 s in all).
  - The run reported `refusals: {}`, because a failed request for more than
    one station was dropped. It is now a recorded refusal for each station in
    it, for forward fetches too.
  - The tick now asks for one station per request (`--chunk 1`), to measure
    whether a smaller request is answered in time.

  The 00:36Z tick of 20 Dec (run 50560182970) answered that:
  - It made 98 one-station requests. The longest took 4.95 s, and they took
    24.2 s in all.
  - It saved 31 station-days for 18 Dec, 30 of them complete. The budget
    stopped it at station 32 of 47, and the rest is left for the next run.
  - The fit for 21 Dec refused with 30 rows over 1 date. It needs 60 rows over
    7 dates.
  - At this pace, 7 full dates (329 rows) take about 11 hours, so the first
    fit should be the one for 22 Dec, at 00:36Z on 21 Dec. That assumes the API
    keeps serving older runs, which is not measured yet.

  The ticks from 01:36Z to 09:36Z on 20 Dec (from their logs) showed why it
  did not:
  - Finishing 17 Dec took 8 runs. Most runs made 3 to 9 requests, most of
    them taking the full 15 s (`ReadTimeout`).
  - The 07:36Z run was refused 144 times by Open-Meteo, "Daily API request
    limit exceeded", on the runner. Its 18 station-days were saved incomplete
    and, until this change, counted as done.
  - The fit for 21 Dec, refused at 00:36Z, was not tried again all day.

  So, since 20 Dec: station-days are asked in parallel, transient refusals are
  asked again, and a refused fit is retried when it has more rows.

  The 10:36Z tick of 20 Dec (run 50614177974, the first on #606, 6 workers):
  - 365 requests in 36.3 s, the longest 3.02 s. 87 station-days saved over
    17, 16 and 15 Dec, 74 of them complete; 18 earlier refusals asked again.
  - 81 requests were refused "Too many concurrent requests".
  - The fit for 21 Dec was retried as attempt 2: 156 rows over 4 dates,
    refused (it needs 7 dates).

  Two consequences, fixed the same day:
  - In the catch-up, a station whose cycle was refused for a transient reason
    is no longer offered the next, older cycle of that family. Falling back is
    for a run the API does not have; after a rate limit it trains on an older
    run than the collector would have used. That station-day stays incomplete
    and is asked again. A forward fetch (`infer`) is unchanged.
  - The tick asks 4 at a time instead of 6, and "too many" in a refusal is
    transient whatever its status.

  In the 10:36Z run, some of the complete station-days may have taken an
  older cycle after such a refusal. How many is not measured: this session
  cannot read the database. Each receipt records `fallback`, so they can be
  counted, and the rows are kept as they are.
- `score` runs `ptw_score()`. `accuracy` prints the three views. Neither needs
  the engine.
- Without `--dry-run` each command writes and logs to `ingest_log` as
  `ptw_<command>`.

Tests:

```bash
PYTHONPATH=scripts python -m pytest tests/test_ptw.py -q
```

```bash
node tests/database/ptw-fitted-weather.cjs
```

```bash
node tests/database/ptw-accuracy.cjs
```

```bash
node tests/database/ptw-retry.cjs
```

In CI, `tests/test_ptw.py` runs the runner against a public stand-in engine
(`tests/ptw_fake_engine.py`), which is not the PolyTherm model. With
`AD4_PTW_ENGINE_ROOT` set, its last test runs the real engine end to end.

## Verified (19 Dec)

- **Private engine tests:** 41 pass under Python 3.11 and 3.13, with numpy
  2.4.6 and scipy 1.17.1. They include PolyTherm's own station-weights test.
- **Parity against `2026-12-18-expected-weather.json`:**
  - The raw 0.8 pick matches on 12 of 12 cities.
  - Every published ladder equals the Gaussian interval mass of its μ and σ
    (largest residual 3.3e-16).
  - The modal bucket equals the published pick.
- **Public tests:** `tests/test_ptw.py` has 49 passing and 1 skipped without
  the engine, and 50 passing with it mounted.
- **Database contracts:** `tests/database/ptw-fitted-weather.cjs` and
  `ptw-accuracy.cjs` pass. The accuracy test checks the Brier, log loss,
  Wilson interval, within-one, reliability and coverage numbers against hand
  computation. The whole database suite passes with every migration applied.
- **Full Python suite:** under Python 3.11 (CI's version), 6,457 passed and 21
  were skipped.

## Not verified or blocked

- **Fitted μ and σ parity.** This cannot be reproduced without PolyTherm's
  training rows and raw packets (`full_model/raw`, `rerun/raw`), which the
  reference zip does not contain. Only the pick rule and the ladder rule are
  proven.
- **Historical cycles.** Whether Open-Meteo's single-runs API serves old D−1
  cycles for a backfill is not established. This container hit its daily
  request limit. One request for the 17 Dec 12Z run worked. The tick's
  `catchup` (19 Dec) asks for the newest missing days every hour, so whatever
  the API serves fills the window within hours. Whatever it does not serve is
  saved incomplete. Without a backfill, the model needs at least 7 forward
  days (60 rows over 7 dates) before its first fit.
- **Live database.** The migrations were applied on 19 Dec. No scheduled run
  has been checked against production yet.
- **Automation.** The runner is wired into the hourly tick (#600, 19 Dec):
  catch-up and fit, infer, and score. The engine is mounted from the archive's
  main branch. Until a scheduled run has a verified save and receipt, this
  model is not called running.
- **Accuracy numbers.** The definition and the scorer are built and tested.
  There are no numbers yet, because no forecast has been made in production.
