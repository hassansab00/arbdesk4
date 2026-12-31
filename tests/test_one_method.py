"""The one daily method: chances, its price rule, bounded learning, and one whole hourly run on a fake store."""
import datetime as dt
import types

import pytest

import freeze_ledger_run as run
from freeze_ledger import one_method as om

UTC = dt.timezone.utc
NOW = dt.datetime(2027, 1, 1, 16, 40, tzinfo=UTC)
ORDER = {'a': 0, 'b': 1, 'c': 2}


def state(w=(0, 0, 0, 0, 0), through='2026-12-29', prior=400.0):
    return {'version': om.VERSION, 'w': list(map(float, w)), 'mean': [0.0] * 5, 'sd': [1.0] * 5, 'calls': 100,
            'learned': 0, 'through': through,
            'precision': [[prior if i == j else 0.0 for j in range(5)] for i in range(5)]}


def market(b=0.70):
    rest = (1 - b) / 2
    return {'a': {'bid': rest - .01, 'ask': rest + .01}, 'b': {'bid': b - .01, 'ask': b + .01},
            'c': {'bid': rest - .01, 'ask': rest + .01}}


PROBS = {'a': 0.05, 'b': 0.9, 'c': 0.05}


def feats(b=0.70):
    return om.features(market(b), PROBS, ORDER, 'b')


def test_with_no_correction_the_chance_is_the_markets_and_nothing_beats_its_price():
    assert om.chances(state(), feats())['b'] == pytest.approx(0.70)
    assert om.sides(state(), feats()) == []


def test_a_side_is_taken_only_when_the_chance_beats_price_and_fee():
    # weight on our model's disagreement: 0.70 -> above 0.71 + fee + 1c for YES
    got = om.sides(state((0, .5, 0, 0, 0)), feats())
    assert (got[0]['band_id'], got[0]['side']) == ('b', 'YES') and om.tier(got[0]['edge']) == 'strong'
    assert all(om.COST_MIN <= om.cost(s['call_ask']) <= om.COST_MAX for s in got)
    no = om.sides(state((-1, 0, 0, 0, 0)), feats())           # every temperature less likely than its price
    assert no and {s['side'] for s in no} == {'NO'}


def test_an_incomplete_ladder_or_prices_that_do_not_add_up_are_refused():
    assert 'complete' in om.features(market(), PROBS, {'a': 0, 'b': 1}, 'b')
    wide = {b: {'bid': None, 'ask': None} for b in ORDER}
    assert 'add up' in om.features(wide, PROBS, ORDER, 'b')


def test_a_night_moves_a_weight_by_a_bounded_step_and_never_past_the_bound():
    calls = [(feats(), 'b')] * 60
    s = om.learn(state(prior=1.0), calls, '2026-12-30')
    assert s['through'] == '2026-12-30' and s['learned'] == 60 and s['calls'] == 160
    assert max(abs(w) for w in s['w']) == pytest.approx(om.MAX_STEP)
    assert s['w'][1] > 0                                          # our model was right, so it gains weight
    for _ in range(80):
        s = om.learn(s, calls, 'x')
    assert max(abs(w) for w in s['w']) <= om.BOUND


def test_too_few_calls_move_nothing_and_the_date_still_counts_as_learned():
    s = om.learn(state(), [(feats(), 'b')] * (om.MIN_CALLS - 1), '2026-12-30')
    assert s['w'] == [0.0] * 5 and s['through'] == '2026-12-30' and s['learned'] == 0


def test_dates_are_learned_in_order_once_settled_and_never_the_day_after():
    today = dt.date(2027, 1, 1)
    assert om.next_date(state(), today, lambda d: (46, 46)) == dt.date(2026, 12, 30)
    assert om.next_date(state(), today, lambda d: (46, 30)) is None
    assert om.next_date(state(), dt.date(2027, 1, 3), lambda d: (46, 30)) == dt.date(2026, 12, 30)
    assert om.next_date(state(through='2026-12-30'), today, lambda d: (46, 46)) is None


def test_opposites_are_seen():
    yes, no = {'band_id': 'b', 'side': 'YES'}, {'band_id': 'b', 'side': 'NO'}
    assert om.opposes('b', 'NO', [yes]) and om.opposes('b', 'YES', [no]) and om.opposes('c', 'YES', [yes])
    assert not om.opposes('b', 'YES', [yes]) and not om.opposes('c', 'NO', [yes]) and not om.opposes('c', 'NO', [no])


def book(price):
    return lambda order, persist: {'asks': [{'price': str(price), 'size': '100'}], 'bids': [], 'snapshot_id': 's',
                                   'observed_at': NOW.isoformat()}


def budget(b, stake, now):
    from decimal import Decimal
    price = Decimal(b['asks'][0]['price'])
    each = price + Decimal('0.05') * price * (1 - price)
    shares = (stake / each).quantize(Decimal('0.01'), rounding='ROUND_DOWN')
    return None, {'shares': str(shares), 'filled_cost': str(shares * each), 'fee': str(shares * (each - price))}


