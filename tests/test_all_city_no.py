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
    # common: the service-role REST helpers (rest, rest_all, insert, upsert, rpc) the store reads and
    # writes the paper ledger with; it holds no order, signing or exchange route.
    # hashlib: the daily card's payload digest (card.py); standard library, no network.
    # market_bar: a fixed formula on the YES ask; it imports only datetime and math (checked below).
    allowed = {'datetime', 'decimal', 'json', 'zoneinfo', 'hashlib', 'original_side_finance', 'all_city_no',
               'common', 'market_bar', '.'}
    bar = ast.parse((pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'market_bar.py').read_text())
    assert {a.name for n in ast.walk(bar) if isinstance(n, ast.Import) for a in n.names} == {'datetime', 'math'}
    assert not [n for n in ast.walk(bar) if isinstance(n, ast.ImportFrom)]
    root = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'all_city_no'
    for path in root.glob('*.py'):
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module or '.'] if isinstance(node, ast.ImportFrom) else [])
            for name in names:
                assert name.split('.')[0] in allowed or getattr(node, 'level', 0), f'{path.name} imports {name}'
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


# --------------------------------------------------------------------------- batch 2: the stored ledger
from all_city_no import ledger  # noqa: E402

ZONES = {c: 'UTC' for c in policy.PRIORS}


def test_a_target_is_due_only_after_the_latest_citys_freeze_lag():
    zones = dict(ZONES, los_angeles='America/Los_Angeles', wellington='Pacific/Auckland')
    # 18:00 PST on 19 Dec is 02:00Z on 20 Dec; + 1 h, 120 s and 15 min
    assert ledger.due_at(dt.date(2026, 12, 20), zones) == dt.datetime(2026, 12, 20, 3, 17, tzinfo=UTC)
    before = dt.datetime(2026, 12, 20, 3, 16, 59, tzinfo=UTC)
    assert ledger.due_dates(before, zones, dt.date(2026, 12, 19)) == []
    assert ledger.due_dates(before + dt.timedelta(seconds=1), zones, dt.date(2026, 12, 19)) == [dt.date(2026, 12, 20)]


def test_due_dates_start_at_the_first_target_and_never_go_behind_a_decision():
    now = dt.datetime(2026, 12, 21, 6, 0, tzinfo=UTC)
    assert ledger.due_dates(now, ZONES, None) == [dt.date(2026, 12, 19), dt.date(2026, 12, 20), dt.date(2026, 12, 21)]
    assert ledger.due_dates(now, ZONES, dt.date(2026, 12, 20)) == [dt.date(2026, 12, 21)]
    with pytest.raises(ValueError, match='no time zone'):
        ledger.due_dates(now, {k: v for k, v in ZONES.items() if k != 'tokyo'}, None)


def _istanbul_decision(**kw):
    c = call()
    quotes, books = pair(c)
    return evaluate.decide('2026-12-19', [c], quotes, books, evidence_complete=False, **kw)


def test_the_decision_row_carries_the_entry_and_its_evidence():
    row = ledger.decision_row(_istanbul_decision(), '2026-12-19T03:36:10Z')
    assert row['strategy_id'] == 'ALL_CITY_NO_PRICE_FILTER_PAPER'
    assert row['record_type'] == 'all_city_no_price_filter_daily'
    assert (row['status'], row['city_key'], row['shares'], row['all_in']) == ('entered', 'istanbul', '11.14', '4.99663')
    assert row['entered_at'] == iso(FREEZE + dt.timedelta(seconds=34.6))      # the quote pair's clock
    assert row['cash_before'] == '30.00' and row['evidence_complete'] is False
    d = row['detail']
    assert d['quotes_are'] == 'historical checkpoint quotes, not live'
    assert d['entry']['no_quote'] == 'call-istanbul-NO-q' and len(d['entry']['levels']) == 2
    assert 'tokyo' in d['missing_cities'] and 'seoul' not in d['missing_cities']
    json.dumps(row)                                                           # every value serialises


