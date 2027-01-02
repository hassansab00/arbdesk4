"""FreezeLedger (freeze-ledger-v1): the decision rules, money rules and clocks, on the real fill simulator."""
import datetime as dt
import json
from decimal import Decimal

import pytest

from freeze_ledger import build, calibration, decide, policy, reports, selection
from original_side_finance import budget_order

UTC = dt.timezone.utc
FREEZE = dt.datetime(2026, 12, 18, 10, 0, tzinfo=UTC)          # Kuala Lumpur 18:00 MYT, 18 Dec
AT = FREEZE + dt.timedelta(minutes=5)


def book(token, ask, *, size='100', at=AT, age=10, minimum='5', rate='0.02', tradeable=True):
    observed = at - dt.timedelta(seconds=age)
    return {'token_id': token, 'observed_at': observed.isoformat(),
            'received_at': (observed + dt.timedelta(seconds=1)).isoformat(), 'bids': [],
            'asks': [{'price': ask, 'size': size}], 'tick_size': '0.01', 'share_step': '0.01',
            'min_order_size': minimum, 'min_order_size_unit': 'shares', 'fee_rate': rate, 'tradeable': tradeable,
            'quote_kind': 'direct', 'snapshot_id': 'snap-' + token}


def cal(p_yes, p_no):
    return {'version': calibration.VERSION, 'promoted': False, 'p_yes': p_yes, 'p_no': p_no}


def cand(city='kuala_lumpur', *, yes='0.30', no='0.68', p_yes=0.40, p_no=0.55, freeze=FREEZE, unit='C',
         lower=31.5, upper=32.5, observed=None, books=None, target='2026-12-19', **over):
    c = {'city_key': city, 'target_date': target, 'station': 'WMKK', 'freeze_at': freeze, 'model': 'ad4-d1_eve',
         'selection': {}, 'call': {'band_id': 'b32'}, 'market_id': 'm', 'band_id': 'b32-' + city, 'bucket': '32°C',
         'calibration': cal(p_yes, p_no), 'unit': unit, 'bucket_lower_c': lower, 'bucket_upper_c': upper,
         'observed_max_c': observed, 'tradeable': True,
         'books': books if books is not None else {'YES': book('y-' + city, yes), 'NO': book('n-' + city, no)}}
    c.update(over)
    return c


# --------------------------------------------------------------------------
# the conservative probability (fl-cal-v1, a candidate)
# --------------------------------------------------------------------------
def test_beta_quantiles_match_scipy():
    stats = pytest.importorskip('scipy.stats')
    for a, b in [(1, 1), (2.5, 7.5), (40, 60), (0.5, 9.5), (3, 1200)]:
        for q in (0.01, 0.1, 0.5, 0.9, 0.99):
            assert calibration.beta_quantile(q, a, b) == pytest.approx(stats.beta.ppf(q, a, b), abs=1e-12)


def test_the_calibration_is_a_candidate_and_says_so():
    c = calibration.conservative(20, 50, 400, 1000, 8)
    assert c['version'] == 'fl-cal-v1' and c['promoted'] is False and calibration.PROMOTED is False
    assert c['prior'] == 0.4 and c['prior_source'] == 'pooled'
    assert c['p_yes'] < 20 / 50 < 1 - c['p_no']      # both sides are conservative
    with pytest.raises(calibration.ColdStart, match='11 settled calls in the pool, 12 needed'):
        calibration.conservative(0, 0, 3, 11, 8)     # no uniform-prior guess (v0's cold start failed the replay)
    assert calibration.conservative(0, 0, 3, 12, 8)['prior'] == 0.25


def test_calibration_history_never_looks_ahead():
    t = dt.datetime(2026, 12, 18, 10, tzinfo=UTC).timestamp()
    outcomes = [{'city_key': 'a', 'target_date': '2026-12-17', 'hit': True, 'settled_at': t - 60},
                {'city_key': 'a', 'target_date': '2026-12-17', 'hit': True, 'settled_at': t + 60},   # after the freeze
                {'city_key': 'a', 'target_date': '2026-12-19', 'hit': True, 'settled_at': t - 60},   # the priced day
                {'city_key': 'b', 'target_date': '2026-12-16', 'hit': False, 'settled_at': t - 600},
                {'city_key': 'a', 'target_date': '2026-12-15', 'hit': None, 'settled_at': t - 600}]
    assert calibration.history(outcomes, 'a', '2026-12-19', t) == (1, 1, 1, 2)


# --------------------------------------------------------------------------
# model selection on the record
# --------------------------------------------------------------------------
def matched(n, ptw_hits, ad4_hits, city='a', ll=(1.0, 1.0)):
    t0 = dt.datetime(2026, 11, 1, tzinfo=UTC)
    return [{'city_key': city, 'target_date': str((t0 + dt.timedelta(days=i)).date()),
             'settled_at': (t0 + dt.timedelta(days=i + 1)).timestamp(), 'hit': i < ptw_hits, 'ad4_hit': i < ad4_hits,
             'log_loss': ll[0], 'ad4_log_loss': ll[1]} for i in range(n)]


def test_selection_needs_twelve_matched_settled_calls():
    now = dt.datetime(2026, 12, 18, tzinfo=UTC).timestamp()
    model, ev = selection.choose(matched(11, 11, 0), 'a', '2026-12-19', now)
    assert model == 'ad4-d1_eve' and ev['matched'] == 11 and 'fewer than 12' in ev['rule']
    assert selection.choose(matched(12, 7, 5), 'a', '2026-12-19', now)[0] == 'ptw-fitted'
    assert selection.choose(matched(12, 5, 7), 'a', '2026-12-19', now)[0] == 'ad4-d1_eve'
    assert selection.choose(matched(12, 6, 6, ll=(0.9, 1.1)), 'a', '2026-12-19', now)[0] == 'ptw-fitted'
    assert selection.choose(matched(12, 6, 6), 'a', '2026-12-19', now)[1]['rule'].startswith('equal hits and log')
    assert selection.choose(matched(30, 30, 0, city='b'), 'a', '2026-12-19', now)[0] == 'ad4-d1_eve'


def test_selection_ignores_calls_settled_after_the_freeze():
    rows = matched(12, 12, 0)
    late = dt.datetime(2026, 11, 12, 12, tzinfo=UTC).timestamp()   # before the last settlement
    assert selection.choose(rows, 'a', '2026-12-19', late)[1]['matched'] == 11


# --------------------------------------------------------------------------
# clocks
# --------------------------------------------------------------------------
def test_freeze_is_city_local_across_dst():
    assert build.freeze_at('2026-12-19', 'Asia/Kuala_Lumpur') == FREEZE
    assert build.freeze_at('2026-10-25', 'Europe/London').hour == 17      # 18:00 BST
    assert build.freeze_at('2026-10-26', 'Europe/London').hour == 18      # 18:00 GMT
    assert build.freeze_at('2026-04-06', 'Australia/Sydney') == dt.datetime(2026, 4, 5, 8, tzinfo=UTC)   # AEST
    assert build.freeze_at('2026-12-19', 'Asia/Kolkata') == dt.datetime(2026, 12, 18, 12, 30, tzinfo=UTC)


SITES = {'kuala_lumpur': {'city_key': 'kuala_lumpur', 'icao': 'WMKK', 'zone': 'Asia/Kuala_Lumpur', 'lat': 2.75, 'lon': 101.7},
         'singapore': {'city_key': 'singapore', 'icao': 'WSSS', 'zone': 'Asia/Singapore', 'lat': 1.36, 'lon': 103.99},
         'tokyo': {'city_key': 'tokyo', 'icao': 'RJTT', 'zone': 'Asia/Tokyo', 'lat': 35.55, 'lon': 139.78},
         'seoul': {'city_key': 'seoul', 'icao': 'RKSI', 'zone': 'Asia/Seoul', 'lat': 37.46, 'lon': 126.44},
         'wellington': {'city_key': 'wellington', 'icao': 'NZWN', 'zone': 'Pacific/Auckland', 'lat': -41.3, 'lon': 174.7}}