class Fake:
    def __init__(self, cities=('london',), others=(), fit=True, age=5):
        self.names, self.others, self.fits, self.picks, self.settled = cities, list(others), [], [], []
        if fit:
            self.fits.append(('f0', state((0, .5, 0, 0, 0))))
        self.at = (NOW - dt.timedelta(minutes=age)).isoformat()

    def one_method_book(self, version):
        return [dict(p, pick_id=str(i), state='open') for i, p in enumerate(self.picks)]

    def band_resolution(self, ids):
        return {}

    def one_method_fit(self, version):
        return self.fits[-1] if self.fits else (None, None)

    def save_one_method_fit(self, s):
        self.fits.append((f'f{len(self.fits)}', s))

    def one_method_clock(self, dates):
        return self.one_method_calls(dates)

    def one_method_calls(self, dates, ids=None):
        out = []
        for d in dates:
            if d in ('2027-01-02', '2026-12-30'):
                out += [{'checkpoint_id': f'{c}-{d}', 'city_key': c, 'target_date': d, 'decided_at': self.at,
                         'top_band_id': f'{c}-b', 'inputs_ok': True,
                         'market': {f'{c}-{b}': q for b, q in market().items()},
                         'probs': {f'{c}-{b}': p for b, p in PROBS.items()}} for c in self.names]
        return [c for c in out if ids is None or c['checkpoint_id'] in ids]

    def one_method_winners(self, date):
        return {f'{c}-{date}': f'{c}-b' for c in self.names}

    def markets(self, dates):
        return [{'market_id': f'{c}|{d}', 'city_key': c, 'resolution_date': d} for c in self.names for d in dates]

    def bands(self, ids):
        return {i: [{'band_id': f"{i.split('|')[0]}-{b}", 'band_index': n, 'band_label': f'{n}°C', 'token_yes': f'y{b}',
                     'token_no': f'n{b}'} for b, n in ORDER.items()] for i in ids}

    def cities(self):
        return [{'city_key': c, 'icao': 'EGLC', 'timezone': 'UTC', 'latitude': 0, 'longitude': 0, 'status': 'active'}
                for c in self.names]

    def market_state(self, dates):
        return {}

    def dated_picks(self, dates):
        return self.others

    def save_one_method_pick(self, row):
        self.picks.append(row)


def one(store, price=0.71, dry=False):
    return run.cmd_one(store, types.SimpleNamespace(at=NOW.isoformat(), dry_run=dry), capture_book=book(price), budget=budget)


def test_an_hour_learns_then_picks_with_the_fit_it_names_and_does_not_pick_twice():
    s = Fake()
    out = one(s)
    assert [x['through'] for x in out['learned']] == ['2026-12-30']
    p, = s.picks
    assert (p['city_key'], p['side'], p['band_id'], p['token_id'], p['bucket']) == ('london', 'YES', 'london-b', 'yb', '1°C')
    assert p['fit_id'] == s.fits[-1][0] == 'f1' and p['target_date'] == '2027-01-02'
    assert one(s)['picks'] == []


def test_ten_a_date_and_no_more():
    s = Fake(tuple('abcdefghijkl'))
    out = one(s)
    assert len(s.picks) == 10 and {p['tier'] for p in s.picks} == {'strong'}
    assert sorted(out['passed'].values()) == ['the date already has 10 picks'] * 2


def test_extras_are_marked_and_stop_at_five_leaving_room_for_strong_picks(monkeypatch):
    monkeypatch.setattr(om, 'sides', lambda state, feats: [{
        'band_id': next(b for b in feats if b.endswith('-b')), 'side': 'YES', 'p': 0.80, 'edge': 0.007,
        'call_ask': 0.78, 'market': 0.78, 'model': 0.9}])
    s = Fake(tuple('abcdefg'))
    out = one(s, 0.78)
    assert [x['tier'] for x in s.picks] == ['extra'] * 5
    assert sorted(out['passed'].values()) == ['the date already has 5 extras'] * 2
    assert om.room('strong', ['extra'] * 5) is None and om.room('strong', ['extra'] * 5 + ['strong'] * 5)
    assert om.tier(0.0099) == 'extra' and om.tier(0.01) == 'strong'


def test_a_strong_pick_must_still_be_strong_on_the_live_book():
    p = om.chances(state((0, .5, 0, 0, 0)), feats())['b']
    ask = next(a / 1000 for a in range(850, 600, -1) if p - om.cost(a / 1000) >= om.EXTRA_MARGIN)
    s = Fake()
    assert 'less than 1c' in one(s, ask)['passed']['london'] and not s.picks


@pytest.mark.parametrize('store,price,why', [
    (Fake(others=[{'city_key': 'london', 'target_date': '2027-01-02', 'band_id': 'london-b', 'side': 'NO',
                   'strategy': 'All-City NO'}]), 0.71, 'opposes'),
    (Fake(), 0.85, 'live: best ask 0.85')])
def test_no_pick_against_another_list_or_when_the_live_price_moved(store, price, why):
    out = one(store, price)
    assert not store.picks and why in out['passed']['london']


def test_no_starting_fit_or_an_old_call_means_no_pick_and_a_dry_run_writes_nothing():
    assert 'no starting fit' in one(Fake(fit=False))['reason']
    assert 'no city locked' in one(Fake(age=50))['reason']
    s = Fake()
    assert one(s, dry=True)['picks'] and not s.picks and len(s.fits) == 1


@pytest.mark.parametrize('side, band, edge, ask, cost, yes', [
    ('NO', 'b', .012, .20, .82, True), ('YES', 'b', .012, .20, .82, False), ('NO', 'other', .012, .20, .82, False),
    ('NO', 'b', .006, .20, .82, False), ('NO', 'b', .012, .32, .70, False), ('NO', 'b', .012, .20, .91, False)])
def test_double_confirmed_is_a_strong_no_on_our_top_that_clears_the_market_bar(side, band, edge, ask, cost, yes):
    got = om.double_confirmed({'side': side, 'band_id': band, 'edge': edge}, {'ask': ask}, 'b', cost)
    assert got is yes


def test_every_pick_records_whether_it_is_double_confirmed_and_the_mark_changes_none():
    s = Fake()
    one(s)
    assert [p['detail']['double_confirmed'] for p in s.picks] == [False]