def test_a_no_entry_row_has_no_position_fields():
    c = call()
    quotes, books = pair(c, no_asks=[('0.90', '100')])                     # edge far below 6c
    row = ledger.decision_row(evaluate.decide('2026-12-19', [c], quotes, books), 'now')
    assert row['status'] == 'no_entry' and 'shares' not in row and 'call_id' not in row
    assert row['reason'].startswith('no qualifier')


def test_settlement_needs_a_confirmed_winner_that_is_one_of_the_entrys_tokens():
    d = {'decision_id': 'd1', 'band_id': 'b-istanbul', 'token_yes': 'istanbul-yes', 'token_no': 'istanbul-no',
         'shares': '11.14', 'all_in': '4.99663'}
    res = lambda **r: {'b-istanbul': dict({'resolution_state': 'confirmed', 'winning_token': 'istanbul-no',
                                           'confirmed_at': '2026-12-20T06:00:00Z'}, **r)}
    rows, blocked = ledger.settlement_rows([d], res())
    assert rows == [{'decision_id': 'd1', 'outcome': 'won', 'winning_token': 'istanbul-no', 'payout_per_share': 1,
                     'payout': '11.14', 'pnl': '6.14337', 'verified_at': '2026-12-20T06:00:00Z'}] and not blocked
    rows, _ = ledger.settlement_rows([d], res(winning_token='istanbul-yes'))
    assert (rows[0]['outcome'], rows[0]['payout'], rows[0]['pnl']) == ('lost', '0.00', '-4.99663')
    for pending in (res(resolution_state='proposed'), res(winning_token=None), res(confirmed_at=None), {}):
        assert ledger.settlement_rows([d], pending) == ([], [])
    rows, blocked = ledger.settlement_rows([d], res(winning_token='someone-else'))
    assert rows == [] and blocked[0]['reason'] == 'winning token is neither side of the entry'


class FakeStore:
    def __init__(self, inputs, zones=ZONES):
        self._inputs, self._zones = inputs, zones
        self.rows, self.paid, self.saved_settlements = [], [], []

    def zones(self):
        return self._zones

    def inputs(self, target):
        return self._inputs.get(str(target), ([], [], {}, 'read'))

    def decisions(self):
        return [dict(r, decision_id=f'd-{r["target_date"]}') for r in self.rows]

    def settlements(self):
        return self.paid

    def band_resolution(self, ids):
        return {i: {'resolution_state': 'confirmed', 'winning_token': 'istanbul-no',
                    'confirmed_at': '2026-12-20T06:00:00Z'} for i in ids}

    def save_decision(self, row):
        assert all(r['target_date'] != row['target_date'] for r in self.rows), 'one decision per date'
        self.rows.append(row)

    def save_settlements(self, rows):
        self.saved_settlements.extend(rows)


def _runner():
    import importlib
    return importlib.import_module('all_city_no_run')


def test_the_runner_decides_each_date_once_and_a_rerun_writes_nothing():
    c = call()
    quotes, books = pair(c)
    store = FakeStore({'2026-12-19': ([c], quotes, books, 'read')})
    now = dt.datetime(2026, 12, 19, 4, 0, tzinfo=UTC)
    out = _runner().run_decide(store, now, dry_run=False)
    assert [(o['target_date'], o['status'], o['written']) for o in out] == [('2026-12-19', 'entered', True)]
    assert _runner().run_decide(store, now, dry_run=False) == [] and len(store.rows) == 1


def test_a_date_with_no_calls_stops_the_run_rather_than_write_an_empty_decision():
    store = FakeStore({})
    out = _runner().run_decide(store, dt.datetime(2026, 12, 21, 6, tzinfo=UTC), dry_run=False)
    assert out == [{'target_date': '2026-12-19', 'written': False,
                    'stopped': 'no d1_eve call in the database for this date; later dates wait'}]
    assert store.rows == []


def test_a_dry_run_writes_nothing():
    c = call()
    quotes, books = pair(c)
    store = FakeStore({'2026-12-19': ([c], quotes, books, 'read')})
    out = _runner().run_decide(store, dt.datetime(2026, 12, 19, 4, tzinfo=UTC), dry_run=True)
    assert out[0]['written'] is False and store.rows == []


