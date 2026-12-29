"""Replay model-market-agree-v1 on every settled first d1_eve call the archive holds.

    PYTHONPATH=scripts:tools python tools/agreement_replay.py --archive ../arbdesk4-archive-001

Each trade date runs hour by hour, as the tick does: the cities called in that hour whose frozen call passes
freeze_ledger.agreement.agrees() are taken likeliest first, three a date at most. The first is the daily pick.

Research prices: the YES ask saved on the call plus 1c and the fee. No depth is checked and no live book is read,
so this is not a record of fills. PolyTherm-chosen cities are not left out, though FreezeLedger blocks them. The
bounds were chosen after comparing a few on these dates, so the older and newer halves are printed apart, and the
picks recorded live are the test.
"""
import argparse
import collections
import csv
import datetime as dt
import glob
import gzip
import json
import os

import freeze_ledger_replay
import market_bar_replay as base
from freeze_ledger import agreement, build, policy

csv.field_size_limit(10 ** 9)
SPLIT = '2026-11-17'
PICKS = 3


def frozen(archive):
    """{checkpoint_id: the call as FreezeLedger sees it}."""
    out = {}
    for path in glob.glob(os.path.join(archive, 'data', 'mirror', 'prediction_checkpoints', '*.gz')):
        with gzip.open(path, 'rt', newline='') as handle:
            for r in csv.DictReader(handle):
                if r['checkpoint'] == 'd1_eve' and r['top_band_id']:
                    ask = build.call_ask(dict(r, market=json.loads(r['market'] or '{}')))
                    out[r['checkpoint_id']] = {'band_id': r['top_band_id'], 'ask': ask,
                                               'market_top_band_id': r['market_top_band_id']}
    return out


def picks(rows, calls):
    """[(rank, date, won, chance, cost a share)]"""
    days = collections.defaultdict(list)
    for r in rows:
        call = calls.get(r['checkpoint_id'])
        if call and r['settled_at'] is not None and r['city_key'] not in policy.RESEARCH_ONLY and agreement.agrees(call):
            hour = dt.datetime.fromtimestamp(r['decided_at'], dt.timezone.utc).strftime('%Y-%m-%dT%H')
            days[r['target_date']].append((hour, -call['ask'], r['city_key'], int(r['hit'])))
    out = []
    for date, found in sorted(days.items()):
        for rank, (_, ask, _, hit) in enumerate(sorted(found)[:PICKS], 1):
            cost = -ask + 0.01
            cost += 0.01 * cost * (1 - cost)
            out.append((rank, date, hit, agreement.market_bar.chance('YES', -ask), cost))
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--archive', required=True)
    args = p.parse_args(argv)
    rows = freeze_ledger_replay.calls(args.archive)
    got = picks(rows, frozen(args.archive))
    print(f'{len({r["target_date"] for r in rows})} settled dates, a pick on {len({g[1] for g in got})}')
    for name, keep in (('older half', lambda d: d < SPLIT), ('newer half', lambda d: d >= SPLIT), ('all', lambda d: True)):
        base.report(f'{name}, daily pick', [g[1:] for g in got if keep(g[1]) and g[0] == 1])
        base.report(f'{name}, up to three', [g[1:] for g in got if keep(g[1])])


if __name__ == '__main__':
    main()
