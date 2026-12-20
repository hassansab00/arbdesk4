"""All-City NO Price Filter port: the handoff's acceptance checks 2-4 on synthetic receipts, and check 1
(Istanbul, 19 Dec) on the private archive's real receipts when that archive is mounted."""
import ast
import datetime as dt
import json
import os
import pathlib
from decimal import Decimal

import pytest

from all_city_no import evaluate, policy

UTC = dt.timezone.utc
FREEZE = dt.datetime(2026, 12, 18, 15, 37, 35, 430058, tzinfo=UTC)   # 18:37:35 Istanbul
ISTANBUL_ASKS = [('0.99', '50.56'), ('0.47', '5'), ('0.45', '40'), ('0.44', '4.39')]


def iso(t):
    return t.isoformat()


def call(city='istanbul', frozen=FREEZE, zone='Europe/Istanbul', target='2026-12-19', call_id=None, **ident):
    base = {'unit': 'C', 'station': 'LTFM', 'timezone': zone, 'token_yes': f'{city}-yes', 'token_no': f'{city}-no',
            'condition_id': f'0x{city}', 'market_id': f'm-{city}', 'predicted_band_id': f'b-{city}',
            'predicted_band_label': '14°C'}
    base.update(ident)
    return {'call_id': call_id or f'call-{city}', 'city_key': city, 'checkpoint': 'd1_eve', 'target_date': target,
            'frozen_at': iso(frozen), 'eligibility': 'eligible', 'identity': base}


def book(c, side, received, observed=None, asks=ISTANBUL_ASKS, snapshot=None, **over):
    ident = c['identity']
    token = ident['token_yes'] if side == 'YES' else ident['token_no']
    meta = {'active': True, 'closed': False, 'acceptingOrders': True, 'conditionId': ident['condition_id'],
            'feesEnabled': True, 'feeSchedule': {'rate': 0.01, 'exponent': 1, 'takerOnly': True}}
    meta.update(over.pop('meta', {}))
    raw = {'asks': [{'price': p, 'size': s} for p, s in asks], 'bids': [], 'asset_id': token,
           'market': ident['condition_id'], 'tick_size': '0.01', 'min_order_size': '5'}
    b = {'snapshot_id': snapshot or f'{c["call_id"]}-{side}', 'token_id': token, 'quote_kind': 'direct',
         'tradeable': True, 'observed_at': iso(observed or received - dt.timedelta(seconds=1.5)),
         'received_at': iso(received), 'fee_rate': '0.01', 'tick_size': '0.01', 'share_step': '0.01',
         'min_order_size': '5', 'min_order_size_unit': 'shares', 'fee_formula': 'shares*rate*p*(1-p)',
         'fee_rounding': 'half_up_5dp', 'raw_book': raw, 'market_metadata': meta}
    b.update(over)
    return b


def quote(c, side, received, requested=None, **over):
    q = {'call_id': c['call_id'], 'side': side, 'quote_kind': 'direct', 'status': 'captured',
         'attempt_id': f'{c["call_id"]}-{side}-q', 'snapshot_id': f'{c["call_id"]}-{side}',
         'requested_at': iso(requested or received - dt.timedelta(seconds=0.6)), 'received_at': iso(received)}
    q.update(over)
    return q


def pair(c, yes_s=34.0, no_s=34.6, no_asks=ISTANBUL_ASKS, yes_over=None, no_over=None, quote_over=None):
    f = evaluate._at(c['frozen_at'])
    y, n = f + dt.timedelta(seconds=yes_s), f + dt.timedelta(seconds=no_s)
    quotes = [quote(c, 'YES', y), quote(c, 'NO', n, **(quote_over or {}))]
    books = {b['snapshot_id']: b for b in (book(c, 'YES', y, **(yes_over or {})),
                                           book(c, 'NO', n, asks=no_asks, **(no_over or {})))}
    return quotes, books


def run(c, **kw):
    quotes, books = pair(c, **kw)
    return evaluate.evaluate_call(c, quotes, books)


# --------------------------------------------------------------------------- the fixed prior
def test_the_registry_is_the_handoffs_and_its_pooled_rate_is_the_pinned_constant():
    assert len(policy.PRIORS) == 47 and policy.EXCLUDED == {'seoul'}
    hits = sum(h for h, _ in policy.PRIORS.values())
    eligible = sum(e for _, e in policy.PRIORS.values())
    assert (hits, eligible) == (946, 2424)
    assert Decimal(eligible - hits) / Decimal(eligible) == pytest.approx(policy.POOLED_NO_RATE, abs=Decimal('1e-16'))
    assert all(e >= 25 for _, e in policy.PRIORS.values())


