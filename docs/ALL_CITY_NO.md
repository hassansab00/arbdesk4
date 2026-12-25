# All-City NO Price Filter (`ALL_CITY_NO_PRICE_FILTER_PAPER`, `acn-price-filter-v1`)

Hassan, 20 Dec 2026: "Can u implement the all city no strategy inside the
freezeledger section too?", with the build handoff "All-City NO Price Filter ·
ArbDesk4 build handoff".

The handoff's rules are the contract. Its constants are copied as given and none
is refitted here.

It is a port of the Dot rule that picked Istanbul for 19 Dec and Tokyo for 20 Dec.
It is paper only and runs as its own strategy. It changes nothing in
FreezeLedger, ThermEdge, Wellington Evening NO, the forecast engines or the
settlement workflows. Wellington is in its universe, but Wellington Evening NO's
own ledger is separate.

## The rule (`scripts/all_city_no/`)

1. **The first call.** For each city, take the earliest immutable `d1_eve` call
   for the target date, by actual freeze time and then call id. It is chosen
   before any quote is read: a later call never replaces it.
   - The freeze must fall on the day before the target, in the station's own
     time zone.
   - Calls frozen before the activation, 2026-12-18T15:35:21Z inclusive, are
     out.
   - Seoul counts in the pooled prior but is never selected. A city outside the
     47-city registry is never selected.
2. **The original quote pair.** Both the direct YES receipt and the direct NO
   receipt are required, each with its own book:
   - Each request is at or after the freeze.
   - Each receipt is at or after its request, and at most 120 s after the
     freeze.
   - Each book is observed at or before its receipt, and is at most 120 s old
     at receipt.
   - Each book must be for the right token and condition, tradeable, and in a
     market that is active, not closed and accepting orders.
   - The fee schedule and precision must verify against the captured raw book
     and metadata (`original_side_finance.quote_metadata`).
   - The original receipt is used, never a later one.
3. **The NO size.** Only the three cheapest direct NO asks are used, priced by
   the existing adapter (`original_side_finance.budget_order`):
   - step-aligned sizes, with the venue minimum in shares;
   - fee `shares × rate × p × (1 − p)`, rounded half-up to 5 decimals per
     executed level;
   - the largest size at or under $5.00 all-in. Under $4.97 is rejected, with
     no smaller fallback.
4. **The probability and the edge.**
   - `p(NO) = (eligible − hits + 20 × 0.6097359735973598) / (eligible + 20)`,
     from the fixed registry in `policy.PRIORS`.
   - The pooled constant equals the registry's own pooled NO rate, 739/1212; a
     test checks it.
   - `edge = p(NO) − all-in ÷ shares`, unrounded. An entry needs an edge of at
     least 0.06.
5. **The choice.** Candidates that pass are ordered by when their quote pair
   completed (`max(YES received, NO received)`), then city, then call id.
   - The **first** one is taken, not the best edge.
   - If none passes, or cash cannot cover the first, the day records a reason
     and no entry.
6. **Cash.**
   - $30 to start, one entry per target, at most $5.
   - Every earlier entry's all-in cost is reserved.
   - A payout counts only once it was verified before the new entry. Each entry
     is credited once, however many settlement events replay.
   - Settlement needs a verified binary payout. An unverified one stays
     pending, and a non-binary one is blocked.

## Acceptance results (20 Dec)

