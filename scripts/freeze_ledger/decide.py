"""The decision for each city and the day's paper entries. Pure: no network, no database.

For each city frozen in this batch:
  1. research-only city, a run outside the city's d1_eve window, no call from
     the chosen model, no single verified market, a decided or closed market,
     or a station reading that already contradicts the bucket  -> Blocked;
  2. price BOTH sides of the locked bucket from their own captured books at one
     batch instant (original_side_finance.budget_order: direct depth, venue
     minimum in shares, fees per level rounded half-up to 5 dp, a book older
     than 120 s at that instant is expired), at the slot stake, or at the single
     $5 maximum when the venue minimum needs more;
  3. edge per share = conservative probability - (cost incl. fees / shares)
     - 1c slippage, per side; the side with the larger edge is the city's pick.
     Neither side priced -> Unpriced.

Then the day (target date), per ledger, with what earlier batches already took:
  qualified  edge >= 6c. The first batch with a qualifier takes slot 1 (its best
             edge); a later batch can take slot 2 only, $2.50, independent of
             slot 1, and only if slot 1 is a $2.50 entry. $5 a day at most.
             From trade date 3 Jan NO only (policy.NO_CHEAP_YES_FROM).
  fallback   Hassan's daily pick whatever the edge: the first batch that prices
             anything takes its best edge, one entry a day. From trade date 27 Dec
             it is the first batch with a side that clears market_bar.py, and its
             likeliest such side; a day where nothing clears has no pick.
             For 31 Dec alone the side had to pass agreement.py instead: YES, where our
             model and the market name the same temperature at 65c to 75c. From 31 Dec
             agreement.py is what the page's secondary and tertiary picks pass.
  From 1 Jan no pick opposes another in the same city (one_side.py).
  Both ledgers: $30 bankroll each, counting open entries at cost.
Every city gets exactly one decision row: Qualified, Fallback, Unpriced or
Blocked, with the reason.
"""
import datetime as dt
import math
from decimal import Decimal

import market_bar

from . import agreement, one_side, policy


def contradiction(bucket_lower_c, bucket_upper_c, observed_max_c, unit):
    """Why the station already decided this bucket, or None.

    A day maximum can only rise. Once the station's reading, as the contract
    rounds it, is above the bucket, YES cannot win and the outcome is decided:
    no entry on either side. (Kuala Lumpur: 34 C rules out a 32 C or 33 C YES.)
    """
    if observed_max_c is None:
        return None
    reading = observed_max_c if unit == 'C' else observed_max_c * 1.8 + 32
    settled_reading = math.floor(reading + 0.5)
    upper = bucket_upper_c if unit == 'C' else (None if bucket_upper_c is None else bucket_upper_c * 1.8 + 32)
    if upper is not None and settled_reading >= upper:
        return f'contradicted by the station: {settled_reading} {unit} observed, above the bucket'
    return None


def price_side(book, budget, at):
    """{'ok': True, ...budget...} or {'ok': False, 'reason': ...}, trying a slot, then the single maximum."""
    if book is None:
        return {'ok': False, 'reason': 'no direct book captured'}
    if isinstance(book, str):
        return {'ok': False, 'reason': book}
    last = None
    for stake, single in ((policy.SLOT_STAKE, False), (policy.SINGLE_MAX, True)):
        try:
            order, result = budget(book, stake, now=at)
        except ValueError as error:
            last = str(error)
            if last == 'allocation_below_venue_minimum':
                continue
            return {'ok': False, 'reason': last, 'snapshot_id': book.get('snapshot_id')}
        shares, cost = Decimal(result['shares']), Decimal(result['filled_cost'])
        return {'ok': True, 'stake': str(stake), 'needs_single': single, 'shares': str(shares),
                'cost': str(cost), 'fee': result['fee'], 'cost_per_share': str((cost / shares).quantize(Decimal('0.000001'))),
                'payout_if_win': result['payout_if_win'], 'profit_if_win': result['profit_if_win'],
                'loss_if_lose': result['loss_if_lose'], 'limit_price': order['limit_price'],
                'snapshot_id': book.get('snapshot_id'), 'observed_at': book.get('observed_at'),
                'received_at': book.get('received_at'), 'token_id': book.get('token_id'),
                'fee_rate': book.get('fee_rate'), 'min_order_size': book.get('min_order_size'),
                'best_ask': min((x['price'] for x in book.get('asks') or []), key=Decimal, default=None)}
    return {'ok': False, 'reason': last or 'unpriced', 'snapshot_id': book.get('snapshot_id')}


