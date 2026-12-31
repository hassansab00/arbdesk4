"""one-method-v1, "SmartPicks" on the page: one daily list that corrects the market's chance with our model's, and learns every night. Pure.

Hassan, 30 Dec: "ITS TIME TO BUILD A WINABLE TRADE MODEL", then "Add it to FreezeLedger". For every temperature of a
city's first d1_eve call, YES and NO:

  1. the market's chance is the middle of bid and ask, each ladder summing to 1. A small logistic correction moves it by
     what our model says: its own chance, how far its forecast sits from the market's, its top temperature, and the
     distance from the market's centre (chances);
  2. a side is `strong` when that chance beats the price, fee included, by MARGIN, at COST_MIN to COST_MAX, and an
     `extra` when it does by EXTRA_MARGIN only (Hassan, 31 Dec: "add the extras, limit to max 10 ... mark");
  3. the same must hold on the live direct books; one bet a city, MAX_PICKS a date with MAX_EXTRAS extras among them
     (so extras never use up the places of strong picks that lock later), in the order cities lock;
  4. a pick that would oppose one already recorded for that city and date is not made.

Learning (learn): each settled date is used once, two days or more after it, so nothing is scored by a fit that saw it.
The correction starts from a fit on 25 Sep to 29 Dec, kept in the private one_method_fits table and never in this
public file, and carries that evidence as its prior: a night can move a weight by MAX_STEP at most, never past BOUND,
and under MIN_CALLS calls nothing moves. Each pick names the fit it used.

Evidence and limits: docs/FREEZE_LEDGER.md, "The one daily method". Paper only; it draws on no ledger's cash.
"""
import datetime as dt
import math
from decimal import Decimal

import market_bar

from . import policy

VERSION = 'one-method-v1'
FIRST_TARGET = dt.date(2027, 1, 1)
MARGIN = 0.01                       # a strong pick
EXTRA_MARGIN = 0.005                # an extra
MARGINS = {'strong': MARGIN, 'extra': EXTRA_MARGIN}
COST_MIN, COST_MAX = 0.50, 0.90
FEE_RATE = 0.05                     # the rate the rule was tested with; the purchase records the venue's own
STAKE = Decimal('5.00')
MAX_PICKS, MAX_EXTRAS = 10, 5
WINDOW = dt.timedelta(minutes=45)   # a call is looked at in the hour it is made, once
SETTLE_DAYS, GIVE_UP_DAYS, SETTLED_SHARE = 2, 4, 0.9   # a date is learned once this share of its calls has settled
CLIP = 5e-4
RIDGE = 20.0                        # the first fit's penalty, on standardised weights
MAX_STEP, BOUND, MIN_CALLS = 0.02, 1.0, 20
NAMES = ('bias', 'model_minus_market', 'forecast_gap', 'our_top', 'distance')


def _clip(p):
    return min(1 - CLIP, max(CLIP, p))


def _logit(p):
    return math.log(p / (1 - p))


def _bound(x, top):
    return min(top, max(-top, x))


def features(market, probs, order, top):
    """{band: {base, x, bid, ask}} for one call, or a reason. order: {band_id: its place, coldest first}."""
    if len(market) < 3 or any(b not in order for b in market):
        return 'the ladder is not complete'
    mids = {}
    for b, q in market.items():
        bid = 0.0 if q.get('bid') is None else float(q['bid'])
        ask = 1.0 if q.get('ask') is None else float(q['ask'])
        mids[b] = (min(1 - CLIP, max(CLIP, (bid + ask) / 2)), bid, ask)
    total = sum(m[0] for m in mids.values())
    if not 0.8 <= total <= 1.4:
        return 'the ladder\'s prices do not add up to about 1'
    q = {b: _clip(m[0] / total) for b, m in mids.items()}
    p = {b: _clip(float(probs.get(b) or 0)) for b in mids}
    market_at, model_at = (sum(v[b] * order[b] for b in mids) for v in (q, p))
    gap, out = _bound(model_at - market_at, 2.0), {}
    for b, (_, bid, ask) in mids.items():
        z, base = _bound(order[b] - market_at, 3.0), _logit(q[b])
        out[b] = {'base': base, 'bid': bid, 'ask': ask, 'market': q[b], 'model': p[b],
                  'x': [1.0, _bound(_logit(p[b]) - base, 3.0), gap * z, float(b == str(top)), -z * z]}
    return out


