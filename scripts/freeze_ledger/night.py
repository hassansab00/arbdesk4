"""FreezeLedger's night pick (freeze-ledger-night-v1): one YES a night, chosen from every city locked by then. Pure.

Hassan, 24 Dec: "Yes build the night pick". The daily pick goes to the first batch that prices anything, so it
is nearly always an Asian city chosen before most cities have locked. The night pick waits until 20:00 UTC
(22:00 Beirut in winter) and compares every city whose d1_eve call is already saved, at the prices of that hour:

  1. the market's favourite is the bucket with the largest share of the ladder's mid prices, over a complete
     ladder quoted in the last SNAPSHOT_MINUTES;
  2. a city is a candidate only if ArbDesk4's first d1_eve call has the same top bucket;
  3. its YES ask is at most ASK_MAX;
  4. candidates rank by the market's probability; the first whose own live book still sells YES at or under
     ASK_MAX is bought, up to STAKE, from asks at or under ASK_MAX only.

It runs beside freeze-ledger-v2, changes none of its decisions, and draws on neither ledger's cash. Paper only.
ASK_MAX was chosen on the same 27 nights it was replayed on (tools/freeze_ledger_night_replay.py), so that
replay is not proof of a profit; the picks recorded from here on are the test.
"""
import datetime as dt
from decimal import Decimal

from . import policy

VERSION = 'freeze-ledger-night-v1'
OPEN_UTC, CLOSE_UTC = 20, 22        # the pick is made in [20:00, 22:00) UTC on the day before the trade date
SNAPSHOT_MINUTES = 90               # the ladder's quotes are at most this old when cities are compared
ASK_MAX = Decimal('0.75')
STAKE = Decimal('5.00')
TRIES = 5                           # live books read before the night is left without a pick
NOT_LOCKED = 'no usable d1_eve call saved yet'
BOARD = 10                          # candidates kept on the record


def target_for(now):
    """The trade date this instant may pick for, or None outside the window."""
    return now.date() + dt.timedelta(days=1) if OPEN_UTC <= now.hour < CLOSE_UTC else None


def market_view(band_ids, quotes, now):
    """{'band_id', 'prob', 'ask', 'observed_at'} of the market's favourite, or a reason string.

    quotes: {band_id: {'best_bid', 'best_ask', 'observed_at' (aware datetime)}}. A side with no order is 0 bid
    or 1 ask, as on the venue; a bucket with no fresh snapshot at all leaves the ladder incomplete.
    """
    oldest = now - dt.timedelta(minutes=SNAPSHOT_MINUTES)
    mids, seen = {}, []
    for band in band_ids:
        q = quotes.get(band)
        if q is None or not oldest <= q['observed_at'] <= now:
            return 'ladder not fully quoted in the last 90 minutes'
        bid = 0.0 if q['best_bid'] is None else float(q['best_bid'])
        ask = 1.0 if q['best_ask'] is None else float(q['best_ask'])
        mids[band] = (bid + ask) / 2
        seen.append(q['observed_at'])
    total = sum(mids.values())
    if total <= 0:
        return 'ladder has no price'
    top = max(sorted(mids), key=lambda b: mids[b])
    ask = quotes[top]['best_ask']
    return {'band_id': top, 'prob': mids[top] / total, 'ask': None if ask is None else float(ask),
            'observed_at': min(seen)}


def rank(cities, now):
    """(candidates best first, {city: reason not a candidate}).

    cities: dicts with city_key, call (the first d1_eve call or None), band_ids, quotes, closed.
    """
    out, passed = [], {}
    for c in cities:
        city, call = c['city_key'], c.get('call')
        if city in policy.RESEARCH_ONLY:
            passed[city] = 'research-only city'
        elif not call or not call.get('inputs_ok', True) or not call.get('top_band_id'):
            passed[city] = NOT_LOCKED
        elif c.get('closed') or not c.get('band_ids'):
            passed[city] = 'no single open market'
        else:
            view = market_view(c['band_ids'], c['quotes'], now)
            if isinstance(view, str):
                passed[city] = view
            elif view['band_id'] != str(call['top_band_id']):
                passed[city] = 'our bucket is not the market favourite'
            elif view['ask'] is None or Decimal(str(view['ask'])) > ASK_MAX:
                passed[city] = 'YES ask over 75c'
            else:
                out.append(dict(c, view=view))
    return sorted(out, key=lambda c: (-c['view']['prob'], c['city_key'])), passed


