"""FreezeLedger's night pick (freeze-ledger-night-v1): which city it takes, what it may pay, and when."""
import argparse
import datetime as dt
from decimal import Decimal

import pytest

import freeze_ledger_run as run
from freeze_ledger import night
from original_side_finance import budget_order

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 24, 20, 37, tzinfo=UTC)
SEEN = dt.datetime(2026, 12, 24, 20, 26, tzinfo=UTC)


def city(name, fav_ask=0.70, *, call='mid', quotes=None, closed=False, seen=SEEN, other=(0.20, 0.24)):
    ids = [f'{name}-{k}' for k in ('low', 'mid', 'high')]
    q = {ids[0]: {'best_bid': other[0], 'best_ask': other[1], 'observed_at': seen},
         ids[1]: {'best_bid': fav_ask - 0.04, 'best_ask': fav_ask, 'observed_at': seen},
         ids[2]: {'best_bid': None, 'best_ask': 0.01, 'observed_at': seen}}
    return {'city_key': name, 'station': 'XXXX', 'market_id': 'm-' + name, 'closed': closed, 'band_ids': ids,
            'quotes': q if quotes is None else quotes, 'labels': {i: i for i in ids}, 'tokens': {i: 't-' + i for i in ids},
            'call': call and {'checkpoint_id': 'c-' + name, 'decided_at': '2026-12-24T18:05:00+00:00',
                              'top_band_id': f'{name}-{call}', 'top_prob': 0.4, 'inputs_ok': True}}


def book(asks, at=NOW):
    seen = at - dt.timedelta(seconds=5)
    return {'token_id': 't', 'observed_at': seen.isoformat(), 'received_at': seen.isoformat(), 'bids': [],
            'asks': [{'price': p, 'size': s} for p, s in asks], 'tick_size': '0.01', 'share_step': '0.01',
            'min_order_size': '5', 'min_order_size_unit': 'shares', 'fee_rate': '0.05', 'tradeable': True,
            'quote_kind': 'direct', 'snapshot_id': 's1'}


def test_the_market_favourite_we_agree_with_at_75c_or_less():
    ranked, passed = night.rank([
        city('london', 0.70), city('paris', 0.74), city('milan', 0.80), city('tokyo', 0.72, call='low'),
        city('dallas', call=None), city('wellington', 0.75), city('madrid', closed=True)], NOW)
    assert [c['city_key'] for c in ranked] == ['paris', 'london']
    assert passed == {'milan': 'YES ask over 75c', 'tokyo': 'our bucket is not the market favourite',
                      'dallas': 'no usable d1_eve call saved yet', 'wellington': 'research-only city',
                      'madrid': 'no single open market'}


@pytest.mark.parametrize('break_it', ['missing', 'old', 'future'])
def test_an_incomplete_or_stale_ladder_is_not_compared(break_it):
    c = city('london')
    if break_it == 'missing':
        del c['quotes']['london-high']
    else:
        minutes = 91 if break_it == 'old' else -1
        c['quotes']['london-high']['observed_at'] = NOW - dt.timedelta(minutes=minutes)
    assert night.rank([c], NOW) == ([], {'london': 'ladder not fully quoted in the last 90 minutes'})


def test_the_fill_never_pays_over_75c_and_spends_at_most_5():
    got = night.buy(book([('0.74', '3'), ('0.75', '2.5'), ('0.76', '500')]), budget_order, NOW)
    assert Decimal(got['shares']) == Decimal('5.5') and got['best_ask'] == '0.74'   # the 76c depth is not taken
    assert Decimal(got['cost']) <= 5 and Decimal(got['fee']) > 0
    full = night.buy(book([('0.70', '500')]), budget_order, NOW)
    assert Decimal('4.9') < Decimal(full['cost']) <= 5
    assert night.buy(book([('0.76', '500')]), budget_order, NOW) == 'no live YES ask at or under 75c'
    assert night.buy(book([('0.70', '500')], at=NOW - dt.timedelta(minutes=5)), budget_order, NOW) == 'book_stale_or_future'
    assert night.buy('book capture failed: x', budget_order, NOW) == 'book capture failed: x'