def test_schedule_finds_due_and_missed_windows_and_never_repeats():
    due, missed = build.schedule(AT, SITES, ['2026-12-19'], set())
    assert {('kuala_lumpur', '2026-12-19'), ('singapore', '2026-12-19'), ('tokyo', '2026-12-19')} <= set(due)
    assert missed == [('wellington', '2026-12-19')]                     # 05:00Z, window closed at 06:15Z
    due2, missed2 = build.schedule(AT, SITES, ['2026-12-19'], {('kuala_lumpur', '2026-12-19'), ('tokyo', '2026-12-19')})
    assert ('kuala_lumpur', '2026-12-19') not in due2 and ('tokyo', '2026-12-19') not in missed2


def test_a_late_run_on_19_dec_makes_no_entry_for_19_dec():
    late = dt.datetime(2026, 12, 19, 18, 40, tzinfo=UTC)
    due, missed = build.schedule(late, SITES, ['2026-12-19'], set())
    assert due == [] and set(missed) <= {(c, '2026-12-19') for c in SITES}
    # and a candidate evaluated late is blocked, never priced
    assert decide.evaluate(cand(), late, budget_order)['status'] == 'Blocked'


# --------------------------------------------------------------------------
# one city's decision
# --------------------------------------------------------------------------
def test_wellington_is_research_only():
    out = decide.evaluate(cand('wellington'), AT, budget_order)
    assert out['status'] == 'Blocked' and 'research-only' in out['reason']


def test_kuala_lumpur_yes_32_is_rejected_once_the_station_reports_34():
    assert decide.evaluate(cand(observed=31.6), AT, budget_order)['status'] == 'Priced'   # rounds to 32: still open
    for reading in (34.0, 33.0, 32.5):
        out = decide.evaluate(cand(observed=reading), AT, budget_order)
        assert out['status'] == 'Blocked' and 'contradicted by the station' in out['reason']
    assert 'quotes' not in decide.evaluate(cand(observed=34.0), AT, budget_order)


def test_the_new_fahrenheit_label_is_contradicted_in_its_own_unit():
    lo, hi = (51.5 - 32) / 1.8, (53.5 - 32) / 1.8                    # "52°F to 53°F"
    open_ = decide.evaluate(cand(unit='F', lower=lo, upper=hi, observed=(53.4 - 32) / 1.8), AT, budget_order)
    shut = decide.evaluate(cand(unit='F', lower=lo, upper=hi, observed=(53.6 - 32) / 1.8), AT, budget_order)
    assert open_['status'] == 'Priced' and shut['status'] == 'Blocked'


def test_both_sides_are_priced_from_their_own_books_with_rounded_fees():
    out = decide.evaluate(cand(), AT, budget_order)
    yes = out['quotes']['YES']
    assert yes['shares'] == '8.21' and yes['fee'] == '0.03448'          # 8.21 x 0.02 x 0.30 x 0.70, half-up 5 dp
    assert Decimal(yes['cost']) == Decimal('2.46300') + Decimal('0.03448')
    assert out['edge_yes'] == Decimal('0.40') - Decimal(yes['cost_per_share']) - Decimal('0.01')
    assert out['side'] == 'YES' and out['qualifies'] is True
    # if the record says the bucket misses more often, the same books make it a NO
    no = decide.evaluate(cand(p_yes=0.20, p_no=0.75), AT, budget_order)
    assert no['side'] == 'NO' and no['edge'] == no['edge_no']


def test_quotes_are_judged_at_one_instant_and_an_old_one_is_expired():
    books = {'YES': book('y', '0.30', age=121), 'NO': book('n', '0.68', age=5)}
    out = decide.evaluate(cand(books=books), AT, budget_order)
    assert out['quotes']['YES'] == {'ok': False, 'reason': 'book_stale_or_future', 'snapshot_id': 'snap-y'}
    assert out['side'] == 'NO'
    both = {'YES': book('y', '0.30', age=130), 'NO': book('n', '0.68', age=200)}
    gone = decide.evaluate(cand(books=both), AT, budget_order)
    assert gone['status'] == 'Unpriced' and 'book_stale_or_future' in gone['reason']


def test_a_thin_book_below_the_minimum_is_unpriced_not_guessed():
    books = {'YES': book('y', '0.30', size='3'), 'NO': 'book capture failed: ValueError: fee_schedule_unverified'}
    out = decide.evaluate(cand(books=books), AT, budget_order)
    assert out['status'] == 'Unpriced'
    assert 'allocation_below_venue_minimum' in out['reason'] and 'fee_schedule_unverified' in out['reason']


def test_a_venue_minimum_above_a_slot_uses_the_single_five_dollar_entry():
    books = {'YES': book('y', '0.30', minimum='10'), 'NO': book('n', '0.95')}
    out = decide.evaluate(cand(books=books), AT, budget_order)
    assert out['quotes']['YES']['needs_single'] is True and out['quotes']['YES']['stake'] == '5.00'


def test_a_closed_market_is_blocked():
    out = decide.evaluate(cand(tradeable=False), AT, budget_order)
    assert out['status'] == 'Blocked' and 'decided, closed' in out['reason']


def test_a_book_that_is_not_tradeable_is_refused_by_the_fill_engine():
    books = {'YES': book('y', '0.30', tradeable=False), 'NO': book('n', '0.68', tradeable=False)}
    assert decide.evaluate(cand(books=books), AT, budget_order)['status'] == 'Unpriced'


# --------------------------------------------------------------------------
# the day: slots, independence, cap, bankroll, fallback
# --------------------------------------------------------------------------
def run(cands, at=AT, day=None, history=None, corr=None, all_city=None):
    ev = [decide.evaluate(c, at, budget_order) for c in cands]
    return decide.assemble(ev, day or {}, history or {}, SITES, corr or {}, at, all_city)


def test_the_first_batch_takes_slot_one_and_one_fallback():
    decisions, entries = run([cand('kuala_lumpur', yes='0.30'), cand('singapore', yes='0.20')])
    by = {d['city_key']: d for d in decisions}
    assert by['singapore']['status'] == 'Qualified'                     # the larger edge
    assert by['kuala_lumpur']['status'] == 'Blocked'
    assert 'slot 1 was taken in this batch' in by['kuala_lumpur']['reason']
    assert sorted((e['ledger'], e['city_key'], e['slot']) for e in entries) == [
        ('fallback', 'singapore', 1), ('qualified', 'singapore', 1)]
    assert 'also the fallback pick' in by['singapore']['reason']


def test_a_later_independent_batch_takes_slot_two():
    _, first = run([cand('singapore', yes='0.20')])
    day = {('qualified', '2026-12-19'): [e for e in first if e['ledger'] == 'qualified'],
           ('fallback', '2026-12-19'): [e for e in first if e['ledger'] == 'fallback']}
    tokyo_freeze = build.freeze_at('2026-12-19', 'Asia/Tokyo')
    later = tokyo_freeze + dt.timedelta(minutes=3)
    tokyo = cand('tokyo', freeze=tokyo_freeze, books={'YES': book('y', '0.25', at=later), 'NO': book('n', '0.70', at=later)})
    # Tokyo's freeze is before Singapore's in UTC; take it as the later batch for the rule's sake
    decisions, entries = decide.assemble([decide.evaluate(tokyo, later, budget_order)], day, {}, SITES, {},
                                         later + dt.timedelta(hours=1))
    assert [(e['ledger'], e['slot']) for e in entries] == [('qualified', 2)]
    assert decisions[0]['status'] == 'Qualified'


def test_from_3_jan_the_qualified_ledger_takes_no_only(monkeypatch):
    """A YES that clears 6c is refused with its reason; the same NO is taken; 2 Jan is unchanged."""
    monkeypatch.setattr(decide.market_bar, 'applies', lambda target: False)
    monkeypatch.setattr(decide.one_side, 'applies', lambda target: False)
    yes = lambda day: cand(yes='0.30', no='0.68', p_yes=0.50, p_no=0.40, target_date=day)
    no = lambda day: cand(yes='0.60', no='0.30', p_yes=0.30, p_no=0.50, target_date=day)
    took = lambda c: [e['side'] for e in run([c])[1] if e['ledger'] == 'qualified']
    assert policy.NO_CHEAP_YES_FROM == dt.date(2027, 1, 3)
    assert took(yes(dt.date(2027, 1, 2))) == ['YES']
    assert took(yes(dt.date(2027, 1, 3))) == []
    assert took(no(dt.date(2027, 1, 3))) == ['NO']
    monkeypatch.setattr(decide.market_bar, 'applies', lambda target: True)
    (row,), entries = run([yes(dt.date(2027, 1, 3))])
    assert entries == [] and row['status'] == 'Blocked' and policy.WHY_NO_CHEAP_YES in row['reason']


