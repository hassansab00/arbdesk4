"""All-City NO: up to three picks a target date, recorded as cities qualify. Pure: no I/O.

Rank 1 is the main pick: the first qualifier by quote-pair clock, the handoff's own choice. Ranks 2 and 3
are the next qualifiers under the same checks. A recorded pick never changes; a later run only adds to them.
Picks draw on no cash: the main ledger ($30) is the decision table's, unchanged.
"""
from . import evaluate, policy


def new_picks(target, calls, quotes, books, existing):
    """The rows to add for `target`, given its already recorded picks."""
    room = policy.MAX_PICKS - len(existing)
    if room <= 0:
        return []
    taken = {p['city_key'] for p in existing}
    candidates = evaluate.candidates_for(evaluate.first_calls(calls, str(target)), quotes, books)
    passing = sorted((c for c in candidates if c['status'] == 'passing' and c['city_key'] not in taken),
                     key=evaluate.order_key)
    return [_row(target, len(existing) + i + 1, c) for i, c in enumerate(passing[:room])]


def _row(target, rank, c):
    return {'strategy_id': policy.STRATEGY_ID, 'version': policy.VERSION, 'target_date': str(target), 'rank': rank,
            'city_key': c['city_key'], 'call_id': str(c['call_id']), 'band_id': str(c['band_id']),
            'bucket': c.get('bucket'), 'token_yes': str(c['token_yes']), 'token_no': str(c['token_no']),
            'shares': str(c['shares']), 'all_in': str(c['all_in']), 'p_no': str(c['p_no']), 'edge': str(c['edge']),
            'quote_pair_at': c['clock'],
            'detail': {'start_ask': str(c['start_ask']), 'local_freeze': c['local_freeze'], 'zone': c['zone'],
                       'station': c['station'], 'yes_quote': c['yes_quote'], 'no_quote': c['no_quote'],
                       'yes_snapshot': c['yes_snapshot'], 'no_snapshot': c['no_snapshot'],
                       'quotes_are': 'historical checkpoint quotes, not live'}}