def test_only_from_20_to_22_utc():
    assert night.target_for(NOW) == dt.date(2026, 12, 25)
    assert night.target_for(NOW.replace(hour=19, minute=59)) is None
    assert night.target_for(NOW.replace(hour=22, minute=0)) is None


class Store:
    def __init__(self, book=(), resolutions=None):
        self.book, self.res, self.picks, self.settled = list(book), resolutions or {}, [], []

    smart = ()

    def one_method_book(self, version):
        return list(self.smart)

    def night_book(self, version):
        assert version == night.VERSION
        return self.book

    def band_resolution(self, ids):
        return self.res

    def cities(self):
        return [{'city_key': c, 'status': 'active', 'icao': 'XXXX', 'timezone': 'Europe/London', 'latitude': 1,
                 'longitude': 1} for c in ('london', 'paris')]

    def ad4_calls(self, dates):
        return {(c, dates[0]): [dict(city(c)['call'], decided_at='2026-12-24T19:05:00+00:00', top_band_id=c + '-low'),
                                city(c)['call']] for c in ('london', 'paris')}

    def markets(self, dates):
        return [{'market_id': 'm-' + c, 'city_key': c, 'resolution_date': dates[0]} for c in ('london', 'paris')]

    def market_state(self, dates):
        return {}

    def bands(self, ids):
        return {m: [{'band_id': m[2:] + '-' + k, 'band_label': k, 'token_yes': 't-' + m[2:] + '-' + k}
                    for k in ('low', 'mid', 'high')] for m in ids}

    def night_quotes(self, ids, since):
        assert since == NOW - dt.timedelta(minutes=90)
        return {**city('london', 0.70)['quotes'], **city('paris', 0.74)['quotes']}

    def save_night_pick(self, row):
        self.picks.append(row)

    def save_night_settlement(self, row):
        self.settled.append(row)


def go(store, *, dry=False, live=None, now=NOW):
    asked = []

    def capture_book(order, persist):
        asked.append(order['token_id'])
        assert order['side'] == 'YES' and persist is not dry
        return book((live or {}).get(order['token_id'], [('0.70', '500')]), at=now)
    out = run.cmd_night(store, argparse.Namespace(at=None, dry_run=dry), capture_book=capture_book, budget=budget_order,
                        clock=lambda: now)
    return out, asked


