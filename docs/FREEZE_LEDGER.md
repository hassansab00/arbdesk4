# FreezeLedger (`freeze-ledger-v2`; `freeze-ledger-v1` until 20 Dec)

Hassan, 19 Dec: a new daily paper strategy that picks YES or NO on one bucket
per city at the evening freeze ("regardless of the accuracy of predictions, i
need yes no trades picks daily, meaning if the accuracy is off, that means
its a no"). It is separate from All-City NO, ThermEdge and PolyTherm's 12-city
job, and it changes none of them.

**Paper only.** Nothing in `scripts/freeze_ledger/` places an order, and no
signing credential exists for it. **Running in the hourly tick since 19 Dec.**
Hassan approved the migrations and the tick wiring on 19 Dec. The three
migrations (`ptw_fitted_weather`, `ptw_accuracy`, `freeze_ledger`) were
applied to production that day. The first scheduled tick on the merged code
(21:36Z) saved its decisions, a paper entry and both in-app reports
(`freeze_ledger_reports`, read at `/freeze-ledger`), as its log shows (below).
The PolyTherm fit has no training history yet, so every city uses ArbDesk4's
call for now.

## The night pick (`freeze-ledger-night-v1`, 24 Dec)

Hassan, 24 Dec: "Yes build the night pick". The daily pick below goes to the
first batch that prices anything, so it is nearly always an Asian city chosen
before most cities have locked. The night pick (`scripts/freeze_ledger/night.py`)
runs in the same hourly tick, at the first run from 20:00 UTC (the 20:36 one),
and compares every city whose `d1_eve` call is saved by then:

- our first `d1_eve` bucket must also be the market's favourite;
- its YES ask must be 75c or less, in the ladder snapshot and again in its own
  live book, from which the paper fill is taken;
- the city the market rates most likely wins; one YES a night, $5 at most.

It is recorded in `freeze_ledger_night_picks` and
`freeze_ledger_night_settlements`, draws on neither ledger's cash, and changes
nothing in `freeze-ledger-v2`.

Replay with the same code (`tools/freeze_ledger_night_replay.py`, archive
checkout 4b5040c8, 27 nights with a complete 20:00 UTC snapshot, targets 17 Nov to
23 Dec): 21 won (77.8%), mean cost 72.15c (snapshot ask + 1c, no fee),
+5.6c a share, 90% interval -8.2c to +17.2c. The 75c limit was chosen on these
nights (a 65c limit lost), so this does not show a profit. The picks recorded
from now on are the test.

## Replacement picks (`pick-replacement-v1`, 28 Dec)

Hassan, 28 Dec: "Yes test replacement picks on past days and build it". After
every strategy's picks, the hourly tick (`freeze_ledger_run.py replace`,
`scripts/freeze_ledger/replacement.py`) reads the newest saved book of each open
FreezeLedger, night and All-City NO pick. One under a 20% live chance gets one
extra paper pick: the likeliest side of our own `d1_eve` bucket in a city of the
same trade date with no pick yet, if `market_bar` passes it (75% likely, 90c or
less) and its bid and ask are within 10c, checked again on its live books. The
fallen pick is not changed and still counts. With nothing good enough, nothing
is recorded and the next run looks again. From target 29 Dec; $5 at most, on no
ledger's cash; stored in `pick_replacements` and `pick_replacement_settlements`.

Replay with the same code (`tools/replacement_pick_replay.py`, archive of 28 Dec,
25 trade dates from 17 Nov): 21 picks fell under 20%, 1 of them still won, 17 had
a replacement and 15 of those won (cost 81.8c, +6.4c a share, 90% interval -8.6c
to +18.8c). The first version, without the 10c gap rule, won 13 of 18: four of
its five losses had a gap of 13c to 43c, where the ask alone overstates the
chance. The gap rule was therefore found on these days. The wider measure is
every unpicked city the first hour it passed: 258 of 325 won (79.4%) at 79.3c,
which is break-even. Expect about that, not 15 of 17. Prices are the snapshot's
direct ask plus 1c and the fee; depth is not checked.

## In the hourly tick

`.github/workflows/tick.yml`, straight after `Checkpoints`, one step each,
in this order:

