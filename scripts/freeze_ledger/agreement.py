"""model-market-agree-v1: FreezeLedger's secondary and tertiary picks from trade date 31 Dec. Pure. Paper only.

It also chose the daily pick, for trade date 31 Dec only. From 1 Jan the daily pick is market_bar's again (Hassan,
30 Dec: "THE SYSTEM WAS WORKING"): 24 of 27 replayed dates won, and 4 of 4 live.

Hassan, 29 Dec: "All should be based on our model", then "Do whats most accurate and can give as prepetual wins and
profit". market-bar-v1 took whichever side the price called 75% likely, up to 90c: often right, and dear enough that
it only broke even. This takes a city only when our model and the market name the same temperature:

  1. our chosen model's bucket is the market's favourite too, both read from the frozen d1_eve call;
  2. that call's YES ask is from ASK_MIN to ASK_MAX;
  3. YES is bought on its own live book at MAX_COST a share or less, and never above its chance of winning.

The chance is market_bar's reading of the ask, because over the settled calls our model's own probability added
nothing to it. The bounds are fixed, nothing is learned while it runs, and a change is a new VERSION.
tools/agreement_replay.py is the evidence. The bounds were chosen after comparing a few on those same days, so the
picks recorded from here on are the test.
"""
import datetime as dt
from decimal import Decimal

import market_bar

VERSION = 'model-market-agree-v1'
FIRST_TARGET = dt.date(2026, 12, 31)
DAILY_UNTIL = dt.date(2027, 1, 1)    # the daily pick is market_bar's again from this trade date
ASK_MIN, ASK_MAX = 0.65, 0.75
MAX_COST = Decimal('0.77')          # 75c, 1c of movement and the fee
WHY_NOT = 'our model and the market do not agree on a temperature at 65c to 75c'


def applies(target):
    return dt.date.fromisoformat(str(target)) >= FIRST_TARGET


def daily(target):
    """Whether this rule, not market_bar, chooses the date's daily pick."""
    return applies(target) and dt.date.fromisoformat(str(target)) < DAILY_UNTIL


def agrees(call):
    """Whether the frozen call's own bucket is the market's favourite, asked at ASK_MIN to ASK_MAX."""
    try:
        ask = float(call.get('ask'))
    except (TypeError, ValueError):
        return False
    return bool(call.get('band_id')) and str(call['band_id']) == str(call.get('market_top_band_id')) \
        and ASK_MIN <= ask <= ASK_MAX


def side(e):
    """The YES of a priced city if it passes, in the shape decide.py's bar uses, else None."""
    call, q = e.get('call') or {}, e['quotes']['YES']
    if not agrees(call) or not q['ok']:
        return None
    p, cost = market_bar.chance('YES', call['ask']), Decimal(q['cost_per_share'])
    if cost > MAX_COST or Decimal(str(p)) < cost:
        return None
    return {'version': VERSION, 'side': 'YES', 'p': p, 'p_yes': p, 'ask': float(call['ask']), 'cost': cost,
            'edge': Decimal(str(p)) - cost}