def test_p_no_matches_the_handoffs_figures():
    assert evaluate.p_no('tokyo') == pytest.approx(Decimal('0.683260'), abs=Decimal('5e-7'))   # Tokyo, 20 Dec
    assert evaluate.p_no('istanbul') == (Decimal(35) + 20 * policy.POOLED_NO_RATE) / Decimal(73)


# --------------------------------------------------------------------------- sizing (check 2)
def test_istanbul_sizes_to_11_14_shares_for_4_99663_all_in():
    c = call()
    out = run(c)
    assert out['status'] == 'passing'
    assert (out['shares'], out['all_in'], out['notional'], out['fee']) == (
        Decimal('11.14'), Decimal('4.99663'), Decimal('4.9691'), Decimal('0.02753'))
    assert [(x['price'], x['shares'], x['fee']) for x in out['levels']] == [
        ('0.44', '4.39', '0.01082'), ('0.45', '6.75', '0.01671')]          # fee rounded per level
    assert out['start_ask'] == Decimal('0.44')
    assert out['edge'] == evaluate.p_no('istanbul') - Decimal('4.99663') / Decimal('11.14')
    assert evaluate.settle(out, 1, True)['pnl'] == Decimal('6.14337')     # 19 Dec settled at 15 C: NO won


def test_the_fourth_ask_is_never_used_and_thin_depth_is_rejected_not_shrunk():
    thin = [('0.40', '3'), ('0.41', '3'), ('0.42', '3'), ('0.43', '500')]   # $5 needs the fourth ask
    out = run(call(), no_asks=thin)
    assert out['status'] == 'rejected' and 'outside 4.97-5.00' in out['reason']


def test_the_4_97_boundary_is_inclusive():
    # 11.3 shares at 0.44 = 4.972 notional + fee 0.02784 -> 4.99984; 0.44 x 11.29 ... below 4.97 rejects
    exact = [('0.497', '10')]  # 10 shares at 0.497 are off the 0.01 tick: rejected as a malformed level
    assert run(call(), no_asks=exact)['status'] == 'rejected'
    ok = run(call(), no_asks=[('0.44', '11.3')])
    assert ok['status'] == 'passing' and Decimal('4.97') <= ok['all_in'] <= Decimal('5.00')
    short = run(call(), no_asks=[('0.44', '11.2')])                    # 4.928 + fee: under 4.97
    assert short['status'] == 'rejected' and '4.97' in short['reason']


def test_the_venue_minimum_in_shares_holds():
    c = call()
    quotes, books = pair(c, no_asks=[('0.44', '100')])
    no = books[f'{c["call_id"]}-NO']
    no['min_order_size'] = '20'                         # 20 shares at 44c cost $8.80: over $5, no valid size
    no['raw_book']['min_order_size'] = '20'
    out = evaluate.evaluate_call(c, quotes, books)
    assert out['status'] == 'rejected' and 'allocation_below_venue_minimum' in out['reason'], out['reason']


def test_missing_fee_metadata_is_rejected_not_assumed_zero():
    out = run(call(), no_over={'meta': {'feeSchedule': None, 'feesEnabled': None}})
    assert out['status'] == 'rejected' and 'fee' in out['reason']
    out = run(call(), no_over={'fee_rate': '0'})
    assert out['status'] == 'rejected' and 'fee_rate' in out['reason']


# --------------------------------------------------------------------------- receipts (check 2)
@pytest.mark.parametrize('kw,why', [
    ({'no_s': 120.001}, 'after the freeze, over 120'),
    ({'quote_over': {'requested_at': iso(FREEZE - dt.timedelta(seconds=1))}}, 'requested before the freeze'),
    ({'no_over': {'observed_at': iso(FREEZE - dt.timedelta(seconds=100))}}, 'old at receipt, over 120'),
    ({'no_over': {'token_id': 'someone-else'}}, 'another token'),
    ({'no_over': {'meta': {'closed': True}}}, 'closed'),
    ({'no_over': {'tradeable': False}}, 'not tradeable'),
    ({'quote_over': {'quote_kind': 'derived'}}, 'not a captured direct'),
])
def test_a_bad_receipt_is_rejected(kw, why):
    out = run(call(), **kw)
    assert out['status'] == 'rejected' and why in out['reason'], out['reason']


def test_exactly_120_seconds_is_accepted():
    assert run(call(), yes_s=119.0, no_s=120.0)['status'] == 'passing'