def test_settlement_writes_stay_off_until_switched_on():
    c = call()
    quotes, books = pair(c)
    store = FakeStore({'2026-12-19': ([c], quotes, books, 'read')})
    _runner().run_decide(store, dt.datetime(2026, 12, 19, 4, tzinfo=UTC), dry_run=False)
    off = _runner().run_settle(store, dry_run=False, writes_on=False)
    assert off['settlement_writes'].startswith('off') and len(off['would_write']) == 1
    assert store.saved_settlements == []
    on = _runner().run_settle(store, dry_run=False, writes_on=True)
    assert len(on['written']) == 1 and store.saved_settlements[0]['pnl'] == '6.14337'


def test_the_runner_reaches_no_order_route_either():
    root = pathlib.Path(__file__).resolve().parents[1] / 'scripts'
    for path in [root / 'all_city_no_run.py', *sorted((root / 'all_city_no').glob('*.py'))]:
        names = set()
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                names |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                names.add(node.module or '')
        assert not any(w in n for n in names for w in ('order', 'exchange', 'clob', 'sign', 'execution')), (path, names)


def _three_dates():
    inputs = {}
    for day in ('2026-12-19', '2026-12-20', '2026-12-21'):
        target = dt.date.fromisoformat(day)
        frozen = dt.datetime.combine(target - dt.timedelta(days=1), dt.time(15, 37, 35), tzinfo=UTC)
        c = call(frozen=frozen, target=day, call_id=f'call-{day}')
        quotes, books = pair(c)
        inputs[day] = ([c], quotes, books, 'read')
    return inputs


def test_a_dry_run_over_several_dates_carries_its_entries_forward():
    """Codex on #610: each date's cash in a dry run is what a writing run would see."""
    store = FakeStore(_three_dates())
    out = _runner().run_decide(store, dt.datetime(2026, 12, 21, 19, tzinfo=UTC), dry_run=True)
    assert [o['cash_before'] for o in out] == ['30.00', '25.00337', '20.00674'] and store.rows == []


def test_with_settlement_writes_on_a_payout_is_recorded_before_the_next_date_is_decided():
    """Codex on #610: a catch-up run settles confirmed entries before each later date, so a payout verified
    before that date's quote time counts in its cash; a decision cannot be corrected afterwards."""
    class SettlingStore(FakeStore):
        def band_resolution(self, ids):        # 19 Dec's NO won, confirmed before 20 Dec's quote pair
            return {i: {'resolution_state': 'confirmed', 'winning_token': 'istanbul-no',
                        'confirmed_at': '2026-12-19T12:00:00Z'} for i in ids}

        def save_settlements(self, rows):
            super().save_settlements(rows)
            self.paid.extend({'decision_id': r['decision_id'], 'payout': r['payout'],
                              'verified_at': r['verified_at']} for r in rows)

        def settlements(self):
            return [dict(p) for p in {p['decision_id']: p for p in self.paid}.values()]

    store = SettlingStore(_three_dates())
    out = _runner().run_decide(store, dt.datetime(2026, 12, 21, 19, tzinfo=UTC), dry_run=False, writes_on=True)
    # 20 Dec: 30 - 4.99663 + 11.14 (paid at 12:00Z on 19 Dec, before 20 Dec's 15:38Z quotes)
    assert [o['cash_before'] for o in out] == ['30.00', '36.14337', '42.28674']
    off = SettlingStore(_three_dates())
    out = _runner().run_decide(off, dt.datetime(2026, 12, 21, 19, tzinfo=UTC), dry_run=False, writes_on=False)
    assert [o['cash_before'] for o in out] == ['30.00', '25.00337', '20.00674'] and off.saved_settlements == []


# ---------------------------------------------------------------------------
# The 08:00 Beirut card (in the app only)
# ---------------------------------------------------------------------------
def _book_row(date, **kw):
    row = {'decision_id': f'd-{date}', 'target_date': date, 'status': 'entered', 'reason': 'first qualifier',
           'evidence_complete': True, 'city_key': 'istanbul', 'bucket': '14°C', 'shares': '11.14',
           'all_in': '4.99663', 'p_no': '0.6465', 'edge': '0.1979', 'entered_at': f'{date}T15:38:10+00:00',
           'cash_before': '30.00', 'decided_at': f'{date}T22:36:00+00:00', 'state': 'open', 'payout': None,
           'pnl': None, 'verified_at': None,
           'detail': {'calls': 47, 'passing': 16, 'reject_breakdown': {'below edge': 31}, 'missing_cities': [],
                      'entry': {'start_ask': '0.44', 'local_freeze': '2026-12-18T18:37:00+03:00',
                                'zone': 'Europe/Istanbul', 'station': 'LTFM', 'levels': []}}}
    row.update(kw)
    return row