def evaluate(candidate, at, budget):
    """One city's decision before the day's slots: blocked, unpriced, or a priced pick."""
    c = candidate
    base = {k: c.get(k) for k in ('city_key', 'target_date', 'station', 'freeze_at', 'model', 'selection',
                                  'call', 'market_id', 'band_id', 'bucket', 'calibration')}
    if c['city_key'] in policy.RESEARCH_ONLY:
        return dict(base, status='Blocked', reason='research-only city: never selected automatically')
    freeze = c['freeze_at']
    if at < freeze or at > freeze + dt.timedelta(minutes=policy.WINDOW_MINUTES):
        return dict(base, status='Blocked', reason='outside the city-local d1_eve window: too late or too early')
    if c.get('block'):
        return dict(base, status='Blocked', reason=c['block'])
    why = contradiction(c['bucket_lower_c'], c['bucket_upper_c'], c.get('observed_max_c'), c['unit'])
    if why:
        return dict(base, status='Blocked', reason=why)
    if not c.get('tradeable', False):
        return dict(base, status='Blocked', reason='market decided, closed or not accepting orders')
    cal = c['calibration']
    p = {'YES': Decimal(str(cal['p_yes'])), 'NO': Decimal(str(cal['p_no']))}
    quotes, edges = {}, {}
    for side in ('YES', 'NO'):
        q = price_side(c['books'].get(side), budget, at)
        quotes[side] = q
        if q['ok']:
            edges[side] = p[side] - Decimal(q['cost_per_share']) - policy.SLIPPAGE
    out = dict(base, quotes=quotes, edge_yes=edges.get('YES'), edge_no=edges.get('NO'))
    if not edges:
        return dict(out, status='Unpriced', reason='neither side priced: YES ' + quotes['YES']['reason']
                    + '; NO ' + quotes['NO']['reason'])
    side = max(edges, key=lambda s: (edges[s], s == 'NO'))  # equal edges: NO, the side accuracy defaults to
    return dict(out, status='Priced', side=side, edge=edges[side], qualifies=edges[side] >= policy.EDGE_MIN)


def distance_km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def nationality(icao):
    """ICAO nationality prefix: one letter for K (US), C (Canada), Y (Australia), Z (China); else two."""
    icao = (icao or '').upper()
    return icao[:1] if icao[:1] in ('K', 'C', 'Y', 'Z') else icao[:2]


def independent(a, b, correlation):
    """a, b: dicts with city_key, icao, lat, lon. correlation: {(x, y): (rho, n_days)}."""
    rec = correlation.get((a['city_key'], b['city_key'])) or correlation.get((b['city_key'], a['city_key']))
    if rec and rec[1] is not None and rec[1] >= policy.RHO_MIN_DAYS and rec[0] is not None:
        ok = abs(rec[0]) < policy.RHO_MAX
        return ok, f'forecast-error correlation {rec[0]:.2f} over {rec[1]} days'
    km = distance_km((a['lat'], a['lon']), (b['lat'], b['lon']))
    ok = nationality(a['icao']) != nationality(b['icao']) and km > policy.MIN_KM
    return ok, f'no correlation record; {"different" if nationality(a["icao"]) != nationality(b["icao"]) else "same"} ' \
               f'ICAO nationality, {km:.0f} km apart'


def bankroll(ledger_rows):
    """Available cash: start + settled P&L - open entries at cost."""
    cash = policy.BANKROLL
    for r in ledger_rows:
        if r.get('pnl') is not None:
            cash += Decimal(str(r['pnl']))
        else:
            cash -= Decimal(str(r['cost']))
    return cash


