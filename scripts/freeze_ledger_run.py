"""FreezeLedger runner (freeze-ledger-v1). Paper only: it never places an order.

    python scripts/freeze_ledger_run.py decide [--at ISO-UTC] [--dry-run]
    python scripts/freeze_ledger_run.py settle [--dry-run]
    python scripts/freeze_ledger_run.py report [--at ISO-UTC] [--dry-run]
    python scripts/freeze_ledger_run.py night [--at ISO-UTC] [--dry-run]
    python scripts/freeze_ledger_run.py replace [--at ISO-UTC] [--dry-run]
    python scripts/freeze_ledger_run.py one [--at ISO-UTC] [--dry-run]

`decide` takes every city whose 18:00-local d1_eve freeze fell in the last 75
minutes: chooses its model on the record, locks the call's bucket, captures the
bucket's YES and NO books, prices both at one batch instant, and writes one
decision per city (Qualified, Fallback, Unpriced or Blocked) and the day's
entries. A city whose window closed with no decision gets a Blocked row saying
it was missed, at the time it is noticed. `settle` settles open entries from
the venue's winning token. `report` writes the 23:00 and 08:00 Asia/Beirut
reports once each. `night` settles the open night picks and, from 20:00 to 22:00
UTC, makes the next trade date's one pick (freeze_ledger/night.py). `replace`
settles the open replacement picks and adds one for each open pick whose live
chance has fallen under 20% (freeze_ledger/replacement.py). `one` settles, learns
and picks for the one daily method (freeze_ledger/one_method.py).
"""
import argparse
import datetime as dt
import json
import sys

from freeze_ledger import build, calibration, decide, night, one_method, one_side, policy, replacement, reports


def _now(at=None):
    return dt.datetime.fromisoformat(at.replace('Z', '+00:00')) if at else dt.datetime.now(dt.timezone.utc)


def capture(token_id, band_id, side, capture_book, persist):
    """A direct book for one side, stamped when it arrived; a reason string if it cannot be had."""
    requested = dt.datetime.now(dt.timezone.utc)
    try:
        book = capture_book({'token_id': token_id, 'band_id': band_id, 'side': side}, persist=persist)
    except Exception as error:  # noqa: BLE001 - every failure is a recorded reason, never a guessed price
        return f'book capture failed: {type(error).__name__}: {str(error)[:120]}'
    book = dict(book, requested_at=requested.isoformat(), received_at=dt.datetime.now(dt.timezone.utc).isoformat(),
                quote_kind='direct')
    book.pop('raw_book', None)
    book.pop('market_metadata', None)
    return book


def _rows_for_save(row):
    out = dict(row)
    out.update(policy_version=policy.VERSION, freeze_at=row['freeze_at'].isoformat()
               if isinstance(row['freeze_at'], dt.datetime) else row['freeze_at'])
    cal = row.get('calibration') or {}
    out.update(calibration_version=cal.get('version'), calibration_promoted=bool(cal.get('promoted', False)))
    for k in ('edge_yes', 'edge_no', 'edge'):
        if out.get(k) is not None:
            out[k] = str(out[k])
    return out