def test_the_card_is_due_from_08_00_beirut_once_a_day_and_never_for_an_earlier_day():
    from all_city_no import card
    # December: Beirut is UTC+2, so 08:00 Beirut is 06:00Z
    assert card.due(dt.datetime(2026, 12, 22, 5, 59, tzinfo=UTC), []) == ('early', '2026-12-22')
    assert card.due(dt.datetime(2026, 12, 22, 6, 0, tzinfo=UTC), []) == ('due', '2026-12-22')
    assert card.due(dt.datetime(2026, 12, 22, 21, 0, tzinfo=UTC), ['2026-12-22']) == ('written', '2026-12-22')
    # 22:30Z on 22 Dec is 00:30 on 23 Dec in Beirut: before that day's 08:00, so nothing, not a late 22 Dec card
    assert card.due(dt.datetime(2026, 12, 22, 22, 30, tzinfo=UTC), []) == ('early', '2026-12-23')
    # summer: Beirut is UTC+3, so 08:00 Beirut is 05:00Z
    assert card.due(dt.datetime(2027, 7, 1, 4, 59, tzinfo=UTC), []) == ('early', '2027-07-01')
    assert card.due(dt.datetime(2027, 7, 1, 5, 0, tzinfo=UTC), []) == ('due', '2027-07-01')
    # no card before the day writes went on
    assert card.due(dt.datetime(2026, 12, 20, 7, 0, tzinfo=UTC), [])[0] == 'early'


def test_the_card_is_built_from_the_stored_decision_with_settlements_since_the_last_card():
    from all_city_no import card
    now = dt.datetime(2026, 12, 21, 6, 36, tzinfo=UTC)
    book = [_book_row('2026-12-19', state='won', payout='11.14', pnl='6.14337',
                      verified_at='2026-12-21T05:00:00+00:00'),
            _book_row('2026-12-20', city_key='tokyo', shares='10.15', all_in='4.99886', state='won',
                      payout='10.15', pnl='5.15114', verified_at='2026-12-20T05:00:00+00:00'),
            _book_row('2026-12-21', city_key='busan', shares='8.03', all_in='4.99752')]
    assert card.build('2026-12-22', book, now) is None, 'no decision, no card'
    since = dt.datetime(2026, 12, 20, 6, 0, tzinfo=UTC)    # the 20 Dec card's build time
    row = card.build('2026-12-21', book, now, since=since)
    p = row['payload']
    assert row['report_date'] == row['target_date'] == '2026-12-21' and row['decision_id'] == 'd-2026-12-21'
    d = p['decision']
    assert (d['city_key'], d['side'], d['shares'], d['all_in']) == ('busan', 'NO', '8.03', '4.99752')
    assert d['payout_if_win'] == '8.03' and d['profit_if_win'] == '3.03248' and d['loss_if_lose'] == '-4.99752'
    assert d['cost_per_share'] == '0.622356'
    assert d['local_freeze'] and d['city_zone'] == 'Europe/Istanbul' and d['start_ask'] == '0.44'
    assert d['reject_breakdown'] == {'below edge': 31}
    assert p['quotes_are'] == 'historical checkpoint quotes, not live' and p['paper_only'] is True
    # since the 20 Dec card (06:00Z): 19 Dec's payout at 05:00Z on 21 Dec counts, Tokyo's at 05:00Z on 20 Dec does not
    assert [(s['target_date'], s['pnl']) for s in p['settled_since_last_card']] == [('2026-12-19', '6.14337')]
    b = p['balance']
    assert (b['realized'], b['open_cost'], b['available']) == ('11.29451', '4.99752', '36.29699')
    assert (b['entries'], b['won'], b['lost'], b['open']) == (3, 2, 0, 1)
    again = card.build('2026-12-21', book, now, since=since)
    assert again['payload_sha256'] == row['payload_sha256'], 'the same inputs build the same card'