1. `ptw_run.py fit`: once per target date.
2. `ptw_run.py infer`: the PolyTherm d1_eve forecasts of the cities due this hour.
3. `freeze_ledger_run.py decide`: one decision per due city, and the entries.
4. `ptw_run.py score`: skipped on a rehearsal, because it writes.
5. `freeze_ledger_run.py settle`.
6. `freeze_ledger_run.py report`.

Each step has its own backstop (`timeout`) inside a step timeout, never fails
the job alone, and a failure is reported by `Report research stage
failures`. A rehearsal (`dry_run`) passes `--dry-run` and writes nothing.

The PolyTherm engine reaches the job only through the verified private mount
(`private_capture_prepare.py --with-ptw-engine`). `AD4_PTW_ENGINE_ROOT` is
set only when `engines/polytherm_weather/MANIFEST.json` is in the archive's
default branch, and `scripts/ptw/engine.py` then checks it against the pinned
SHA-256. The engine reached the archive's default branch on 19 Dec (archive
PR #1, merge 4e5e831a; the merged manifest's SHA-256 matches the pin). If it is
ever missing, every `ptw_run.py` command except `score` refuses and logs
`skipped`, and FreezeLedger keeps ArbDesk4's call for every city.

The job's timeout went from 10 to 20 minutes for the six step timeouts
(10 minutes between them). Their run time is not measured yet. The tick's
arrival windows in `clock_expected_jobs` went from 20 to 30 minutes to match
(`20261224130000_the_tick_has_room_for_freeze_ledger.sql`, applied 19 Dec).

The eight tables are now in the repository mirror (`mirror_to_repo.TABLES`):
`freeze_ledger_*` and `ptw_*`.

### The first scheduled tick (19 Dec, 21:36Z)

Actions run 50542726149 on bf59af38, conclusion success. The numbers below are
from its job log and the jobs API.

- **Job:** 3 min 30 s. The six new steps took 90 s together:
  - fit: 29 s
  - infer: 30 s
  - decide: 26 s
  - score: 1 s
  - settle: 1 s
  - report: 3 s
- **Engine mount:** `{"ptw_engine_mounted": true}`.
- **PolyTherm:**
  - The fit for 20 Dec refused: "Insufficient verified weather training
    history", with 0 rows.
  - Infer had 2 cities due (Buenos Aires and São Paulo, for 20 Dec). Both were
    blocked for lack of a fitted state.
- **Decide:** 2 due and 47 missed, so 49 decisions were saved.
  - Buenos Aires, 20 Dec: **Fallback NO on 33°C**. The edge was 0.0541, under
    0.06. It entered the fallback ledger: 8.16 shares for $4.99701 (fee
    $0.01941). Profit if it wins: $3.16299.
  - São Paulo, 20 Dec: Blocked, with an edge of -0.0782.
  - The 47 missed rows are windows that closed before the first run. They
    were recorded when noticed, not backdated.
- **Settle:** 1 open entry and 0 settled.
- **Report:**
  - `asia_2300` for 19 Dec, trade date 20 Dec, with 1 pick.
  - `recap_0800` for 19 Dec, with 0 picks. It was written late, at the first
    run after it fell due.
  - Both are stored in `freeze_ledger_reports` and read at `/freeze-ledger`.

## The flow, per city and trade date D

1. **Freeze** at 18:00 city-local on D−1, the `d1_eve` clock in
   `scripts/tick.py` (`policy.FREEZE_LOCAL`). A decision or entry is valid
   only inside the 75 minutes that follow (`policy.WINDOW_MINUTES`). The
   database enforces the window by its own receipt time. A city whose window
   closed with no decision gets a `Blocked` row saying it was missed, written
   when it is noticed. It is never backdated, and the freeze is never moved to
   suit the Beirut delivery.
2. **Model.** ArbDesk4's first `d1_eve` call, or PolyTherm fitted weather
   (`docs/PTW_FITTED_WEATHER.md`):
   - The choice is made on earlier settled calls for the same city in the same
     window: `ptw_scores` rows with both models' results that had settled
     before the freeze.
   - With fewer than 12 matched calls, ArbDesk4 is kept as the incumbent.
   - Otherwise the model with more hits wins, then the lower mean log loss,
     then the incumbent.
   - If the chosen model has no usable call, the city is `Blocked`. No other
     model, no market favourite and no later call is used in its place
     (`selection.py`, `build.py`).