def cmd_decide(store, args, capture_book=None, budget=None, clock=None):
    clock = clock or (lambda: _now(args.at) if args.at else dt.datetime.now(dt.timezone.utc))
    now = clock()
    sites = build.roster(store.cities())
    targets = [str(now.date() + dt.timedelta(days=k)) for k in (0, 1, 2)]
    decided = store.decided(policy.VERSIONS, targets)
    due, missed = build.schedule(now, sites, targets, decided)
    out = {'due': len(due), 'missed': len(missed), 'decisions': [], 'entries': []}
    for city, target in missed:
        row = {'city_key': city, 'target_date': target, 'station': sites[city]['icao'],
               'freeze_at': build.freeze_at(target, sites[city]['zone']), 'status': 'Blocked',
               'reason': 'missed: no run inside the city-local d1_eve window; recorded when noticed, not backdated'}
        out['decisions'].append({'city': city, 'target': target, 'status': 'Blocked', 'reason': row['reason']})
        if not args.dry_run:
            store.save_decision(_rows_for_save(row))
    if not due:
        return out
    dates = sorted({t for _, t in due})
    ad4 = store.ad4_calls(dates)
    ptw = store.ptw_forecasts(dates)
    scores = [dict(r, settled_at=_unix(r['settled_at'])) for r in store.ptw_scores()]
    ad4_outcomes = [dict(r, settled_at=_unix(r['settled_at']))
                    for r in calibration.first_calls(store.ad4_outcomes())]
    markets = {}
    for m in store.markets(dates):
        markets.setdefault((m['city_key'], str(m['resolution_date'])), []).append(m)
    closed = store.market_state(dates)
    for ms in markets.values():
        for m in ms:
            m['closed'] = closed.get(m['market_id'], False)
    bands = store.bands([m['market_id'] for ms in markets.values() for m in ms]) if markets else {}
    candidates = [build.candidate(city, target, sites[city], ad4_calls=ad4, ptw_forecasts=ptw, matched=scores,
                                  ad4_outcomes=ad4_outcomes, ptw_outcomes=scores, markets=markets,
                                  bands_by_market=bands, now=now) for city, target in due]
    if capture_book is None:
        from paper_worker import capture_book
    if budget is None:
        from original_side_finance import budget_order as budget
    for c in candidates:
        if c['city_key'] in policy.RESEARCH_ONLY or c.get('block') or not c.get('calibration'):
            continue
        c['books'] = {'YES': capture(c['token_yes'], c['band_id'], 'YES', capture_book, not args.dry_run),
                      'NO': capture(c['token_no'], c['band_id'], 'NO', capture_book, not args.dry_run)}
    at = clock()  # the batch instant: every quote is judged at this one moment
    evaluated = [decide.evaluate(c, at, budget) for c in candidates]
    day_entries, history = {}, {}
    for e in store.book(policy.VERSION):
        history.setdefault(e['ledger'], []).append({'cost': e['cost'], 'pnl': e.get('pnl')})
        day_entries.setdefault((e['ledger'], str(e['target_date'])), []).append(
            {'city_key': e['city_key'], 'stake': str(e['stake']), 'cost': str(e['cost']),
             'entered_at': str(e['entered_at'])})
    all_city = store.all_city_ranks(dates) if any(one_side.applies(d) for d in dates) else {}
    decisions, entries = decide.assemble(evaluated, day_entries, history, sites, store.correlation(), at, all_city)
    ids = {}
    for row in decisions:
        out['decisions'].append({'city': row['city_key'], 'target': row['target_date'], 'status': row['status'],
                                 'model': row.get('model'), 'bucket': row.get('bucket'), 'side': row.get('side'),
                                 'edge': row.get('edge'), 'reason': row['reason']})
        if not args.dry_run:
            ids[(row['city_key'], row['target_date'])] = store.save_decision(_rows_for_save(row))
    for entry in entries:
        out['entries'].append(entry)
        if not args.dry_run:
            store.save_entry(dict(entry, policy_version=policy.VERSION,
                                  decision_id=ids[(entry['city_key'], entry['target_date'])]))
    return out


def _unix(value):
    if value is None:
        return None
    return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()


def cmd_settle(store, args):
    open_entries = [e for v in policy.VERSIONS for e in store.book(v) if e['state'] == 'open']
    rows = reports.settle(open_entries, store.band_resolution({e['band_id'] for e in open_entries}))
    if not args.dry_run:
        for r in rows:
            store.save_settlement(r)
    return {'open': len(open_entries), 'settled': len(rows), 'rows': rows}


def cmd_report(store, args):
    now = _now(args.at)
    todo = reports.due_reports(now, store.reports(policy.VERSION, None))
    out = []
    for kind, report_date, trade_date in todo:
        first = str(dt.date.fromisoformat(trade_date) - dt.timedelta(days=1))
        row = reports.build(kind, report_date, trade_date, store.decisions(policy.VERSION, first, trade_date),
                            store.book(policy.VERSION), store.balances(policy.VERSION), now)
        if not args.dry_run:
            store.save_report(row)
        out.append({'kind': kind, 'report_date': report_date, 'trade_date': trade_date,
                    'picks': len(row['payload']['picks']), 'sha256': row['payload_sha256']})
    return {'written' if not args.dry_run else 'would_write': out}