def test_a_no_entry_day_gets_a_card_with_its_reason():
    from all_city_no import card
    row = card.build('2026-12-22', [_book_row('2026-12-22', status='no_entry', reason='no city reached 6c',
                                              city_key=None, shares=None, all_in=None, p_no=None, edge=None,
                                              entered_at=None, state=None, detail={'calls': 47, 'passing': 0})],
                     dt.datetime(2026, 12, 22, 6, 36, tzinfo=UTC))
    d = row['payload']['decision']
    assert d['status'] == 'no_entry' and d['reason'] == 'no city reached 6c' and d['side'] is None
    assert d['shares'] is None and d['profit_if_win'] is None and d['cost_per_share'] is None


class CardStore:
    def __init__(self, book):
        self._book, self.saved = book, []

    def cards(self):
        return [{'report_date': c['report_date'], 'built_at': c['payload']['built_at']} for c in self.saved]

    def book(self):
        return self._book

    def save_card(self, row):
        self.saved.append(row)


def test_the_runner_writes_the_card_once_waits_without_a_decision_and_a_dry_run_writes_nothing():
    run = _runner().run_card
    store = CardStore([_book_row('2026-12-21')])
    assert run(store, dt.datetime(2026, 12, 21, 5, 36, tzinfo=UTC), False)['state'] == 'early'
    dry = run(store, dt.datetime(2026, 12, 21, 6, 36, tzinfo=UTC), True)
    assert dry['state'] == 'would_write' and store.saved == []
    out = run(store, dt.datetime(2026, 12, 21, 6, 36, tzinfo=UTC), False)
    assert out['state'] == 'written' and out['city_key'] == 'istanbul' and len(store.saved) == 1
    assert run(store, dt.datetime(2026, 12, 21, 7, 36, tzinfo=UTC), False)['state'] == 'written'
    assert len(store.saved) == 1, 'a rerun writes nothing'
    waiting = run(CardStore([]), dt.datetime(2026, 12, 22, 6, 36, tzinfo=UTC), False)
    assert waiting['state'].startswith('waiting')


def test_each_settlement_is_on_exactly_one_card_even_when_a_card_is_late_or_a_day_is_skipped():
    """Codex on #616: a window starting at the nominal 08:00 listed a settlement verified between 08:00 and
    the previous card's actual build twice, and a skipped day lost settlements. The window now starts at
    the previous stored card's build time."""
    from all_city_no import card
    run = _runner().run_card
    book = [_book_row(f'2026-12-{d}') for d in (21, 22, 23, 24)]
    store = CardStore(book)
    # 21 Dec's card is built at 06:36Z; a settlement verified at 06:20Z on 21 Dec is on that card only
    book[0].update(state='won', payout='11.14', pnl='6.14337', verified_at='2026-12-21T06:20:00+00:00')
    run(store, dt.datetime(2026, 12, 21, 6, 36, tzinfo=UTC), False)
    # a settlement verified at 06:50Z on 21 Dec, after that card was built, is on the next one
    book[1].update(state='lost', payout='0', pnl='-4.99663', verified_at='2026-12-21T06:50:00+00:00')
    run(store, dt.datetime(2026, 12, 22, 6, 36, tzinfo=UTC), False)
    # 23 Dec's card is skipped (no run that day); a settlement verified on 23 Dec still reaches 24 Dec's card
    book[2].update(state='won', payout='11.14', pnl='6.14337', verified_at='2026-12-23T12:00:00+00:00')
    run(store, dt.datetime(2026, 12, 24, 6, 36, tzinfo=UTC), False)
    listed = {c['report_date']: [x['target_date'] for x in c['payload']['settled_since_last_card']] for c in store.saved}
    assert listed == {'2026-12-21': ['2026-12-21'], '2026-12-22': ['2026-12-22'], '2026-12-24': ['2026-12-23']}
    assert card.previous_cutoff(store.cards(), '2026-12-21') is None, 'the first card lists every settlement'



