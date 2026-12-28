"""Replacement picks (pick-replacement-v1): when an open pick falls under a 20% live chance, one more pick. Pure.

Hassan, 28 Dec: "Yes test replacement picks on past days and build it". The fallen pick stays on the record and is
settled as it was. A replacement is an extra paper pick, with its own price and result:

  1. a pick has fallen when its bucket's newest saved book (90 minutes at most) puts it under TRIGGER, read at the
     middle of bid and ask, and only when that gap is MAX_SPREAD or less;
  2. the choice is our own first d1_eve bucket, YES or NO, in a city of the same trade date with no pick yet;
  3. it must pass market_bar (75% likely, 90c or less all-in) on a book with a gap of MAX_SPREAD or less;
  4. the likeliest is taken if its own live books still say so, up to STAKE; otherwise the next, TRIES at most;
  5. if none passes, nothing is recorded and the next hourly run looks again while the fallen pick is open.

The gap rule came from the replay (tools/replacement_pick_replay.py): with a 45c bid and an 88c ask, the ask alone
makes a coin flip look 88% likely. It was found on the days it was tested on, so the picks recorded from here on are
the test. A replacement is never itself replaced. Paper only; it draws on no ledger's cash.
"""
import datetime as dt
from decimal import Decimal

import market_bar

from . import policy

VERSION = 'pick-replacement-v1'
FIRST_TARGET = dt.date(2026, 12, 29)
TRIGGER = 0.20
MAX_SPREAD = 0.10
SNAPSHOT_MINUTES = 90
STAKE = Decimal('5.00')
TRIES = 5
EXTRAS = 2


def _gap_mid(bid, ask):
    bid, ask = 0.0 if bid is None else float(bid), 1.0 if ask is None else float(ask)
    return (bid + ask) / 2 if -1e-9 <= ask - bid <= MAX_SPREAD + 1e-9 else None


def live_chance(quote, side, now):
    """The market's chance that this side wins, or None when its saved book is old, missing or too wide."""
    if not quote or not now - dt.timedelta(minutes=SNAPSHOT_MINUTES) <= quote['observed_at'] <= now:
        return None
    if quote['best_bid'] is None and quote['best_ask'] is None:
        return None
    mid = _gap_mid(quote['best_bid'], quote['best_ask'])
    return None if mid is None else round(mid if side == 'YES' else 1 - mid, 6)


def ledger_extras(decisions, entries):
    """FreezeLedger's secondary and tertiary picks as the page shows them (web/lib/freezeLedger.ts extraPicks)."""
    out, by_date = [], {}
    for d in decisions:
        by_date.setdefault(str(d['target_date']), []).append(d)
    for date, rows in by_date.items():
        held = [e for e in entries if str(e['target_date']) == date]
        entered = {e['city_key'] for e in held}
        two = any(e['ledger'] == 'qualified' and int(e['slot']) == 2 for e in held)
        bars = [(d, (d.get('detail') or {}).get('market_bar')) for d in rows
                if d['status'] != 'Unpriced' and d['city_key'] not in entered]
        found = sorted(((d, b) for d, b in bars if b), key=lambda x: (
            dt.datetime.fromisoformat(str((x[0].get('detail') or {}).get('decided_at') or x[0]['decided_at']).replace('Z', '+00:00')),
            -float(x[1]['p']), -float(x[1]['edge']), x[0]['city_key']))
        out += [{'strategy': 'FreezeLedger', 'target_date': date, 'city_key': d['city_key'], 'side': b['side'],
                 'band_id': str(d['band_id']), 'bucket': d.get('bucket')} for d, b in found[:EXTRAS - two]]
    return out


def fallen(picks, quotes, now, done):
    """The open picks under TRIGGER with no replacement yet, worst first. One bucket and side counts once."""
    merged = {}
    for p in picks:
        key = (str(p['target_date']), p['city_key'], str(p['band_id']), p['side'])
        if dt.date.fromisoformat(key[0]) < FIRST_TARGET or key in done:
            continue
        chance = live_chance(quotes.get(key[2]), p['side'], now)
        if chance is None or chance >= TRIGGER:
            continue
        got = merged.setdefault(key, dict(p, band_id=key[2], target_date=key[0], chance=chance, strategies=set(),
                                          seen_at=quotes[key[2]]['observed_at']))
        got['strategies'].add(p['strategy'])
        got['bucket'] = got.get('bucket') or p.get('bucket')
    return sorted((dict(m, strategies=sorted(m['strategies'])) for m in merged.values()),
                  key=lambda m: (m['chance'], m['target_date'], m['city_key'], m['side']))


