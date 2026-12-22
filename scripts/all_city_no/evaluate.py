"""The pure All-City NO evaluator: no network, no database, no order route.

Per target date (see the handoff's runtime flow):
  1. each eligible city's first immutable d1_eve call, chosen before any quote is looked at;
  2. its paired original direct YES and NO receipts and books, validated;
  3. the direct NO ask ladder sized (three cheapest asks, $4.97-$5.00 all-in, recorded fee rule);
  4. p(NO) from the fixed city prior, edge = p(NO) - all-in cost per share;
  5. passing candidates ordered by the clock their quote pair completed, then city, then call id;
     the first one is entered if cash permits, otherwise an explicit zero-entry reason.
"""
import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo

from . import policy


def _at(value):
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value
    return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))


def p_no(city):
    """Fixed-prior probability that the city's first d1_eve bucket loses. Decimal, unrounded."""
    hits, eligible = policy.PRIORS[city]
    return (Decimal(eligible - hits) + policy.PRIOR_STRENGTH * policy.POOLED_NO_RATE) / Decimal(
        eligible + policy.PRIOR_STRENGTH)


def first_calls(calls, target_date):
    """{city: call}: the earliest d1_eve call per city for the target, by actual freeze then call id.

    Chosen before quotes are read: a later call never replaces the first because
    its quote looks better or the first's is missing.
    """
    out = {}
    for c in calls:
        if c.get('checkpoint') != policy.CHECKPOINT or str(c.get('target_date')) != str(target_date):
            continue
        key = (_at(c['frozen_at']), str(c['call_id']))
        if c['city_key'] not in out or key < out[c['city_key']][0]:
            out[c['city_key']] = (key, c)
    return {k: v[1] for k, v in out.items()}


def candidates_for(firsts, quotes, books):
    """Each first call evaluated, in city order."""
    by_call = {}
    for q in quotes:
        by_call.setdefault(q.get('call_id'), []).append(q)
    return [evaluate_call(c, by_call.get(c['call_id'], []), books) for _, c in sorted(firsts.items())]


def _reject(call, reason, **extra):
    return dict(city_key=call.get('city_key'), call_id=call.get('call_id'), status='rejected', reason=reason, **extra)


def book_for_sizing(stored):
    """The stored direct book in the shape budget_order reads, asks taken from the captured raw book."""
    raw = stored.get('raw_book') or {}
    return dict({k: v for k, v in stored.items() if k not in ('raw_book', 'market_metadata')},
                asks=raw.get('asks') or [], bids=raw.get('bids') or [])


def _metadata_reason(stored, call):
    """Why the captured market metadata cannot be verified for this call's market, or None."""
    from original_side_finance import quote_metadata
    meta, raw = stored.get('market_metadata') or {}, stored.get('raw_book') or {}
    ident = call['identity']
    if not meta or not raw:
        return 'market metadata or raw book not captured'
    if meta.get('conditionId') != ident.get('condition_id') or raw.get('market') != ident.get('condition_id'):
        return 'book or metadata is for another condition'
    if meta.get('closed') or not meta.get('active') or meta.get('acceptingOrders') is False:
        return 'market closed, inactive or not accepting orders'
    try:
        expected = quote_metadata(raw, meta)
    except ValueError as error:
        return f'fee or precision unverified: {error}'
    for key in ('fee_rate', 'tick_size', 'share_step', 'min_order_size', 'fee_formula', 'fee_rounding'):
        if str(stored.get(key)) != str(expected[key]) and Decimal(str(stored.get(key) or 'NaN')) != Decimal(
                str(expected[key])):
            return f'captured {key} {stored.get(key)} differs from the verified {expected[key]}'
    return None


def _decimal_equal(a, b):
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except Exception:  # noqa: BLE001
        return False


def validate_side(call, side, quote, book):
    """None, or why this side's receipt cannot be used. Times are the stored ones, never re-read."""
    ident, freeze = call['identity'], _at(call['frozen_at'])
    token = ident['token_yes'] if side == 'YES' else ident['token_no']
    if quote is None:
        return f'no {side} receipt'
    if quote.get('quote_kind') != 'direct' or quote.get('status') != 'captured' or quote.get('side') != side:
        return f'{side} receipt is not a captured direct {side} quote'
    if book is None:
        return f'{side} book {quote.get("snapshot_id")} not found'
    if book.get('snapshot_id') != quote.get('snapshot_id'):
        return f'{side} book does not match its receipt'
    if book.get('token_id') != token or (book.get('raw_book') or {}).get('asset_id', token) != token:
        return f'{side} book is for another token'
    if book.get('quote_kind', 'direct') != 'direct':
        return f'{side} book is not direct'
    requested, received = _at(quote.get('requested_at')), _at(quote.get('received_at'))
    observed = _at(book.get('observed_at'))
    if requested is None or received is None or observed is None:
        return f'{side} receipt is missing a time'
    if requested < freeze:
        return f'{side} requested before the freeze'
    if received < requested:
        return f'{side} received before it was requested'
    if (received - freeze).total_seconds() > policy.QUOTE_WINDOW_S:
        return f'{side} received {(received - freeze).total_seconds():.1f} s after the freeze, over {policy.QUOTE_WINDOW_S}'
    if observed > received:
        return f'{side} book observed after its receipt'
    if (received - observed).total_seconds() > policy.BOOK_AGE_S:
        return f'{side} book {(received - observed).total_seconds():.1f} s old at receipt, over {policy.BOOK_AGE_S}'
    if not book.get('tradeable'):
        return f'{side} book not tradeable'
    why = _metadata_reason(book, call)
    return f'{side}: {why}' if why else None