def _score(state, f):
    s = f['base']
    for w, x, mu, sd in zip(state['w'], f['x'], state['mean'], state['sd']):
        s += w * (x - mu) / sd
    return 1 / (1 + math.exp(-_bound(s, 35.0)))


def chances(state, feats):
    """{band: P(it is the day's temperature)}."""
    return {b: _score(state, f) for b, f in feats.items()}


def cost(ask):
    return ask + FEE_RATE * ask * (1 - ask)


def tier(edge):
    return 'strong' if edge >= MARGIN - 1e-12 else 'extra'


def room(kind, held):
    """None if the date can take this kind of pick, or why not. held: the tiers it already has."""
    if len(held) >= MAX_PICKS:
        return f'the date already has {MAX_PICKS} picks'
    if kind == 'extra' and held.count('extra') >= MAX_EXTRAS:
        return f'the date already has {MAX_EXTRAS} extras'
    return None


def sides(state, feats, margin=EXTRA_MARGIN):
    """This city's sides that beat their price by margin, best first."""
    out = []
    for b, p in chances(state, feats).items():
        f = feats[b]
        for side, chance, ask in (('YES', p, f['ask']), ('NO', 1 - p, 1 - f['bid'])):
            c = cost(ask)
            if COST_MIN <= c <= COST_MAX and chance - c >= margin - 1e-12:
                out.append({'band_id': b, 'side': side, 'p': round(chance, 6), 'edge': round(chance - c, 6),
                            'call_ask': round(ask, 4), 'market': round(f['market'], 6), 'model': round(f['model'], 6)})
    return sorted(out, key=lambda s: (-s['edge'], s['band_id'], s['side']))


def _solve(a, b):
    """x with a x = b, by elimination; a is positive definite."""
    n = len(b)
    m = [row[:] + [v] for row, v in zip(a, b)]
    for i in range(n):
        k = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[k] = m[k], m[i]
        for r in range(i + 1, n):
            f = m[r][i] / m[i][i]
            for c in range(i, n + 1):
                m[r][c] -= f * m[i][c]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (m[i][n] - sum(m[i][c] * x[c] for c in range(i + 1, n))) / m[i][i]
    return x


def learn(state, calls, through):
    """The next state after one settled date. calls: [(features, winning band)]. The old state is the prior."""
    calls = [(f, str(w)) for f, w in calls if not isinstance(f, str) and str(w) in f]
    if len(calls) < MIN_CALLS:
        return dict(state, through=str(through), learned=0)
    rows = [(f['base'], [(x - mu) / sd for x, mu, sd in zip(f['x'], state['mean'], state['sd'])], float(b == won))
            for feats, won in calls for b, f in feats.items()]
    n, prior, w = len(state['w']), state['precision'], list(state['w'])
    for _ in range(8):
        grad = [sum(prior[i][j] * (w[j] - state['w'][j]) for j in range(n)) for i in range(n)]
        hess = [row[:] for row in prior]
        for base, x, y in rows:
            p = 1 / (1 + math.exp(-_bound(base + sum(a * b for a, b in zip(w, x)), 35.0)))
            v = p * (1 - p)
            for i in range(n):
                grad[i] += x[i] * (p - y)
                for j in range(n):
                    hess[i][j] += v * x[i] * x[j]
        step = _solve(hess, grad)
        w = [a - s for a, s in zip(w, step)]
        if max(abs(s) for s in step) < 1e-9:
            break
    moved = [_bound(old + _bound(new - old, MAX_STEP), BOUND) for old, new in zip(state['w'], w)]
    return dict(state, w=[round(v, 8) for v in moved], precision=[[round(v, 4) for v in row] for row in hess],
                through=str(through), learned=len(calls), calls=state['calls'] + len(calls))


