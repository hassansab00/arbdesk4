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
