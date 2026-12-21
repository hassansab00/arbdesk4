"""FreezeLedger replay over the repository archive, with no look-ahead.

    python scripts/freeze_ledger_replay.py --archive ../arbdesk4-archive-001 [--json out.json]

What it measures, from archived rows only:

1. Calibration of the conservative candidate (calibration.VERSION, promotion blocked). For every
   city-day's first ArbDesk4 d1_eve call (fact_checkpoint_outcome), the
   conservative P(YES) and P(NO) of its bucket are computed from the outcomes
   that had settled before that call was decided and whose target date was
   earlier. Then they are scored against the settled result: hit rate, mean
   conservative probability, Brier, and a reliability table.
2. Quote coverage. For the call's bucket, does the archive hold a direct book
   observed inside the city's d1_eve window (18:00 city-local D-1 plus 75
   minutes) and not before the call? Counted separately for the YES token and
   the NO token (paper_book_evidence, by token), and for the hourly band
   snapshots (book_snapshots_full). A replay fill is only ever taken from such
   a book; where none exists the gap is reported and no price is invented.

What it does not do: model selection (PolyTherm fitted-weather forecasts have
no archived history before this build) and the All-City NO comparison (no
All-City NO paper record exists in the archive). Both are reported as blocked.
"""
import argparse
import csv
import datetime as dt
import glob
import gzip
import json
import os
import sys
from zoneinfo import ZoneInfo

from freeze_ledger import calibration, policy

csv.field_size_limit(10 ** 9)
BINS = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0000001]


def _ts(text):
    return dt.datetime.fromisoformat(str(text).replace('Z', '+00:00')).timestamp()


def _rows(archive, table, columns=None):
    for path in sorted(glob.glob(os.path.join(archive, 'data', 'mirror', table, '*.csv.gz'))):
        with gzip.open(path, 'rt', newline='') as handle:
            for row in csv.DictReader(handle):
                yield {k: row.get(k) for k in columns} if columns else row


def latest_cities(archive):
    paths = sorted(glob.glob(os.path.join(archive, 'data', 'mirror', 'cities', 'cities-*.csv.gz')))
    with gzip.open(paths[-1], 'rt', newline='') as handle:
        return {r['city_key']: r for r in csv.DictReader(handle)}, os.path.basename(paths[-1])


def calls(archive):
    """The first d1_eve call of each city-day that has a settled result."""
    by_id = {}
    for r in _rows(archive, 'fact_checkpoint_outcome'):
        by_id[r['checkpoint_id']] = r   # a later file's copy of the same row replaces the earlier
    rows = [r for r in by_id.values() if r['checkpoint'] == 'd1_eve' and r['hit'] in ('True', 'False') and r['settled_at']]
    out = []
    for r in calibration.first_calls(rows):
        out.append({'checkpoint_id': r['checkpoint_id'], 'city_key': r['city_key'], 'target_date': r['target_date'],
                    'decided_at': _ts(r['decided_at']), 'settled_at': _ts(r['settled_at']), 'hit': r['hit'] == 'True',
                    'n_bands': int(r['n_bands'] or 0)})
    return sorted(out, key=lambda r: (r['target_date'], r['city_key']))


def score(rows):
    """(scored, cold): each call's conservative probabilities from earlier settled calls only, and the calls
    the calibration refused because the pool was still too thin (they would be Blocked, not priced)."""
    scored, cold = [], []
    for r in rows:
        hits, n, pool_hits, pool_n = calibration.history(rows, r['city_key'], r['target_date'], r['decided_at'])
        try:
            c = calibration.conservative(hits, n, pool_hits, pool_n, max(r['n_bands'], 2))
        except calibration.ColdStart:
            cold.append(r)
            continue
        scored.append(dict(r, p_yes=c['p_yes'], p_no=c['p_no'], mean=c['a'] / (c['a'] + c['b']), city_n=n,
                           prior_source=c['prior_source']))
    return scored, cold


