"""Replacement picks (pick-replacement-v1): when a pick has fallen, what may replace it, and what is left alone."""
import argparse
import datetime as dt
from decimal import Decimal

import pytest

import freeze_ledger_run as run
from freeze_ledger import replacement
from original_side_finance import budget_order

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 29, 6, 48, tzinfo=UTC)
SEEN = NOW - dt.timedelta(minutes=20)
DAY = '2026-12-29'


def q(bid, ask, no_ask=None, seen=SEEN):
    return {'best_bid': bid, 'best_ask': ask, 'no_best_ask': no_ask, 'observed_at': seen}


def pick(city='busan', side='NO', strategy='All-City NO', date=DAY):
    return {'target_date': date, 'city_key': city, 'side': side, 'band_id': 'b-' + city, 'bucket': '8°C', 'strategy': strategy}


def book(bids, asks, at=NOW):
    seen = (at - dt.timedelta(seconds=5)).isoformat()
    return {'token_id': 't', 'observed_at': seen, 'received_at': seen, 'bids': [{'price': p, 'size': '500'} for p in bids],
            'asks': [{'price': p, 'size': '500'} for p in asks], 'tick_size': '0.01', 'share_step': '0.01',
            'min_order_size': '5', 'min_order_size_unit': 'shares', 'fee_rate': '0.05', 'tradeable': True,
            'quote_kind': 'direct', 'snapshot_id': 's1'}


@pytest.mark.parametrize('quote,chance', [
    (q(0.88, 0.92), 0.10), (q(None, 0.05), 0.975), (q(0.96, None), 0.02),
    (q(0.45, 0.88), None), (q(None, None), None), (None, None),
    (q(0.88, 0.92, seen=NOW - dt.timedelta(minutes=91)), None), (q(0.88, 0.92, seen=NOW + dt.timedelta(minutes=1)), None)])
def test_a_wide_old_or_missing_price_says_nothing(quote, chance):
    assert replacement.live_chance(quote, 'NO', NOW) == (None if chance is None else pytest.approx(chance))


def test_only_picks_under_20_percent_fall_and_the_same_bucket_counts_once():
    picks = [pick(), pick(strategy='FreezeLedger'), pick('paris'), pick('oslo', 'YES'), pick('rome'), pick('lima', date='2026-12-28')]
    quotes = {'b-busan': q(0.88, 0.92), 'b-paris': q(0.79, 0.81), 'b-oslo': q(0.10, 0.12), 'b-rome': q(0.90, 0.94), 'b-lima': q(0.98, 0.99)}
    lost = replacement.fallen(picks, quotes, NOW, {(DAY, 'rome', 'b-rome', 'NO')})
    # paris is at exactly 20%; rome already has its replacement; 28 Dec is before the first date
    assert [(x['city_key'], x['strategies']) for x in lost] == [('busan', ['All-City NO', 'FreezeLedger']), ('oslo', ['All-City NO'])]


def test_the_likeliest_unpicked_side_first_and_never_one_with_a_wide_gap():
    cities = [{'city_key': c, 'band_id': 'b-' + c} for c in ('london', 'karachi', 'milan', 'tokyo', 'wellington', 'delhi')]
    quotes = {'b-london': q(0.78, 0.80, 0.22), 'b-karachi': q(0.45, 0.88, 0.55), 'b-milan': q(0.14, 0.16, 0.86),
              'b-tokyo': q(0.84, 0.86, 0.16), 'b-wellington': q(0.80, 0.82, 0.2), 'b-delhi': q(0.92, 0.94, 0.08)}
    got = replacement.rank(cities, quotes, {'tokyo'}, NOW)
    assert [(c['city_key'], c['side']) for c in got] == [('milan', 'NO'), ('london', 'YES')]     # delhi costs over 90c
    assert replacement.rank([dict(c, closed=True) for c in cities], quotes, set(), NOW) == []