def test_the_runner_takes_the_most_likely_city_from_the_first_calls(monkeypatch):
    # capture() stamps a book with the wall clock; this test's clock is fixed, so the book passes through as made
    monkeypatch.setattr(run, 'capture', lambda token, band, side, cb, persist: cb(
        {'token_id': token, 'band_id': band, 'side': side}, persist=persist))
    store = Store()
    out, asked = go(store)
    assert asked == ['t-paris-mid'] and store.picks == [out['pick']]
    pick = out['pick']
    assert (pick['city_key'], pick['bucket'], pick['token_id'], pick['target_date']) == (
        'paris', 'mid', 't-paris-mid', '2026-12-25')
    assert pick['checkpoint_id'] == 'c-paris' and pick['call_decided_at'] == '2026-12-24T18:05:00+00:00'
    assert pick['detail']['candidates'] == 2 and pick['detail']['compared'] == 2

    # the best city's live price has run away: the next one is taken and the record says why
    second = Store()
    out, asked = go(second, live={'t-paris-mid': [('0.80', '500')]})
    assert asked == ['t-paris-mid', 't-london-mid'] and second.picks[0]['city_key'] == 'london'
    assert second.picks[0]['detail']['tried_first'] == {'paris': 'no live YES ask at or under 75c'}

    # from trade date 1 Jan it never takes a city another pick has, whichever side that pick is on
    monkeypatch.setattr(run.one_side, 'FIRST_TARGET', dt.date(2026, 12, 25))
    third = Store()
    third.dated_picks = lambda dates: [{'city_key': 'paris', 'side': 'NO', 'strategy': 'All-City NO', 'target_date': dates[0]}]
    out, asked = go(third)
    assert asked == ['t-london-mid'] and out['skipped'] == {'paris': 'another pick already has this city'}
    assert third.picks[0]['detail']['not_candidates'] == {'another pick already has this city': 1}

    # it may share a city with SmartPicks, but never bet against it (Hassan, 31 Dec)
    def smart(band, side):
        s = Store()
        s.dated_picks = lambda dates: []
        s.smart = [{'city_key': 'paris', 'target_date': '2026-12-25', 'band_id': band, 'side': side}]
        return s
    for band, side in (('paris-mid', 'NO'), ('paris-low', 'YES')):
        s = smart(band, side)
        out, asked = go(s)
        assert asked == ['t-london-mid'] and s.picks[0]['city_key'] == 'london'
        assert s.picks[0]['detail']['not_candidates'] == {'opposes a SmartPicks pick': 1}
    for band, side in (('paris-mid', 'YES'), ('paris-low', 'NO')):
        s = smart(band, side)
        assert go(s)[1] == ['t-paris-mid'] and s.picks[0]['city_key'] == 'paris'

    dry = Store()
    dry.dated_picks = lambda dates: []
    out, _ = go(dry, dry=True)
    assert out['pick'] and not dry.picks


def test_one_pick_a_night_and_settlement_every_hour():
    held = [{'pick_id': 'p1', 'target_date': '2026-12-25', 'band_id': 'b1', 'token_id': 'yes', 'shares': '6.9',
             'cost': '4.99', 'state': 'open'},
            {'pick_id': 'p2', 'target_date': '2026-12-23', 'band_id': 'b2', 'token_id': 'yes', 'shares': '7',
             'cost': '4.9', 'state': 'open'},
            {'pick_id': 'p3', 'target_date': '2026-12-22', 'band_id': 'b3', 'token_id': 'yes', 'shares': '7',
             'cost': '4.9', 'state': 'open'}]
    store = Store(held, {'b1': {'resolution_state': 'proposed', 'winning_token': 'yes'},
                         'b2': {'resolution_state': 'confirmed', 'winning_token': 'yes'},
                         'b3': {'resolution_state': 'confirmed', 'winning_token': 'no'}})
    out, asked = go(store)
    assert out['reason'] == '2026-12-25 already has its night pick' and not asked and not store.picks
    assert [(r['pick_id'], r['payout_per_share'], r['pnl']) for r in store.settled] == [('p2', 1, '2.1'), ('p3', 0, '-4.9')]
    late, _ = go(Store(), now=NOW.replace(hour=22))
    assert late['reason'] == 'outside 20:00-22:00 UTC'


def test_the_record_counts_only_cities_locked_by_then():
    ranked, passed = night.rank([city('paris', 0.74), city('milan', 0.80), city('dallas', call=None),
                                 city('wellington', 0.75)], NOW)
    bought = night.buy(book([('0.70', '500')]), budget_order, NOW)
    detail = night.row('2026-12-25', ranked[0], bought, ranked, passed, {})['detail']
    assert (detail['compared'], detail['candidates']) == (2, 1)
    assert detail['not_candidates']['no usable d1_eve call saved yet'] == 1


def test_a_city_locked_in_the_last_hour_waits_for_all_city_no():
    from freeze_ledger import one_side
    late = city('buenos_aires')
    late['call']['decided_at'] = '2026-12-24T20:05:00+00:00'
    free, out = one_side.open_to_night([city('london'), late, city('dallas', call=None)], [], NOW)
    assert [c['city_key'] for c in free] == ['london', 'dallas'] and list(out) == ['buenos_aires']
