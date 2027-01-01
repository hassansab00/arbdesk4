"""PolyTherm fitted weather in ArbDesk4: the runner (policy ad4-ptw-d1eve-v1).

    python scripts/ptw_run.py fit      [--target YYYY-MM-DD] [--dry-run]
    python scripts/ptw_run.py infer    [--at ISO-UTC] [--dry-run]
    python scripts/ptw_run.py ahead    [--at ISO-UTC] [--dry-run]
    python scripts/ptw_run.py backfill --first YYYY-MM-DD --last YYYY-MM-DD [--dry-run]
    python scripts/ptw_run.py catchup  [--days N] [--budget S] [--workers W] [--at ISO-UTC] [--dry-run]
    python scripts/ptw_run.py score
    python scripts/ptw_run.py accuracy

`fit` trains for a target date from verified settlements available before
now. A fitted state is final for its target. A refusal is tried again on a
later run only when more usable training rows exist than it had, at most
MAX_FIT_ATTEMPTS times (20261225090000). `infer` writes the d1_eve forecast of every city whose 18:00-local
freeze fell in the last 75 minutes, from cycles fetched now. `ahead` saves the
cycles of every city that freezes in the next three hours or so, for `infer` to use
only when the request at the freeze goes unanswered. `backfill` fetches
past days' D-1 cycles for training only; those rows can never be forecasts.
`catchup` is the bounded backfill the hourly tick runs: the newest days of
tomorrow's training window (D-32..D-2) that still lack a row, at most `--days`
of them, one station-day at a time on `--workers` threads, starting no request
after `--budget` seconds (each request times out after 15 s). A station-day is
saved as soon as it is fetched; one the budget cut off is not saved and is
asked again next run. A station-day the API answered but could not serve is
saved incomplete and never asked again. One refused only for a transient
reason (cycles.transient: a timeout, a connection error, a rate limit) is
asked again as a new attempt, at most MAX_INPUT_ATTEMPTS in all.
`score` scores made forecasts against confirmed venue winners (ptw_score());
`accuracy` prints v_ptw_accuracy, v_ptw_coverage and v_ptw_reliability. Those
two need no engine.
The engine is the reviewed private module (scripts/ptw/engine.py); without it
every command refuses and says so.
"""
import argparse
import datetime as dt
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from ptw import cycles, engine as engine_mod, runner

CATCHUP_REQUEST_S = 15   # a catch-up request's own timeout: the budget is checked between requests
MAX_INPUT_ATTEMPTS = 4   # ptw_inputs_attempt_bounds
MAX_FIT_ATTEMPTS = 24    # ptw_fits_attempt_bounds


def _now(at=None):
    return dt.datetime.fromisoformat(at.replace('Z', '+00:00')) if at else dt.datetime.now(dt.timezone.utc)


def _labels(eng, store, first, last):
    dates = [str(first + dt.timedelta(days=i)) for i in range((last - first).days + 1)]
    markets = store.markets(dates)
    ids = [m['market_id'] for m in markets]
    return runner.labels(eng, markets, store.bands(ids, ids=False), store.resolutions(ids))


def cmd_fit(eng, store, args, manifest):
    now = _now(args.at)
    target = dt.date.fromisoformat(args.target) if args.target else now.date() + dt.timedelta(days=1)
    earlier = store.fits_for(runner.POLICY, str(target))
    if any(f.get('status') == 'fitted' for f in earlier):
        return {'status': 'exists', 'target': str(target)}
    if len(earlier) >= MAX_FIT_ATTEMPTS:
        return {'status': 'refused_final', 'target': str(target), 'attempts': len(earlier)}
    stations, excluded = runner.roster(store.cities())
    first, last = runner.training_window(target)
    label_map, label_excluded = _labels(eng, store, first, last)
    record, _ = runner.fit(eng, stations, store.inputs(first, last), label_map,
                           label_excluded + [{'key': s['city_key'], 'reason': s['reason']} for s in excluded],
                           target, now.timestamp(), manifest)
    record['attempt'] = len(earlier) + 1
    if earlier and record['status'] != 'fitted' and record['rows'] <= int(earlier[-1].get('row_count') or 0):
        # Nothing new to learn from: the same refusal is not written again.
        return {'status': 'unchanged', 'target': str(target), 'rows': record['rows'], 'dates': record['dates'],
                'attempts': len(earlier), 'refusal': record.get('refusal')}
    if not args.dry_run:
        store.save_fit(record)
    return {k: record[k] for k in ('status', 'fit_for_target', 'rows', 'dates', 'cycle_mix', 'attempt')} | (
        {'refusal': record['refusal']} if record['status'] != 'fitted' else {})