# --------------------------------------------------------------------------- main, secondary, tertiary picks
def _cities(*spec):
    calls, quotes, books = [], [], {}
    for city, seconds in spec:
        c = call(city=city, frozen=FREEZE + dt.timedelta(seconds=seconds), target='2026-12-23')
        c['frozen_at'] = iso(FREEZE.replace(day=22) + dt.timedelta(seconds=seconds))
        q, b = pair(c)
        calls.append(c)
        quotes += q
        books.update(b)
    return calls, quotes, books


def test_picks_are_the_first_three_qualifiers_in_clock_order_and_the_first_is_the_decision():
    from all_city_no import picks
    calls, quotes, books = _cities(('tokyo', 30), ('istanbul', 0), ('helsinki', 45), ('miami', 60), ('london', 15))
    out = picks.new_picks('2026-12-23', calls, quotes, books, [])
    passing = [c for c in evaluate.candidates_for(evaluate.first_calls(calls, '2026-12-23'), quotes, books)
               if c['status'] == 'passing']
    expected = [c['city_key'] for c in sorted(passing, key=evaluate.order_key)][:3]
    assert len(expected) == 3 and [(r['rank'], r['city_key']) for r in out] == list(zip((1, 2, 3), expected))
    assert evaluate.decide('2026-12-23', calls, quotes, books)['entry']['city_key'] == expected[0]


def test_a_recorded_pick_is_kept_and_only_the_free_places_are_filled():
    from all_city_no import picks
    calls, quotes, books = _cities(('istanbul', 0), ('london', 15), ('tokyo', 30), ('helsinki', 45))
    first = picks.new_picks('2026-12-23', calls[:1], quotes, books, [])
    more = picks.new_picks('2026-12-23', calls, quotes, books, first)
    assert [r['rank'] for r in first + more] == [1, 2, 3]
    assert len({r['city_key'] for r in first + more}) == 3
    assert picks.new_picks('2026-12-23', calls, quotes, books, first + more) == []


def test_from_27_dec_the_second_and_third_picks_clear_the_market_bar_and_the_main_pick_is_unchanged(monkeypatch):
    import market_bar
    from all_city_no import picks
    monkeypatch.setattr(market_bar, 'FIRST_TARGET', dt.date(2026, 12, 23))
    calls, quotes, books = _cities(('istanbul', 0), ('london', 15), ('tokyo', 30), ('helsinki', 45), ('miami', 60))
    main = evaluate.decide('2026-12-23', calls, quotes, books)['entry']

    def price(city, yes, no):
        for side, ask in (('YES', yes), ('NO', no)):
            books[f'call-{city}-{side}']['raw_book']['asks'] = [{'price': ask, 'size': '500'}]
    price('london', '0.40', '0.61')                 # passes the old check, 62% likely: no longer taken
    price('tokyo', '0.17', '0.84')
    price('helsinki', '0.05', '0.96')               # likely enough, over 90c
    price('miami', '0.20', '0.81')
    out = picks.new_picks('2026-12-23', calls, quotes, books, [])
    assert [(r['rank'], r['city_key'], r['version']) for r in out] == [
        (1, main['city_key'], policy.VERSION), (2, 'tokyo', 'market-bar-v1'), (3, 'miami', 'market-bar-v1')]
    second = out[1]
    assert float(second['p_no']) == market_bar.chance('NO', '0.17') and Decimal(second['edge']) > 0
    assert Decimal(second['edge']) == Decimal(second['p_no']) - Decimal(second['all_in']) / Decimal(second['shares'])
    assert second['detail']['yes_ask'] == '0.17' and second['detail']['city_rate_p_no']
    # a later run gives the same picks, and never reaches back to a price from an earlier hour
    assert picks.new_picks('2026-12-23', calls, quotes, books, out[:1]) == out[1:]
    late = dict(out[0], quote_pair_at='2026-12-22T23:00:00+00:00')
    assert picks.new_picks('2026-12-23', calls, quotes, books, [late]) == []