def test_slot_two_needs_independence():
    _, first = run([cand('kuala_lumpur', yes='0.20')])
    day = {('qualified', '2026-12-19'): [e for e in first if e['ledger'] == 'qualified']}
    sg = decide.evaluate(cand('singapore', yes='0.20'), AT, budget_order)
    decisions, entries = decide.assemble([sg], day, {}, SITES, {}, AT + dt.timedelta(minutes=1))
    assert [e['ledger'] for e in entries] == ['fallback']        # no fallback was taken earlier in this toy day
    assert decisions[0]['status'] == 'Fallback'
    assert 'qualified: not independent of slot 1: no correlation record; different ICAO nationality' in decisions[0]['reason']
    ok, why = decide.independent(SITES['kuala_lumpur'], SITES['singapore'], {})
    assert not ok and why.endswith('km apart') and int(why.split(', ')[1].split(' ')[0]) < 500
    ok, why = decide.independent(SITES['kuala_lumpur'], SITES['singapore'], {('singapore', 'kuala_lumpur'): (0.1, 45)})
    assert ok and 'correlation 0.10 over 45 days' in why


def test_slot_two_is_refused_after_a_single_five_dollar_entry():
    day = {('qualified', '2026-12-19'): [{'city_key': 'kuala_lumpur', 'stake': '5.00', 'cost': '4.99',
                                          'entered_at': (AT - dt.timedelta(hours=2)).isoformat()}]}
    decisions, entries = run([cand('tokyo', yes='0.20')], day=day)
    assert [e['ledger'] for e in entries] == ['fallback']
    assert decisions[0]['status'] == 'Fallback' and 'qualified: slot 1 used the single $5 entry' in decisions[0]['reason']


def test_the_bankroll_counts_open_entries():
    history = {'qualified': [{'cost': '2.50', 'pnl': None}] * 11 + [{'cost': '2.50', 'pnl': '-2.50'}],
               'fallback': [{'cost': '2.50', 'pnl': '5.00'}]}
    assert decide.bankroll(history['qualified']) == Decimal('0.00')
    assert decide.bankroll(history['fallback']) == Decimal('35.00')
    decisions, entries = run([cand('singapore', yes='0.20')], history=history)
    assert [e['ledger'] for e in entries] == ['fallback']
    assert 'bankroll' in decisions[0]['reason']


def test_the_fallback_names_a_pick_even_when_nothing_qualifies():
    decisions, entries = run([cand('singapore', yes='0.42', no='0.62')])   # no edge either side
    assert decisions[0]['status'] == 'Fallback' and 'below 0.06' in decisions[0]['reason']
    assert [e['ledger'] for e in entries] == ['fallback']


def barred(city, yes, no, **over):
    c = cand(city, yes=yes, no=no, **over)
    return dict(c, call={'band_id': 'b32', 'ask': float(yes)})


def test_from_27_dec_the_daily_pick_is_the_likeliest_side_past_the_market_bar(monkeypatch):
    import market_bar
    cands = [barred('singapore', '0.40', '0.61', p_yes=0.10, p_no=0.80),   # the best old edge, 62% likely
             barred('kuala_lumpur', '0.15', '0.86', p_yes=0.10, p_no=0.80),
             barred('tokyo', '0.20', '0.81', p_yes=0.10, p_no=0.80),
             barred('seoul', '0.04', '0.97', p_yes=0.01, p_no=0.80)]         # likelier still, over 90c
    _, before = run(cands)
    assert [e['city_key'] for e in before if e['ledger'] == 'fallback'] == ['singapore']
    monkeypatch.setattr(market_bar, 'FIRST_TARGET', dt.date(2026, 12, 19))
    decisions, entries = run(cands)
    by = {d['city_key']: d for d in decisions}
    daily = [e for e in entries if e['ledger'] == 'fallback']
    assert [(e['city_key'], e['side'], e['token_id']) for e in daily] == [('kuala_lumpur', 'NO', 'n-kuala_lumpur')]
    row = by['kuala_lumpur']
    assert row['status'] == 'Fallback' and row['side'] == 'NO' and row['calibration']['version'] == 'market-bar-v1'
    assert row['calibration']['p_no'] == pytest.approx(market_bar.chance('NO', 0.15), abs=2e-6)
    assert row['calibration']['conservative'] == cands[1]['calibration'] and row['edge'] == daily[0]['edge']
    assert 'neither side is 75% likely at 0.90 or less' in by['seoul']['reason']
    assert 'fallback pick went to kuala_lumpur' in by['tokyo']['reason'] and by['tokyo']['market_bar']['side'] == 'NO'
    assert 'market_bar' not in by['seoul']
    # the qualified ledger is untouched: the same city, side and money as before
    qualified = [[e for e in x if e['ledger'] == 'qualified'] for x in (before, entries)]
    assert qualified[0] == qualified[1] and by['singapore']['calibration'] == cands[0]['calibration']


def test_a_day_where_nothing_clears_the_bar_has_no_daily_pick(monkeypatch):
    import market_bar
    monkeypatch.setattr(market_bar, 'FIRST_TARGET', dt.date(2026, 12, 19))
    decisions, entries = run([barred('singapore', '0.42', '0.62')])
    assert entries == [] and decisions[0]['status'] == 'Blocked'
    decisions, entries = run([cand('singapore', yes='0.15', no='0.86')])        # no ask on the call: no chance, no pick
    assert not [e for e in entries if e['ledger'] == 'fallback']


def agreed(city, yes, top='b32', **over):
    c = cand(city, yes=yes, no='0.40', p_yes=0.10, p_no=0.10, **over)
    return dict(c, call={'band_id': 'b32', 'ask': float(yes), 'market_top_band_id': top})


def test_from_31_dec_the_daily_pick_needs_our_model_and_the_market_to_agree(monkeypatch):
    import market_bar
    from freeze_ledger import agreement
    monkeypatch.setattr(market_bar, 'FIRST_TARGET', dt.date(2026, 12, 19))
    cands = [agreed('singapore', '0.74', top='b33'),        # the market's favourite is another temperature
             agreed('kuala_lumpur', '0.70'), agreed('tokyo', '0.66'),
             agreed('seoul', '0.80')]                       # too dear
    _, before = run(cands)
    assert [e['city_key'] for e in before if e['ledger'] == 'fallback'] == ['seoul']        # market-bar-v1's choice
    monkeypatch.setattr(agreement, 'FIRST_TARGET', dt.date(2026, 12, 19))
    decisions, entries = run(cands)
    by = {d['city_key']: d for d in decisions}
    assert [(e['city_key'], e['side']) for e in entries if e['ledger'] == 'fallback'] == [('kuala_lumpur', 'YES')]
    row = by['kuala_lumpur']
    assert row['calibration']['version'] == 'model-market-agree-v1'
    assert 'our model and the market agree on this temperature' in row['reason']
    # what the page's secondary and tertiary picks read
    assert by['tokyo']['market_bar']['version'] == 'model-market-agree-v1' and by['tokyo']['market_bar']['side'] == 'YES'
    for city in ('singapore', 'seoul'):
        assert 'market_bar' not in by[city] and agreement.WHY_NOT in by[city]['reason']


def test_from_1_jan_the_daily_pick_is_the_market_bars_and_the_others_need_agreement(monkeypatch):
    import market_bar
    from freeze_ledger import agreement
    monkeypatch.setattr(market_bar, 'FIRST_TARGET', dt.date(2026, 12, 19))
    monkeypatch.setattr(agreement, 'FIRST_TARGET', dt.date(2026, 12, 19))
    monkeypatch.setattr(agreement, 'DAILY_UNTIL', dt.date(2026, 12, 19))
    decisions, entries = run([agreed('kuala_lumpur', '0.70'), agreed('tokyo', '0.66'), agreed('seoul', '0.80')])
    by = {d['city_key']: d for d in decisions}
    assert [(e['city_key'], e['side']) for e in entries if e['ledger'] == 'fallback'] == [('seoul', 'YES')]
    assert by['seoul']['calibration']['version'] == 'market-bar-v1' and 'market_bar' not in by['seoul']
    assert {c: by[c]['market_bar']['version'] for c in ('kuala_lumpur', 'tokyo')} == dict.fromkeys(
        ('kuala_lumpur', 'tokyo'), 'model-market-agree-v1')
    assert not agreement.WHY_NOT in by['tokyo']['reason']