def summary(scored):
    def block(pairs):
        n = len(pairs)
        if not n:
            return {'n': 0}
        return {'n': n, 'mean_conservative': round(sum(p for p, _ in pairs) / n, 4),
                'observed_rate': round(sum(1 for _, y in pairs if y) / n, 4),
                'brier': round(sum((p - (1 if y else 0)) ** 2 for p, y in pairs) / n, 4),
                'reliability': [{'bin': f'{lo:.1f}-{min(hi, 1):.1f}', 'n': len(b),
                                 'mean_conservative': round(sum(p for p, _ in b) / len(b), 4),
                                 'observed_rate': round(sum(1 for _, y in b if y) / len(b), 4)}
                                for lo, hi in zip(BINS, BINS[1:])
                                for b in [[(p, y) for p, y in pairs if lo <= p < hi]] if b]}
    mature = [s for s in scored if s['city_n'] >= policy.MIN_MATCHED]
    return {'calls': len(scored), 'first_date': scored[0]['target_date'] if scored else None,
            'last_date': scored[-1]['target_date'] if scored else None,
            'yes_side': block([(s['p_yes'], s['hit']) for s in scored]),
            'no_side': block([(s['p_no'], not s['hit']) for s in scored]),
            'posterior_mean': block([(s['mean'], s['hit']) for s in scored]),
            'with_12_city_calls': {'yes_side': block([(s['p_yes'], s['hit']) for s in mature]),
                                   'no_side': block([(s['p_no'], not s['hit']) for s in mature])}}


def call_asks(archive):
    """{checkpoint_id: YES ask on the call's top bucket}, as each d1_eve call recorded it (fl-cal-v2's price)."""
    from freeze_ledger.build import call_ask
    out = {}
    for r in _rows(archive, 'prediction_checkpoints', ['checkpoint_id', 'checkpoint', 'top_band_id', 'market']):
        if r['checkpoint'] != 'd1_eve':
            continue
        try:
            market = json.loads(r['market'] or '{}')
        except ValueError:
            market = {}
        out[r['checkpoint_id']] = call_ask({'top_band_id': r['top_band_id'], 'market': market})
    return out


def price_replay(rows, asks):
    """v1 against fl-cal-v2 on the same calls, walk-forward, and the YES picks each would make.

    A pick here is research only: it is judged at the YES ask the call itself
    recorded, less 1c slippage, with no fee (the fee needs the venue's schedule
    at that time, which the archive does not hold). The NO side is scored for
    calibration only: the call recorded no NO ask, and 1 minus YES is never a
    price.
    """
    rows = [dict(r, ask=asks.get(r['checkpoint_id'])) for r in rows]
    priced = [r for r in rows if calibration.price_band(r['ask']) is not None]
    both, v2_cold = [], 0
    for r in priced:
        hist = calibration.history(rows, r['city_key'], r['target_date'], r['decided_at'])
        try:
            v1 = calibration.conservative(*hist)
        except calibration.ColdStart:
            continue
        try:
            v2 = calibration.conservative_at_price(rows, r['city_key'], r['target_date'], r['decided_at'], r['ask'])
        except calibration.ColdStart:
            v2_cold += 1
            v2 = None
        both.append((r, v1, v2))

    def picks(version):
        chosen = []
        for r, v1, v2 in both:
            c = v1 if version == 'v1' else v2
            if c is None:
                continue
            edge = c['p_yes'] - r['ask'] - float(policy.SLIPPAGE)
            if edge >= float(policy.EDGE_MIN):
                chosen.append((r, c['p_yes']))
        n = len(chosen)
        if not n:
            return {'n': 0}
        won = sum(1 for r, _ in chosen if r['hit'])
        cost = sum(r['ask'] + float(policy.SLIPPAGE) for r, _ in chosen)
        return {'n': n, 'claimed_p_yes': round(sum(p for _, p in chosen) / n, 4), 'won': round(won / n, 4),
                'mean_ask': round(sum(r['ask'] for r, _ in chosen) / n, 4),
                'research_pnl_per_share': round((won - cost) / n, 4)}

    scored = [(r, v2) for r, _, v2 in both if v2 is not None]
    return {'calls_with_a_recorded_ask': len(priced), 'scored_by_both': len(both), 'v2_cold_start': v2_cold,
            'v2_calibration': {
                'yes_side': _block([(v2['p_yes'], r['hit']) for r, v2 in scored]),
                'no_side': _block([(v2['p_no'], not r['hit']) for r, v2 in scored])},
            'yes_picks_at_the_recorded_ask': {'v1': picks('v1'), 'v2': picks('v2')},
            'note': 'research prices: the YES ask each call recorded, less 1c, no fee; not fills'}