def size_no(no_book, at):
    """The NO purchase: the largest size within the three cheapest direct asks, $4.97-$5.00 all-in.

    Uses the existing verified adapter (original_side_finance.budget_order: step-aligned,
    venue minimum in shares, fee per executed level rounded half-up to 5 dp). Raises
    ValueError with the reason when no valid size exists. `at` is the NO receipt time.
    """
    from original_side_finance import budget_order
    book = book_for_sizing(no_book)
    asks = sorted(book['asks'], key=lambda a: Decimal(str(a['price'])))[:policy.NO_LEVELS]
    if not asks:
        raise ValueError('no direct NO asks')
    order, result = budget_order(dict(book, asks=asks), policy.COST_MAX, now=_at(at))
    cost = Decimal(result['filled_cost'])
    if not policy.COST_MIN <= cost <= policy.COST_MAX:
        raise ValueError(f'all-in cost {cost} outside {policy.COST_MIN}-{policy.COST_MAX}: depth within '
                         f'{policy.NO_LEVELS} asks too thin')
    shares = Decimal(result['shares'])
    return {'shares': shares, 'notional': Decimal(result['notional']), 'fee': Decimal(result['fee']),
            'all_in': cost, 'effective_cost': cost / shares, 'start_ask': Decimal(str(asks[0]['price'])),
            'levels': [{'price': str(f['price']), 'shares': str(f['shares']), 'notional': str(f.get('notional')),
                        'fee': str(f.get('fee'))} for f in result['fills']],
            'limit_price': order['limit_price']}


def evaluate_call(call, quotes, books, now=None):
    """One city's candidate: rejected with a reason, or passing/below with its numbers.

    quotes: this call's receipts; books: {snapshot_id: stored book}.
    """
    city = call['city_key']
    if city not in policy.PRIORS:
        return _reject(call, 'city not in the fixed prior registry')
    if city in policy.EXCLUDED:
        return _reject(call, 'excluded from selection (kept in the pooled prior only)')
    if call.get('eligibility') != 'eligible':
        return _reject(call, f'call eligibility: {call.get("eligibility")}')
    ident, freeze = call.get('identity') or {}, _at(call['frozen_at'])
    for key in ('station', 'timezone', 'token_yes', 'token_no', 'condition_id', 'market_id', 'predicted_band_id'):
        if not ident.get(key):
            return _reject(call, f'identity missing {key}')
    local_freeze = freeze.astimezone(ZoneInfo(ident['timezone']))
    target = dt.date.fromisoformat(str(call['target_date']))
    if local_freeze.date() != target - dt.timedelta(days=1):
        return _reject(call, f'freeze is on {local_freeze.date()} station-local, not the day before {target}')
    if freeze < policy.ACTIVATED_AT:
        return _reject(call, 'frozen before activation')
    pair = {}
    for side in ('YES', 'NO'):
        side_quotes = sorted((q for q in quotes if q.get('side') == side and q.get('call_id') == call['call_id']),
                             key=lambda q: (str(q.get('received_at')), str(q.get('attempt_id'))))
        captured = [q for q in side_quotes if q.get('status') == 'captured' and q.get('quote_kind') == 'direct']
        quote = captured[0] if captured else (side_quotes[0] if side_quotes else None)  # the original, never a later one
        why = validate_side(call, side, quote, books.get(quote.get('snapshot_id')) if quote else None)
        if why:
            return _reject(call, why)
        pair[side] = quote
    clock = max(_at(pair['YES']['received_at']), _at(pair['NO']['received_at']))
    no_book = books[pair['NO']['snapshot_id']]
    try:
        size = size_no(no_book, pair['NO']['received_at'])
    except ValueError as error:
        return _reject(call, f'NO not sizable: {error}', clock=clock.isoformat())
    p = p_no(city)
    edge = p - size['effective_cost']
    hits, eligible = policy.PRIORS[city]
    return {'city_key': city, 'call_id': call['call_id'], 'status': 'passing' if edge >= policy.EDGE_MIN else 'below',
            'reason': (f'edge {edge:.6f} >= {policy.EDGE_MIN}' if edge >= policy.EDGE_MIN
                       else f'edge {edge:.6f} below {policy.EDGE_MIN}'),
            'clock': clock.isoformat(), 'freeze_at': freeze.isoformat(), 'local_freeze': local_freeze.isoformat(),
            'zone': ident['timezone'], 'station': ident['station'], 'bucket': ident.get('predicted_band_label'),
            'band_id': ident['predicted_band_id'], 'condition_id': ident['condition_id'],
            'token_yes': ident['token_yes'], 'token_no': ident['token_no'],
            'yes_quote': pair['YES']['attempt_id'], 'no_quote': pair['NO']['attempt_id'],
            'yes_received_at': pair['YES']['received_at'], 'no_received_at': pair['NO']['received_at'],
            'yes_snapshot': pair['YES']['snapshot_id'], 'no_snapshot': pair['NO']['snapshot_id'],
            'prior': {'hits': hits, 'eligible': eligible, 'strength': policy.PRIOR_STRENGTH,
                      'pooled_no': str(policy.POOLED_NO_RATE)},
            'p_no': p, 'edge': edge, **size}