def test_from_1_jan_no_pick_buys_a_yes_all_city_no_could_answer(monkeypatch):
    import market_bar
    from freeze_ledger import agreement, one_side
    for module, name in ((market_bar, 'FIRST_TARGET'), (agreement, 'FIRST_TARGET'), (agreement, 'DAILY_UNTIL'),
                         (one_side, 'FIRST_TARGET')):
        monkeypatch.setattr(module, name, dt.date(2026, 12, 19))
    # seoul is never an All-City city; tokyo and kuala_lumpur have NO at 40c, which its main pick would take
    cands = [agreed('kuala_lumpur', '0.70'), agreed('tokyo', '0.80'), agreed('seoul', '0.78')]
    decisions, entries = run(cands)
    by = {d['city_key']: d for d in decisions}
    assert [e['city_key'] for e in entries if e['ledger'] == 'fallback'] == ['seoul']
    assert 'market_bar' not in by['kuala_lumpur'] and one_side.WHY_NOT in by['tokyo']['reason']
    # its main pick is made: it can no longer take NO at these prices, so both are free again
    decisions, entries = run(cands, all_city={str(decisions[0]['target_date']): [1]})
    by = {d['city_key']: d for d in decisions}
    assert [e['city_key'] for e in entries if e['ledger'] == 'fallback'] == ['tokyo'] and by['kuala_lumpur']['market_bar']


def test_what_all_city_no_could_still_take():
    from freeze_ledger import one_side
    e = lambda city, ask, no: {'city_key': city, 'call': {'ask': ask}, 'quotes': {'NO': {'cost_per_share': no}}}  # noqa: E731
    assert one_side.may_take_no(e('manila', 0.62, '0.44'), []) and not one_side.may_take_no(e('manila', 0.62, '0.44'), [1])
    assert not one_side.may_take_no(e('manila', 0.42, '0.60'), [])                 # no edge for its main pick, not 75% likely
    assert one_side.may_take_no(e('manila', 0.09, '0.90'), [1])                    # a cheap YES: its 2nd or 3rd pick's NO
    assert not one_side.may_take_no(e('manila', 0.09, '0.90'), [1, 2, 3])
    assert one_side.may_take_no(e('manila', 0.42, None), []) and not one_side.may_take_no(e('seoul', 0.62, '0.30'), [])
    assert not one_side.applies('2026-12-31') and one_side.applies('2027-01-01')


def test_agreement_is_fixed_bounded_and_dated():
    from freeze_ledger import agreement
    assert not agreement.applies('2026-12-30') and agreement.applies('2026-12-31')
    assert agreement.daily('2026-12-31') and not agreement.daily('2027-01-01') and not agreement.daily('2026-12-30')
    call = {'band_id': 'b', 'market_top_band_id': 'b', 'ask': 0.65}
    assert agreement.agrees(call) and agreement.agrees(dict(call, ask=0.75))
    for bad in ({'ask': 0.64}, {'ask': 0.76}, {'ask': None}, {'market_top_band_id': None}, {'market_top_band_id': 'c'},
                {'band_id': None, 'market_top_band_id': None}):
        assert not agreement.agrees(dict(call, **bad))
    quote = lambda ok, cost: {'call': dict(call, ask=0.75), 'quotes': {'YES': {'ok': ok, 'cost_per_share': cost}}}  # noqa: E731
    assert agreement.side(quote(True, '0.7625'))['side'] == 'YES'
    assert agreement.side(quote(True, '0.7701')) is None and agreement.side(quote(False, None)) is None     # the live book moved


def test_the_market_bar_is_fixed_bounded_and_dated():
    import market_bar
    assert market_bar.VERSION == 'market-bar-v1' and not market_bar.applies('2026-12-26') and market_bar.applies('2026-12-27')
    for bad in (None, 'x', 0, 1, 1.2, -0.1):
        assert market_bar.chance('NO', bad) is None
    chances = [market_bar.chance('NO', a / 100) for a in range(1, 100)]
    assert chances == sorted(chances, reverse=True) and 0 < min(chances) and max(chances) < 1
    assert market_bar.chance('YES', 0.3) + market_bar.chance('NO', 0.3) == pytest.approx(1, abs=2e-6)
    assert market_bar.clears(0.80, '0.80') and not market_bar.clears(0.80, '0.81')
    assert not market_bar.clears(0.7499, '0.5') and not market_bar.clears(0.95, '0.9001') and not market_bar.clears(None, '0.5')


def test_every_city_gets_exactly_one_decision_with_a_reason():
    decisions, _ = run([cand('wellington'), cand('kuala_lumpur', observed=34.0), cand('singapore', yes='0.20'),
                        cand('tokyo', books={'YES': 'no direct book captured', 'NO': None})])
    assert sorted(d['city_key'] for d in decisions) == ['kuala_lumpur', 'singapore', 'tokyo', 'wellington']
    assert {d['status'] for d in decisions} <= set(policy.STATUSES)
    assert all(d['reason'] for d in decisions)


# --------------------------------------------------------------------------
# settlement and reports
# --------------------------------------------------------------------------
def test_settlement_pays_only_the_venues_winning_token():
    entries = [{'entry_id': 'e1', 'band_id': 'b', 'token_id': 'yes-tok', 'shares': '8.21', 'cost': '2.49748'},
               {'entry_id': 'e2', 'band_id': 'b', 'token_id': 'no-tok', 'shares': '3.60', 'cost': '2.49'},
               {'entry_id': 'e3', 'band_id': 'c', 'token_id': 'x', 'shares': '1', 'cost': '1'}]
    res = {'b': {'resolution_state': 'confirmed', 'winning_token': 'yes-tok', 'confirmed_at': 'T'},
           'c': {'resolution_state': 'disputed', 'winning_token': None}}
    rows = {r['entry_id']: r for r in reports.settle(entries, res)}
    assert rows['e1']['payout_per_share'] == 1 and rows['e1']['pnl'] == '5.71252'
    assert rows['e2']['payout_per_share'] == 0 and rows['e2']['pnl'] == '-2.49'
    assert 'e3' not in rows


def _book_view_columns():
    """The columns of v_freeze_ledger_book as the newest migration that defines it leaves them."""
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parents[1] / 'supabase' / 'migrations'
    body = None
    for path in sorted(root.glob('*.sql')):
        m = re.search(r'create or replace view public\.v_freeze_ledger_book\b.*?\bas\s+select(.*?)\bfrom\b',
                      path.read_text(), re.S | re.I)
        if m:
            body = m.group(1)
    assert body, 'no migration defines v_freeze_ledger_book'
    cols = set()
    for item in re.split(r',\s*(?![^()]*\))', body):
        item = item.strip()
        alias = re.search(r'\bas\s+(\w+)\s*$', item, re.I)
        cols.add(alias.group(1) if alias else item.split('.')[-1])
    return cols


def test_the_book_view_carries_every_entry_key_settlement_reads():
    """21 Dec: the first confirmed band stopped the settle step with KeyError 'token_id', because the
    book view never selected it. Every e['key'] reports.settle reads must be a column of the view."""
    import inspect
    import re
    read = set(re.findall(r"\be\['(\w+)'\]", inspect.getsource(reports.settle)))
    assert {'entry_id', 'band_id', 'token_id', 'shares', 'cost'} <= read
    assert read <= _book_view_columns()


def test_reports_run_at_beirut_23_and_08_once_each():
    before = dt.datetime(2026, 12, 19, 20, 59, tzinfo=UTC)               # 22:59 Beirut
    assert [k for k, _, _ in reports.due_reports(before, set())] == ['recap_0800']
    after = dt.datetime(2026, 12, 19, 21, 36, tzinfo=UTC)                # 23:36 Beirut
    due = reports.due_reports(after, {('recap_0800', '2026-12-19')})
    assert due == [('asia_2300', '2026-12-19', '2026-12-20')]
    assert reports.due_reports(after, {('recap_0800', '2026-12-19'), ('asia_2300', '2026-12-19')}) == []
    summer = dt.datetime(2026, 7, 1, 20, 1, tzinfo=UTC)                   # 23:01 Beirut, UTC+3
    assert ('asia_2300', '2026-07-01', '2026-07-02') in reports.due_reports(summer, set())