# 20-25 Dec, 474 forecast requests: 156 were never answered, and of all answered
# ones 99% took under 4.6 s. So a request is given 6 s and asked again, instead
# of 25 s twice until the time was gone.
INFER_REQUEST_S = 6
INFER_TRIES = 3         # of one cycle, before an older one is asked
INFER_BUDGET_S = 45.0   # infer: no request starts after this; see cycles.fetch_day_by_family
AHEAD_BUDGET_S = 40.0   # the same, for `ahead`


def cmd_infer(eng, store, args, manifest, get=None, monotonic=time.monotonic, sleep=time.sleep):
    deadline = monotonic() + INFER_BUDGET_S
    now = _now(args.at)
    stations, _ = runner.roster(store.cities())
    dates = [str(now.date() + dt.timedelta(days=k)) for k in (0, 1, 2)]
    todo = runner.due(now, stations, dates, store.written(runner.POLICY, dates))
    markets = {}
    # Only the due cities' markets: the forecast reads no other city's buckets.
    due = {(station[0], target) for station, target, _, _ in todo}
    for m in store.markets(sorted({t for _, t in due})) if todo else []:
        key = (m['city_key'], str(m['resolution_date']))
        if key in due:
            markets.setdefault(key, []).append(m)
    bands = store.bands([m['market_id'] for ms in markets.values() for m in ms]) if markets else {}
    get = get or cycles.http_get(timeout=INFER_REQUEST_S)
    results = []
    by_target = {}
    for station, target, _, _ in todo:
        by_target.setdefault(target, []).append(station)
    for target, group in sorted(by_target.items()):
        day = dt.date.fromisoformat(target)
        selected, receipts = cycles.fetch_day_by_family(eng, [s[:4] for s in group], day, get,
                                                        deadline=deadline, monotonic=monotonic,
                                                        tries=INFER_TRIES, sleep=sleep)
        fit_record = store.fit_for(runner.POLICY, target)
        training = None
        for station in group:
            row = runner.input_row(eng, station, day, selected[station[0]], receipts, 'forecast',
                                   runner.FORWARD, _now(args.at) if args.at else dt.datetime.now(dt.timezone.utc))
            saved = row if args.dry_run else store.save_input(row)
            if not row['complete']:
                saved = runner.best_input(saved, store.input_for(station[0], target, 'forecast_ahead'))
            if not saved['complete'] and saved['maxima_c'] and training is None and fit_record \
                    and fit_record.get('status') == 'fitted':
                first, last = runner.training_window(target)
                label_map, _ = _labels(eng, store, first, last)
                training, _, _ = runner.training_rows(eng, store.inputs(first, last), label_map, target,
                                                      runner.unix(fit_record['fit_cutoff']) + 1e-6,
                                                      set(fit_record['roster']))
            ms = markets.get((station[0], target), [])
            out = runner.forecast(eng, station=station, target=target, market=ms[0] if len(ms) == 1 else None,
                                  bands=bands.get(ms[0]['market_id'], []) if len(ms) == 1 else [],
                                  input_row_saved=saved, fit_record=fit_record, training=training,
                                  cutoff=now.timestamp(), manifest_sha256=manifest)
            out['input_cycle_policy'] = saved.get('cycle_policy')
            if not args.dry_run:
                store.save_forecast(out)
            results.append({'city': station[0], 'target': target, 'model': out['model'],
                            'pick': out.get('pick_bucket'), 'p': out.get('pick_prob'), 'block': out['block_reason']})
    return {'due': len(todo), 'forecasts': results}