def buy(book, budget, at):
    """The paper purchase from a live direct YES book, or a reason string. Never pays over ASK_MAX."""
    if isinstance(book, str):
        return book
    asks = [a for a in book.get('asks') or [] if Decimal(str(a['price'])) <= ASK_MAX]
    if not asks:
        return 'no live YES ask at or under 75c'
    try:
        _, result = budget(dict(book, asks=asks), STAKE, now=at)
    except ValueError as error:
        return str(error)
    shares, cost = Decimal(result['shares']), Decimal(result['filled_cost'])
    return {'shares': str(shares), 'cost': str(cost), 'fee': str(result['fee']),
            'cost_per_share': str((cost / shares).quantize(Decimal('0.000001'))),
            'best_ask': str(min(Decimal(str(a['price'])) for a in asks)), 'snapshot_id': book['snapshot_id'],
            'observed_at': book['observed_at'], 'received_at': book['received_at']}


def choose(candidates, capture, budget, clock):
    """(winning candidate, purchase, tried reasons). capture(candidate) -> book or reason, read once each."""
    tried = {}
    for c in candidates[:TRIES]:
        got = buy(capture(c), budget, clock())
        if isinstance(got, dict):
            return c, got, tried
        tried[c['city_key']] = got
    return None, None, tried


def row(target, chosen, bought, candidates, passed, tried):
    call, view = chosen['call'], chosen['view']
    reasons = {}
    for why in passed.values():
        reasons[why] = reasons.get(why, 0) + 1
    return {'policy_version': VERSION, 'target_date': str(target), 'city_key': chosen['city_key'],
            'station': chosen['station'], 'market_id': str(chosen['market_id']), 'band_id': view['band_id'],
            'bucket': chosen['labels'].get(view['band_id']), 'token_id': str(chosen['tokens'][view['band_id']]),
            'checkpoint_id': str(call['checkpoint_id']), 'call_decided_at': str(call['decided_at']),
            'model_prob': call.get('top_prob'), 'market_prob': round(view['prob'], 6),
            'market_seen_at': view['observed_at'].isoformat(), 'shares': bought['shares'], 'cost': bought['cost'],
            'fee': bought['fee'], 'best_ask': bought['best_ask'], 'snapshot_id': bought['snapshot_id'],
            'detail': {'compared': len(candidates) + sum(w not in (NOT_LOCKED, 'research-only city')
                                                              for w in passed.values()),
                       'candidates': len(candidates),
                       'not_candidates': reasons, 'tried_first': tried,
                       'board': [{'city': c['city_key'], 'bucket': c['labels'].get(c['view']['band_id']),
                                  'market_prob': round(c['view']['prob'], 4), 'ask': c['view']['ask']}
                                 for c in candidates[:BOARD]],
                       'book_received_at': bought['received_at']}}


def settle(open_picks, resolutions):
    """Settlement rows from the venue's confirmed winning token only."""
    out = []
    for p in open_picks:
        r = resolutions.get(str(p['band_id']))
        if not r or r.get('resolution_state') != 'confirmed' or not r.get('winning_token'):
            continue
        payout = int(str(r['winning_token']) == str(p['token_id']))
        out.append({'pick_id': p['pick_id'], 'winning_token': str(r['winning_token']), 'payout_per_share': payout,
                    'pnl': str(Decimal(str(p['shares'])) * payout - Decimal(str(p['cost']))),
                    'confirmed_at': r.get('confirmed_at')})
    return out
