"""Replay replacement picks: when an open pick's live chance falls under 20%, is there a better one to take?

    PYTHONPATH=scripts:tools python tools/replacement_pick_replay.py --archive ../arbdesk4-archive-001 [--cache FILE]

The original picks of each trade date after 16 Nov come from the live code: All-City NO's three (picks.new_picks),
FreezeLedger's daily pick (the likeliest side past market_bar in the first batch that has one) and the night pick
(freeze_ledger.night.rank). market_bar's A and B are refitted for every date on calls settled before that date's
first call. Then, hour by hour from the pick, the live rule's own code (freeze_ledger.replacement: live_chance and
rank) says which picks fell under 20% and which side replaces each; with none, the next hour looks again until the
fallen pick's own book stops being saved. FreezeLedger's secondary and tertiary picks are not replayed as originals.

Research prices: the snapshot's direct YES or NO ask plus 1c and the fee, with no depth check, so this is not a
record of fills. The replacement is scored on the venue's winning token only.
"""
import argparse
import collections
import csv
import datetime as dt
import glob
import gzip
import json
import os
import pickle
import random
import re
from concurrent.futures import ProcessPoolExecutor

import all_city_no_replay
import freeze_ledger_replay
import market_bar
import market_bar_replay as base
from all_city_no import evaluate, picks, policy
from freeze_ledger import policy as fl_policy
from freeze_ledger import replacement

csv.field_size_limit(10 ** 9)
FRESH = dt.timedelta(minutes=replacement.SNAPSHOT_MINUTES)
SLIPPAGE = 0.01
FEE = 0.01                      # of p x (1 - p) a share, what the recorded entries paid
RUN_MINUTE = 50


def _at(text):
    return dt.datetime.fromisoformat(str(text).replace('Z', '+00:00'))


def _quotes(job):
    path, want = job
    out = []
    with gzip.open(path, 'rt', newline='') as handle:
        for x in csv.DictReader(handle):
            if x['band_id'] in want:
                j = json.loads(x['source_json'])
                out.append((x['band_id'], _at(x['observed_at']), j.get('best_bid'), j.get('best_ask'), j.get('no_best_ask')))
    return out


def load(archive):
    calls, quotes, books = all_city_no_replay.load(archive)
    calls = [c for c in calls if c.get('checkpoint') == policy.CHECKPOINT and str(c['target_date']) >= base.FIRST]
    ids = {str(c['call_id']) for c in calls}
    quotes = [q for q in quotes if str(q['call_id']) in ids]
    keep = {q['snapshot_id'] for q in quotes}
    asks = freeze_ledger_replay.call_asks(archive)
    rows = [dict(r, ask=asks[r['checkpoint_id']]) for r in freeze_ledger_replay.calls(archive)
            if asks.get(r['checkpoint_id']) and 0 < asks[r['checkpoint_id']] < 1 and r['settled_at'] is not None]
    want = {str(c['identity']['predicted_band_id']) for c in calls}
    paths = [p for p in glob.glob(os.path.join(archive, 'data', 'mirror', 'book_snapshots_full', '*.gz'))
             if re.search(r'raw-books-(\d{4}-\d\d-\d\d)', p)[1] >= '2026-11-14']
    seen = collections.defaultdict(list)
    with ProcessPoolExecutor(4) as pool:
        for got in pool.map(_quotes, [(p, want) for p in paths], chunksize=2):
            for band, *q in got:
                seen[band].append(q)
    return calls, quotes, {k: v for k, v in books.items() if k in keep}, rows, {b: sorted(set(map(tuple, v)), key=lambda q: q[0])
                                                                              for b, v in seen.items()}, base.winners(archive)


def newest(seen, band, now):
    got = [q for q in seen.get(band, []) if now - FRESH <= q[0] <= now]
    return got[-1] if got else None


def quote(q):
    return q and {'observed_at': q[0], 'best_bid': q[1], 'best_ask': q[2], 'no_best_ask': q[3]}


def cost_of(q, side):
    cost = float(q['best_ask'] if side == 'YES' else q['no_best_ask']) + SLIPPAGE
    return cost + FEE * cost * (1 - cost)


def side_for(q):
    """The likelier side past market_bar at this quote: (chance, side, all-in cost), or None."""
    out = []
    for side, ask in (('YES', q[2]), ('NO', q[3])):
        if ask is None or q[2] is None:
            continue
        cost = float(ask) + SLIPPAGE
        cost += FEE * cost * (1 - cost)
        p = market_bar.chance(side, q[2])
        if cost < 1 and market_bar.clears(p, cost):
            out.append((p, side, cost))
    return max(out) if out else None


def originals(date, firsts, day, quotes, books, seen):
    """[(strategy, city, side, picked at)] of one trade date."""
    out, stored = [], []
    mine = {str(c['call_id']) for c in day}
    quotes = [q for q in quotes if str(q['call_id']) in mine]
    hours = sorted({str(c['frozen_at'])[:13] for c in day})
    for hour in hours:
        stored += picks.new_picks(date, [c for c in day if str(c['frozen_at'])[:13] <= hour], quotes, books, stored)
    out += [(f'All-City {"main" if r["rank"] == 1 else "2nd/3rd"}', r['city_key'], 'NO', _at(r['quote_pair_at'])) for r in stored]
    taken = 0
    for hour in hours:
        now = _at(hour + ':00:00+00:00') + dt.timedelta(minutes=RUN_MINUTE)
        batch = []
        for city, c in firsts.items():
            if str(c['frozen_at'])[:13] == hour and city not in fl_policy.RESEARCH_ONLY:
                q = newest(seen, str(c['identity']['predicted_band_id']), now)
                got = q and side_for(q)
                if got:
                    batch.append((*got, city))
        if batch:
            p, side, _, city = max(batch)
            out.append(('FreezeLedger daily', city, side, now))
            break
    return out


