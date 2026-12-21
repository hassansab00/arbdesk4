"""fl-cal-v1: the conservative probability that a frozen top bucket wins. A CANDIDATE.

No approved conservative calibration exists in ArbDesk4 (searched 19 Dec:
p_cons_at_entry was never filled, calibration_map has applies=false, belief.py
gives a posterior mean only). This is the proposed replacement. Its promotion
is blocked (PROMOTED = False) and every decision row carries VERSION and that
flag, so nothing that used it can be mistaken for the approved flow.

What it is: the measured hit rate of the chosen model's d1_eve top bucket for
this city, from calls settled before the freeze (walk-forward, never the day
it prices), as a Beta posterior shrunk toward the model's pooled hit rate
across cities:

    a = PRIOR_STRENGTH * prior + hits      b = PRIOR_STRENGTH * (1 - prior) + misses
    YES wins  conservatively  P = Beta(a, b) 10th percentile
    NO  wins  conservatively  P = 1 - Beta(a, b) 90th percentile

The model's own stated probability is not used: Hassan, 19 Dec, "if the
accuracy is off, that means it's a NO". Rule 11: the prior is the pooled rate
(bounded to [PRIOR_LOW, PRIOR_HIGH]), the result is a quantile in (0, 1),
one more settled call moves it by at most about 1/(a + b), and VERSION is on
every decision.

v1 (19 Dec) refuses a cold start. v0 used 1/ladder size as the prior until
the pool held MIN_POOL settled calls. In the archive replay
(scripts/freeze_ledger_replay.py, 3,433 first d1_eve calls from 25 Sep to
18 Dec), the 101 calls priced on that uniform prior (25-27 Sep) made up 95 of
the 102 calls in the 0.7-0.8 P(NO) bin, and that bin settled NO 0.686 of the
time against a mean of 0.784: not conservative. A stronger prior did not fix
it. So with fewer than MIN_POOL settled calls in the pool there is no
conservative probability, and the city-day is blocked, not priced.
"""
import math

VERSION = 'fl-cal-v1'
PROMOTED = False
QUANTILE = 0.10
PRIOR_STRENGTH = 10.0
PRIOR_LOW, PRIOR_HIGH = 0.05, 0.95
MIN_POOL = 12


def _betacf(a, b, x):
    tiny, eps = 1e-300, 3e-16
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            return h
    raise ArithmeticError('incomplete beta did not converge')


def beta_cdf(x, a, b):
    """Regularized incomplete beta I_x(a, b), pure Python (the tick has no scipy)."""
    if a <= 0 or b <= 0:
        raise ValueError('beta parameters must be positive')
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def beta_quantile(q, a, b):
    if not 0 < q < 1:
        raise ValueError('quantile must be inside (0, 1)')
    lo, hi = 0.0, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if beta_cdf(mid, a, b) < q:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


class ColdStart(ValueError):
    """Fewer than MIN_POOL settled calls in the pool: no conservative probability exists yet."""


def prior_rate(pool_hits, pool_n):
    if pool_n < MIN_POOL:
        raise ColdStart(f'calibration cold start: {pool_n} settled calls in the pool, {MIN_POOL} needed')
    return min(PRIOR_HIGH, max(PRIOR_LOW, pool_hits / pool_n)), 'pooled'


def conservative(hits, n, pool_hits, pool_n, ladder_size=None):
    if not 0 <= hits <= n or not 0 <= pool_hits <= pool_n:
        raise ValueError('hits must be within the sample')
    prior, source = prior_rate(pool_hits, pool_n)
    a = PRIOR_STRENGTH * prior + hits
    b = PRIOR_STRENGTH * (1 - prior) + (n - hits)
    yes = beta_quantile(QUANTILE, a, b)
    no = 1.0 - beta_quantile(1 - QUANTILE, a, b)
    return {'version': VERSION, 'promoted': PROMOTED, 'quantile': QUANTILE, 'hits': hits, 'n': n,
            'prior': round(prior, 6), 'prior_source': source, 'pool_hits': pool_hits, 'pool_n': pool_n,
            'a': round(a, 6), 'b': round(b, 6), 'p_yes': round(yes, 6), 'p_no': round(no, 6)}