def rank(cities, quotes, taken, now):
    """The sides that pass at the saved prices, likeliest first. cities: city_key, call, closed, band_id, ..."""
    out = []
    for c in cities:
        if c['city_key'] in policy.RESEARCH_ONLY or c['city_key'] in taken or c.get('closed') or not c.get('band_id'):
            continue
        q = quotes.get(str(c['band_id']))
        if live_chance(q, 'YES', now) is None or q['best_ask'] is None:
            continue
        for side, ask in (('YES', q['best_ask']), ('NO', q.get('no_best_ask'))):
            p = market_bar.chance(side, q['best_ask'])
            if ask is not None and market_bar.clears(p, ask):
                out.append(dict(c, side=side, p=p))
    return sorted(out, key=lambda c: (-c['p'], c['city_key'], c['side']))


def buy(books, side, budget, at):
    """The paper purchase from the live direct books of one side, or a reason string."""
    for s in ('YES', 'NO'):
        if isinstance(books[s], str):
            return books[s]
    price = lambda rows, pick: pick((Decimal(str(r['price'])) for r in rows or []), default=None)  # noqa: E731
    yes_ask, yes_bid = price(books['YES'].get('asks'), min), price(books['YES'].get('bids'), max)
    if yes_ask is None:
        return 'no live YES ask to read the chance from'
    if _gap_mid(yes_bid, yes_ask) is None:
        return 'live bid and ask more than 10c apart'
    p = market_bar.chance(side, yes_ask)
    asks = [a for a in books[side].get('asks') or [] if Decimal(str(a['price'])) <= Decimal(str(market_bar.MAX_COST))]
    if not asks or p is None or p < market_bar.MIN_P:
        return f'live: {side} not 75% likely at 90c or less'
    try:
        _, result = budget(dict(books[side], asks=asks), STAKE, now=at)
    except ValueError as error:
        return str(error)
    shares, cost = Decimal(result['shares']), Decimal(result['filled_cost'])
    if not market_bar.clears(p, cost / shares):
        return f'live: {side} not 75% likely at 90c or less'
    return {'p': p, 'yes_ask': str(yes_ask), 'shares': str(shares), 'cost': str(cost), 'fee': str(result['fee']),
            'best_ask': str(min(Decimal(str(a['price'])) for a in asks)), 'snapshot_id': books[side]['snapshot_id'],
            'cost_per_share': str((cost / shares).quantize(Decimal('0.000001')))}


def row(lost, chosen, bought, candidates, tried):
    call = chosen['call']
    return {'policy_version': VERSION, 'target_date': lost['target_date'], 'for_city': lost['city_key'],
            'for_side': lost['side'], 'for_band_id': lost['band_id'], 'for_bucket': lost.get('bucket'),
            'for_strategies': lost['strategies'], 'for_chance': lost['chance'],
            'for_seen_at': lost['seen_at'].isoformat(), 'city_key': chosen['city_key'], 'station': chosen['station'],
            'market_id': str(chosen['market_id']), 'band_id': str(chosen['band_id']), 'bucket': chosen.get('bucket'),
            'side': chosen['side'], 'token_id': str(chosen['tokens'][chosen['side']]),
            'checkpoint_id': str(call['checkpoint_id']), 'call_decided_at': str(call['decided_at']),
            'bar_version': market_bar.VERSION, 'win_chance': bought['p'], 'yes_ask': bought['yes_ask'],
            'best_ask': bought['best_ask'], 'shares': bought['shares'], 'cost': bought['cost'], 'fee': bought['fee'],
            'snapshot_id': bought['snapshot_id'],
            'detail': {'passed': len(candidates), 'tried_first': tried, 'cost_per_share': bought['cost_per_share'],
                       'board': [{'city': c['city_key'], 'side': c['side'], 'chance': c['p']} for c in candidates[:10]]}}
