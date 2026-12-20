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

## Station evidence

At a `d1_eve` freeze the target's local day has not started, so no reading of
that day exists. The guard is the local-date rule: a call frozen on any day
other than the day before its target is rejected. A bucket a later reading has
already exceeded cannot reach the decision path. An evidence gap is a rejection,
not a forecast miss.

## Not built, pending approval

- Batch 2: the stored decisions and ledger (a migration), a read-only shadow
  step that reads the live receipts (this gives the Tokyo parity), and the
  All-City NO panel on the FreezeLedger page.
- Native scheduling, settlement writes in production, and any change to the
  existing Dot publisher. The Dot report remains the official sender.
- No order route, signing key, notification or live price exists.