def test_the_live_books_decide_and_nothing_is_paid_over_90c():
    good = replacement.buy({'YES': book(['0.78'], ['0.80', '0.95']), 'NO': book(['0.20'], ['0.22'])}, 'YES', budget_order, NOW)
    assert good['p'] >= 0.75 and good['best_ask'] == '0.80' and Decimal('4.8') < Decimal(good['cost']) <= 5
    ask = lambda yes, no, side: replacement.buy({'YES': yes, 'NO': no}, side, budget_order, NOW)  # noqa: E731
    assert ask(book(['0.45'], ['0.88']), book(['0.1'], ['0.55']), 'YES') == 'live bid and ask more than 10c apart'
    assert ask(book(['0.60'], ['0.62']), book(['0.38'], ['0.40']), 'YES') == 'live: YES not 75% likely at 90c or less'
    assert ask(book(['0.93'], ['0.95']), book(['0.05'], ['0.07']), 'YES') == 'live: YES not 75% likely at 90c or less'
    assert ask('book capture failed: x', book(['0.1'], ['0.2']), 'NO') == 'book capture failed: x'
    assert ask(book(['0.78'], ['0.80'], NOW - dt.timedelta(minutes=5)), book(['0.2'], ['0.22']), 'YES') == 'book_stale_or_future'


def test_secondary_and_tertiary_are_read_as_the_page_reads_them():
    def d(city, p, minute, status='Blocked', bar=True):
        return {'target_date': DAY, 'city_key': city, 'status': status, 'band_id': 'b-' + city, 'bucket': '1°C', 'decided_at': 'x',
                'detail': {'decided_at': f'2026-12-28T09:{minute}:00+00:00', 'market_bar': {'side': 'NO', 'p': p, 'edge': '0.01'} if bar else None}}
    rows = [d('a', 0.9, 50), d('b', 0.8, 40), d('c', 0.85, 40), d('held', 0.99, 10), d('un', 0.99, 10, 'Unpriced'), d('nobar', 0.9, 10, bar=False)]
    held = [{'target_date': DAY, 'city_key': 'held', 'ledger': 'fallback', 'slot': 1}]
    assert [x['city_key'] for x in replacement.ledger_extras(rows, held)] == ['c', 'b']
    two = held + [{'target_date': DAY, 'city_key': 'z', 'ledger': 'qualified', 'slot': 2}]
    assert [x['city_key'] for x in replacement.ledger_extras(rows, two)] == ['c']


class Store:
    def __init__(self, held=(), confirmed=(), picks=None):
        self.held, self.confirmed, self.saved, self.settled = list(held), confirmed, [], []
        self.picks = [pick(), pick('tokyo')] if picks is None else picks

    smart = ()

    def one_method_book(self, version):
        return list(self.smart)

    def replacement_book(self, version):
        assert version == replacement.VERSION
        return self.held

    def dated_picks(self, dates):
        assert dates == ['2026-12-28', DAY, '2026-12-30']
        return self.picks

    def band_resolution(self, ids):
        return {b: {'resolution_state': 'confirmed', 'winning_token': 'no-x'} for b in ids if b in self.confirmed}

    def night_quotes(self, ids, since):
        assert since == NOW - dt.timedelta(minutes=90)
        all_ = {'b-busan': q(0.88, 0.92, 0.12), 'b-tokyo': q(0.10, 0.12, 0.9), 'b-london': q(0.78, 0.80, 0.22), 'b-milan': q(0.14, 0.16, 0.86)}
        return {b: all_[b] for b in ids}

    def cities(self):
        return [{'city_key': c, 'status': 'active', 'icao': 'XXXX', 'timezone': 'Europe/London', 'latitude': 1, 'longitude': 1}
                for c in ('busan', 'tokyo', 'london', 'milan')]

    def ad4_calls(self, dates):
        return {(c, DAY): [{'checkpoint_id': 'c-' + c, 'decided_at': '2026-12-28T18:05:00+00:00', 'top_band_id': 'b-' + c,
                            'top_prob': 0.4, 'inputs_ok': True}] for c in ('busan', 'tokyo', 'london', 'milan')}

    def markets(self, dates):
        return [{'market_id': 'm-' + c, 'city_key': c, 'resolution_date': DAY} for c in ('busan', 'tokyo', 'london', 'milan')]

    def market_state(self, dates):
        return {}

    def bands(self, ids):
        return {m: [{'band_id': 'b-' + m[2:], 'band_label': '1°C', 'token_yes': 'yes-' + m[2:], 'token_no': 'no-' + m[2:]}] for m in ids}

    def save_replacement_pick(self, row):
        self.saved.append(row)

    def save_replacement_settlement(self, row):
        self.settled.append(row)