def assemble(evaluated, day_entries, ledger_history, sites, correlation, batch_at, all_city=None):
    """Decision rows and new entries for one batch.

    evaluated: evaluate() results for this batch's cities (one target date each).
    day_entries: {(ledger, target_date): [entries already taken by earlier batches]}.
    ledger_history: {ledger: [every entry, with cost and pnl (None while open)]}.
    sites: {city_key: {city_key, icao, lat, lon}}.
    all_city: {target_date: the ranks All-City NO has already recorded for it}.
    """
    decisions, entries = [], []
    taken = {k: list(v) for k, v in day_entries.items()}
    history = {k: list(v) for k, v in ledger_history.items()}
    by_target = {}
    for e in evaluated:
        by_target.setdefault(str(e['target_date']), []).append(e)
    outcome, chosen, sides_held = {}, {}, {}

    def clash(e, side):
        """Why this side would oppose another pick, or None (one_side.py, from 1 Jan)."""
        target = str(e['target_date'])
        if not one_side.applies(target):
            return None
        if sides_held.get((e['city_key'], target), side) != side:
            return one_side.WHY_OPPOSITE
        return one_side.WHY_NOT if side == 'YES' and one_side.may_take_no(e, (all_city or {}).get(target, ())) else None

    for target, group in sorted(by_target.items()):
        priced = sorted((e for e in group if e['status'] == 'Priced'),
                        key=lambda e: (-e['edge'], e['city_key']))
        for ledger in policy.LEDGERS:
            day = taken.setdefault((ledger, target), [])
            pool = [e for e in priced if e['qualifies']] if ledger == 'qualified' else priced
            barred = ledger == 'fallback' and market_bar.applies(target)
            if barred:                                  # the day's pick from 27 Dec: the likeliest side past the bar
                sides = {e['city_key']: s for e in priced for s in (_past_bar(e),) if s}
                for e in priced:
                    if e['city_key'] not in sides:
                        outcome.setdefault(e['city_key'], {})[ledger] = (
                            agreement.WHY_NOT if agreement.daily(target) else
                            f'neither side is {market_bar.MIN_P:.0%} likely at {market_bar.MAX_COST:.2f} or less')
                pool = sorted((e for e in priced if e['city_key'] in sides),
                              key=lambda e: (-sides[e['city_key']]['p'], e['city_key']))
            notes = outcome
            for e in pool:
                if barred:
                    e = dict(e, side=sides[e['city_key']]['side'], edge=sides[e['city_key']]['edge'])
                if ledger == 'qualified' and e['side'] == 'YES' and \
                        dt.date.fromisoformat(target) >= policy.NO_CHEAP_YES_FROM:
                    notes.setdefault(e['city_key'], {}).setdefault(ledger, policy.WHY_NO_CHEAP_YES)
                    continue
                why = clash(e, e['side']) or _slot_for(ledger, e, day, sites, correlation, batch_at)
                if isinstance(why, str):
                    notes.setdefault(e['city_key'], {}).setdefault(ledger, why)
                    continue
                slot, stake_quote = why
                cash = bankroll(history.get(ledger, []))
                cost = Decimal(stake_quote['cost'])
                if cash < cost:
                    notes.setdefault(e['city_key'], {}).setdefault(ledger, f'bankroll: ${cash} available, '
                                                                           f'${cost} needed')
                    continue
                entry = {'ledger': ledger, 'city_key': e['city_key'], 'target_date': target, 'slot': slot,
                         'side': e['side'], 'band_id': e['band_id'], 'token_id': stake_quote['token_id'],
                         'stake': stake_quote['stake'], 'shares': stake_quote['shares'], 'cost': stake_quote['cost'],
                         'fee': stake_quote['fee'], 'cost_per_share': stake_quote['cost_per_share'],
                         'payout_if_win': stake_quote['payout_if_win'], 'profit_if_win': stake_quote['profit_if_win'],
                         'loss_if_lose': stake_quote['loss_if_lose'], 'snapshot_id': stake_quote['snapshot_id'],
                         'edge': str(e['edge']), 'entered_at': batch_at.isoformat()}
                entries.append(entry)
                day.append(entry)
                sides_held[(e['city_key'], target)] = e['side']
                history.setdefault(ledger, []).append({'cost': entry['cost'], 'pnl': None})
                notes.setdefault(e['city_key'], {})[ledger] = 'entered'
                if barred:
                    chosen[(e['city_key'], target)] = sides[e['city_key']]
                if ledger == 'fallback':
                    for other in pool:
                        if other['city_key'] != e['city_key']:
                            notes.setdefault(other['city_key'], {}).setdefault(
                                ledger, f'the day\'s fallback pick went to {e["city_key"]}')
                    break
    for e in evaluated:
        row = {k: v for k, v in e.items() if k not in ('qualifies', 'edge')}
        row['decided_at'] = batch_at.isoformat()
        if e['status'] != 'Priced':
            decisions.append(row)
            continue
        took = outcome.get(e['city_key'], {})
        row['edge'] = str(e['edge'])
        s = chosen.get((e['city_key'], str(e['target_date'])))
        x = _extra(e) if market_bar.applies(e['target_date']) else None
        if x and not clash(e, x['side']):              # what the page's secondary and tertiary picks read
            row['market_bar'] = {'version': x['version'], 'side': x['side'], 'p': x['p'], 'edge': str(x['edge'])}
        if took.get('qualified') == 'entered':
            row.update(status='Qualified', reason=f'edge {e["edge"]:.4f} >= {policy.EDGE_MIN}; entered in the '
                                                  f'qualified ledger'
                                                  + ('' if took.get('fallback') != 'entered' else '; also the fallback pick'
                                                     if not s else f'; also the day\'s pick, on {s["side"]}: {s["p"]:.0%} '
                                                                   f'likely from today\'s market price'))
        elif took.get('fallback') == 'entered' and (e['city_key'], str(e['target_date'])) in chosen:
            s = chosen[(e['city_key'], str(e['target_date']))]
            row.update(status='Fallback', side=s['side'], edge=str(s['edge']),
                       calibration={'version': s['version'], 'promoted': False, 'p_yes': s['p_yes'],
                                    'p_no': round(1 - s['p_yes'], 6), 'ask': s['ask'], 'conservative': e['calibration']},
                       reason=('the day\'s pick: our model and the market agree on this temperature, '
                               f'{s["p"]:.0%} likely, at {s["cost"]:.4f} a share' if s['version'] == agreement.VERSION
                               else f'the day\'s pick: {s["side"]} is the likeliest side of its batch, {s["p"]:.0%} '
                                    f'from today\'s market price, at {s["cost"]:.4f} a share')
                              + (f'; qualified: {took["qualified"]}' if took.get('qualified') else ''))
        elif took.get('fallback') == 'entered':
            row.update(status='Fallback', reason=f'the day\'s fallback pick: best edge of its batch ({e["edge"]:.4f})'
                                                 + ('' if e['qualifies'] else f', below {policy.EDGE_MIN}')
                                                 + (f'; qualified: {took["qualified"]}' if took.get('qualified') else ''))
        else:
            parts = [f'edge {e["edge"]:.4f}' + ('' if e['qualifies'] else f' below {policy.EDGE_MIN}')]
            for ledger in policy.LEDGERS:
                if took.get(ledger):
                    parts.append(f'{ledger}: {took[ledger]}')
            row.update(status='Blocked', reason='priced, not entered: ' + '; '.join(parts))
        decisions.append(row)
    return decisions, entries


