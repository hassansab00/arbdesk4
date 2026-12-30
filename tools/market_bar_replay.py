"""Replay market-bar-v1 with the live code on the archive's captured YES and NO books.

    PYTHONPATH=scripts python tools/market_bar_replay.py --archive ../arbdesk4-archive-001

For each trade date after 16 Nov (when All-City NO's city rates were pinned), the evening calls and their direct
quotes go through all_city_no.picks.new_picks and freeze_ledger.decide.assemble twice: with the rule each used
until 26 Dec, and with the rules from 1 Jan: market_bar for the daily pick and All-City's 2nd and 3rd, agreement for
FreezeLedger's 2nd and 3rd, and one_side between them. A and B are refitted for every date on calls settled before that date's first
call, so no date is scored by a fit that saw it. The live constants use every date and are printed last.

Fills are the direct asks at the call's own quote, with fees. Not checked: other traders taking the depth.
FreezeLedger's books are the paired captures of the same calls, not the ones its own step would have taken.
MIN_P was chosen after looking at these dates (0.70 to 0.85 were compared), so the picks made live are the test.
"""
import argparse
import collections
import csv
import datetime as dt
import glob
import gzip
import math
import os
import random

import all_city_no_replay
import freeze_ledger_replay
import market_bar
from all_city_no import evaluate, picks, policy
from freeze_ledger import agreement, build, calibration, decide, one_side
from freeze_ledger import policy as fl_policy
from original_side_finance import budget_order

FIRST = '2026-11-17'
RIDGE = 10.0


def fit(rows):
    """(A, B): logistic on logit(ask), ridge toward the ask itself. Newton, two parameters."""
    data = [(math.log(a / (1 - a)), 1.0 if r['hit'] else 0.0) for r in rows
            for a in (min(1 - market_bar.CLIP, max(market_bar.CLIP, r['ask'])),)]
    a, b = 0.0, 1.0
    for _ in range(25):
        g0, g1, h00, h01, h11 = RIDGE * a, RIDGE * (b - 1), RIDGE, 0.0, RIDGE
        for x, y in data:
            p = 1 / (1 + math.exp(-(a + b * x)))
            w = p * (1 - p)
            g0, g1 = g0 + p - y, g1 + (p - y) * x
            h00, h01, h11 = h00 + w, h01 + w * x, h11 + w * x * x
        det = h00 * h11 - h01 * h01
        a, b = a - (h11 * g0 - h01 * g1) / det, b - (h00 * g1 - h01 * g0) / det
    return a, b


def winners(archive):
    out = {}
    for path in glob.glob(os.path.join(archive, 'data', 'mirror', 'resolution_verdicts', '*.gz')):
        with gzip.open(path, 'rt', newline='') as handle:
            for r in csv.DictReader(handle):
                out[r['condition_id']] = r['winning_token']
    return out


