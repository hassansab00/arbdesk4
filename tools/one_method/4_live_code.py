"""Replay freeze_ledger.one_method, the live code, night by night. Run after 2_table.py, in the same folder.

    PYTHONPATH=<repo>/scripts python <repo>/tools/one_method/4_live_code.py [--write-start]

The start is fitted on dates before 25 Oct, then every date is learned two days after it. --write-start fits the
live start on every date instead, into start.json: it seeds one_method_fits and is not committed.
"""
import collections
import json
import random
import sys

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from freeze_ledger import one_method as om


def table():
    d = pd.read_pickle('eve2.pkl')
    d = d[(d.cp == 'd1_eve') & (d.city != 'wellington')]
    for c in ('ask', 'bid', 'p', 'band_index'):
        d[c] = pd.to_numeric(d[c], errors='coerce')
    out = collections.defaultdict(list)
    for _, g in d.groupby('ck'):
        if g.won.sum() != 1:
            continue
        ok = lambda v: None if pd.isna(v) else float(v)  # noqa: E731
        f = om.features({r.band: {'ask': ok(r.ask), 'bid': ok(r.bid)} for r in g.itertuples()},
                        {r.band: ok(r.p) for r in g.itertuples()}, {r.band: int(r.band_index) for r in g.itertuples()},
                        next((r.band for r in g.itertuples() if r.top), None))
        if not isinstance(f, str):
            out[g.date.iloc[0]].append((str(g['at'].iloc[0])[:13], g.city.iloc[0], f, g.band[g.won == 1].iloc[0]))
    return out


def fit(calls, through):
    X = np.array([x['x'] for *_, f, _ in calls for x in f.values()])
    base = np.array([x['base'] for *_, f, _ in calls for x in f.values()])
    y = np.array([float(b == w) for *_, f, w in calls for b in f])
    mean, sd = X.mean(0), X.std(0)
    mean[0], sd[0] = 0, 1
    A = (X - mean) / sd

    def loss(w):
        s = base + A @ w
        p = 1 / (1 + np.exp(-s))
        return np.logaddexp(0, s).sum() - (y * s).sum() + om.RIDGE * w @ w, A.T @ (p - y) + 2 * om.RIDGE * w
    w = minimize(loss, np.zeros(5), jac=True, method='L-BFGS-B').x
    p = 1 / (1 + np.exp(-(base + A @ w)))
    H = (A * (p * (1 - p))[:, None]).T @ A + 2 * om.RIDGE * np.eye(5)
    r = lambda v, k: [round(float(x), k) for x in v]  # noqa: E731
    return {'version': om.VERSION, 'names': list(om.NAMES), 'w': r(w, 8), 'mean': r(mean, 8), 'sd': r(sd, 8),
            'precision': [r(row, 4) for row in H], 'calls': len(calls), 'learned': 0, 'through': str(through)}


def main():
    days = table()
    if '--write-start' in sys.argv:
        s = fit([c for d in sorted(days) for c in days[d]], max(days))
        with open('start.json', 'w') as handle:
            handle.write(json.dumps(s, indent=1) + '\n')
        return print('start written', s['calls'], s['through'], dict(zip(om.NAMES, s['w'])))
    first = '2026-10-25'
    early = [d for d in sorted(days) if d < '2026-10-24']
    state, waiting, bets = fit([c for d in early for c in days[d]], early[-1]), sorted(d for d in days if d not in early), []
    for d in [d for d in sorted(days) if d >= first]:
        limit = str(pd.Timestamp(d) - pd.Timedelta(days=2))[:10]
        while waiting and waiting[0] <= limit:
            w = waiting.pop(0)
            state = om.learn(state, [(f, won) for *_, f, won in days[w]], w)
        found = [(hour, -s[0]['edge'], city, s[0], won) for hour, city, f, won in days[d] for s in [om.sides(state, f)] if s]
        held = []
        for *_, city, s, won in sorted(found, key=lambda x: x[:3]):
            kind = om.tier(s['edge'])
            if om.room(kind, held):
                continue
            held.append(kind)
            hit = (s['band_id'] == won) == (s['side'] == 'YES')
            bets.append((d, hit, om.cost(s['call_ask']), s['side'], s['p'], kind))
    for name, part in (('all', bets), ('before 22 Dec', [b for b in bets if b[0] < '2026-12-22']),
                       ('22 Dec on', [b for b in bets if b[0] >= '2026-12-22']), ('strong', [b for b in bets if b[5] == 'strong']), ('extra', [b for b in bets if b[5] == 'extra']),
                       ('YES', [b for b in bets if b[3] == 'YES']),
                       ('NO', [b for b in bets if b[3] == 'NO'])):
        by = collections.defaultdict(list)
        for d, h, c, *_ in part:
            by[d].append(h - c)
        rng, keys = random.Random(1), list(by)
        boot = sorted(sum(sum(by[k]) for k in s) / sum(len(by[k]) for k in s)
                      for s in ([rng.choice(keys) for _ in keys] for _ in range(4000)))
        print(f'{name}: {sum(b[1] for b in part)} of {len(part)} won on {len(by)} dates, claimed '
              f'{sum(b[4] for b in part) / len(part):.1%}, cost {sum(b[2] for b in part) / len(part):.3f}, '
              f'{100 * sum(b[1] - b[2] for b in part) / len(part):+.1f}c (90% {100 * boot[200]:+.1f} to {100 * boot[3800]:+.1f})')
    print('last weights', dict(zip(om.NAMES, state['w'])))


if __name__ == '__main__':
    main()