def test_a_missing_yes_quote_rejects_even_with_a_good_no():
    c = call()
    quotes, books = pair(c)
    out = evaluate.evaluate_call(c, [q for q in quotes if q['side'] == 'NO'], books)
    assert out['status'] == 'rejected' and out['reason'] == 'no YES receipt'


def test_wrong_date_station_and_activation_are_rejected():
    assert 'not the day before' in run(call(target='2026-12-20'))['reason']
    assert 'identity missing station' in run(call(station=''))['reason']
    early = call(frozen=policy.ACTIVATED_AT - dt.timedelta(seconds=1))
    assert run(early)['reason'] == 'frozen before activation'
    assert run(call(frozen=policy.ACTIVATED_AT))['status'] == 'passing'      # activation is inclusive


def test_exactly_six_cents_is_accepted(monkeypatch):
    cost = Decimal('4.99663') / Decimal('11.14')
    monkeypatch.setattr(evaluate, 'p_no', lambda city: cost + Decimal('0.06'))
    assert run(call())['status'] == 'passing'
    monkeypatch.setattr(evaluate, 'p_no', lambda city: cost + Decimal('0.06') - Decimal('1e-12'))
    assert run(call())['status'] == 'below'


def test_seoul_and_unlisted_cities_are_never_selected():
    assert 'excluded' in run(call('seoul', zone='Asia/Seoul', frozen=dt.datetime(2026, 12, 18, 9, 37, tzinfo=UTC)))['reason']
    assert 'registry' in run(call('gotham'))['reason']


# --------------------------------------------------------------------------- ordering (check 3)
def _cohort(*specs):
    calls, quotes, books = [], [], {}
    for city, zone, frozen, no_s, asks in specs:
        c = call(city, frozen=frozen, zone=zone)
        q, b = pair(c, yes_s=no_s - 0.5, no_s=no_s, no_asks=asks)
        calls.append(c)
        quotes += q
        books.update(b)
    return calls, quotes, books


def test_the_earliest_completed_pair_wins_over_a_later_higher_edge():
    rich = [('0.30', '100')]                                # a far bigger edge, 3.6 s later
    calls, quotes, books = _cohort(('istanbul', 'Europe/Istanbul', FREEZE, 34.6, ISTANBUL_ASKS),
                                   ('moscow', 'Europe/Moscow', FREEZE, 38.2, rich))
    d = evaluate.decide('2026-12-19', calls, quotes, books)
    assert d['entry']['city_key'] == 'istanbul' and d['passing'] == 2
    assert d['candidates'][1]['edge'] > d['candidates'][0]['edge']


def test_ties_break_on_city_then_call_id_stably():
    calls, quotes, books = _cohort(('moscow', 'Europe/Moscow', FREEZE, 34.6, ISTANBUL_ASKS),
                                   ('istanbul', 'Europe/Istanbul', FREEZE, 34.6, ISTANBUL_ASKS))
    for order in (calls, list(reversed(calls))):
        assert evaluate.decide('2026-12-19', order, quotes, books)['entry']['city_key'] == 'istanbul'


def test_a_later_call_never_replaces_the_first_even_with_a_better_quote():
    first = call(call_id='first')
    later = call(call_id='later', frozen=FREEZE + dt.timedelta(minutes=30))
    q1, b1 = pair(first, no_asks=[('0.70', '100')])          # the first call's NO is too dear
    q2, b2 = pair(later)                                    # the later one would pass
    d = evaluate.decide('2026-12-19', [later, first], q1 + q2, {**b1, **b2})
    assert d['entry'] is None and d['candidates'][0]['call_id'] == 'first'
    assert d['reason'].startswith('no qualifier')


def test_a_later_receipt_for_the_same_call_is_not_used():
    c = call()
    quotes, books = pair(c, no_asks=[('0.70', '100')])
    f = evaluate._at(c['frozen_at'])
    late_q = quote(c, 'NO', f + dt.timedelta(seconds=60), attempt_id='late', snapshot_id='late')
    late_b = book(c, 'NO', f + dt.timedelta(seconds=60), snapshot='late')
    out = evaluate.evaluate_call(c, quotes + [late_q], {**books, 'late': late_b})
    assert out['no_quote'] == f'{c["call_id"]}-NO-q' and out['status'] == 'below'