def cmd_night(store, args, capture_book=None, budget=None, clock=None):
    clock = clock or (lambda: _now(args.at))
    now = clock()
    book = store.night_book(night.VERSION)
    still_open = [p for p in book if p['state'] == 'open']
    settled = night.settle(still_open, store.band_resolution({p['band_id'] for p in still_open})) if still_open else []
    if not args.dry_run:
        for r in settled:
            store.save_night_settlement(r)
    out = {'open': len(still_open), 'settled': len(settled), 'rows': settled, 'pick': None}
    target = night.target_for(now)
    if target is None:
        return dict(out, reason='outside 20:00-22:00 UTC')
    if any(str(p['target_date']) == str(target) for p in book):
        return dict(out, reason=f'{target} already has its night pick')
    sites, calls = build.roster(store.cities()), store.ad4_calls([str(target)])
    markets = {}
    for m in store.markets([str(target)]):
        markets.setdefault(m['city_key'], []).append(m)
    closed = store.market_state([str(target)])
    single = {city: ms[0] for city, ms in markets.items() if len(ms) == 1 and city in sites}
    bands = store.bands([m['market_id'] for m in single.values()]) if single else {}
    quotes = store.night_quotes([str(b['band_id']) for bs in bands.values() for b in bs],
                                now - dt.timedelta(minutes=night.SNAPSHOT_MINUTES))
    cities = []
    for city, site in sorted(sites.items()):
        m = single.get(city)
        ladder = bands.get(m['market_id'], []) if m else []
        cities.append({'city_key': city, 'station': site['icao'], 'market_id': m['market_id'] if m else None,
                       'call': build.first_call(calls.get((city, str(target)), [])),
                       'closed': bool(m and closed.get(m['market_id'])),
                       'band_ids': [str(b['band_id']) for b in ladder], 'quotes': quotes,
                       'labels': {str(b['band_id']): b.get('band_label') for b in ladder},
                       'tokens': {str(b['band_id']): b.get('token_yes') for b in ladder}})
    skipped = {}
    if one_side.applies(target):
        cities, skipped = one_side.open_to_night(cities, store.dated_picks([str(target)]), now)
    candidates, passed = night.rank(cities, now)
    passed.update(skipped)
    smart = one_method.by_place(store.one_method_book(one_method.VERSION))
    against = {c['city_key'] for c in candidates
               if one_method.opposes(c['view']['band_id'], 'YES', smart.get((c['city_key'], str(target)), []))}
    candidates = [c for c in candidates if c['city_key'] not in against]
    passed.update({city: 'opposes a SmartPicks pick' for city in against})
    if capture_book is None:
        from paper_worker import capture_book
    if budget is None:
        from original_side_finance import budget_order as budget
    chosen, bought, tried = night.choose(
        candidates, lambda c: capture(c['tokens'][c['view']['band_id']], c['view']['band_id'], 'YES', capture_book,
                                      not args.dry_run), budget, clock)
    out.update(compared=len(cities), skipped=skipped, candidates=len(candidates), tried=tried)
    if chosen is None:
        return dict(out, reason='no city qualified: ' + (json.dumps(tried) if tried else 'none at or under 75c'))
    row = night.row(target, chosen, bought, candidates, passed, tried)
    if not args.dry_run:
        store.save_night_pick(row)
    return dict(out, pick=row)


