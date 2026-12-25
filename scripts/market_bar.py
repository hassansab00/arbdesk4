"""market-bar-v1: the chance our bucket hits, read from today's market price. Paper only.

Hassan, 25 Dec: "Apply smarter where necessary". Two selections were losing: All-City NO's secondary and
tertiary picks (18 of 48 in the 24-day replay, against 63% expected) and FreezeLedger's daily pick (8 of 24).
Both priced a city from its own past record and so bought whatever the market had marked down, usually for a
reason. This reads the price instead:

    P(bucket hits) = sigmoid(A + B x logit(YES ask))

A and B are FIXED: a logistic fit (ridge 10 toward A = 0, B = 1, which is the ask itself) on the 3,712 settled first
d1_eve calls from 25 Sep to 24 Dec with a recorded YES ask. Nothing is learned while it runs; a refit is a new
VERSION. The bar is one for both strategies, not tuned for each: a side is taken only at MIN_P or better, at
MAX_COST a share or less, and never above its own chance of winning. The probability is never used as a price:
every cost is a direct ask with its fee. `tools/market_bar_replay.py` is the evidence.
"""
import datetime as dt
import math

VERSION = 'market-bar-v1'
FIRST_TARGET = dt.date(2026, 12, 27)    # the first trade date chosen this way; earlier picks keep their rule
A, B = -0.022831, 1.177568
MIN_P = 0.75
MAX_COST = 0.90
CLIP = 0.015                            # the fit's own clip on the ask


def applies(target):
    return dt.date.fromisoformat(str(target)) >= FIRST_TARGET


def p_yes(yes_ask, a=None, b=None):
    """P(the bucket hits) from its YES ask, or None without a usable ask."""
    try:
        ask = float(yes_ask)
    except (TypeError, ValueError):
        return None
    if not 0 < ask < 1:
        return None
    ask = min(1 - CLIP, max(CLIP, ask))
    return 1 / (1 + math.exp(-((A if a is None else a) + (B if b is None else b) * math.log(ask / (1 - ask)))))


def chance(side, yes_ask):
    p = p_yes(yes_ask)
    return None if p is None else round(p if side == 'YES' else 1 - p, 6)


def clears(p, cost_per_share):
    """Whether a side with this chance of winning, at this all-in cost a share, passes the bar."""
    return p is not None and p >= MIN_P and float(cost_per_share) <= MAX_COST and p >= float(cost_per_share)