def cmd_ahead(eng, store, args, manifest, get=None, monotonic=time.monotonic, sleep=time.sleep):
    """Save the cycles already out for each city that freezes soon, until one complete input is held."""
    deadline = monotonic() + AHEAD_BUDGET_S
    now = _now(args.at)
    stations, _ = runner.roster(store.cities())
    dates = [str(now.date() + dt.timedelta(days=k)) for k in (0, 1, 2)]
    get = get or cycles.http_get(timeout=INFER_REQUEST_S)
    held, by_target, saved = {}, {}, []
    for station, target, _, _ in runner.upcoming(now, stations, dates):
        before = held[(station[0], target)] = store.input_for(station[0], target, 'forecast_ahead')
        if not (before and before['complete']):
            by_target.setdefault(target, []).append(station)
    for target, group in sorted(by_target.items()):
        day = dt.date.fromisoformat(target)
        selected, receipts = cycles.fetch_day_by_family(eng, [s[:4] for s in group], day, get, deadline=deadline,
                                                        monotonic=monotonic, tries=INFER_TRIES, sleep=sleep)
        for station in group:
            before = held[(station[0], target)]
            row = runner.input_row(eng, station, day, selected[station[0]], receipts, 'forecast_ahead', runner.AHEAD,
                                   _now(args.at) if args.at else dt.datetime.now(dt.timezone.utc),
                                   attempt=int(before['attempt']) + 1 if before else 1)
            # Only an input that adds a family is kept: `infer` records its own misses.
            if len(row['maxima_c']) <= len((before or {}).get('maxima_c') or {}):
                continue
            if not args.dry_run:
                store.save_input(row)
            saved.append((station[0], target, row['complete']))
    return {'upcoming': len(held), 'asked': sum(map(len, by_target.values())), 'rows': len(saved),
            'complete': sum(1 for s in saved if s[2])}


def cmd_backfill(eng, store, args, manifest, get=None):
    stations, _ = runner.roster(store.cities())
    first, last = dt.date.fromisoformat(args.first), dt.date.fromisoformat(args.last)
    if last >= dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1):
        raise SystemExit('A backfill is for settled past days only')
    have = {(r['city_key'], str(r['target_date'])) for r in store.input_status(first, last)}
    get = get or cycles.http_get()
    out = []
    day = first
    while day <= last:
        _backfill_day(eng, store, stations, day, have, get, args.dry_run, out)
        day += dt.timedelta(days=1)
    return {'rows': len(out), 'complete': sum(1 for x in out if x[2]),
            'incomplete': [x for x in out if not x[2]][:20]}


def _backfill_day(eng, store, stations, day, have, get, dry_run, out, deadline=None, monotonic=time.monotonic,
                  attempt=1):
    group = [s for s in stations if (s[0], str(day)) not in have]
    if not group:
        return []
    selected, receipts = cycles.fetch_day(eng, [s[:4] for s in group], day, get, deadline=deadline,
                                          monotonic=monotonic, stop_on_transient=True)
    for station in group:
        row = runner.input_row(eng, station, day, selected[station[0]], receipts, 'training_backfill',
                               runner.BACKFILL, dt.datetime.now(dt.timezone.utc), attempt=attempt)
        if not dry_run:
            store.save_input(row)
        out.append((station[0], str(day), row['complete'], sorted(row['maxima_c'])))
    return receipts


def _work(inputs, off_hour=()):
    """{(city, day): next attempt} for station-days still to ask; others are done.

    Done: a complete input of any purpose; an incomplete backfill whose
    refusal was not transient (the API answered); or the last allowed attempt.
    Otherwise the next attempt number. A day whose own freeze missed a family
    is asked for here like any other, so the miss does not also cost a
    training day. `off_hour`: cities whose local midnight is not a whole UTC
    hour; every answer for them was refused before 26 Dec, so an answered
    refusal is asked again.
    """
    keys = {}
    for r in inputs:
        keys.setdefault((r['city_key'], str(r['target_date'])), []).append(r)
    todo = {}
    for key, rows in keys.items():
        if any(r.get('complete') for r in rows):
            continue
        rows = [r for r in rows if r.get('purpose') == 'training_backfill']
        if not rows:
            todo[key] = 1
            continue
        last = max(rows, key=lambda r: int(r.get('attempt') or 1))
        n = int(last.get('attempt') or 1)
        if n < MAX_INPUT_ATTEMPTS and (key[0] in off_hour
                                       or any(cycles.transient(a) for a in (last.get('attempts') or []))):
            todo[key] = n + 1
    return todo, set(keys)


def _request_stats(receipts):
    """One entry per request (receipts repeat per station): count, seconds, refusals."""
    seen = {}
    for r in receipts:
        seen.setdefault((r['source_url'], r['asked_at']), r)
    secs = [(dt.datetime.fromisoformat(r['received_at']) - dt.datetime.fromisoformat(r['asked_at'])).total_seconds()
            for r in seen.values()]
    refusals = {}
    for r in seen.values():
        if r.get('refusal'):
            refusals[r['refusal'][:60]] = refusals.get(r['refusal'][:60], 0) + 1
    return {'requests': len(secs), 'request_s_max': round(max(secs), 2) if secs else None,
            'request_s_total': round(sum(secs), 2), 'refusals': refusals}