| Check | Result |
|---|---|
| 1. Istanbul 19 Dec parity from the archived receipts (`scripts/all_city_no_replay.py --archive … --target 2026-12-19`) | Matches. NO 14°C, frozen 18:37:35 Istanbul; NO received 15:38:10.009993Z (34.6 s after the freeze); start ask 44¢; levels 4.39 @ 0.44 (fee 0.01082) and 6.75 @ 0.45 (fee 0.01671); **11.14 shares, $4.99663 all-in**; p(NO) 0.646503, edge 0.197972. P&L if NO won: **+$6.14337**. Moscow had a bigger edge (0.408) but completed its pair 3.6 s later, so Istanbul is first. 47 calls: 16 frozen before activation, Seoul excluded, 30 priced, 16 passing. |
| 1. Tokyo 20 Dec parity | **Not run.** The archive's mirror ends before the 20 Dec calls were registered. The receipts are in the live `arbdesk_private` tables, which only the tick can read. p(NO) 0.683260 is reproduced from the registry; the sizing ($4.99886 for 10.15 shares) is not yet checked against the receipts. |
| 1. Operations receipts | **Missing.** No `all_city_no_price_filter_daily` record exists in this repository or the archive. Parity is checked against the handoff's figures, not against Dot's own receipts. |
| 2. Rejections and boundaries | `tests/test_all_city_no.py` covers: a receipt over 120 s (exactly 120 s accepted); a request before the freeze; a stale book; the wrong token; a closed market; a book not tradeable; a quote that is not direct; the wrong local date; a missing station; before activation (activation itself is accepted); missing fee metadata or a mismatched fee rate; depth beyond the three cheapest asks; the $4.97 boundary; an off-tick level; the venue minimum; a missing YES receipt with a good NO; an edge of exactly 6¢ (accepted). |
| 3. Ordering | An earlier pair beats a later, higher edge. Ties break on city, then call id, in either input order. A later call never replaces the first. A later receipt for the same call is not used. Local clocks are tested across the date line (Wellington, NZDT), UTC midnight (Los Angeles), and the March DST nights (New York, London). |
| 4. Cash and settlement | No borrowing against an open or later payout. One credit per entry under replayed settlement events. Pending and blocked payouts. No entry when cash is short. The package imports no order, signing or execution module (an AST check). |
| 4. Reruns and concurrent writes | **Not built yet.** These need the stored decision, unique on (strategy_id, target_date), which is batch 2. |

## Main, secondary and tertiary picks (22 Dec)

Hassan, 22 Dec: up to three picks a date if they meet the requirements, the main one marked, known by
23:00 Beirut the evening before. This is an addition to the handoff, whose rule, $30 ledger and 08:00 card
are unchanged.

- The hourly run records a pick as soon as a city qualifies, in quote-pair clock order (the main pick's own
  order, not the biggest edge). Rank 1 is the main pick. A recorded pick never changes.
- Ranks 2 and 3 draw on no cash. They are settled like the main pick and totalled separately.
- A city qualifying after 23:00 Beirut can still take a free place.
- Picks start at target 23 Dec. Earlier dates have none; they are not reconstructed.
- In the 4 decided dates (19-22 Dec, `all_city_no_decisions.detail`), 10 to 16 cities qualified each day, and
  the third qualified by 18:38 Beirut the day before.

Stored in `all_city_no_picks` and `all_city_no_pick_settlements` (`20261228100000_all_city_no_picks.sql`),
append-only, service role only.

## Station evidence

At a `d1_eve` freeze the target's local day has not started, so no reading of
that day exists. The guard is the local-date rule: a call frozen on any day
other than the day before its target is rejected. A bucket a later reading has
already exceeded cannot reach the decision path. An evidence gap is a rejection,
not a forecast miss.

## Batch 2: stored ledger, hourly step and panel (20 Dec)

Hassan approved this on 20 Dec ("Yes proceed").

**Live database.** Two migrations are applied: `20261226090000_all_city_no` and
`20261226100000_the_tick_has_room_for_all_city_no`.

- `public.all_city_no_inputs(target)` reads one target date's d1_eve
  original-side calls, their quote receipts and the books they captured. It is
  read-only and the service role alone may run it.
- `all_city_no_decisions` holds one immutable row per (strategy_id,
  target_date). The database refuses:
  - a second row for a date;
  - an earlier date after a later one (no backfill);
  - a target before 19 Dec;
  - an entry outside $4.97-$5.00 all-in, or under 6c of edge;
  - an entry whose recorded `cash_before` differs from the ledger's own count;
  - an entry its cash cannot cover.
  A trigger serialises writers with an advisory lock.
- `all_city_no_settlements` holds at most one row per entry. A replay is
  ignored. The payout must be shares x (1 if the NO token won), and the winning
  token must be one of the entry's two tokens.
- `v_all_city_no_book` gives each decision with its settlement. The service role
  alone may read it.
- `tests/database/all-city-no.cjs` checks all of these. Two writers at once is
  not tested, because PGlite has one connection.

**The hourly step** (`scripts/all_city_no_run.py`, tick step `acn_run`,
timeout 1 minute):

- Since 25 Dec the entry is booked in the hour its first city qualifies; see "Booked before the day" below.
  The next points describe the close, which now writes only the dates nothing qualified for.