def _block(pairs):
    n = len(pairs)
    if not n:
        return {'n': 0}
    return {'n': n, 'mean_conservative': round(sum(p for p, _ in pairs) / n, 4),
            'observed_rate': round(sum(1 for _, y in pairs if y) / n, 4),
            'reliability': [{'bin': f'{lo:.1f}-{min(hi, 1):.1f}', 'n': len(b),
                             'mean_conservative': round(sum(p for p, _ in b) / len(b), 4),
                             'observed_rate': round(sum(1 for _, y in b if y) / len(b), 4)}
                            for lo, hi in zip(BINS, BINS[1:])
                            for b in [[(p, y) for p, y in pairs if lo <= p < hi]] if b]}


def coverage(archive, scored, cities):
    """Direct books inside each call's window, not before the call. Nothing is priced from them here."""
    tops = {r['checkpoint_id']: r['top_band_id']
            for r in _rows(archive, 'prediction_checkpoints', ['checkpoint_id', 'top_band_id', 'checkpoint'])
            if r['checkpoint'] == 'd1_eve'}
    tokens = {}
    for r in _rows(archive, 'bands', ['band_id', 'token_yes', 'token_no']):
        tokens[r['band_id']] = (r['token_yes'], r['token_no'])
    windows, by_band, by_token = {}, {}, {}
    for s in scored:
        city = cities.get(s['city_key'])
        band = tops.get(s['checkpoint_id'])
        if not city or not city.get('timezone') or not band:
            continue
        day = dt.date.fromisoformat(s['target_date']) - dt.timedelta(days=1)
        start = dt.datetime.combine(day, dt.time(18, 0), ZoneInfo(city['timezone'])).timestamp()
        window = (max(start, s['decided_at']), start + policy.WINDOW_MINUTES * 60)
        windows[s['checkpoint_id']] = (band, window)
        by_band.setdefault(band, []).append(window)
        for token in tokens.get(band, ()):
            if token:
                by_token.setdefault(token, []).append(window)
    seen_band, seen_token = set(), set()
    for r in _rows(archive, 'book_snapshots_full', ['band_id', 'observed_at']):
        for w in by_band.get(r['band_id'], ()):
            if w[0] <= _ts(r['observed_at']) <= w[1]:
                seen_band.add((r['band_id'], w))
    for r in _rows(archive, 'paper_book_evidence', ['token_id', 'observed_at']):
        for w in by_token.get(r['token_id'], ()):
            if w[0] <= _ts(r['observed_at']) <= w[1]:
                seen_token.add((r['token_id'], w))
    out = {'calls': len(scored), 'with_bucket_and_clock': len(windows), 'band_snapshot_in_window': 0,
           'direct_yes_book_in_window': 0, 'direct_no_book_in_window': 0, 'both_direct_books_in_window': 0}
    for band, w in windows.values():
        yes, no = tokens.get(band, (None, None))
        has_yes, has_no = (yes, w) in seen_token, (no, w) in seen_token
        out['band_snapshot_in_window'] += (band, w) in seen_band
        out['direct_yes_book_in_window'] += has_yes
        out['direct_no_book_in_window'] += has_no
        out['both_direct_books_in_window'] += has_yes and has_no
    return out