def first_calls(outcomes):
    """One outcome per city-day: the earliest decided call, the one a freeze would have used.

    fact_checkpoint_outcome can hold a second d1_eve row for a city-day (one in
    the 3,434 archived to 18 Dec); counting both would weigh that day twice.
    """
    best = {}
    for o in outcomes:
        key = (o['city_key'], str(o['target_date']))
        rank = (str(o.get('decided_at') or ''), str(o.get('checkpoint_id') or ''))
        if key not in best or rank < best[key][0]:
            best[key] = (rank, o)
    return [v[1] for _, v in sorted(best.items())]


def history(outcomes, city, target_date, decided_at):
    """(city hits, city n, pooled hits, pooled n) from outcomes settled before the decision.

    outcomes: dicts with city_key, target_date (ISO), hit (bool), settled_at (unix seconds).
    A call counts only if its target date is before the priced date and it settled
    before the decision instant: no look-ahead.
    """
    usable = [o for o in outcomes
              if o['settled_at'] is not None and o['settled_at'] < decided_at and str(o['target_date']) < str(target_date)
              and o['hit'] is not None]
    mine = [o for o in usable if o['city_key'] == city]
    return (sum(1 for o in mine if o['hit']), len(mine),
            sum(1 for o in usable if o['hit']), len(usable))


# --------------------------------------------------------------------------
# fl-cal-v2 (20 Dec): the same Beta quantile, measured only on calls the market priced alike.
# --------------------------------------------------------------------------
# v1 used the city's top-bucket hit rate at any price. Hassan, 20 Dec: "Some bets
# in freezeledger are illogical.. they seem like profitable but are unlikely to win
# or reach, like chicago dec20". Chicago 20 Dec: YES on 44-45 F at 19.2c, priced at
# about 0.31 from the city's record. In the archive (3,433 first d1_eve calls,
# 25 Sep - 18 Dec) a top bucket whose YES ask at the call was 15-20c won 12.9% of
# the time (139 calls), and the 432 calls v1 would have qualified as YES won 9.7%
# against about 0.31 claimed. The market's price on the call's bucket is evidence
# v1 threw away. v2 keeps every rule of v1 (walk-forward, settled before the
# decision, Beta posterior shrunk to a pooled prior, 10th / 90th percentile,
# no cold start) but counts only calls whose top bucket's YES ask, recorded on
# the call itself, fell in the same band as this call's.
VERSION_V2 = 'fl-cal-v2'
PRICE_BANDS = (0.0, 0.10, 0.20, 0.30, 0.40, 0.50, 0.70, 1.0000001)


def price_band(ask):
    """The index of the band holding a YES ask, or None for no usable ask."""
    if ask is None:
        return None
    try:
        a = float(ask)
    except (TypeError, ValueError):
        return None
    if not 0 < a < 1:
        return None
    return next(i for i, (lo, hi) in enumerate(zip(PRICE_BANDS, PRICE_BANDS[1:])) if lo <= a < hi)


def band_label(index):
    return f'{PRICE_BANDS[index]:.2f}-{min(PRICE_BANDS[index + 1], 1.0):.2f}'


def conservative_at_price(outcomes, city, target_date, decided_at, ask):
    """fl-cal-v2 for one call. outcomes carry `ask`, the call's own YES ask on its top bucket.

    Raises ColdStart when the call has no usable ask or the band's pool holds
    fewer than MIN_POOL settled calls: no conservative probability, so blocked.
    """
    band = price_band(ask)
    if band is None:
        raise ColdStart('no YES ask recorded on the call\'s bucket: the price band is unknown')
    alike = [o for o in outcomes if price_band(o.get('ask')) == band]
    hits, n, pool_hits, pool_n = history(alike, city, target_date, decided_at)
    try:
        out = conservative(hits, n, pool_hits, pool_n)
    except ColdStart as error:
        raise ColdStart(f'{error} at YES ask {band_label(band)}') from None
    return dict(out, version=VERSION_V2, price_band=band_label(band), ask=float(ask))