def cmd_catchup(eng, store, args, manifest, get=None, monotonic=time.monotonic):
    """The newest missing days of tomorrow's training window, bounded in days, workers and time."""
    now = _now(args.at)
    first, last = runner.training_window(now.date() + dt.timedelta(days=1))
    last = min(last, now.date() - dt.timedelta(days=2))   # settled past days only, as `backfill`
    stations, _ = runner.roster(store.cities())
    retry, seen = _work(store.input_status(first, last),
                        {s[0] for s in stations if runner.off_the_hour(s[3], last)})
    jobs_by_day, day = {}, last
    while day >= first:
        for s in stations:
            key = (s[0], str(day))
            if key in retry or key not in seen:
                jobs_by_day.setdefault(day, []).append((s, retry.get(key, 1)))
        day -= dt.timedelta(days=1)
    missing = sorted(jobs_by_day, reverse=True)
    chosen = missing[:max(0, args.days)]
    jobs = [(d, s, n) for d in chosen for s, n in jobs_by_day[d]]
    get = get or cycles.http_get(timeout=CATCHUP_REQUEST_S)
    started, out = monotonic(), []
    deadline = started + args.budget

    def one(job):
        d, station, n = job
        try:
            return _backfill_day(eng, store, [station], d, set(), get, args.dry_run, out, deadline=deadline,
                                 monotonic=monotonic, attempt=n), False
        except cycles.OutOfTime as cut:
            return cut.receipts, True

    receipts, cut = [], 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for got, was_cut in pool.map(one, jobs):
            receipts += got
            cut += was_cut
    done = {(x[0], x[1]) for x in out}
    left_keys = {(s[0], str(d)) for d in missing for s, _ in jobs_by_day[d]} - done
    return {'window': [str(first), str(last)], 'missing_days': len(missing), 'tried': [str(d) for d in chosen],
            'left': len({k[1] for k in left_keys}), 'left_station_days': len(left_keys),
            'retried': sum(1 for d, s, n in jobs if n > 1 and (s[0], str(d)) in done),
            'rows': len(out), 'complete': sum(1 for x in out if x[2]),
            'stopped': f'budget: {cut} station-day(s) cut, not saved' if cut else None,
            'seconds': round(monotonic() - started, 2), **_request_stats(receipts)}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('command', choices=('fit', 'infer', 'ahead', 'backfill', 'catchup', 'score', 'accuracy'))
    p.add_argument('--target')
    p.add_argument('--at')
    p.add_argument('--first')
    p.add_argument('--last')
    p.add_argument('--days', type=int, default=2, help='catchup: most days per run')
    p.add_argument('--budget', type=float, default=35.0, help='catchup: start no request after this many seconds')
    p.add_argument('--workers', type=int, default=1, help='catchup: station-days asked at once')
    p.add_argument('--dry-run', action='store_true')
    args = p.parse_args(argv)
    from common import log_run
    from ptw.store import Store
    if args.command == 'score':
        n = Store().score()
        print(json.dumps({'scored': n}))
        log_run('ptw_score', 'ok', n or 0, {'scored': n})
        return 0
    if args.command == 'accuracy':
        print(json.dumps(Store().accuracy(), default=str, indent=1))
        return 0
    try:
        eng = engine_mod.load()
    except engine_mod.EngineUnavailable as error:
        print(json.dumps({'status': 'refused', 'reason': str(error)}))
        if not args.dry_run:
            log_run('ptw_' + args.command, 'skipped', 0, {'reason': str(error)})
        return 0
    manifest = engine_mod.MANIFEST_SHA256
    store = Store()
    result = {'fit': cmd_fit, 'infer': cmd_infer, 'ahead': cmd_ahead, 'backfill': cmd_backfill,
              'catchup': cmd_catchup}[args.command](eng, store, args, manifest)
    print(json.dumps(result, default=str))
    if not args.dry_run:
        log_run('ptw_' + args.command, 'ok', len(result.get('forecasts', [])) or result.get('rows', 0) or 0,
                {k: v for k, v in result.items() if k != 'forecasts'})
    return 0


if __name__ == '__main__':
    sys.exit(main())