def cmd_replace(store, args, capture_book=None, budget=None, clock=None):
    clock = clock or (lambda: _now(args.at))
    now = clock()
    book = store.replacement_book(replacement.VERSION)
    still_open = [p for p in book if p['state'] == 'open']
    settled = night.settle(still_open, store.band_resolution({p['band_id'] for p in still_open})) if still_open else []
    if not args.dry_run:
        for r in settled:
            store.save_replacement_settlement(r)
    out = {'open': len(still_open), 'settled': len(settled), 'rows': settled, 'fallen': 0, 'picks': [], 'none': {}}
    dates = [str(now.date() + dt.timedelta(days=k)) for k in (-1, 0, 1)]
    picks = store.dated_picks(dates)
    if not picks:
        return out
    decided = store.band_resolution({p['band_id'] for p in picks})
    live = [p for p in picks if (decided.get(str(p['band_id'])) or {}).get('resolution_state') != 'confirmed']
    since = now - dt.timedelta(minutes=replacement.SNAPSHOT_MINUTES)
    done = {(str(r['target_date']), r['for_city'], str(r['for_band_id']), r['for_side']) for r in book}
    lost = replacement.fallen(live, store.night_quotes([str(b) for b in {p['band_id'] for p in live}], since), now, done)
    out['fallen'] = len(lost)
    if not lost:
        return out
    dates = sorted({p['target_date'] for p in lost})
    sites, calls, markets = build.roster(store.cities()), store.ad4_calls(dates), {}
    for m in store.markets(dates):
        markets.setdefault((m['city_key'], str(m['resolution_date'])), []).append(m)
    closed = store.market_state(dates)
    single = {key: ms[0] for key, ms in markets.items() if len(ms) == 1 and key[0] in sites}
    bands = store.bands([m['market_id'] for m in single.values()]) if single else {}
    cities = {}
    for (city, date), m in sorted(single.items()):
        call = build.first_call(calls.get((city, date), []))
        top = next((b for b in bands.get(m['market_id'], [])
                    if call and call.get('inputs_ok', True) and str(b['band_id']) == str(call.get('top_band_id'))), None)
        if top:
            cities.setdefault(date, []).append({
                'city_key': city, 'station': sites[city]['icao'], 'market_id': m['market_id'], 'call': call,
                'closed': bool(closed.get(m['market_id'])), 'band_id': str(top['band_id']), 'bucket': top.get('band_label'),
                'tokens': {'YES': top.get('token_yes'), 'NO': top.get('token_no')}})
    quotes = store.night_quotes([c['band_id'] for cs in cities.values() for c in cs], since)
    if capture_book is None:
        from paper_worker import capture_book
    if budget is None:
        from original_side_finance import budget_order as budget
    taken = {}
    for p in picks + book:
        taken.setdefault(str(p['target_date']), set()).add(p['city_key'])
    smart = one_method.by_place(store.one_method_book(one_method.VERSION))
    read = {}                                           # a city's live books are read once a run
    for pick in lost:
        date, name = pick['target_date'], f"{pick['city_key']} {pick['target_date']}"
        candidates = [c for c in replacement.rank(cities.get(date, []), quotes, taken[date], now)
                      if not one_method.opposes(c['band_id'], c['side'], smart.get((c['city_key'], date), []))]
        tried = {}
        for c in candidates[:replacement.TRIES]:
            key = (date, c['city_key'])
            if key not in read:
                read[key] = {s: capture(c['tokens'][s], c['band_id'], s, capture_book, not args.dry_run)
                             for s in ('YES', 'NO')}
            bought = replacement.buy(read[key], c['side'], budget, clock())
            if isinstance(bought, str):
                tried[c['city_key']] = bought
                continue
            made = replacement.row(pick, c, bought, candidates, tried)
            taken[date].add(c['city_key'])
            out['picks'].append(made)
            if not args.dry_run:
                store.save_replacement_pick(made)
            break
        else:
            out['none'][name] = tried or 'no unpicked city is 75% likely at 90c or less'
    return out


def _ladder(bands):
    return {str(b['band_id']): int(b['band_index']) for b in bands if b.get('band_index') is not None}


def _single_markets(store, dates):
    markets = {}
    for m in store.markets(dates):
        markets.setdefault((m['city_key'], str(m['resolution_date'])), []).append(m)
    single = {key: ms[0] for key, ms in markets.items() if len(ms) == 1}
    return single, store.bands([m['market_id'] for m in single.values()]) if single else {}


def _learn_one(store, state, today):
    """The states after each date that is ready, oldest first; at most five a run."""
    out = []
    for _ in range(5):
        winners = {}

        def settled(day):
            made = {c['city_key'] for c in store.one_method_clock([day])}
            winners.update(store.one_method_winners(day))
            return len(made), len(winners)
        day = one_method.next_date(state, today, settled)
        if day is None:
            break
        calls = {}
        for c in sorted(store.one_method_calls([str(day)]), key=lambda c: (str(c['decided_at']), str(c['checkpoint_id']))):
            calls.setdefault(c['city_key'], c)
        single, bands = _single_markets(store, [str(day)])
        seen = []
        for city, c in calls.items():
            m = single.get((city, str(day)))
            if m and c['checkpoint_id'] in winners and city not in policy.RESEARCH_ONLY and c.get('inputs_ok', True):
                seen.append((one_method.features(c.get('market') or {}, c.get('probs') or {},
                                                 _ladder(bands.get(m['market_id'], [])), c['top_band_id']),
                             winners[c['checkpoint_id']]))
        state = one_method.learn(state, seen, day)
        out.append(state)
    return out


