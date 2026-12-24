"""Replay freeze-ledger-night-v1 on the archive, with the live rule's own code (freeze_ledger.night.rank).

    PYTHONPATH=scripts python tools/freeze_ledger_night_replay.py --archive ../arbdesk4-archive-001 [--json out]

For each night the archive holds a complete 20:00 UTC price snapshot, the cities whose first d1_eve call was
saved by then are ranked at those prices, and the first candidate is scored against the settled bucket. Research
prices: the snapshot's best YES ask plus 1c, no fee and no depth check, so this is not a record of fills. ASK_MAX
was chosen on these nights: read the result as why the rule is worth recording, not as proof that it pays.
"""
import argparse
import csv
import datetime as dt
import glob
import gzip
import json
import os
import random
import re
from concurrent.futures import ProcessPoolExecutor

import freeze_ledger_replay as replay
from freeze_ledger import night

csv.field_size_limit(10 ** 9)
SLIPPAGE = 0.01


def _books(job):
    path, want = job
    out = []
    with gzip.open(path, 'rt', newline='') as handle:
        for x in csv.DictReader(handle):
            if x['band_id'] in want and x['observed_at'][11:13] == '20':
                j = json.loads(x['source_json'])
                out.append((x['band_id'], x['observed_at'], j.get('best_bid'), j.get('best_ask')))
    return out


def load(archive):
    calls = {r['checkpoint_id']: r for r in replay.calls(archive)}
    for r in replay._rows(archive, 'prediction_checkpoints', ['checkpoint_id', 'top_band_id', 'probs', 'inputs_ok']):
        if r['checkpoint_id'] in calls:
            calls[r['checkpoint_id']].update(top_band_id=r['top_band_id'], bands=sorted(json.loads(r['probs'] or '{}')),
                                             inputs_ok=r['inputs_ok'] != 'False')
    for r in replay._rows(archive, 'fact_checkpoint_outcome', ['checkpoint_id', 'winner_band_id']):
        if r['checkpoint_id'] in calls:
            calls[r['checkpoint_id']]['winner'] = r['winner_band_id']
    rows = [c for c in calls.values() if c.get('bands')]
    first = str(dt.date.fromisoformat(min(c['target_date'] for c in rows)) - dt.timedelta(days=2))
    want = {b for c in rows for b in c['bands']}
    paths = [p for p in sorted(glob.glob(os.path.join(archive, 'data', 'mirror', 'book_snapshots_full', '*.gz')))
             if re.search(r'raw-books-(\d{4}-\d\d-\d\d)', p) and re.search(r'raw-books-(\d{4}-\d\d-\d\d)', p)[1] >= first]
    quotes = {}
    with ProcessPoolExecutor(3) as pool:
        for got in pool.map(_books, [(p, want) for p in paths], chunksize=4):
            for band, at, bid, ask in got:
                seen = dt.datetime.fromisoformat(at.replace('Z', '+00:00'))
                have = quotes.setdefault(at[:10], {})
                if band not in have or seen > have[band]['observed_at']:
                    have[band] = {'best_bid': bid, 'best_ask': ask, 'observed_at': seen}
    return rows, quotes


def nights(rows, quotes, min_cities=8):
    out = []
    for target in sorted({r['target_date'] for r in rows}):
        eve = str(dt.date.fromisoformat(target) - dt.timedelta(days=1))
        now = dt.datetime.fromisoformat(eve + 'T20:59:59+00:00')
        have = quotes.get(eve, {})
        cities = [{'city_key': r['city_key'], 'call': r, 'band_ids': r['bands'], 'quotes': have, 'closed': False}
                  for r in rows if r['target_date'] == target and r['decided_at'] <= now.timestamp()]
        complete = [c for c in cities if all(b in have for b in c['band_ids'])]
        if len(complete) < min_cities:
            continue
        ranked, _ = night.rank(complete, now)
        if ranked:
            top = ranked[0]
            out.append({'target': target, 'city': top['city_key'], 'ask': top['view']['ask'],
                        'market_prob': round(top['view']['prob'], 4), 'cities': len(complete),
                        'won': top['view']['band_id'] == top['call']['winner']})
        else:
            out.append({'target': target, 'city': None, 'cities': len(complete)})
    return out


def summary(picks):
    made = [p for p in picks if p['city']]
    pnl = [int(p['won']) - p['ask'] - SLIPPAGE for p in made]
    rng = random.Random(1)
    boot = sorted(sum(rng.choices(pnl, k=len(pnl))) / len(pnl) for _ in range(2000))
    return {'version': night.VERSION, 'nights': len(picks), 'picks': len(made), 'won': sum(p['won'] for p in made),
            'hit_rate': round(sum(p['won'] for p in made) / len(made), 4),
            'mean_cost': round(sum(p['ask'] + SLIPPAGE for p in made) / len(made), 4),
            'pnl_per_share': round(sum(pnl) / len(pnl), 4), 'pnl_90pct': [round(boot[100], 4), round(boot[1899], 4)],
            'first': made[0]['target'], 'last': made[-1]['target']}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--archive', required=True)
    p.add_argument('--json')
    args = p.parse_args(argv)
    picks = nights(*load(args.archive))
    result = dict(summary(picks), picks_by_night=picks)
    print(json.dumps({k: v for k, v in result.items() if k != 'picks_by_night'}, indent=1))
    if args.json:
        with open(args.json, 'w') as handle:
            json.dump(result, handle, indent=1)


if __name__ == '__main__':
    main()
