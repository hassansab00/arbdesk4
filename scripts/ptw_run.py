"""PolyTherm fitted weather in ArbDesk4: the runner (policy ad4-ptw-d1eve-v1).

    python scripts/ptw_run.py fit      [--target YYYY-MM-DD] [--dry-run]
    python scripts/ptw_run.py infer    [--at ISO-UTC] [--dry-run]
    python scripts/ptw_run.py backfill --first YYYY-MM-DD --last YYYY-MM-DD [--dry-run]
    python scripts/ptw_run.py catchup  [--days N] [--budget S] [--at ISO-UTC] [--dry-run]
    python scripts/ptw_run.py score
    python scripts/ptw_run.py accuracy

`fit` trains once for a target date from verified settlements available
before now. `infer` writes the d1_eve forecast of every city whose 18:00-local
freeze fell in the last 75 minutes, from cycles fetched now. `backfill` fetches
past days' D-1 cycles for training only; those rows can never be forecasts.
`catchup` is the bounded backfill the hourly tick runs: the newest days of
tomorrow's training window (D-32..D-2) that still lack a row, at most `--days`
of them, in chunks of `--chunk` stations, starting no request after
`--budget` seconds (each request times out after 15 s). A chunk is saved as
soon as it is fetched; a chunk the budget cut off is not saved and is asked
again next run. A day the API no longer serves is saved incomplete, so it is
never asked for again.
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

from ptw import cycles, engine as engine_mod, runner

CATCHUP_REQUEST_S = 15   # a catch-up request's own timeout: the budget is checked between requests


def _now(at=None):
    return dt.datetime.fromisoformat(at.replace('Z', '+00:00')) if at else dt.datetime.now(dt.timezone.utc)


def _labels(eng, store, first, last):
    dates = [str(first + dt.timedelta(days=i)) for i in range((last - first).days + 1)]
    markets = store.markets(dates)
    ids = [m['market_id'] for m in markets]
    return runner.labels(eng, markets, store.bands(ids), store.resolutions(ids))


def cmd_fit(eng, store, args, manifest):
    now = _now(args.at)
    target = dt.date.fromisoformat(args.target) if args.target else now.date() + dt.timedelta(days=1)
    if store.fit_for(runner.POLICY, str(target)):
        return {'status': 'exists', 'target': str(target)}
    stations, excluded = runner.roster(store.cities())
    first, last = runner.training_window(target)
    label_map, label_excluded = _labels(eng, store, first, last)
    record, _ = runner.fit(eng, stations, store.inputs(first, last), label_map,
                           label_excluded + [{'key': s['city_key'], 'reason': s['reason']} for s in excluded],
                           target, now.timestamp(), manifest)
    if not args.dry_run:
        store.save_fit(record)
    return {k: record[k] for k in ('status', 'fit_for_target', 'rows', 'dates', 'cycle_mix')} | (
        {'refusal': record['refusal']} if record['status'] != 'fitted' else {})


def cmd_infer(eng, store, args, manifest, get=None):
    now = _now(args.at)
    stations, _ = runner.roster(store.cities())
    dates = [str(now.date() + dt.timedelta(days=k)) for k in (0, 1, 2)]
    todo = runner.due(now, stations, dates, store.written(runner.POLICY, dates))
    markets = {}
    for m in store.markets(sorted({t for _, t, _, _ in todo})) if todo else []:
        markets.setdefault((m['city_key'], str(m['resolution_date'])), []).append(m)
    bands = store.bands([m['market_id'] for ms in markets.values() for m in ms]) if markets else {}
    get = get or cycles.http_get()
    results = []
    by_target = {}
    for station, target, _, _ in todo:
        by_target.setdefault(target, []).append(station)
    for target, group in sorted(by_target.items()):
        day = dt.date.fromisoformat(target)
        selected, receipts = cycles.fetch_day(eng, [s[:4] for s in group], day, get)
        fit_record = store.fit_for(runner.POLICY, target)
        training = None
        for station in group:
            row = runner.input_row(eng, station, day, selected[station[0]], receipts, 'forecast',
                                   runner.FORWARD, _now(args.at) if args.at else dt.datetime.now(dt.timezone.utc))
            saved = row if args.dry_run else store.save_input(row)
            if not row['complete'] and row['maxima_c'] and training is None and fit_record \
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
            if not args.dry_run:
                store.save_forecast(out)
            results.append({'city': station[0], 'target': target, 'model': out['model'],
                            'pick': out.get('pick_bucket'), 'p': out.get('pick_prob'), 'block': out['block_reason']})
    return {'due': len(todo), 'forecasts': results}


def cmd_backfill(eng, store, args, manifest, get=None):
    stations, _ = runner.roster(store.cities())
    first, last = dt.date.fromisoformat(args.first), dt.date.fromisoformat(args.last)
    if last >= dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1):
        raise SystemExit('A backfill is for settled past days only')
    have = {(r['city_key'], str(r['target_date'])) for r in store.inputs(first, last)}
    get = get or cycles.http_get()
    out = []
    day = first
    while day <= last:
        _backfill_day(eng, store, stations, day, have, get, args.dry_run, out)
        day += dt.timedelta(days=1)
    return {'rows': len(out), 'complete': sum(1 for x in out if x[2]),
            'incomplete': [x for x in out if not x[2]][:20]}


def _backfill_day(eng, store, stations, day, have, get, dry_run, out, deadline=None, monotonic=time.monotonic):
    group = [s for s in stations if (s[0], str(day)) not in have]
    if not group:
        return []
    selected, receipts = cycles.fetch_day(eng, [s[:4] for s in group], day, get, deadline=deadline,
                                          monotonic=monotonic)
    for station in group:
        row = runner.input_row(eng, station, day, selected[station[0]], receipts, 'training_backfill',
                               runner.BACKFILL, dt.datetime.now(dt.timezone.utc))
        if not dry_run:
            store.save_input(row)
        out.append((station[0], str(day), row['complete'], sorted(row['maxima_c'])))
    return receipts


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
    """The newest missing days of tomorrow's training window, bounded in days, chunk size and time."""
    now = _now(args.at)
    first, last = runner.training_window(now.date() + dt.timedelta(days=1))
    last = min(last, now.date() - dt.timedelta(days=2))   # settled past days only, as `backfill`
    stations, _ = runner.roster(store.cities())
    have = {(r['city_key'], str(r['target_date'])) for r in store.inputs(first, last)}
    missing = []
    day = last
    while day >= first:
        if any((s[0], str(day)) not in have for s in stations):
            missing.append(day)
        day -= dt.timedelta(days=1)
    get = get or cycles.http_get(timeout=CATCHUP_REQUEST_S)
    started, out, tried, receipts, stopped = monotonic(), [], [], [], None
    deadline = started + args.budget
    chunk = max(1, args.chunk)
    for day in missing[:max(0, args.days)]:
        group = [s for s in stations if (s[0], str(day)) not in have]
        tried.append(str(day))
        for i in range(0, len(group), chunk):
            try:
                receipts += _backfill_day(eng, store, group[i:i + chunk], day, have, get, args.dry_run, out,
                                          deadline=deadline, monotonic=monotonic)
            except cycles.OutOfTime as cut:
                receipts += cut.receipts
                stopped = f'budget: {day} cut at station {i + 1} of {len(group)}, not saved'
                break
        if stopped:
            break
    now_have = have | {(x[0], x[1]) for x in out}
    left = sum(1 for d in missing if any((s[0], str(d)) not in now_have for s in stations))
    return {'window': [str(first), str(last)], 'missing_days': len(missing), 'tried': tried, 'left': left,
            'rows': len(out), 'complete': sum(1 for x in out if x[2]), 'stopped': stopped,
            'seconds': round(monotonic() - started, 2), **_request_stats(receipts)}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('command', choices=('fit', 'infer', 'backfill', 'catchup', 'score', 'accuracy'))
    p.add_argument('--target')
    p.add_argument('--at')
    p.add_argument('--first')
    p.add_argument('--last')
    p.add_argument('--days', type=int, default=2, help='catchup: most days per run')
    p.add_argument('--budget', type=float, default=35.0, help='catchup: start no request after this many seconds')
    p.add_argument('--chunk', type=int, default=10, help='catchup: stations per saved chunk')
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
    result = {'fit': cmd_fit, 'infer': cmd_infer, 'backfill': cmd_backfill,
              'catchup': cmd_catchup}[args.command](eng, store, args, manifest)
    print(json.dumps(result, default=str))
    if not args.dry_run:
        log_run('ptw_' + args.command, 'ok', len(result.get('forecasts', [])) or result.get('rows', 0) or 0,
                {k: v for k, v in result.items() if k != 'forecasts'})
    return 0


if __name__ == '__main__':
    sys.exit(main())
