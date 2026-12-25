"""All-City NO: up to three picks a target date, recorded as cities qualify. Pure: no I/O.

Rank 1 is the main pick: the first qualifier by quote-pair clock, the handoff's own choice. Ranks 2 and 3
are the next cities in clock order. Until target 26 Dec they pass the main pick's own checks; from 27 Dec they
pass market_bar.py instead (the same direct quotes and sizing, but the chance of winning comes from today's
YES ask, not the city's past rate). A recorded pick never changes; a later run only adds to them.
Picks draw on no cash: the main ledger ($30) is the decision table's, unchanged.
"""
import datetime as dt
from decimal import Decimal

import market_bar

from . import evaluate, policy

SAME_RUN = dt.timedelta(minutes=10)     # a city locked in the main pick's own run


def new_picks(target, calls, quotes, books, existing):
    """The rows to add for `target`, given its already recorded picks."""
    room = policy.MAX_PICKS - len(existing)
    if room <= 0:
        return []
    taken = {p['city_key'] for p in existing}
    candidates = evaluate.candidates_for(evaluate.first_calls(calls, str(target)), quotes, books)
    passing = sorted((c for c in candidates if c['status'] == 'passing' and c['city_key'] not in taken),
                     key=evaluate.order_key)
    if not market_bar.applies(target):
        return [_row(target, len(existing) + i + 1, c) for i, c in enumerate(passing[:room])]
    rows = []
    if not existing:
        if not passing:
            return []                                   # no main pick yet: the others wait for it
        rows, taken = [_row(target, 1, passing[0])], {passing[0]['city_key']}
    main_at = rows[0]['quote_pair_at'] if rows else next(p for p in existing if int(p['rank']) == 1)['quote_pair_at']
    since = evaluate._at(main_at) - SAME_RUN            # never a price from an earlier hour
    sure = sorted((s for s in (_sure(c, books) for c in candidates if c['city_key'] not in taken)
                   if s and evaluate._at(s['clock']) >= since), key=evaluate.order_key)
    have = len(existing) + len(rows)
    return rows + [_row(target, have + i + 1, c, market_bar.VERSION)
                   for i, c in enumerate(sure[:policy.MAX_PICKS - have])]


def _sure(c, books):
    """The candidate with market_bar's P(NO) and edge if its NO clears the bar, else None."""
    if c['status'] == 'rejected':
        return None
    asks = (books[c['yes_snapshot']].get('raw_book') or {}).get('asks') or []
    if not asks:
        return None
    yes_ask = min(Decimal(str(a['price'])) for a in asks)
    p = market_bar.chance('NO', yes_ask)
    if not market_bar.clears(p, c['effective_cost']):
        return None
    p = Decimal(str(p))
    return dict(c, p_no=p, edge=p - c['effective_cost'], yes_ask=yes_ask, city_rate_p_no=c['p_no'])


def _row(target, rank, c, version=None):
    detail = {'start_ask': str(c['start_ask']), 'local_freeze': c['local_freeze'], 'zone': c['zone'],
              'station': c['station'], 'yes_quote': c['yes_quote'], 'no_quote': c['no_quote'],
              'yes_snapshot': c['yes_snapshot'], 'no_snapshot': c['no_snapshot'],
              'quotes_are': 'historical checkpoint quotes, not live'}
    if version:
        detail.update(yes_ask=str(c['yes_ask']), city_rate_p_no=str(c['city_rate_p_no']))
    return {'strategy_id': policy.STRATEGY_ID, 'version': version or policy.VERSION, 'target_date': str(target),
            'rank': rank, 'city_key': c['city_key'], 'call_id': str(c['call_id']), 'band_id': str(c['band_id']),
            'bucket': c.get('bucket'), 'token_yes': str(c['token_yes']), 'token_no': str(c['token_no']),
            'shares': str(c['shares']), 'all_in': str(c['all_in']), 'p_no': str(c['p_no']), 'edge': str(c['edge']),
            'quote_pair_at': c['clock'], 'detail': detail}
