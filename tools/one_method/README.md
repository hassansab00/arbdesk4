# One daily method: the first study (30 Dec)

Research only; nothing here picks or trades. Needs numpy, pandas and scipy. In an empty working folder, with
`ARCHIVE` set to a checkout of the private archive, run `1_labels.py`, `2_table.py .`, `3_walk_forward.py d1_eve`.

Every temperature of every first d1_eve call, YES and NO. A ridge logistic correction to the market's chance
(our model's chance, its distance from the market, its top temperature) is refitted weekly on earlier dates only.
The rule: cost with fee 50-90c, chance at least 1c above cost, one bet a city, five a day at most in lock order.

- Rule chosen on 25 Oct to 21 Dec: 93 of 118 won, +7.6c a share.
- 22 to 29 Dec, run once after the rule was fixed: 17 of 22, +5.4c (90% -9.5c to +21.9c).
- All, in lock order: 109 of 140 at 71.2c, +6.6c (+0.8c to +11.9c), 50 dates with a pick of 56; 20 lost money.
- YES 61 of 82, +12.0c. NO 48 of 58, -0.9c.
- Weak point: at a 0.5c margin instead of 1c it falls to +2.1c, and the exam dates to -8.3c.
- Adding each city's own record did not help. 21 to 30 Nov are not scored (cause not checked).
- NO prices are 1 minus the YES bid; direct NO asks within the hour averaged 0.2c higher (80 bets).

## Correction, 31 Dec: 6.6c was one lucky refit day

The figures above refit every Sunday. The same rule refitted on each other weekday made +3.6c to +6.6c a share, so the
spread is luck in the timing, and the first figure was the top of it. Refitted every day: +3.7c.

`4_live_code.py` replays the code that runs live (`scripts/freeze_ledger/one_method.py`), which learns each date once,
two days later: 102 of 137 won, cost 71.0c, **+3.5c a share (90% -2.6c to +9.5c)**, 51 dates. Before 22 Dec 88 of 119,
+2.8c; from 22 Dec 14 of 18, +7.5c. YES 57 of 80, +8.9c; NO 45 of 57, -4.2c. These are the numbers to quote.
`--write-start` writes the first fit to start.json. It goes into the private one_method_fits table, not into this repo.

Later on 31 Dec: up to ten a date, with extras (half a cent of margin) marked and at most five of them. Strong 104 of
139, +3.6c; extras 107 of 145, -1.5c; together 211 of 284, +1.0c. Five a date had shut out three picks from the
Americas, which lock last.