def buy(book, p, budget, at, margin=MARGIN):
    """The paper purchase from one side's live direct book, or a reason. The chance must still beat the price by margin."""
    if isinstance(book, str):
        return book
    asks = [a for a in book.get('asks') or [] if COST_MIN <= cost(float(a['price'])) <= COST_MAX
            and p - cost(float(a['price'])) >= margin - 1e-12]
    best = min((float(a['price']) for a in book.get('asks') or []), default=None)
    if best is None or not asks or min(float(a['price']) for a in asks) > best:
        return f'live: best ask {best} leaves less than {100 * margin:g}c over the price' if best is not None else 'live: nobody selling'
    try:
        _, result = budget(dict(book, asks=asks), STAKE, now=at)
    except ValueError as error:
        return str(error)
    shares, paid = Decimal(result['shares']), Decimal(result['filled_cost'])
    if not Decimal(str(COST_MIN)) <= paid / shares <= Decimal(str(COST_MAX)) or Decimal(str(p)) <= paid / shares:
        return f'live: {paid / shares:.3f} a share after the venue\'s own fee is outside the rule'
    return {'shares': str(shares), 'cost': str(paid), 'fee': str(result['fee']), 'best_ask': str(best),
            'cost_per_share': str((paid / shares).quantize(Decimal('0.000001'))), 'snapshot_id': book['snapshot_id'],
            'received_at': book['received_at']}


def due(calls, now):
    """Each city's first call, if it was made in the last WINDOW and is usable; oldest first."""
    first = {}
    for c in sorted(calls, key=lambda c: (str(c['decided_at']), str(c['checkpoint_id']))):
        first.setdefault((c['city_key'], str(c['target_date'])), c)
    return [c for c in first.values() if c['city_key'] not in policy.RESEARCH_ONLY and c.get('inputs_ok', True)
            and c.get('top_band_id')
            and now - WINDOW <= dt.datetime.fromisoformat(str(c['decided_at']).replace('Z', '+00:00')) <= now]


def opposes(band_id, side, picks):
    """The recorded pick this one contradicts, or None. YES on two temperatures, or YES and NO on one, cannot both win."""
    for p in picks:
        same, other = str(p['band_id']) == str(band_id), p.get('side')
        if (same and other != side) or (not same and other == side == 'YES'):
            return p
    return None


def by_place(book):
    """{(city, trade date): this method's picks there}, for the lists that pick after it (Hassan, 31 Dec: block a
    later pick against it)."""
    out = {}
    for p in book:
        out.setdefault((p['city_key'], str(p['target_date'])), []).append(p)
    return out


def double_confirmed(side, feat, top, cost_per_share):
    """A strong NO on our own top temperature that also clears market-bar-v1. A mark only: it changes no pick.
    22 of 23 won on 25 Oct to 29 Dec, the best of about 17 rules compared on those dates: the live picks are its test."""
    return bool(side['side'] == 'NO' and str(side['band_id']) == str(top) and tier(side['edge']) == 'strong'
                and market_bar.clears(market_bar.chance('NO', feat['ask']), cost_per_share))


def next_date(state, today, settled):
    """The next date to learn, or None: in order, once each. settled(date) -> (calls, settled calls)."""
    day = dt.date.fromisoformat(str(state['through'])) + dt.timedelta(days=1)
    if day > today - dt.timedelta(days=SETTLE_DAYS):
        return None
    made, done = settled(str(day))
    return day if done >= SETTLED_SHARE * made or day <= today - dt.timedelta(days=GIVE_UP_DAYS) else None


def row(call, station, market_id, label, side, bought, fit_id, rank):
    return {'policy_version': VERSION, 'target_date': str(call['target_date']), 'city_key': call['city_key'],
            'station': station, 'market_id': str(market_id), 'band_id': side['band_id'], 'bucket': label,
            'side': side['side'], 'tier': tier(side['edge']), 'token_id': str(side['token_id']), 'checkpoint_id': call['checkpoint_id'],
            'call_decided_at': str(call['decided_at']), 'fit_id': fit_id, 'win_chance': side['p'],
            'market_prob': side['market'], 'model_prob': side['model'], 'best_ask': bought['best_ask'],
            'shares': bought['shares'], 'cost': bought['cost'], 'fee': bought['fee'],
            'snapshot_id': bought['snapshot_id'],
            'detail': {'margin': MARGINS[tier(side['edge'])], 'edge_at_call': side['edge'], 'price_at_call': side['call_ask'],
                       'cost_per_share': bought['cost_per_share'], 'order_in_hour': rank,
                       'book_received_at': bought['received_at']}}