3. **Lock** the station, the trade date, the one verified market (exactly one,
   or `Blocked`), and the call's bucket on the ladder checked by
   `ptw.contract`. Old and new °F labels (including "52°F to 53°F") are parsed
   there.
4. **Check** the market and the station:
   - A market that is decided, closed or not accepting orders is `Blocked`.
   - A bucket the station has already passed is `Blocked`. The rounded
     reading is compared in the contract's unit, so Kuala Lumpur's 32°C is
     refused once WMKK reports 34°C.
   - At `d1_eve` the target local day has not started, so this check records
     "not applicable" rather than inventing a reading.
   - Wellington (`policy.RESEARCH_ONLY`) is always `Blocked`.
5. **Quote** both sides from direct books:
   - Both the YES token's book and the NO token's book are captured through
     `paper_worker.capture_book` (Gamma token identity, the fee schedule, the
     `tradeable` flag).
   - Each is priced by `original_side_finance.budget_order`:
     - the book must be at most 120 s old;
     - the venue minimum is counted in shares;
     - the fee is `shares × rate × p × (1−p)`, rounded half up to 5 dp.
   - Only books valid at the run's one batch instant are ranked together.
   - Never used as a fill: 1 minus the other side, a midpoint, a later quote,
     or a vendor's probability. A test fails if any of them appears in the code.
6. **Score** each side as conservative probability − cost a share with fees −
   1¢ slippage.
   - The side with the larger edge is the pick; a tie goes to NO.
   - An edge of at least 6¢ qualifies.
   - When neither side can be priced, the city is `Unpriced`, with each side's
     reason.
7. **Enter**, on two ledgers, each with its own $30 bankroll. The bankroll
   counts open entries at cost.
   - **Qualified ledger.** Slot 1 goes to the first batch of the day with a
     qualifier. Slot 2 comes only from a later batch: $2.50, after a $2.50
     slot 1. It must be independent of slot 1:
     - error correlation at most 0.3 over at least 30 days;
     - at least 500 km apart;
     - a different country.

     A slot is $2.50, or up to $5 for a single entry when the venue minimum
     needs it. A ledger spends at most $5 a day.
   - **Fallback ledger.** One pick a day, the best edge of the day's first
     priced batch, even below 6¢. This is the daily YES/NO pick Hassan asked
     for. It is recorded separately and is never counted as the strategy's
     result.
8. **Record** one decision per city and trade date, with its reason:
   `Qualified`, `Fallback`, `Unpriced` or `Blocked`.
9. **Settle** only from the venue's confirmed winning token
   (`v_venue_band_resolution`), never from chart odds. Payout is 1 a share if
   the entry's token won, else 0. P&L is shares × payout − cost, and the
   database checks both.
10. **Report** at 23:00 Asia/Beirut (the picks for the next trade date) and at
   08:00 (the trade date, with what settled). There is one report of each kind
   per Beirut date, with a payload hash, and a late run never writes a past
   day's report.

The database enforces the window, the slot rules, the $5 day, the $30 bankroll
and the settlement arithmetic as well as the Python
(`20261224120000_freeze_ledger.sql`). The rows are append-only and
service-only.

## v2 (20 Dec): the probability counts only calls the market priced alike

Hassan, 20 Dec: "Some bets in freezeledger are illogical.. they seem like
profitable by are unlikely to win or reach, like chicago dec20". Then "yes
build the price aware v2".

**What was wrong.** Chicago 20 Dec was a Qualified YES on 44-45 F, at a cost
of 19.2c a share. Its edge was 11.6c, from a conservative P(YES) of about 0.31,
which is Chicago's top-bucket record at any price. The market's 19c price on
that bucket was evidence v1 did not use. In the archive's first `d1_eve` calls
(25 Sep to 18 Dec, measured 20 Dec):

| YES ask on the call's top bucket | calls | top bucket won |
|---|---|---|
| 10-15c | 129 | 7.8% |
| 15-20c | 139 | 12.9% |
| 20-30c | 425 | 21.2% |

**What changed.**
- `fl-cal-v2` (`calibration.conservative_at_price`) keeps every rule of v1:
  - walk-forward, settled before the decision;
  - first call per city-day;
  - Beta posterior shrunk to a pooled prior;
  - 10th and 90th percentiles;
  - no cold start.