def test_without_a_main_pick_the_other_places_wait(monkeypatch):
    import market_bar
    from all_city_no import picks
    monkeypatch.setattr(market_bar, 'FIRST_TARGET', dt.date(2026, 12, 23))
    calls, quotes, books = _cities(('tokyo', 0))
    for side, ask in (('YES', '0.17'), ('NO', '0.84')):
        books[f'call-tokyo-{side}']['raw_book']['asks'] = [{'price': ask, 'size': '500'}]
    assert picks.new_picks('2026-12-23', calls, quotes, books, []) == []


class PickStore:
    def __init__(self, inputs, decided=()):
        self._inputs, self._decided, self.saved = inputs, list(decided), []

    def decisions(self):
        return self._decided

    def picks(self):
        return self.saved

    def inputs(self, target):
        return self._inputs.get(str(target), ([], [], {}, 'read'))

    def save_picks(self, rows):
        self.saved.extend(rows)


def test_the_runner_records_picks_before_the_date_is_decided_and_never_for_a_decided_one():
    calls, quotes, books = _cities(('istanbul', 0), ('london', 15))
    inputs = {'2026-12-23': (calls, quotes, books, 'read')}
    at = dt.datetime(2026, 12, 22, 16, tzinfo=UTC)
    store = PickStore(inputs, [{'target_date': '2026-12-22'}])
    assert len(_runner().run_picks(store, at, dry_run=False)) == len(store.saved) > 0
    assert _runner().run_picks(store, at, dry_run=False) == []
    dry = PickStore(inputs)
    assert _runner().run_picks(dry, at, dry_run=True) and dry.saved == []
    decided = PickStore(inputs, [{'target_date': '2026-12-23'}])
    assert _runner().run_picks(decided, at, dry_run=False) == []


def test_a_decided_date_keeps_filling_its_second_and_third_places_but_never_gains_a_main_pick():
    calls, quotes, books = _cities(('istanbul', 0), ('london', 15), ('tokyo', 30))
    at = dt.datetime(2026, 12, 22, 16, tzinfo=UTC)
    store = PickStore({'2026-12-23': (calls[:1], quotes, books, 'read')})
    _runner().run_picks(store, at, dry_run=False)
    store._decided, store._inputs = [{'target_date': '2026-12-23'}], {'2026-12-23': (calls, quotes, books, 'read')}
    _runner().run_picks(store, at, dry_run=False)
    assert [r['rank'] for r in store.saved] == [1, 2, 3] and store.saved[0]['city_key'] == 'istanbul'


# --------------------------------------------------------------------------- booked before the day (25 Dec)
def test_a_record_counts_as_before_the_day_only_until_the_citys_own_midnight():
    """Hassan, 25 Dec: Tokyo was booked at 03:37:39Z on the trade date, 12:37 there."""
    check = ledger.booked_before_day
    assert not check('2026-12-25T03:37:39.004578+00:00', 'Asia/Tokyo', '2026-12-25')
    assert check('2026-12-24T10:39:18.941155+00:00', 'Asia/Tokyo', '2026-12-25')
    assert check('2026-12-24T14:59:59Z', 'Asia/Tokyo', '2026-12-25')
    assert not check('2026-12-24T15:00:00Z', 'Asia/Tokyo', '2026-12-25')
    assert check('2026-12-25T03:37:39Z', 'America/Los_Angeles', '2026-12-25')      # 19:37 the evening before
    assert not check('2026-12-24T10:39:18Z', None, '2026-12-25')