def run(data):
    calls, quotes, books, rows, seen, won = data
    policy.ACTIVATED_AT = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)      # the archive's earlier dates too
    by_date = collections.defaultdict(list)
    for c in calls:
        by_date[str(c['target_date'])].append(c)
    market_bar.FIRST_TARGET = dt.date.min
    lost, first_picks, board, once = {}, [], [], {}
    for date in sorted(by_date):
        day = by_date[date]
        firsts = evaluate.first_calls(day, date)
        win = {city: won.get(c['identity'].get('condition_id')) for city, c in firsts.items()}
        if not all(win.values()):
            continue
        start = min(_at(c['frozen_at']).timestamp() for c in day)
        market_bar.A, market_bar.B = base.fit([r for r in rows if r['settled_at'] < start and r['target_date'] < date])
        hit = {city: 'YES' if win[city] == c['identity']['token_yes'] else 'NO' for city, c in firsts.items()}
        band = {city: str(c['identity']['predicted_band_id']) for city, c in firsts.items()}
        chosen = originals(date, firsts, day, quotes, books, seen)
        for name, city, side, at in chosen:
            first_picks.append((name, date, city, int(hit[city] == side)))
        taken = {c for _, c, _, _ in chosen}
        open_ = {}
        for _, city, side, at in chosen:
            open_[(city, side)] = min(at, open_.get((city, side), at))
        hour = dt.datetime.fromtimestamp(start, dt.timezone.utc).replace(minute=RUN_MINUTE, second=0, microsecond=0)
        end = dt.datetime.fromisoformat(date + 'T00:00:00+00:00') + dt.timedelta(days=1, hours=12)
        while hour <= end:
            ready = [{'city_key': city, 'band_id': band[city]} for city, c in firsts.items() if _at(c['frozen_at']) <= hour]
            quotes_now = {band[city]: quote(newest(seen, band[city], hour)) for city in firsts}
            passing = [dict(r, cost=cost_of(quotes_now[r['band_id']], r['side']))
                       for r in replacement.rank(ready, quotes_now, set(), hour)]
            passing = [r for r in passing if market_bar.clears(r['p'], r['cost'])]
            free = [r for r in passing if r['city_key'] not in taken]
            if free:
                board.append((date, int(hit[free[0]['city_key']] == free[0]['side']), free[0]['p'], free[0]['cost']))
                for r in free:
                    once.setdefault((date, r['city_key'], r['side']), (date, int(hit[r['city_key']] == r['side']), r['p'], r['cost']))
            for (city, side), at in sorted(open_.items()):
                live = replacement.live_chance(quotes_now[band[city]], side, hour) if at < hour else None
                if live is None or live >= replacement.TRIGGER:
                    continue
                row = lost.setdefault((date, city, side), {'date': date, 'for': city, 'side': side, 'live': live, 'fell_at': hour,
                                                           'original_won': hit[city] == side})
                free = [r for r in free if r['city_key'] not in taken]
                if free:
                    del open_[(city, side)]
                    new = free[0]
                    taken.add(new['city_key'])
                    row.update(city=new['city_key'], pick=new['side'], p=new['p'], cost=new['cost'], at=hour,
                               won=int(hit[new['city_key']] == new['side']))
            hour += dt.timedelta(hours=1)
    return list(lost.values()), first_picks, board, list(once.values())


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--archive', required=True)
    p.add_argument('--cache')
    args = p.parse_args(argv)
    if args.cache and os.path.exists(args.cache):
        data = pickle.load(open(args.cache, 'rb'))
    else:
        data = load(args.archive)
        if args.cache:
            pickle.dump(data, open(args.cache, 'wb'))
    found, first_picks, board, once = run(data)
    for name in sorted({f[0] for f in first_picks}):
        got = [f for f in first_picks if f[0] == name]
        print(f'{name}: {sum(f[3] for f in got)} of {len(got)} won on {len({f[1] for f in got})} dates')
    print(f'fell under {replacement.TRIGGER:.0%}: {len(found)}; of those {sum(f["original_won"] for f in found)} still won; '
          f'{sum("city" in f for f in found)} had a replacement')
    base.report('replacements', [(f['date'], f['won'], f['p'], f['cost']) for f in found if 'city' in f])
    for f in found:
        print(f['date'], f'{f["for"]} {f["side"]} fell to {f["live"]:.0%} at {f["fell_at"]:%d %H:%M}Z ->',
              f'{f["at"]:%d %H:%M}Z {f["city"]} {f["pick"]} {f["p"]:.0%} at {f["cost"]:.3f} {"WON" if f["won"] else "LOST"}' if 'city' in f else 'none')
    base.report('every unpicked side the first hour it passed', once)
    base.report('the best unpicked side, every hour', board)


if __name__ == '__main__':
    main()