def cmd_one(store, args, capture_book=None, budget=None, clock=None):
    clock = clock or (lambda: _now(args.at))
    now = clock()
    book = store.one_method_book(one_method.VERSION)
    still_open = [p for p in book if p['state'] == 'open']
    settled = night.settle(still_open, store.band_resolution({p['band_id'] for p in still_open})) if still_open else []
    if not args.dry_run:
        for r in settled:
            store.save_one_method_settlement(r)
    out = {'open': len(still_open), 'settled': len(settled), 'rows': settled, 'learned': [], 'picks': [], 'passed': {}}
    fit_id, state = store.one_method_fit(one_method.VERSION)
    if state is None:
        return dict(out, reason='no starting fit in one_method_fits')
    for state in _learn_one(store, state, now.date()):
        out['learned'].append({'through': state['through'], 'calls': state['learned']})
        if not args.dry_run:
            store.save_one_method_fit(state)
            fit_id = store.one_method_fit(one_method.VERSION)[0]
    dates = [str(d) for d in (now.date() + dt.timedelta(days=k) for k in (0, 1, 2)) if d >= one_method.FIRST_TARGET]
    fresh = one_method.due(store.one_method_clock(dates), now) if dates else []
    if not fresh:
        return dict(out, reason='no city locked in the last 45 minutes')
    sites, closed = build.roster(store.cities()), store.market_state(dates)
    single, bands = _single_markets(store, sorted({str(c['target_date']) for c in fresh}))
    recorded, count, found = {}, {}, []
    for p in store.dated_picks(dates):
        recorded.setdefault((p['city_key'], str(p['target_date'])), []).append(p)
    for p in book:
        count.setdefault(str(p['target_date']), []).append(p['tier'])
    mine = {(p['city_key'], str(p['target_date'])) for p in book}
    for c in store.one_method_calls(dates, [c['checkpoint_id'] for c in fresh]):
        key = (c['city_key'], str(c['target_date']))
        m = single.get(key)
        if key in mine:
            continue
        if not m or key[0] not in sites or closed.get(m['market_id']):
            out['passed'][key[0]] = 'no single open market'
            continue
        ladder = {str(b['band_id']): b for b in bands.get(m['market_id'], [])}
        feats = one_method.features(c.get('market') or {}, c.get('probs') or {}, _ladder(ladder.values()), c['top_band_id'])
        sides = feats if isinstance(feats, str) else one_method.sides(state, feats)
        if isinstance(sides, str) or not sides:
            out['passed'][key[0]] = sides or 'no side beats its price by half a cent at 50c to 90c'
            continue
        best = sides[0]
        against = one_method.opposes(best['band_id'], best['side'], recorded.get(key, []))
        if against:
            out['passed'][key[0]] = f"opposes {against['strategy']}'s {against.get('side')} {against.get('bucket') or ''}".strip()
            continue
        band = ladder[best['band_id']]
        best['feat'], best['top'] = feats[best['band_id']], c['top_band_id']
        best['token_id'] = band['token_yes' if best['side'] == 'YES' else 'token_no']
        found.append((str(c['target_date']), -best['edge'], key[0], c, m, band, best))
    if capture_book is None:
        from paper_worker import capture_book
    if budget is None:
        from original_side_finance import budget_order as budget
    for rank, (date, _, city, c, m, band, best) in enumerate(sorted(found, key=lambda f: f[:3]), 1):
        kind = one_method.tier(best['edge'])
        full = one_method.room(kind, count.setdefault(date, []))
        if full:
            out['passed'][city] = full
            continue
        bought = one_method.buy(capture(best['token_id'], best['band_id'], best['side'], capture_book, not args.dry_run),
                                best['p'], budget, clock(), one_method.MARGINS[kind])
        if isinstance(bought, str):
            out['passed'][city] = bought
            continue
        made = one_method.row(c, sites[city]['icao'], m['market_id'], band.get('band_label'), best, bought, fit_id, rank)
        made['detail']['double_confirmed'] = one_method.double_confirmed(best, best['feat'], best['top'],
                                                                         bought['cost_per_share'])
        out['picks'].append(made)
        count[date].append(kind)
        if not args.dry_run:
            store.save_one_method_pick(made)
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('command', choices=('decide', 'settle', 'report', 'night', 'replace', 'one'))
    p.add_argument('--at')
    p.add_argument('--dry-run', action='store_true')
    args = p.parse_args(argv)
    from common import log_run
    from freeze_ledger.store import Store
    store = Store()
    result = {'decide': cmd_decide, 'settle': cmd_settle, 'report': cmd_report,
              'night': cmd_night, 'replace': cmd_replace, 'one': cmd_one}[args.command](store, args)
    print(json.dumps(result, default=str, indent=1))
    if not args.dry_run:
        log_run('freeze_ledger_' + args.command, 'ok', len(result.get('decisions', result.get('rows', []))) or 0,
                {k: v for k, v in result.items() if k not in ('decisions', 'entries', 'rows')}
                | {'calibration': calibration.VERSION, 'calibration_promoted': calibration.PROMOTED})
    return 0


if __name__ == '__main__':
    sys.exit(main())