- It counts only the calls whose top bucket's YES ask, as recorded on the call
  itself (`prediction_checkpoints.market`), fell in the same band as this
  call's.
  - Live, the settled calls' asks are read from `checkpoint_call_record`
    through `call_record_history`, which adds the archive's copy of the calls
    the record's prune has moved out. The tick mounts `call_record` for this.
    `prediction_checkpoints` keeps only 7 days of target dates, so a join there
    would have calibrated on one week. Codex found this on #609.
  - The bands: 0-10c, 10-20c, 20-30c, 30-40c, 40-50c, 50-70c, 70c-1.
  - The live call's band uses the same recorded ask, so history and today are
    measured the same way.
  - A call with no recorded ask, or a band whose pool holds fewer than 12
    settled calls, is `Blocked`.
- A PolyTherm fitted-weather call is `Blocked` under v2: its forecasts record
  no ask yet, so there is no price-conditioned record for it.
- Nothing else changes. The edge rule, slots, caps, bankroll, fallback and
  settlement are v1's.
- `freeze-ledger-v2` keeps its own ledger, with its own $30 per ledger.
- v1 makes no new decision. A city-day either version decided is not decided
  again, and v1's open entries still settle. The page reads either version
  ("Rules").

**Replay, no look-ahead** (`scripts/freeze_ledger_replay.py`, `price_replay`;
3,332 calls scored by both, 28 Sep to 18 Dec). The YES picks each version
would make at the YES ask the call recorded. These are research prices, less
1c, with no fee, not fills:

| version | YES picks | claimed P(YES) | won | mean ask | research P&L per share |
|---|---|---|---|---|---|
| v1 | 442 | 0.318 | 10.2% | 15.9c | -6.8c |
| v2 | 26 | 0.592 | 26.9% | 49.9c | -23.9c |

v2 removes the cheap long-shot YES picks. Its total research loss over the
period is 6.2 per-share units against v1's 29.9. **It still shows no winning
YES rule at d1_eve.**
- The 26 picks that remain are cities whose short record at 50-70c looked
  strong (Seoul 19 of 23, Paris 17 of 20), and they then won 7 of 26.
- Requiring 12 or 20 calls of the city's own at that price did not help: 19
  picks won 4, and 9 picks won 2. It was not adopted, and no other setting was
  tuned on this archive.
- Across all calls v2 stays conservative: mean P(YES) 0.273 against 0.397
  observed, and mean P(NO) 0.455 against 0.603.
- The NO side cannot be priced here: the calls recorded no NO ask, and 1 minus
  YES is never a price.

## Secondary and tertiary picks (from trade date 24 Dec)