def order_key(candidate):
    return (candidate['clock'], candidate['city_key'], str(candidate['call_id']))


def select(candidates, cash):
    """(entry or None, reason). The first passing candidate in clock order, never the best edge."""
    passing = sorted((c for c in candidates if c['status'] == 'passing'), key=order_key)
    if not passing:
        tested = sum(1 for c in candidates if c['status'] in ('passing', 'below'))
        return None, (f'no qualifier: {tested} priced, none at edge >= {policy.EDGE_MIN}; '
                      f'{len(candidates) - tested} rejected')
    first = passing[0]
    if first['all_in'] > cash:
        return None, f'first qualifier {first["city_key"]} needs ${first["all_in"]}, ${cash} available'
    return first, f'first qualifier by quote-pair clock: {first["city_key"]} at {first["clock"]}'


def cash_available(entries, settlements, at):
    """Opening $30, less the all-in cost of every earlier entry, plus only payouts verified before `at`.

    entries: [{'entry_id', 'all_in', 'entered_at'}]; settlements: [{'entry_id', 'payout', 'verified_at'}].
    An open or later-resolved position is never borrowed against.
    """
    at = _at(at)
    cash = policy.BANKROLL
    for e in entries:
        if _at(e['entered_at']) < at:
            cash -= Decimal(str(e['all_in']))
    seen = set()
    for s in settlements:
        if s['entry_id'] in seen:
            continue                                # one credit per entry, whatever replays arrive
        if _at(s['verified_at']) < at and any(e['entry_id'] == s['entry_id'] and _at(e['entered_at']) < at
                                               for e in entries):
            cash += Decimal(str(s['payout']))
            seen.add(s['entry_id'])
    return cash


def decide(target_date, calls, quotes, books, entries=(), settlements=(), evidence_complete=True):
    """The one decision for a target date: an entry, or an explicit zero-entry reason."""
    firsts = first_calls(calls, target_date)
    candidates = candidates_for(firsts, quotes, books)
    passing = [c for c in candidates if c['status'] == 'passing']
    at = min((c['clock'] for c in passing), default=None)
    cash = cash_available(entries, settlements, at) if at else policy.BANKROLL
    entry, reason = select(candidates, cash)
    rejects = {}
    for c in candidates:
        if c['status'] == 'rejected':
            key = c['reason'].split(':')[0][:60]
            rejects[key] = rejects.get(key, 0) + 1
    return {'strategy_id': policy.STRATEGY_ID, 'version': policy.VERSION, 'target_date': str(target_date),
            'entry': entry, 'reason': reason, 'cash_before': cash, 'evidence_complete': evidence_complete,
            'calls': len(firsts), 'priced': sum(1 for c in candidates if c['status'] != 'rejected'),
            'passing': len(passing), 'reject_breakdown': rejects,
            'ordering': [(c['clock'], c['city_key'], str(c['call_id']), str(c['edge'])) for c in
                         sorted(passing, key=order_key)],
            'candidates': candidates}


def settle(entry, payout_no, verified):
    """Gross payout and P&L for a NO entry from a verified binary payout (1 or 0 per NO share)."""
    if not verified:
        return {'state': 'pending', 'payout': None, 'pnl': None}
    if payout_no not in (0, 1, Decimal(0), Decimal(1)):
        return {'state': 'blocked', 'payout': None, 'pnl': None}
    payout = entry['shares'] * Decimal(payout_no)
    return {'state': 'won' if payout_no == 1 else 'lost', 'payout': payout, 'pnl': payout - entry['all_in']}