- It decides each target date once, oldest first, starting at 19 Dec.
- A date is due once the latest registry city's 18:00 freeze on the day before
  has passed by 1 h 17 min. That allows for the hourly freeze, the 120 s window
  and 15 minutes of margin. In winter that is about 03:17 UTC for Los Angeles,
  so the 03:36 UTC run decides.
- A date with no call in the database is not decided: the run stops there and
  says so.
- A city without a call is listed, and the decision's `evidence_complete` is
  false.
- The tick job's timeout goes from 20 to 21 minutes, and the watchdog window
  from 30 to 31 minutes.

**Settlement** uses the venue's confirmed winning token
(`v_venue_band_resolution`), as FreezeLedger does. It is **computed every run
and written when `ACN_SETTLEMENT_WRITES` is `on`**. Hassan turned writes on
on 21 Dec ("turn on all city no writes"). The tick sets
`${{ vars.ACN_SETTLEMENT_WRITES || 'on' }}`, so writes are on unless the
repository variable is set to something else, which turns them off.

**The panel** sits on the FreezeLedger page, below FreezeLedger's own ledgers
(`/api/all-city-no`, read-only). It shows each target's entry or zero-entry
reason, the cash, and whether the evidence was complete. Prices are labelled as
historical checkpoint quotes, not live. There is no order button.

**First live runs (Actions logs of the tick):**

- 22:36Z, 20 Dec: decided 19 Dec, Istanbul NO 14°C, 11.14 shares, $4.99663,
  edge 0.19797, cash before $30.00. It also decided 20 Dec, Tokyo NO 10°C,
  10.15 shares, $4.99886, edge 0.19076, cash before $25.00337. Both had 47
  first calls, 16 passing, and complete evidence. Both match the handoff's
  replay numbers.
- Settlement, computed with writes off: both are confirmed NO wins. Istanbul
  pays $11.14 (P&L +$6.14337) and Tokyo $10.15 (P&L +$5.15114).
- 03:36Z, 21 Dec: decided 21 Dec, Busan, 8.03 shares, $4.99752, edge 0.07479,
  cash before $20.00451.

**21 Dec's cash understates what was available.** Writes were off when 21 Dec
was decided, so the 19 and 20 Dec payouts, verified at 22:36Z on 19 Dec and
15:36Z on 20 Dec, were not yet credited. Busan's recorded cash before is $30
minus the two open entries. With the payouts written, the rule ("credit
earlier verified payouts known before each entry") gives $31.29902. The
decision is immutable and stays as written. It is still within the $5 cap,
and the entry is the same either way, since the first qualifier does not
depend on cash above $5. From 22 Dec on, decisions credit the written
payouts.

## Batch 3: the 08:00 Beirut card, in the app (21 Dec)

Hassan, 21 Dec: "turn on all city no writes and proceed to build what's left".

**The card** (`scripts/all_city_no/card.py`, table `all_city_no_cards`, migration
`20261227100000_all_city_no_cards.sql`):

- **When:** from 08:00 Beirut on date X, the hourly step writes one card for
  target date X. The handoff says "Target is the daily card's intended Beirut
  calendar date". In December 08:00 Beirut is 06:00Z, so the first tick
  after it is 06:36Z. In summer it is 05:00Z, and the test covers both.
- **What it holds:** the stored decision for X, nothing re-quoted:
  - the city, NO and the bucket, shares and all-in;
  - cost a share, p(NO), edge, and the payout, profit and loss if it wins
    or loses;
  - the saved NO ask, the city-time freeze with its zone, and the station;
  - the quote-pair time, the calls and passing counts, the reject
    breakdown, and the missing cities.
  - On a no-entry day it holds the reason.
  - It also lists settlements verified since the previous card, and the
    cash: available, open at cost, and settled.
- **Rules:**
  - The card is written once. The database refuses a second card for a date,
    any edit or delete, and a card before 08:00 Beirut or before 21 Dec. It
    also refuses a card that names another date's decision.
  - A rerun, or two jobs at once, leaves the first card.
  - A late run writes today's card, never an earlier day's.
  - With no decision for X yet, the run waits and says so.
- **Delivery:** in the app only. The panel shows, per date, when the card was
  written and its digest. Nothing is sent: no email, message or notification.
  The handoff keeps native publishing off "until parity and authorized
  cutover", and the Dot report remains the official sender.

**The panel** now also shows, per date:

- the selected city's freeze in its own time and zone;
- the saved NO ask, marked historical, not live;
- why the other first calls were not taken (the stored reject breakdown,
  most common first);
- whether the 08:00 card was written.

**Tests:**

- `tests/test_all_city_no.py`: the card's clock (December and summer, past
  midnight, before 21 Dec), its contents, a no-entry card, settlements in the
  window, the balance, a rerun writing nothing, waiting, and a dry run.