Hassan, 23 Dec: "alow freeze ledger to make secodnary and tertiary". The page
marks the main pick (the qualified ledger's first slot, else the fallback pick)
and adds up to two more: cities that passed every check with an edge of at
least 6¢ and took no ledger slot, in the order they qualified. A qualified
slot 2 entry counts as the secondary, so a date has three picks at most. A date
can have one, two or three. They are read
from the stored decisions (`extraPicks` in `web/lib/freezeLedger.ts`), draw on
neither ledger's cash, and do not apply the two-slot independence rule, so
their outcomes can be correlated with the main pick's. They are not in the
23:00 and 08:00 report payloads.

## The conservative probability: `fl-cal-v1`, a candidate, promotion blocked

No approved conservative calibration exists in ArbDesk4. A search on 19 Dec
found that `p_cons_at_entry` was never filled, `calibration_map` has
`applies=false`, and `belief.py` gives only a posterior mean. `fl-cal-v1` is
the proposed replacement (`scripts/freeze_ledger/calibration.py`).
`PROMOTED = False` and the version are written on every decision.

It does not use the model's own stated probability. It uses the measured hit
rate of the chosen model's top bucket for the city:

- Only calls settled before the freeze, whose trade date is earlier, count.
- Only the first call of each city-day counts.
- The rate is a Beta posterior shrunk toward the pooled hit rate, bounded to
  [0.05, 0.95], with strength 10.
- P(YES) is its 10th percentile. P(NO) is 1 minus its 90th percentile.

**v0 to v1.** v0 used 1/ladder size as the prior until the pool held 12
settled calls. The replay below found that cold start was not conservative,
so v1 refuses it: with fewer than 12 settled calls in the pool, the city-day
is `Blocked`. A stronger prior (20, 30 or 50) did not fix the cold start; it
pushed the overstated bin higher.

### Replay, no look-ahead (`scripts/freeze_ledger_replay.py`, run 19 Dec)

The source is the archive repository's mirrored `fact_checkpoint_outcome`:
3,433 first `d1_eve` calls on 3,433 city-days, from 25 Sep to 18 Dec. One more
city-day has a second `d1_eve` row; it is counted once, and the live history
read does the same (`calibration.first_calls`). The 101 calls of 25-27 Sep are
cold starts and are blocked, which leaves 3,332 calls (28 Sep - 18 Dec):

| side | n | mean conservative p | observed rate | Brier |
|---|---|---|---|---|
| YES (top bucket wins) | 3,332 | 0.2863 | 0.3974 | 0.2557 |
| NO (top bucket loses) | 3,332 | 0.5151 | 0.6026 | 0.2507 |
| posterior mean, for comparison | 3,332 | 0.3839 | 0.3974 | 0.2428 |

Reliability, YES side, as conservative p → observed rate (n):

- 0.0-0.1: 0.086 → 0.487 (39)
- 0.1-0.2: 0.160 → 0.367 (420)
- 0.2-0.3: 0.253 → 0.394 (1,362)
- 0.3-0.4: 0.345 → 0.393 (1,326)
- 0.4-0.5: 0.437 → 0.503 (179)
- 0.5-0.6: 0.505 → 0.500 (6)

Reliability, NO side:

- 0.2-0.3: 0.284 → 0.500 (6)
- 0.3-0.4: 0.372 → 0.575 (259)
- 0.4-0.5: 0.458 → 0.584 (1,237)
- 0.5-0.6: 0.549 → 0.617 (1,285)
- 0.6-0.7: 0.633 → 0.628 (538)
- 0.7-0.8: 0.710 → 0.429 (7)

What this says:

- The YES side is conservative in every bin with more than 6 calls.
- The NO side is conservative up to 0.6. It is level at 0.6-0.7 (0.633
  against 0.628, n=538; one standard error is about 0.021). The 0.7-0.8 bin
  holds only 7 calls.
- The city's own record barely separates the calls. The observed YES rate is
  0.37-0.39 from 0.1 to 0.4, so most of what the probability carries is the
  pooled rate.
- On calls with at least 12 city calls (2,816), the figures are YES 0.2999 →
  0.3952 and NO 0.5203 → 0.6048.

That is why promotion stays blocked: it needs live settled FreezeLedger
results, judged at `d1_eve`, not this replay alone.

**Quote coverage, and why replay P&L is blocked.** Of the 3,433 calls, the
archive holds:

- a direct YES book inside the call's window, at or after the call, for 112;
- a direct NO book, for 104;
- both, for 12;
- an hourly band snapshot, for 16.

A replay fill needs both direct books, so there is no replay P&L. The
comparison with All-City NO on the same city-dates is blocked too: the
archive holds no All-City NO paper record. Neither gap is filled with an
invented price.

## 19 Dec audit

Run at 19:19 UTC on 19 Dec, from the archive (`--audit 2026-12-19`). The
per-city rows went to the private archive repository, under
`docs/freeze_ledger/`, because the calls are private. Of the 47 active cities:

- **37 Unpriced:** each has a usable `d1_eve` call archived, but the archive
  holds no direct book for either token inside its window. Kuala Lumpur's call
  (WMKK, decided 18 Dec 10:37 UTC, inside 10:00-11:15) had a conservative
  P(YES) of 0.263 and P(NO) of 0.604, from 23 hits in 72 earlier calls, and no
  archived book.
- **9 Blocked:** no usable call archived.
- **1 Blocked:** Wellington, research-only.
- **A run now is late for all 47.** Every 19 Dec window closed on 18 Dec, so
  a run writes `Blocked` (missed) for each city and enters nothing. This is
  tested: `test_the_trade_date_audit_prices_nothing_it_cannot_and_a_late_run_enters_nothing`,
  plus the late-19-Dec runner test.

The live database was not queried; this session could not open a database
notebook. Production may hold books the archive does not mirror, so the 37
Unpriced count holds for the archive only.

## Sample card

This card is synthetic: it comes from the runner's end-to-end test fixture
(`tests/test_freeze_ledger.py`), not from a market.

> **Kuala Lumpur · YES 32°C** · Fallback ledger · WMKK · model ad4-d1_eve (fewer than 12 matched calls: the incumbent)
> Stake $2.50 · 12.30 shares · cost $2.49936 including the $0.03936 fee · 20.32¢ a share
> Conservative P(YES) 0.22707 (fl-cal-v1: 9 hits in 28, pooled prior 0.321) · edge 0.22707 − 0.2032 − 0.01 = 1.39¢, below 6¢, so this is the day's fallback pick, not a qualifier
> If it wins +$9.80064 · if it loses −$2.49936 · conservative expectation 12.30 × 0.22707 − 2.49936 = +$0.29
> NO side was priced too: a $5 single entry at the venue minimum, 79.33¢ a share, edge −22.33¢

The page at `/freeze-ledger` shows these cards per trade date with their
potential and settled P&L. Every date in the range is listed, including a
date with no rows, so a missed day is visible. The page also shows both
ledgers' balances, the reports, and PolyTherm's accuracy against settlement.
The route is read-only and follows the platform's sign-in switch (Hassan, 20 Dec: "Im the only one using ... So no gating accross the platform"):
open while sign-in is off, and an owner session or the private operator with
`OPERATOR_SIGN_IN=required`. `/api/polytherm`, `/api/private-archive` and
`/api/original-sides` follow the same switch.

## Run commands

```bash
PYTHONPATH=scripts python scripts/freeze_ledger_run.py decide --dry-run   # captures books, writes nothing
PYTHONPATH=scripts python scripts/freeze_ledger_run.py decide
PYTHONPATH=scripts python scripts/freeze_ledger_run.py settle
PYTHONPATH=scripts python scripts/freeze_ledger_run.py report
PYTHONPATH=scripts python scripts/freeze_ledger_replay.py --archive ../arbdesk4-archive-001 --audit 2026-12-19
PYTHONPATH=scripts python -m pytest tests/test_freeze_ledger.py -q
npm test --prefix tests/database        # includes freeze-ledger.cjs
```

## 21 Dec: settlement stopped on the first confirmed band

The 03:36Z tick of 21 Dec was the first to find a confirmed band for an open
entry. Its settle step stopped with `KeyError: 'token_id'`, and so did every
tick through 07:36Z (Actions logs). `reports.settle` pays on the entry's own
token, and reads open entries from `v_freeze_ledger_book`, which selected every
entry column but `token_id`. The unit tests built entries by hand with the
key, so they never read the view's shape. Nothing was written: the step failed
before its first insert.

`20261227090000_the_freeze_ledger_book_carries_the_token.sql` appends
`token_id` as the view's last column. Two tests now hold the shape:
`test_the_book_view_carries_every_entry_key_settlement_reads` (every key
`settle` reads is a column of the newest view definition; it fails without the
migration) and the database contract, which reads an open entry's token back
from the view.

## Verified and blocked

**Verified:**

- `tests/test_freeze_ledger.py` (34 tests) covers:
  - city-local dates and DST, and late wakes;
  - a late 19 Dec run giving no entry, and Wellington blocked;
  - Kuala Lumpur's 34°C over 32°C, and °F contradiction;
  - fee rounding (8.21 shares, fee 0.03448), and expired and simultaneous quotes;
  - thin books, the $5 single entry, and a closed market;
  - slots, independence, the bankroll and the fallback;
  - one decision per city, settlement, and the Beirut reports and their hashes;
  - duplicate runs, and a dry run writing nothing;
  - the banned price sources;
  - calibration without look-ahead, and the cold-start refusal;
  - the replay and the audit.
- `tests/database/freeze-ledger.cjs` covers, against the real migration in
  PGlite:
  - the freeze and the window, and the receipt time;
  - the missed row;
  - slot 2, the $5 daily cap, and two slots at most;
  - the fallback ledger's single slot;
  - the bankroll with open entries, reopened by a settlement;
  - the settlement arithmetic;
  - one report per kind and date;
  - append-only rows, and service-only access.
- `web/tests/freeze-ledger.test.cjs` covers the open read with sign-in off and
  the owner gate with sign-in required, the read-only and policy-scoped reads, the window, and the 503 with
  nothing substituted.

**Not verified or blocked:**

- The rows were checked in the run's log, not read back from the database:
  this session has no database read access.
- One run is not a day: the six steps' time is measured on one tick (90 s),
  not across a day's runs.
- PolyTherm in the tick: the engine is merged into the archive's default
  branch (19 Dec), but its load in a scheduled tick is not yet checked.
- The PolyTherm fit needs 60 rows and 7 dates of inputs. The tick's
  `ptw_run.py catchup` saved 31 station-days of 18 Dec on its first working
  run (00:36Z, 20 Dec). At that pace, the first fit should be the one for
  22 Dec, at 00:36Z on 21 Dec. Until then every city uses ArbDesk4's call.
  How far back the API serves runs is not measured yet.
- Model selection on the record: no PolyTherm fitted-weather forecast has been
  scored yet, so every city keeps the ArbDesk4 incumbent.
- Replay P&L and the All-City NO comparison, for the gaps above.
- Promoting `fl-cal-v1` or `fl-cal-v2`.
- Delivery of the 23:00 and 08:00 reports outside the app. Hassan, 19 Dec:
  "Just report in app". Reports are read at `/freeze-ledger`. No other
  channel is wired, and email workflows stay disabled.

## The daily pick reads today's price (from trade date 27 Dec)

The daily ("fallback") pick took its batch's best edge over the calls the market priced alike, which kept buying what
the market had marked down. From 27 Dec it is the first batch with a side at least 75% likely from the call's own YES
ask, at 90¢ a share or less and at most its own chance (`scripts/market_bar.py`), and the likeliest such side. A day
where nothing clears has no daily pick. The page's secondary and tertiary picks read the same bar
(`detail.market_bar`). The qualified ledger, the night pick, the money rules and every stored row are unchanged.
The entry's decision records `market-bar-v1` as its calibration version, with the old one beside it. Evidence and its limits:
`docs/ALL_CITY_NO.md`, "The second and third picks read today's price".

## The daily pick needs our model and the market to agree (from trade date 31 Dec)

Hassan, 29 Dec: "All should be based on our model", then "Do whats most accurate and can give as prepetual wins and
profit". From trade date 31 Dec the daily, secondary and tertiary picks use `model-market-agree-v1`
(`scripts/freeze_ledger/agreement.py`): YES on our frozen call's bucket when it is also the market's favourite and the
call's YES ask is 65¢ to 75¢, bought live at 77¢ a share or less. Up to three a date in the order the cities lock,
likeliest first within an hour. A day with no such city has no pick. The qualified ledger, the night pick, All-City NO,
replacement picks and every stored row are unchanged.

Compared on 29 Dec, before choosing (3,852 settled first d1_eve calls, 25 Sep to 27 Dec, every fit walk-forward):

- Our model's own probability added nothing to the price: log loss 0.6689 for the model, 0.5950 for the market, 0.5951
  for both together (3,418 calls from 5 Oct).
- Our model deciding alone won 48 of 81 at 66¢ (three a day, 27 dates with both direct books); the market bar won 57
  of 73 at 82¢, 4¢ a share behind.
- `tools/agreement_replay.py`: 122 of 166 won on 74 of 85 dates at 69.8¢, +3.7¢ a share (90% interval -1.6¢ to
  +8.7¢). Older half +5.9¢, newer half +1.5¢. The daily pick alone: 54 of 74, +3.4¢ (-5.0¢ to +11.6¢).

Limits: the prices are the ask saved on the call plus 1¢ and the fee, not fills; the bounds were chosen after comparing
a few on these dates; the interval includes a loss. The live picks are the test.

## The daily pick goes back, and no pick opposes another (from trade date 1 Jan)

30 Dec: All-City NO held Manila NO 33°C and the night pick took Manila YES 33°C. Hassan: "I WANT MULTIPLE TRADES PICKS A
DAY ... WHY IS MANILA TWICE PRESENT", and "THE SYSTEM WAS WORKING". From trade date 1 Jan:

- The daily pick is `market-bar-v1`'s again, as on 27 to 30 Dec. `model-market-agree-v1` chose it for 31 Dec only.
- The secondary and tertiary picks stay on `model-market-agree-v1`.
- `one-side-v1` (`scripts/freeze_ledger/one_side.py`): FreezeLedger does not buy a YES that All-City NO could still
  answer with a NO at these prices, its own picks never oppose each other in a city, and the night pick takes only a
  city no other pick has for the date, and none that locked in the last hour. All-City NO is unchanged.
- Recorded picks, the money rules and replacement picks are unchanged.

`tools/market_bar_replay.py` runs all of it together with the live code, 27 dates from 17 Nov: daily 24 of 27 won, +7.5¢ a
share (90% -3.9¢ to +16.4¢); secondary and tertiary 35 of 48, +3.7¢ (-7.6¢ to +14.5¢); All-City main 19 of 27, +21.8¢; no
date with opposite sides. The night pick on a city no other pick had won 27 of 33 nights at 69¢, against 26 of 33 before
(a one-off calculation from `tools/freeze_ledger_night_replay.py`'s ranking and these picks, without the last-hour rule).

Limits: the 90% intervals include a loss for all but All-City main, the rules were chosen on these dates, and All-City's
pick is guessed from FreezeLedger's books a few minutes earlier (2¢ of slack). A run that All-City misses and makes up in
a later hour could still oppose an earlier pick.

## SmartPicks, the one daily method (`one-method-v1`, in shadow from trade date 1 Jan)

Hassan, 30 Dec: one method that picks daily, uses our model and the past days, and learns; then "Add it to
FreezeLedger". `scripts/freeze_ledger/one_method.py`, the tick's last pick step (`freeze_ledger_run.py one`):

- For every temperature of a city's first d1_eve call, a logistic correction moves the market's chance by what our model
  says. A YES or NO is bought when that chance beats the live direct ask, fee included, at 50¢ to 90¢ all in:
  by 1¢ it is a strong pick, by half a cent an extra (Hassan, 31 Dec: "add the extras, limit to max 10 ... mark").
- One a city, ten a date with five of them extras (so extras leave room for strong picks that lock later), in the order cities lock. A pick that opposes one already recorded is not made. The night
  and replacement picks, made in later hours, skip a side that opposes one here (Hassan, 31 Dec). FreezeLedger and
  All-City NO price a city before this step does in the same run, so this one gives way to them; only an All-City NO
  pick made up in a later run could still oppose it.
- It learns each settled date once, two days later or more, from the previous fit as its prior: a weight moves 0.02 a
  night at most, stays within 1, and does not move under 20 calls. Every pick names its fit (`one_method_fits`).
- The weights live only in that private table. The first row is seeded when the migration is applied.

`tools/one_method/4_live_code.py`, the live code night by night, 25 Oct to 29 Dec: strong picks 104 of 139 won, +3.6¢ a
share (90% -2.4¢ to +9.5¢); extras 107 of 145, -1.5¢ (-8.0¢ to +5.1¢); together 211 of 284, +1.0¢, about 5 a day. Limits: the interval includes a loss; the price rule was chosen on
dates before 22 Dec; the prices are the ones saved on the call, not fills; each city's own record added nothing. It
replaces no other pick. The live picks are the test.

**Double-confirmed** (Hassan, 31 Dec; `one_method.double_confirmed`, in the pick's `detail`) marks a strong NO on our own
top temperature that also clears `market-bar-v1`. It chooses nothing. On 25 Oct to 29 Dec, 56 dates, NO on our top
temperature at 75% likely and 90¢ or less won 175 of 215 at 82¢ (-0.5¢ a share); moving the 75% from 60% to 85% did not
change that (-1.0¢ to +0.3¢). With the strong rule on top it won 22 of 23 (+10.5¢), in both halves of the period. That is
the best of about 17 rules compared on the same dates and about three a week, so the live record is the test.

**All-City NO's main pick stays on the city record.** A first test suggested the market bar instead, but it chose the
wrong city when several passed in one hour. With the live code on the captured books, 32 dates, both rules won 21 of 32:
the city record at about 49¢ (+$53 at $5 a day), the market bar at about 81¢ (-$30). Every city that passed the
city-record rule, not just the first, lost 5.4¢ a share (506 bets), so the main pick's own result may be luck.