@pytest.fixture
def go(monkeypatch):
    monkeypatch.setattr(run, 'capture', lambda token, band, side, cb, persist: cb(token, persist))

    def inner(store, live=None, dry=False):
        books = {'yes-milan': book(['0.14'], ['0.16']), 'no-milan': book(['0.84'], ['0.86']),
                 'yes-london': book(['0.78'], ['0.80']), 'no-london': book(['0.20'], ['0.22']), **(live or {})}

        def cb(token, persist):
            assert persist is not dry
            return books[token]
        return run.cmd_replace(store, argparse.Namespace(at=None, dry_run=dry), capture_book=cb, budget=budget_order, clock=lambda: NOW)
    return inner


def test_a_fallen_pick_gets_one_replacement_and_keeps_its_own_record(go):
    store = Store()
    before = [dict(p) for p in store.picks]
    out = go(store)
    assert out['fallen'] == 1 and store.saved == out['picks'] and store.picks == before
    made = store.saved[0]
    assert (made['for_city'], made['for_side'], made['for_chance']) == ('busan', 'NO', 0.1)
    assert (made['city_key'], made['side'], made['token_id'], made['checkpoint_id']) == ('milan', 'NO', 'no-milan', 'c-milan')
    # the likeliest city's live price ran away: the next is taken, and the record says why
    second = Store()
    go(second, {'yes-milan': book(['0.30'], ['0.32']), 'no-milan': book(['0.68'], ['0.70'])})
    assert second.saved[0]['city_key'] == 'london' and second.saved[0]['detail']['tried_first'] == {'milan': 'live: NO not 75% likely at 90c or less'}
    # the likeliest city would oppose a SmartPicks pick: the next is taken (Hassan, 31 Dec)
    third = Store()
    third.smart = [{'city_key': 'milan', 'target_date': DAY, 'band_id': 'b-milan', 'side': 'YES'}]
    go(third)
    assert third.saved[0]['city_key'] == 'london'
    dry = Store()
    assert go(dry, dry=True)['picks'] and not dry.saved


def test_nothing_is_forced_and_a_decided_pick_is_left_alone(go):
    store = Store()
    out = go(store, {k: 'book capture failed: x' for k in ('yes-milan', 'yes-london')})
    assert not store.saved and set(out['none']['busan 2026-12-29']) == {'milan', 'london'}
    assert go(Store(confirmed={'b-busan'}))['fallen'] == 0
    assert go(Store(picks=[]))['fallen'] == 0


def test_a_second_run_adds_nothing_and_settles_from_the_winning_token(go):
    held = [{'pick_id': 'r1', 'target_date': DAY, 'for_city': 'busan', 'for_side': 'NO', 'for_band_id': 'b-busan', 'city_key': 'milan',
             'band_id': 'b-milan', 'token_id': 'no-x', 'shares': '5.7', 'cost': '4.95', 'state': 'open'}]
    store = Store(held, confirmed={'b-milan'})
    out = go(store)
    assert not store.saved and out['fallen'] == 0
    assert [(r['pick_id'], r['payout_per_share'], r['pnl']) for r in store.settled] == [('r1', 1, '0.75')]