- `tests/database/all-city-no.cjs`: every refusal above, against the
  migration.
- `web/tests/all-city-no.test.cjs`: the new fields and the cards read.

## Still off, pending approval

- Native publishing of the card (any channel outside the app). The Dot report
  remains the official sender.
- No order route, signing key, notification or live price exists.

## Not done, and why

- **Parity against the Operations receipts** (acceptance 1 and 5): the
  receipts were never found in this repository or the archive. The parity
  check is against the handoff's figures, and the first live runs match them
  (above).
- **Importing old Dot receipts as labelled history:** the same reason. Nothing
  was fabricated in their place.

## Booked before the day (25 Dec)

Hassan, 25 Dec: Tokyo's position for 25 Dec was written at 05:37 Beirut that day, "after 11°C was already
observed. So it must be treated as a retrospective simulation, not a prospective trade."

**What was wrong.** The entry was written only once every city had locked, about 03:37Z on the trade date. Its
quotes were real and captured the evening before, but the position was not. In the live book of 25 Dec all seven
positions (19 to 25 Dec) were written after the chosen city's own trade date had begun. The separate main pick was
recorded before the day for 24 Dec (Busan) and 25 Dec (Tokyo), and after it had begun for 23 Dec (Tokyo).

**What changed.**

- The entry is booked in the hourly run in which its first city qualifies. The choice is the same: the rule takes the
  earliest quote pair to pass, and a pair received later cannot have an earlier clock. A test compares the two at
  every stage of arrival.
- "No entry" still waits for every city.
- `scripts/original_side_paper.py --capture-only` runs straight after the checkpoints, so the pair is saved before the
  forecasts and the same run can use it. It had been running after them, up to 160 s after the checkpoints ended
  (00:36Z, 25 Dec), and cities were refused for quotes over 120 s old. More cities can now pass that check, so the
  chosen city can differ from the one the old timing would have given. The rule itself is unchanged.
- The page and the 08:00 card mark each position "booked before the city's day" or "retrospective simulation", by the
  city's own midnight, and count the two apart. No stored row was changed.
- An entry booked early holds only the cities in by then (`evidence_complete` false, `detail.booked`
  `as_qualified`). The whole day's counts go to the run log (`closed`) at the hour the last city closes.

## The second and third picks read today's price (from trade date 27 Dec)

Hassan, 25 Dec: "Apply smarter where necessary". **The main pick is not changed.** The second and third were losing, so
from 27 Dec they use `scripts/market_bar.py` (`market-bar-v1`): the next cities, by quote clock, whose NO is at least
75% likely from the YES ask of the same quote pair and costs at most 90¢ a share and at most its own chance of winning.
FreezeLedger's daily pick uses the same bar.

**Evidence** (`tools/market_bar_replay.py`, run 25 Dec on the archive's captured books: 23 settled dates, 17 Nov to 24 Dec,
the price fit remade for each date on earlier settlements only):

| Pick | Before | With the bar |
| --- | --- | --- |
| All-City NO main | 17 of 23, +24.9¢ a share | the same, unchanged |
| All-City NO 2nd and 3rd | 17 of 46, −10.6¢ a share (90%: −22.3 to +1.5) | 34 of 43, −2.8¢ (−13.2 to +7.1) |
| FreezeLedger daily pick | 7 of 23, −25.9¢ a share (−42.2 to −8.4) | 20 of 23, +4.5¢ (−7.8 to +14.1) |

- **It wins more often. A profit is not shown:** both new ranges include zero. A win pays little and a loss costs most
  of the stake.
- The 75% bar was picked after comparing 0.70 to 0.85 on these same dates, so the picks recorded live from 27 Dec are
  the test. The page counts them apart from the earlier rule's.
- The chance is never a price: every cost is a direct ask with its fee. The fit is fixed; a refit is a new version.
- `20261231070000_picks_may_use_the_market_bar.sql` lets that version alone record an edge under 6¢, and refuses it at
  rank 1, before 27 Dec or under 75%.