def _past_bar(e):
    """The side of a priced city that clears its trade date's daily bar (market_bar; agreement on 31 Dec), else None."""
    if agreement.daily(e['target_date']):
        return agreement.side(e)
    ask = (e.get('call') or {}).get('ask')
    found = []
    for side in ('YES', 'NO'):
        q, p = e['quotes'][side], market_bar.chance(side, ask)
        if q['ok'] and market_bar.clears(p, q['cost_per_share']):
            found.append({'version': market_bar.VERSION, 'side': side, 'p': p, 'p_yes': market_bar.chance('YES', ask), 'ask': float(ask),
                          'cost': Decimal(q['cost_per_share']), 'edge': Decimal(str(p)) - Decimal(q['cost_per_share'])})
    return max(found, key=lambda s: s['p']) if found else None


def _extra(e):
    """The side a secondary or tertiary pick would take: agreement from 31 Dec, the daily bar before it."""
    return agreement.side(e) if agreement.applies(e['target_date']) else _past_bar(e)


def _slot_for(ledger, e, day, sites, correlation, batch_at):
    quote = e['quotes'][e['side']]
    if ledger == 'fallback':
        if day:
            return 'the day\'s fallback pick is already taken'
        return 1, quote
    if not day:
        return 1, quote
    if len(day) >= 2:
        return 'both slots taken'
    first = day[0]
    if first['entered_at'] == batch_at.isoformat():
        return 'slot 1 was taken in this batch; a second entry must come from a later batch'
    if Decimal(first['stake']) > policy.SLOT_STAKE:
        return 'slot 1 used the single $5 entry'
    if quote['needs_single']:
        return 'slot 2 is $2.50 and the venue minimum needs more'
    if Decimal(first['cost']) + Decimal(quote['cost']) > policy.DAILY_CAP:
        return f'daily cap ${policy.DAILY_CAP}'
    ok, why = independent(sites[first['city_key']], sites[e['city_key']], correlation)
    if not ok:
        return 'not independent of slot 1: ' + why
    return 2, quote