def test_a_report_has_its_hash_and_counts():
    now = dt.datetime(2026, 12, 19, 21, 36, tzinfo=UTC)
    decisions = [{'target_date': '2026-12-20', 'status': 'Blocked', 'reason': 'research-only city'},
                 {'target_date': '2026-12-20', 'status': 'Qualified', 'reason': 'x'}]
    book_rows = [{'target_date': '2026-12-20', 'ledger': 'qualified', 'city_key': 'tokyo', 'cost': Decimal('2.4'),
                  'state': 'open'}]
    r = reports.build('asia_2300', '2026-12-19', '2026-12-20', decisions, book_rows, [], now)
    assert r['payload']['decisions']['Blocked'] == 1 and r['payload']['picks'][0]['cost'] == '2.4'
    assert len(r['payload_sha256']) == 64


# --------------------------------------------------------------------------
# the runner end to end on an in-memory store
# --------------------------------------------------------------------------
def band_rows(market):
    rows = [{'band_id': f'{market}-lo', 'band_index': 0, 'band_label': '30°C or below', 'band_lo': None, 'band_hi': 31,
             'open_low': True, 'open_high': False, 'token_yes': f'{market}-lo-y', 'token_no': f'{market}-lo-n'}]
    for i, t in enumerate(range(31, 35), start=1):
        rows.append({'band_id': f'{market}-{t}', 'band_index': i, 'band_label': f'{t}°C', 'band_lo': t, 'band_hi': t + 1,
                     'open_low': False, 'open_high': False, 'token_yes': f'{market}-{t}-y', 'token_no': f'{market}-{t}-n'})
    rows.append({'band_id': f'{market}-hi', 'band_index': 5, 'band_label': '35°C or higher', 'band_lo': 35, 'band_hi': None,
                 'open_low': False, 'open_high': True, 'token_yes': f'{market}-hi-y', 'token_no': f'{market}-hi-n'})
    return rows


class Memory:
    def __init__(self):
        self.decision_rows, self.entry_rows, self.settled, self.report_rows = [], [], [], []

    def cities(self):
        return [{'city_key': k, 'icao': v['icao'], 'timezone': v['zone'], 'latitude': v['lat'], 'longitude': v['lon'],
                 'status': 'active'} for k, v in SITES.items()]

    def decided(self, policy_version, dates):
        return {(d['city_key'], d['target_date']) for d in self.decision_rows}

    def ad4_calls(self, dates):
        return {(c, d): [{'checkpoint_id': f'cp-{c}', 'decided_at': '2026-12-18T10:00:30+00:00', 'top_band_id': f'm{c}-32',
                          'top_prob': 0.31, 'inputs_ok': True, 'engine_version': 'v',
                          'market': {f'm{c}-32': {'ask': 0.20, 'bid': 0.19, 'last': 0.2}}}]
                for c in SITES for d in dates}

    def ptw_forecasts(self, dates):
        return {}

    def ptw_scores(self):
        return []

    def ad4_outcomes(self):
        # 28 calls whose top bucket was asked at 20-30c (the band of today's 0.20), and 10 at
        # 50-70c that fl-cal-v2 must not count
        alike = [{'city_key': 'kuala_lumpur', 'target_date': f'2026-11-{d:02d}', 'hit': d % 3 == 0, 'ask': 0.25,
                  'settled_at': f'2026-11-{d + 1:02d}T08:00:00+00:00'} for d in range(1, 29)]
        dear = [{'city_key': 'kuala_lumpur', 'target_date': f'2026-10-{d:02d}', 'hit': True, 'ask': 0.6,
                 'settled_at': f'2026-10-{d + 1:02d}T08:00:00+00:00'} for d in range(1, 11)]
        return alike + dear

    def markets(self, dates):
        return [{'market_id': f'm{c}', 'city_key': c, 'resolution_date': d, 'unit': 'C'} for c in SITES for d in dates]

    def market_state(self, dates):
        return {}

    def bands(self, ids):
        return {i: band_rows(i) for i in ids}

    def book(self, policy_version):
        return [dict(e, pnl=None, state='open') for e in self.entry_rows]

    def correlation(self):
        return {}

    def save_decision(self, row):
        self.decision_rows.append(row)
        return f'd{len(self.decision_rows)}'

    def save_entry(self, entry):
        self.entry_rows.append(entry)


def fake_capture(order, persist=True):
    price = '0.20' if order['side'] == 'YES' else '0.79'
    b = book(order['token_id'], price, at=dt.datetime.now(UTC))
    b.pop('received_at')
    return b


def test_the_runner_decides_each_due_city_once_and_records_the_rest(monkeypatch):
    import argparse
    import freeze_ledger_run as fl
    store = Memory()
    args = argparse.Namespace(at=None, dry_run=False)
    clock = lambda: AT  # noqa: E731
    real_now = dt.datetime.now(UTC)

    def budget(b, stake, now):
        return budget_order(b, stake, now=real_now + dt.timedelta(seconds=2))

    out = fl.cmd_decide(store, args, capture_book=fake_capture, budget=budget, clock=clock)
    status = {(d['city'], d['target']): d['status'] for d in out['decisions']}
    assert status[('wellington', '2026-12-19')] == 'Blocked'               # missed and research-only either way
    assert status[('kuala_lumpur', '2026-12-18')] == 'Blocked'             # yesterday's window, recorded as missed
    assert status[('tokyo', '2026-12-19')] in policy.STATUSES                # 09:00Z freeze: still in its window
    assert status[('kuala_lumpur', '2026-12-19')] in ('Qualified', 'Fallback')
    entered = [(e['ledger'], e['city_key']) for e in store.entry_rows]
    assert ('fallback', entered[0][1]) in entered
    kl = next(r for r in store.decision_rows if r['city_key'] == 'kuala_lumpur' and r['target_date'] == '2026-12-19')
    assert kl['calibration_version'] == 'fl-cal-v2' and kl['calibration_promoted'] is False
    assert kl['calibration']['n'] == 28 and kl['model'] == 'ad4-d1_eve'   # the 10 dearer calls are not counted
    assert kl['calibration']['price_band'] == '0.20-0.30' and kl['calibration']['ask'] == 0.20
    assert all(r['policy_version'] == 'freeze-ledger-v2' for r in store.decision_rows)
    n = len(store.decision_rows)
    again = fl.cmd_decide(store, args, capture_book=fake_capture, budget=budget, clock=clock)
    assert again['due'] == 0 and again['missed'] == 0 and len(store.decision_rows) == n


def test_the_runner_dry_run_writes_nothing():
    import argparse
    import freeze_ledger_run as fl
    store = Memory()
    calls = []

    def capture(order, persist=True):
        calls.append(persist)
        return fake_capture(order)

    fl.cmd_decide(store, argparse.Namespace(at=None, dry_run=True), capture_book=capture,
                  budget=lambda b, s, now: budget_order(b, s, now=dt.datetime.now(UTC)), clock=lambda: AT)
    assert store.decision_rows == [] and store.entry_rows == [] and calls and not any(calls)


def test_freezeledger_never_reads_a_derived_no_price_or_a_midpoint():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1] / 'scripts'
    for path in list((root / 'freeze_ledger').glob('*.py')) + [root / 'freeze_ledger_run.py']:
        src = path.read_text()
        for banned in ('derived_no_scenario', '1 - bid', '1-bid', 'midpoint', 'mid_price', 'book_mark', 'last_trade'):
            assert banned not in src, (path.name, banned)


def test_the_freeze_clock_is_the_tick_d1_eve_clock():
    import pathlib
    import re
    src = (pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'tick.py').read_text()
    assert re.search(r'"d1_eve":\s*\(-1,\s*18,\s*0\)', src) and policy.FREEZE_LOCAL == (-1, 18, 0)
    # Named exactly: a glob's first match follows directory order, and
    # 20261224130000_the_tick_has_room_for_freeze_ledger.sql matches too (CI on #602).
    mig = (pathlib.Path(__file__).resolve().parents[1] / 'supabase' / 'migrations'
           / '20261224120000_freeze_ledger.sql')
    text = mig.read_text()
    for rule in ("interval '75 minutes'", 'spent + new.cost > 5.00', '30.00 + coalesce(sum(s.pnl), 0)'):
        assert rule in text
    assert json.dumps(str(policy.DAILY_CAP)) == '"5.00"' and policy.BANKROLL == Decimal('30.00')