def test_the_entry_is_booked_the_evening_before_and_is_the_one_the_whole_day_would_choose():
    """Whatever has arrived when the first city qualifies, waiting for every other city picks the same entry."""
    spec = [('denver', 0), ('istanbul', 40), ('london', 300), ('tokyo', 3600), ('helsinki', 7200)]
    calls, quotes, books = _cities(*spec)
    calls[0]['identity']['station'] = None                      # the first city to lock is refused
    whole = evaluate.decide('2026-12-23', calls, quotes, books)['entry']
    assert whole['city_key'] == 'istanbul'

    class Growing(FakeStore):
        def decisions(self):
            return [{'decision_id': 'd-22', 'target_date': '2026-12-22', 'status': 'no_entry'}] + super().decisions()

    booked = []
    for seen in range(1, len(calls) + 1):
        store = Growing({'2026-12-23': (calls[:seen], quotes, books, 'read')})
        out = _runner().run_decide(store, dt.datetime(2026, 12, 22, 15, 41, tzinfo=UTC), dry_run=False)
        booked.append([(r['city_key'], r['shares'], r['all_in'], r['entered_at']) for r in store.rows])
        if store.rows:
            assert out[-1]['booked'] == store.rows[0]['detail']['booked'] == 'as_qualified'
            assert store.rows[0]['evidence_complete'] is False
            assert _runner().run_decide(store, dt.datetime(2026, 12, 22, 16, 36, tzinfo=UTC), dry_run=False) == []
    assert booked[0] == [], 'nothing qualified yet: the date stays open, no early "no entry"'
    want = (whole['city_key'], str(whole['shares']), str(whole['all_in']), whole['clock'])
    assert booked[1:] == [[want]] * (len(calls) - 1)


def test_a_day_nothing_qualified_for_is_closed_only_after_every_city():
    c = call(target='2026-12-19')
    quotes, books = pair(c, no_asks=[('0.90', '100')])
    store = FakeStore({'2026-12-19': ([c], quotes, books, 'read')})
    assert _runner().run_decide(store, dt.datetime(2026, 12, 18, 16, tzinfo=UTC), dry_run=False) == []
    out = _runner().run_decide(store, dt.datetime(2026, 12, 19, 4, tzinfo=UTC), dry_run=False)
    assert [(o['status'], o['booked']) for o in out] == [('no_entry', 'at_close')]


def test_the_close_logs_the_whole_days_counts_once():
    c = call()
    quotes, books = pair(c)
    store = FakeStore({'2026-12-19': ([c], quotes, books, 'read')})
    due = ledger.due_at(dt.date(2026, 12, 19), ZONES)
    got = _runner().run_close(store, due + dt.timedelta(minutes=19))
    assert (got['target_date'], got['calls'], got['passing'], got['first_qualifier']) == ('2026-12-19', 1, 1, 'istanbul')
    assert _runner().run_close(store, due - dt.timedelta(minutes=1)) is None
    assert _runner().run_close(store, due + dt.timedelta(hours=1)) is None


def test_the_card_says_whether_the_position_was_booked_before_the_day():
    from all_city_no import card
    now = dt.datetime(2026, 12, 21, 6, 36, tzinfo=UTC)
    for at, want in (('2026-12-20T20:59:00+00:00', True), ('2026-12-20T21:00:00+00:00', False)):   # Istanbul midnight
        row = card.build('2026-12-21', [_book_row('2026-12-21', decided_at=at)], now)
        assert row['payload']['decision']['booked_before_day'] is want


def test_the_early_capture_saves_prices_only_and_never_settles_or_orders(monkeypatch):
    import original_side_paper as side
    asked, logged = [], []
    monkeypatch.setattr(side, 'rpc', lambda name, args=None: asked.append(name) or
                        {'calls': [{'checkpoint_id': 'a'}, {'checkpoint_id': 'b'}], 'accounts': [{'x': 1}]})
    monkeypatch.setattr(side, 'observe', lambda row: ({'eligibility': 'eligible'},
                                                      side.Counter(YES_captured=1, NO_captured=1)))
    monkeypatch.setattr(side, 'log_run', lambda *a: logged.append(a))
    got = side.capture()
    assert asked == ['original_side_runtime'] and got['counts']['YES_captured'] == got['counts']['NO_captured'] == 2
    assert logged[0][:3] == ('original_side_capture', 'ok', 4)


def test_the_tick_captures_prices_before_the_forecasts_and_books_after_them():
    import yaml
    doc = yaml.safe_load((pathlib.Path(__file__).resolve().parents[1] / '.github/workflows/tick.yml').read_text())
    steps = next(iter(doc['jobs'].values()))['steps']
    at = {s.get('id') or s.get('name'): i for i, s in enumerate(steps)}
    assert at['side_capture'] == at['Checkpoints'] + 1 < at['ptw_fit'] < at['acn_run']
    assert '--capture-only' in steps[at['side_capture']]['run']