@pytest.mark.parametrize('city,zone,frozen,target', [
    ('wellington', 'Pacific/Auckland', dt.datetime(2026, 12, 18, 5, 37, tzinfo=UTC), '2026-12-19'),   # NZDT, +13
    ('los_angeles', 'America/Los_Angeles', dt.datetime(2026, 12, 19, 2, 37, tzinfo=UTC), '2026-12-19'),  # over UTC midnight
    ('nyc', 'America/New_York', dt.datetime(2026, 3, 7, 23, 37, tzinfo=UTC), '2026-03-08'),          # the DST night
    ('london', 'Europe/London', dt.datetime(2026, 3, 28, 18, 37, tzinfo=UTC), '2026-03-29'),         # BST starts
])
def test_freeze_clocks_are_station_local_across_the_date_line_and_dst(city, zone, frozen, target, monkeypatch):
    monkeypatch.setattr(policy, 'ACTIVATED_AT', dt.datetime(2026, 1, 1, tzinfo=UTC))
    out = run(call(city, zone=zone, frozen=frozen, target=target))
    assert out['status'] in ('passing', 'below'), out['reason']
    assert evaluate._at(out['local_freeze']).hour == 18


# --------------------------------------------------------------------------- cash (check 4)
def test_cash_never_borrows_against_an_open_or_later_payout_and_credits_once():
    e1 = {'entry_id': 'e1', 'all_in': '4.99663', 'entered_at': '2026-12-18T15:38:10Z'}
    pay = {'entry_id': 'e1', 'payout': '11.14', 'verified_at': '2026-12-19T22:00:00Z'}
    before = evaluate.cash_available([e1], [pay], '2026-12-19T09:37:46Z')     # Tokyo's entry, before 19 Dec settled
    assert before == Decimal('30.00') - Decimal('4.99663')
    after = evaluate.cash_available([e1], [pay, dict(pay), dict(pay, verified_at='2026-12-20T01:00:00Z')],
                                    '2026-12-20T09:00:00Z')
    assert after == Decimal('30.00') - Decimal('4.99663') + Decimal('11.14')   # one credit, replays ignored


def test_no_qualifier_when_cash_cannot_cover_the_first_qualifier():
    c = call()
    quotes, books = pair(c)
    entries = [{'entry_id': f'e{i}', 'all_in': '5.00', 'entered_at': '2026-12-10T00:00:00Z'} for i in range(6)]
    d = evaluate.decide('2026-12-19', [c], quotes, books, entries=entries)
    assert d['entry'] is None and 'available' in d['reason']


def test_unverified_or_disputed_payouts_do_not_settle():
    entry = {'shares': Decimal('11.14'), 'all_in': Decimal('4.99663')}
    assert evaluate.settle(entry, 1, False)['state'] == 'pending'
    assert evaluate.settle(entry, Decimal('0.5'), True)['state'] == 'blocked'
    assert evaluate.settle(entry, 0, True)['pnl'] == Decimal('-4.99663')


def test_the_port_cannot_reach_an_order_route():
    """Paper only: nothing in the package imports an order, signing or execution module."""
    allowed = {'datetime', 'decimal', 'zoneinfo', 'original_side_finance', 'all_city_no', '.'}
    root = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'all_city_no'
    for path in root.glob('*.py'):
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module or '.'] if isinstance(node, ast.ImportFrom) else [])
            for name in names:
                assert name.split('.')[0] in allowed or node.level, f'{path.name} imports {name}'
    import original_side_finance as f
    assert 'budget_order' in dir(f)      # the sizing adapter only; it simulates, it does not submit


# --------------------------------------------------------------------------- parity (check 1)
ARCHIVE = os.environ.get('AD4_ARCHIVE_ROOT') or str(pathlib.Path(__file__).resolve().parents[2] / 'arbdesk4-archive-001')


@pytest.mark.skipif(not pathlib.Path(ARCHIVE, 'data', 'mirror', 'original_side_evidence').is_dir(),
                    reason='the private archive is not mounted')
def test_istanbul_19_dec_parity_from_the_archived_receipts():
    import all_city_no_replay as replay
    d = replay.decide_from_archive(ARCHIVE, '2026-12-19')
    e = d['entry']
    assert e['city_key'] == 'istanbul' and e['bucket'] == '14°C'
    assert e['local_freeze'].startswith('2026-12-18T18:37:35')
    assert (e['start_ask'], e['shares'], e['all_in']) == (Decimal('0.44'), Decimal('11.14'), Decimal('4.99663'))
    assert d['ordering'][1][1] == 'moscow' and Decimal(d['ordering'][1][3]) > e['edge']   # bigger edge, later
    assert d['reject_breakdown'].get('frozen before activation') == 16