def audit(archive, target, now, rows, cities):
    """What FreezeLedger could do for one trade date, from the archive, and what a run at `now` may do.

    Per active city: the first archived d1_eve call, its freeze window, the
    conservative probability from outcomes settled before the call, which
    direct books the archive holds inside the window, and the decision the
    rules allow. Prices are not replayed: a book present is reported, not filled.
    """
    calls_for_day = {}
    for r in _rows(archive, 'prediction_checkpoints', ['checkpoint_id', 'city_key', 'target_date', 'checkpoint',
                                                       'decided_at', 'top_band_id', 'inputs_ok', 'block_reason']):
        if r['checkpoint'] == 'd1_eve' and r['target_date'] == target:
            key = (r['decided_at'], r['checkpoint_id'])
            if r['city_key'] not in calls_for_day or key < calls_for_day[r['city_key']][0]:
                calls_for_day[r['city_key']] = (key, r)
    tokens = {r['band_id']: (r['token_yes'], r['token_no']) for r in _rows(archive, 'bands', ['band_id', 'token_yes', 'token_no'])}
    books = {}
    for r in _rows(archive, 'paper_book_evidence', ['token_id', 'observed_at']):
        books.setdefault(r['token_id'], []).append(_ts(r['observed_at']))
    out = []
    for key, city in sorted(cities.items()):
        if city.get('status') != 'active' or not city.get('timezone') or not city.get('icao'):
            continue
        day = dt.date.fromisoformat(target) - dt.timedelta(days=1)
        start = dt.datetime.combine(day, dt.time(18, 0), ZoneInfo(city['timezone']))
        end = start + dt.timedelta(minutes=policy.WINDOW_MINUTES)
        row = {'city_key': key, 'station': city['icao'], 'zone': city['timezone'],
               'window_utc': [start.astimezone(dt.timezone.utc).isoformat(), end.astimezone(dt.timezone.utc).isoformat()],
               'late_at_audit': now > end.timestamp()}
        call = calls_for_day.get(key, (None, None))[1]
        if key in policy.RESEARCH_ONLY:
            row.update(decision='Blocked', reason='research-only city: never selected for entry')
        elif not call or call['inputs_ok'] != 'True' or not call['top_band_id']:
            row.update(decision='Blocked', reason='no usable ArbDesk4 d1_eve call archived'
                       + (f": {call['block_reason']}" if call and call['block_reason'] else ''))
        else:
            decided = _ts(call['decided_at'])
            hits, n, pool_hits, pool_n = calibration.history(rows, key, target, decided)
            yes, no = tokens.get(call['top_band_id'], (None, None))
            lo, hi = max(start.timestamp(), decided), end.timestamp()
            has = {side: any(lo <= t <= hi for t in books.get(tok, ())) if tok else False
                   for side, tok in (('yes', yes), ('no', no))}
            row.update(call=call['checkpoint_id'], band_id=call['top_band_id'], call_decided_at=call['decided_at'],
                       call_after_window=decided > hi, city_hits=hits, city_n=n,
                       direct_yes_book_in_window=has['yes'], direct_no_book_in_window=has['no'])
            try:
                c = calibration.conservative(hits, n, pool_hits, pool_n)
                row.update(p_yes=c['p_yes'], p_no=c['p_no'])
            except calibration.ColdStart as error:
                row.update(decision='Blocked', reason=str(error))
            if 'decision' not in row:
                if decided > hi:
                    row.update(decision='Blocked', reason='the call was saved after the window closed')
                elif not (has['yes'] and has['no']):
                    row.update(decision='Unpriced', reason='the archive holds no direct book for '
                               + ' and '.join(s.upper() for s in ('yes', 'no') if not has[s]) + ' inside the window')
                else:
                    row.update(decision='Priceable', reason='both direct books are archived inside the window; '
                               'prices are not replayed here')
        out.append(row)
    late = [r for r in out if r['late_at_audit']]
    return {'target_date': target, 'audited_at': dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(),
            'cities': len(out), 'late_at_audit': len(late),
            'decisions': {s: sum(1 for r in out if r.get('decision') == s) for s in ('Priceable', 'Unpriced', 'Blocked')},
            'a_run_now': 'no entry: every window has closed, so every city is recorded as Blocked (missed)'
                         if len(late) == len(out) else f'{len(out) - len(late)} windows are still open or ahead',
            'rows': out}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--archive', required=True, help='a checkout of the archive repository')
    parser.add_argument('--json', help='write the result here as well')
    parser.add_argument('--no-coverage', action='store_true', help='skip the book scan (it reads every archived book)')
    parser.add_argument('--audit', metavar='DATE', help='also audit one trade date (YYYY-MM-DD)')
    parser.add_argument('--at', help='the audit instant (ISO, default now)')
    args = parser.parse_args(argv)
    cities, cities_file = latest_cities(args.archive)
    rows = calls(args.archive)
    scored, cold = score(rows)
    result = {'policy': policy.VERSION, 'calibration': calibration.VERSION_V2, 'promoted': calibration.PROMOTED,
              'archive': os.path.basename(os.path.abspath(args.archive)), 'cities_file': cities_file,
              'calibration_replay': dict(summary(scored), cold_start_blocked=len(cold),
                                         cold_start_dates=sorted({r['target_date'] for r in cold}),
                                         version=calibration.VERSION),
              'price_replay': price_replay(rows, call_asks(args.archive)),
              'quote_coverage': None if args.no_coverage else coverage(args.archive, rows, cities),
              'blocked': {'model_selection': 'no archived PolyTherm fitted-weather forecasts to match against',
                          'all_city_no_comparison': 'no All-City NO paper record exists in the archive',
                          'replay_pnl': 'a fill needs both direct books inside the window; see quote_coverage'}}
    if args.audit:
        now = _ts(args.at) if args.at else dt.datetime.now(dt.timezone.utc).timestamp()
        result['audit'] = audit(args.archive, args.audit, now, rows, cities)
    text = json.dumps(result, indent=2)
    if args.json:
        with open(args.json, 'w') as handle:
            handle.write(text + '\n')
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