def report(name, rows):
    """rows: (date, won, claimed chance, cost a share)."""
    if not rows:
        return print(f'{name}: none')
    n, days = len(rows), collections.defaultdict(list)
    for d, w, _, c in rows:
        days[d].append(w - c)
    rng, keys = random.Random(1), list(days)
    boot = sorted(sum(sum(days[d]) for d in s) / sum(len(days[d]) for d in s)
                  for s in ([rng.choice(keys) for _ in keys] for _ in range(4000)))
    print(f'{name}: {sum(r[1] for r in rows)} of {n} won on {len(days)} dates, claimed {sum(r[2] for r in rows) / n:.1%}, '
          f'cost {sum(r[3] for r in rows) / n:.3f}, {sum(r[1] - r[3] for r in rows) / n:+.3f} a share '
          f'(90% {boot[200]:+.3f} to {boot[3800]:+.3f})')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--archive', required=True)
    args = p.parse_args(argv)
    import agreement_replay                                                     # it imports this module
    policy.ACTIVATED_AT = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)      # the archive's earlier dates too
    agreement.FIRST_TARGET = agreement.DAILY_UNTIL = dt.date.min               # from 1 Jan: the daily pick is market_bar's,
    frozen = agreement_replay.frozen(args.archive)                             # the 2nd and 3rd are agreement.py's
    calls, quotes, books = all_city_no_replay.load(args.archive)
    calls = {str(c['call_id']): c for c in calls if c.get('checkpoint') == policy.CHECKPOINT}
    by_call = collections.defaultdict(dict)
    for q in quotes:
        if str(q['call_id']) in calls:
            by_call[str(q['call_id'])][q['attempt_id']] = q
    by_date = collections.defaultdict(list)
    for c in calls.values():
        by_date[str(c['target_date'])].append(c)
    won = winners(args.archive)
    asks = freeze_ledger_replay.call_asks(args.archive)
    rows = [dict(r, ask=asks[r['checkpoint_id']]) for r in freeze_ledger_replay.calls(args.archive)
            if asks.get(r['checkpoint_id']) and 0 < asks[r['checkpoint_id']] < 1 and r['settled_at'] is not None]
    record = {r['checkpoint_id']: r for r in rows}
    alike = collections.defaultdict(list)
    for r in rows:
        alike[calibration.price_band(r['ask'])].append(r)
    clashes = []
    result, live = collections.defaultdict(list), (market_bar.A, market_bar.B)
    for date in sorted(d for d in by_date if d >= FIRST):
        day = by_date[date]
        settled = {str(c['call_id']): won.get(c['identity'].get('condition_id')) for c in day}
        if not all(settled.values()):
            continue
        start = min(evaluate._at(c['frozen_at']).timestamp() for c in day)
        market_bar.A, market_bar.B = fit([r for r in rows if r['settled_at'] < start and r['target_date'] < date])
        qs = [q for c in day for q in by_call[str(c['call_id'])].values()]
        for rule, first in (('old', dt.date.max), ('new', dt.date.min)):
            market_bar.FIRST_TARGET = one_side.FIRST_TARGET = first
            stored = []
            for hour in sorted({str(c['frozen_at'])[:13] for c in day}):          # run by run, as the tick does
                seen = [c for c in day if str(c['frozen_at'])[:13] <= hour]
                stored += picks.new_picks(date, seen, qs, books, stored)
            for r in stored:
                cost = float(r['all_in']) / float(r['shares'])
                result[f'All-City NO {"main" if r["rank"] == 1 else "2nd and 3rd"}, {rule}'].append(
                    (date, int(settled[r['call_id']] == r['token_no']), float(r['p_no']), cost))
            taken, extras = {}, []
            for hour in sorted({str(c['frozen_at'])[:13] for c in day}):
                batch, at = [], None
                for city, c in evaluate.first_calls(day, date).items():
                    if str(c['frozen_at'])[:13] != hour or city in fl_policy.RESEARCH_ONLY:
                        continue
                    r, side = record.get(str(c['call_id'])), {}
                    for q in sorted(by_call[str(c['call_id'])].values(), key=lambda q: str(q.get('received_at'))):
                        if q['status'] == 'captured' and q['quote_kind'] == 'direct':
                            side.setdefault(q['side'], q)
                    if r is None or len(side) < 2:
                        continue
                    got = max(evaluate._at(q['received_at']) for q in side.values())
                    at = got if at is None else max(at, got)
                    batch.append((city, c, r, side))
                priced = []
                for city, c, r, side in batch:
                    try:
                        cal = calibration.conservative_at_price(alike[calibration.price_band(r['ask'])], city, date,
                                                                r['decided_at'], r['ask'])
                    except calibration.ColdStart:
                        continue
                    ident = c['identity']
                    priced.append(decide.evaluate({
                        'city_key': city, 'target_date': date, 'freeze_at': build.freeze_at(date, ident['timezone']),
                        'call': dict(frozen.get(r['checkpoint_id']) or {}, ask=r['ask']), 'band_id': ident['predicted_band_id'], 'calibration': cal,
                        'bucket_lower_c': None, 'bucket_upper_c': None, 'unit': ident.get('unit'), 'tradeable': True,
                        'books': {s: evaluate.book_for_sizing(books[q['snapshot_id']]) for s, q in side.items()}},
                        at, budget_order))
                if not priced:
                    continue
                sites = {e['city_key']: {'city_key': e['city_key'], 'icao': None, 'lat': None, 'lon': None} for e in priced}
                priced = [dict(e, qualifies=False) if e['status'] == 'Priced' else e for e in priced]  # the daily pick alone
                ranks = [x['rank'] for x in stored if str(x['quote_pair_at'])[:13] < hour]        # what All-City held by then
                decisions, entries = decide.assemble(priced, taken, {}, sites, {}, at, {date: ranks})
                if rule == 'new':
                    extras += sorted((-d['market_bar']['p'], d['city_key'], d['market_bar']['side'],
                                      float(d['quotes'][d['market_bar']['side']]['cost_per_share']))
                                     for d in decisions if d.get('market_bar'))
                for e in entries:
                    taken.setdefault((e['ledger'], date), []).append(e)
                    d = next(d for d in decisions if d['city_key'] == e['city_key'])
                    c = next(c for city, c, _, _ in batch if city == e['city_key'])
                    result[f'FreezeLedger daily pick, {rule}'].append(
                        (date, int(settled[str(c['call_id'])] == c['identity'][f'token_{e["side"].lower()}']),
                         float(d['calibration']['p_yes' if e['side'] == 'YES' else 'p_no']), float(e['cost_per_share'])))
            calls_by_city, daily = evaluate.first_calls(day, date), [e for es in taken.values() for e in es]
            shown = [x for x in extras if x[1] not in {e['city_key'] for e in daily}][:2]
            for p_neg, city, side, cost in shown:
                c = calls_by_city[city]
                result['FreezeLedger 2nd and 3rd, new'].append(
                    (date, int(settled[str(c['call_id'])] == c['identity'][f'token_{side.lower()}']), -p_neg, cost))
            if rule == 'new':
                yes = {e['city_key'] for e in daily if e['side'] == 'YES'} | {x[1] for x in shown if x[2] == 'YES'}
                clashes += [(date, r['city_key']) for r in stored if r['city_key'] in yes]
    for name in sorted(result):
        report(name, result[name])
    print(f'opposite sides of one temperature, new: {len(clashes)} {clashes}')
    a, b = fit(rows)
    print(f'live constants: A {a:.6f}, B {b:.6f} on {len(rows)} calls to {max(r["target_date"] for r in rows)}; '
          f'in the module: {live}')


if __name__ == '__main__':
    main()