def test_a_repeated_call_counts_once_in_the_history():
    from freeze_ledger import calibration
    rows = [{'checkpoint_id': 'b', 'city_key': 'x', 'target_date': '2026-12-01', 'decided_at': '2026-11-30T17:00:00+00:00', 'hit': False},
            {'checkpoint_id': 'a', 'city_key': 'x', 'target_date': '2026-12-01', 'decided_at': '2026-11-30T16:00:00+00:00', 'hit': True},
            {'checkpoint_id': 'c', 'city_key': 'x', 'target_date': '2026-12-02', 'decided_at': '2026-12-01T16:00:00+00:00', 'hit': False}]
    first = calibration.first_calls(rows)
    assert [r['checkpoint_id'] for r in first] == ['a', 'c']


def _archive(root, tables):
    import csv as _csv, gzip as _gzip, os as _os
    for table, rows in tables.items():
        folder = _os.path.join(root, 'data', 'mirror', table)
        _os.makedirs(folder, exist_ok=True)
        name = 'cities-2026-12-18.csv.gz' if table == 'cities' else f'{table}-x.csv.gz'
        with _gzip.open(_os.path.join(folder, name), 'wt', newline='') as handle:
            w = _csv.DictWriter(handle, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def test_the_replay_never_looks_ahead_blocks_a_cold_start_and_counts_books_only_inside_the_window(tmp_path):
    import freeze_ledger_replay as replay
    outcomes, checkpoints = [], []
    for i in range(16):                       # one city, 16 days; day 12 settles after days 13 and 14 are decided
        day = dt.date(2026, 11, 1) + dt.timedelta(days=i)
        decided = dt.datetime.combine(day - dt.timedelta(days=1), dt.time(10), UTC)
        settled = decided + dt.timedelta(days=2 if i == 12 else 0, hours=12)
        outcomes.append({'checkpoint_id': f'c{i}', 'city_key': 'x', 'target_date': str(day), 'checkpoint': 'd1_eve',
                         'decided_at': decided.isoformat(), 'n_bands': '8', 'hit': str(i % 2 == 0),
                         'settled_at': settled.isoformat()})
        checkpoints.append({'checkpoint_id': f'c{i}', 'checkpoint': 'd1_eve', 'top_band_id': f'b{i}'})
    _archive(tmp_path, {
        'fact_checkpoint_outcome': outcomes, 'prediction_checkpoints': checkpoints,
        'cities': [{'city_key': 'x', 'timezone': 'UTC', 'status': 'active'}],
        'bands': [{'band_id': f'b{i}', 'token_yes': f'y{i}', 'token_no': f'n{i}'} for i in range(16)],
        # day 14's window is 13 Nov 18:00-19:15 UTC: both tokens inside; day 15's NO book is 2 minutes late
        'paper_book_evidence': [{'token_id': 'y14', 'observed_at': '2026-11-14T18:05:00+00:00'},
                                {'token_id': 'n14', 'observed_at': '2026-11-14T18:06:00+00:00'},
                                {'token_id': 'y15', 'observed_at': '2026-11-15T18:10:00+00:00'},
                                {'token_id': 'n15', 'observed_at': '2026-11-15T19:17:00+00:00'}],
        'book_snapshots_full': [{'band_id': 'b14', 'observed_at': '2026-11-14T17:59:00+00:00'}]})
    rows = replay.calls(str(tmp_path))
    scored, cold = replay.score(rows)
    assert [r['target_date'] for r in cold] == [str(dt.date(2026, 11, 1) + dt.timedelta(days=i)) for i in range(12)]
    # day 12 (13 Nov) sees days 0-11; days 13 and 14 do not see day 12, which had not settled; day 15 sees all
    assert [(r['target_date'], r['city_n']) for r in scored] == [
        ('2026-11-13', 12), ('2026-11-14', 12), ('2026-11-15', 13), ('2026-11-16', 15)]
    cover = replay.coverage(str(tmp_path), rows, {'x': {'timezone': 'UTC'}})
    assert cover['both_direct_books_in_window'] == 1 and cover['direct_yes_book_in_window'] == 2
    assert cover['direct_no_book_in_window'] == 1 and cover['band_snapshot_in_window'] == 0


def test_the_trade_date_audit_prices_nothing_it_cannot_and_a_late_run_enters_nothing(tmp_path):
    import freeze_ledger_replay as replay
    history = [{'checkpoint_id': f'{c}{i}', 'city_key': c, 'target_date': str(dt.date(2026, 12, 1) + dt.timedelta(days=i)),
                'checkpoint': 'd1_eve', 'decided_at': f'2026-12-{i + 1:02d}T00:00:00+00:00', 'n_bands': '8',
                'hit': str(i % 3 == 0), 'settled_at': f'2026-12-{i + 1:02d}T12:00:00+00:00'}
               for i in range(14) for c in ('tokyo', 'paris')]
    city = lambda k, zone, icao: {'city_key': k, 'timezone': zone, 'status': 'active', 'icao': icao}
    _archive(tmp_path, {
        'fact_checkpoint_outcome': history,
        'cities': [city('tokyo', 'Asia/Tokyo', 'RJTT'), city('paris', 'Europe/Paris', 'LFPG'),
                   city('wellington', 'Pacific/Auckland', 'NZWN'), city('lima', 'America/Lima', 'SPJC')],
        # Tokyo's window for 19 Dec: 18 Dec 09:00-10:15 UTC; Paris's: 18 Dec 17:00-18:15 UTC
        'prediction_checkpoints': [
            {'checkpoint_id': 't', 'city_key': 'tokyo', 'target_date': '2026-12-19', 'checkpoint': 'd1_eve',
             'decided_at': '2026-12-18T09:01:00+00:00', 'top_band_id': 'bt', 'inputs_ok': 'True', 'block_reason': ''},
            {'checkpoint_id': 'p', 'city_key': 'paris', 'target_date': '2026-12-19', 'checkpoint': 'd1_eve',
             'decided_at': '2026-12-18T17:02:00+00:00', 'top_band_id': 'bp', 'inputs_ok': 'True', 'block_reason': ''}],
        'bands': [{'band_id': 'bt', 'token_yes': 'ty', 'token_no': 'tn'}, {'band_id': 'bp', 'token_yes': 'py', 'token_no': 'pn'}],
        'paper_book_evidence': [{'token_id': 'ty', 'observed_at': '2026-12-18T09:05:00+00:00'},
                                {'token_id': 'tn', 'observed_at': '2026-12-18T09:05:30+00:00'},
                                {'token_id': 'py', 'observed_at': '2026-12-18T17:05:00+00:00'},
                                {'token_id': 'pn', 'observed_at': '2026-12-18T16:59:00+00:00'}]})   # before the window
    rows = replay.calls(str(tmp_path))
    cities, _ = replay.latest_cities(str(tmp_path))
    late = dt.datetime(2026, 12, 19, 19, 0, tzinfo=UTC).timestamp()
    a = replay.audit(str(tmp_path), '2026-12-19', late, rows, cities)
    got = {r['city_key']: r for r in a['rows']}
    assert got['tokyo']['decision'] == 'Priceable' and got['tokyo']['city_n'] == 14
    assert got['paris']['decision'] == 'Unpriced' and 'NO' in got['paris']['reason']
    assert got['wellington']['decision'] == 'Blocked' and 'research-only' in got['wellington']['reason']
    assert got['lima']['decision'] == 'Blocked' and 'no usable' in got['lima']['reason']
    assert a['late_at_audit'] == 4 and a['a_run_now'].startswith('no entry')
    early = replay.audit(str(tmp_path), '2026-12-19', dt.datetime(2026, 12, 18, 9, 30, tzinfo=UTC).timestamp(), rows, cities)
    assert early['late_at_audit'] == 1 and not early['a_run_now'].startswith('no entry')   # only Wellington's window is over


# ---------------------------------------------------------------------------
# the tick wiring (19 Dec, approved by Hassan)
# ---------------------------------------------------------------------------
def _tick_steps():
    import pathlib
    import yaml
    root = pathlib.Path(__file__).resolve().parents[1]
    doc = yaml.safe_load((root / '.github' / 'workflows' / 'tick.yml').read_text())
    return next(iter(doc['jobs'].values()))['steps']


def test_the_tick_runs_ptw_then_freezeledger_right_after_the_checkpoints():
    steps = _tick_steps()
    ids = [s.get('id') for s in steps]
    names = [s.get('name') for s in steps]
    order = ['ptw_fit', 'ptw_infer', 'fl_decide', 'ptw_score', 'fl_settle', 'fl_report']
    at = [ids.index(i) for i in order]
    assert at == sorted(at) and at == list(range(at[0], at[0] + 6)), 'in this order, one after another'
    # 25 Dec: only the 45 s prices-first step comes between (All-City NO refuses a quote over 120 s old)
    assert ids[at[0] - 1] == 'side_capture' and int(steps[at[0] - 1]['run'].split('timeout ')[1].split()[0]) <= 45
    assert at[0] == names.index('Checkpoints') + 2, 'decided inside the d1_eve window, before the slower stages'
    commands = {'ptw_fit': 'ptw_run.py fit', 'ptw_infer': 'ptw_run.py infer', 'fl_decide': 'freeze_ledger_run.py decide',
                'ptw_score': 'ptw_run.py score', 'fl_settle': 'freeze_ledger_run.py settle',
                'fl_report': 'freeze_ledger_run.py report'}
    for sid, command in commands.items():
        s = steps[ids.index(sid)]
        assert s['continue-on-error'] is True and '!cancelled()' in s['if']
        assert 'timeout ' in s['run'] and command in s['run'] and int(s['timeout-minutes']) >= 1
        backstop = int(s['run'].split('timeout ')[1].split()[0])
        assert backstop < int(s['timeout-minutes']) * 60, 'the shell backstop ends the run before the step timeout'
        if sid == 'ptw_score':
            assert "dry_run != 'true'" in s['if'], 'score writes, so a rehearsal skips it'
        else:
            assert '--dry-run' in s['run'] and s['env']['TICK_DRY_RUN'] == '${{ github.event.inputs.dry_run }}'
    # 26 Dec: cycles for later freezes wait until All-City NO has read its quotes
    assert ids.index('ptw_ahead') > ids.index('acn_run') and '--dry-run' in steps[ids.index('ptw_ahead')]['run']
    report = next(s for s in steps if s.get('name') == 'Report research stage failures')
    for sid in order + ['ptw_ahead']:
        assert f"steps.{sid}.outcome == 'failure'" in report['if'], 'a failed stage is reported, not hidden'


def test_the_tick_offers_the_engine_only_through_the_verified_mount():
    steps = _tick_steps()
    prep = next(s for s in steps if s.get('name') == 'Prepare verified private weather captures')
    assert '--with-ptw-engine' in prep['run']
    assert all('AD4_PTW_ENGINE_ROOT' not in str(s.get('env', {})) for s in steps), 'set only by the mount'


def test_the_tick_steps_pass_dry_run_and_at_as_arguments(tmp_path):
    import os
    import stat
    import subprocess
    steps = _tick_steps()
    s = next(x for x in steps if x.get('id') == 'fl_decide')
    fake = tmp_path / '.venv' / 'bin' / 'python'
    fake.parent.mkdir(parents=True)
    fake.write_text('#!/bin/bash\necho "$@"\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    for dry, at, expect in (('true', '2026-12-19T15:36:00Z', 'scripts/freeze_ledger_run.py decide --dry-run --at 2026-12-19T15:36:00Z'),
                            ('false', '', 'scripts/freeze_ledger_run.py decide'),
                            ('', '', 'scripts/freeze_ledger_run.py decide')):
        env = {**os.environ, 'TICK_DRY_RUN': dry, 'TICK_AT': at}
        out = subprocess.run(['bash', '--noprofile', '--norc', '-eo', 'pipefail', '-c', s['run']],
                             cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
        assert out.returncode == 0 and out.stdout.strip() == expect, out.stdout + out.stderr


def test_the_ledger_and_forecast_tables_are_mirrored():
    import mirror_to_repo as mirror
    expected = {'freeze_ledger_decisions': 'decided_at', 'freeze_ledger_entries': 'entered_at',
                'freeze_ledger_settlements': 'settled_at', 'freeze_ledger_reports': 'built_at',
                'ptw_inputs': 'recorded_at', 'ptw_fits': 'recorded_at', 'ptw_forecasts': 'frozen_at',
                'ptw_scores': 'scored_at'}
    for table, time in expected.items():
        assert mirror.TABLES[table] == {'kind': 'append', 'time': time, 'pk': mirror.TABLES[table]['pk']}
        assert table not in mirror.NOT_MIRRORED


def test_the_engine_root_is_offered_only_when_its_manifest_is_mounted(tmp_path, monkeypatch):
    import sys
    import private_capture_prepare as prep
    assert prep.ptw_engine_root(tmp_path) is None
    engine = tmp_path / 'engines' / 'polytherm_weather'
    engine.mkdir(parents=True)
    (engine / 'MANIFEST.json').write_text('{}')
    assert prep.ptw_engine_root(tmp_path) == str(engine)
    for mounted in (str(engine), None):
        out = tmp_path / f'env-{bool(mounted)}'
        monkeypatch.setenv('GITHUB_ENV', str(out))
        seen = {}

        def fake(*a, _m=mounted, **k):
            seen.update(k)
            return {'root': str(tmp_path), 'commit': 'c' * 40, 'files': 1, 'rows': 1, 'training': False,
                    'models': False, 'research': False, 'history': [], 'checkpoints': [], 'ptw_engine': _m}
        monkeypatch.setattr(prep, 'prepare', fake)
        monkeypatch.setattr(sys, 'argv', ['private_capture_prepare.py', '--private-root', str(tmp_path / 'm'),
                                          '--github-env', '--with-ptw-engine'])
        assert prep.main() == 0
        assert seen['include_ptw_engine'] is True
        assert ('AD4_PTW_ENGINE_ROOT=' + str(engine) in out.read_text()) is bool(mounted)
        if not mounted:
            assert 'AD4_PTW_ENGINE_ROOT' not in out.read_text()


def test_the_fit_step_catches_up_first_and_reports_a_failed_catchup(tmp_path):
    import os
    import re
    import stat
    import subprocess
    s = next(x for x in _tick_steps() if x.get('id') == 'ptw_fit')
    backstops = [int(n) for n in re.findall(r'timeout (\d+) ', s['run'])]
    assert len(backstops) == 2 and sum(backstops) < int(s['timeout-minutes']) * 60
    fake = tmp_path / '.venv' / 'bin' / 'python'
    fake.parent.mkdir(parents=True)
    fake.write_text('#!/bin/bash\necho "$@" >> calls.txt\n[ "$2" = catchup ] && exit "${CATCHUP_RC:-0}"\nexit 0\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    for rc in ('0', '3'):
        (tmp_path / 'calls.txt').unlink(missing_ok=True)
        env = {**os.environ, 'TICK_DRY_RUN': 'false', 'TICK_AT': '', 'CATCHUP_RC': rc}
        out = subprocess.run(['bash', '--noprofile', '--norc', '-eo', 'pipefail', '-c', s['run']],
                             cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
        calls = (tmp_path / 'calls.txt').read_text().splitlines()
        assert calls == ['scripts/ptw_run.py catchup --days 3 --budget 35 --workers 4', 'scripts/ptw_run.py fit']
        assert out.returncode == int(rc), 'the fit runs either way; a failed catch-up fails the step'


def test_the_catchup_backstop_covers_its_budget_and_one_request():
    """22:36Z, 19 Dec: the catch-up ran past its 70 s backstop (exit 124) and
    saved nothing. No request starts after the budget, and one request lasts
    at most CATCHUP_REQUEST_S, so the backstop must cover both, with room to
    start up and save the last chunk."""
    import re
    import ptw_run
    s = next(x for x in _tick_steps() if x.get('id') == 'ptw_fit')
    backstop, budget = map(int, re.search(r'timeout (\d+) \S+ scripts/ptw_run\.py catchup .*--budget (\d+)',
                                          s['run']).groups())
    assert backstop >= budget + ptw_run.CATCHUP_REQUEST_S + 15


# --------------------------------------------------------------------------
# fl-cal-v2: the probability counts only calls the market priced alike (20 Dec)
# --------------------------------------------------------------------------
def _calls(n, hit_every, ask, month=11, city='chicago'):
    return [{'city_key': city, 'target_date': f'2026-{month:02d}-{d:02d}', 'hit': d % hit_every == 0, 'ask': ask,
             'settled_at': dt.datetime(2026, month, d + 1, 8, tzinfo=UTC).timestamp()} for d in range(1, n + 1)]


CHICAGO_AT = dt.datetime(2026, 12, 20, 0, 36, tzinfo=UTC).timestamp()


def test_a_cheap_top_bucket_is_priced_from_cheap_calls_not_the_city_average():
    """Chicago 20 Dec: YES on 44-45 F at 19.2c. Chicago's top bucket won often when
    the market agreed (asked 50-70c) and rarely when it was cheap; v1 averaged the two."""
    history = _calls(20, 1, 0.60, month=10) + _calls(20, 10, 0.17)   # dear: all won; cheap: 2 of 20
    v1 = calibration.conservative(*calibration.history(history, 'chicago', '2026-12-20', CHICAGO_AT))
    v2 = calibration.conservative_at_price(history, 'chicago', '2026-12-20', CHICAGO_AT, 0.192)
    assert v2['version'] == 'fl-cal-v2' and v2['price_band'] == '0.10-0.20' and v2['n'] == 20
    assert v1['p_yes'] > 0.192 + 0.07          # v1: a YES "edge" at 19.2c
    assert v2['p_yes'] < 0.192                 # v2: no YES edge at 19.2c
    assert v2['p_no'] > v1['p_no']


def test_v2_never_counts_a_call_settled_after_the_decision():
    late = [dict(c, settled_at=CHICAGO_AT + 1) for c in _calls(20, 1, 0.15, month=12)]
    out = calibration.conservative_at_price(_calls(12, 4, 0.15) + late, 'chicago', '2026-12-20', CHICAGO_AT, 0.15)
    assert out['n'] == 12 and out['pool_n'] == 12


def test_v2_blocks_without_an_ask_or_with_too_few_calls_at_that_price():
    import pytest
    history = _calls(28, 3, 0.25)
    for ask in (None, 0, 1, 'x'):
        with pytest.raises(calibration.ColdStart, match='no YES ask'):
            calibration.conservative_at_price(history, 'chicago', '2026-12-20', CHICAGO_AT, ask)
    with pytest.raises(calibration.ColdStart, match='at YES ask 0.50-0.70'):
        calibration.conservative_at_price(history + _calls(11, 2, 0.55, month=10), 'chicago', '2026-12-20',
                                          CHICAGO_AT, 0.55)


def test_price_bands_cover_every_ask_once():
    assert [calibration.price_band(a) for a in (0.001, 0.0999, 0.10, 0.45, 0.69, 0.70, 0.999)] == [0, 0, 1, 4, 5, 6, 6]


def test_a_polytherm_call_is_blocked_under_v2_until_it_records_prices(monkeypatch):
    import freeze_ledger.build as b
    monkeypatch.setattr(b.selection, 'choose', lambda *a: ('ptw-fitted', {'why': 'test'}))
    cand = b.candidate('chicago', '2026-12-20', {'icao': 'KORD', 'zone': 'America/Chicago'},
                       ad4_calls={}, ptw_forecasts={('chicago', '2026-12-20'): {
                           'forecast_id': 'f1', 'model': 'fitted-weather', 'pick_band_id': 'mchicago-32',
                           'pick_prob': 0.4, 'model_version': 'v', 'frozen_at': '2026-12-20T00:00:00Z'}},
                       matched=[], ad4_outcomes=[], ptw_outcomes=[],
                       markets={('chicago', '2026-12-20'): [{'market_id': 'mchicago', 'unit': 'C'}]},
                       bands_by_market={'mchicago': band_rows('mchicago')},
                       now=dt.datetime(2026, 12, 20, 0, 36, tzinfo=UTC))
    assert cand['model'] == 'ptw-fitted' and 'fl-cal-v2' in cand['block'] and cand['calibration'] is None


def test_the_call_ask_is_the_one_recorded_on_the_calls_own_bucket():
    from freeze_ledger.build import call_ask
    call = {'top_band_id': 'b1', 'market': {'b1': {'ask': 0.19, 'bid': 0.17}, 'b2': {'ask': 0.5}}}
    assert call_ask(call) == 0.19
    assert call_ask({'top_band_id': 'b3', 'market': call['market']}) is None
    assert call_ask({'top_band_id': 'b1', 'market': None}) is None


def test_a_city_day_v1_decided_is_not_decided_again_and_v1_entries_still_settle(monkeypatch):
    import argparse
    import freeze_ledger.store as st
    import freeze_ledger_run as fl
    seen = {}
    monkeypatch.setattr(st, 'rest', lambda table, params: seen.setdefault(table, params) and [])
    st.Store.decided(object.__new__(st.Store), policy.VERSIONS, ['2026-12-20'])
    assert seen['freeze_ledger_decisions']['policy_version'] == 'in.(freeze-ledger-v2,freeze-ledger-v1)'

    class Books:
        asked = []

        def book(self, version):
            self.asked.append(version)
            return [{'entry_id': f'e-{version}', 'state': 'open', 'band_id': 'b'}]

        def band_resolution(self, ids):
            return {}
    out = fl.cmd_settle(Books(), argparse.Namespace(dry_run=True))
    assert set(Books.asked) == {'freeze-ledger-v1', 'freeze-ledger-v2'} and out['open'] == 2


def test_v2_reads_every_settled_calls_ask_from_the_call_record_not_the_7_day_table(monkeypatch):
    """Codex on #609: prediction_checkpoints keeps 7 days, so joining asks there left every older outcome
    without one and fl-cal-v2 calibrated on a week. The asks come from checkpoint_call_record through
    call_record_history, which adds the archive's copy of what the record's prune moved out."""
    from freeze_ledger import store as fl_store
    reads = []

    def fake_rest_all(name, params, order=None, page_size=1000):
        reads.append(name)
        assert name == 'fact_checkpoint_outcome', name
        return [{'checkpoint_id': 'old', 'city_key': 'chicago', 'target_date': '2026-10-01',
                 'decided_at': '2026-09-30T23:00:00Z', 'hit': False, 'settled_at': '2026-10-02T06:00:00Z'},
                {'checkpoint_id': 'new', 'city_key': 'chicago', 'target_date': '2026-12-18',
                 'decided_at': '2026-12-17T23:00:00Z', 'hit': True, 'settled_at': '2026-12-19T06:00:00Z'}]

    def fake_history(name, params, *, rest_fn=None, rest_all_fn, order, **kw):
        reads.append(name)
        assert name == 'checkpoint_call_record' and rest_all_fn is fake_rest_all and rest_fn is not None
        assert dict(params)['checkpoint'] == 'eq.d1_eve'
        return [{'checkpoint_id': 'old', 'top_band_id': 'b1', 'market': {'b1': {'ask': 0.15}}},   # archived
                {'checkpoint_id': 'new', 'top_band_id': 'b2', 'market': {'b2': {'ask': 0.42}}}]

    monkeypatch.setattr(fl_store, 'rest_all', fake_rest_all)
    monkeypatch.setattr(fl_store.call_record_history, 'read', fake_history)
    out = {r['checkpoint_id']: r['ask'] for r in fl_store.Store.ad4_outcomes(object.__new__(fl_store.Store))}
    assert out == {'old': 0.15, 'new': 0.42}
    assert 'prediction_checkpoints' not in reads


def test_the_tick_mounts_the_call_record_archive_before_freezeledger_decides():
    import shlex
    steps = _tick_steps()
    prep = next(s for s in steps if 'scripts/private_capture_prepare.py' in s.get('run', ''))
    args = shlex.split(prep['run'])
    assert 'call_record' in args[args.index('--with-history') + 1].split(',')
    decide_step = next(s for s in steps if s.get('id') == 'fl_decide')
    assert steps.index(prep) < steps.index(decide_step)
