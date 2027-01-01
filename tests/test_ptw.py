"""PolyTherm fitted weather in ArbDesk4: contract ladder, engine gate, runner and storage.

The runner is exercised with tests/ptw_fake_engine.py (the PolyTherm engine
itself is private). If AD4_PTW_ENGINE_ROOT points at the reviewed private
engine, the last tests run the real model end to end.
"""
import datetime as dt
import hashlib
import json
import math
import os
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

import ptw_fake_engine as fake  # noqa: E402
from ptw import contract, engine as engine_mod, runner, cycles, store as store_mod  # noqa: E402


# --------------------------------------------------------------------------
# contract: labels, stored bounds, intervals
# --------------------------------------------------------------------------
@pytest.mark.parametrize('label,expected', [
    ('52°F to 53°F', (52, 53, False, False, 'F')),
    ('52-53°F', (52, 53, False, False, 'F')),
    ('52 to 53°F', (52, 53, False, False, 'F')),
    ('52–53°F', (52, 53, False, False, 'F')),
    ('11°C', (11, 11, False, False, 'C')),
    ('−3°C', (-3, -3, False, False, 'C')),
    ('-6°C or below', (None, -6, True, False, 'C')),
    ('39°F or below', (None, 39, True, False, 'F')),
    ('16°F or lower', (None, 16, True, False, 'F')),
    ('58°F or higher', (58, None, False, True, 'F')),
    ('49°F or above', (49, None, False, True, 'F')),
    ('57 or higher', (57, None, False, True, None)),
])
def test_every_label_shape_reads(label, expected):
    assert contract.parse_label(label) == expected


@pytest.mark.parametrize('label', ['<29°F', '52°F to 53°C', '53-52°F', 'hot', ''])
def test_unreadable_labels_are_refused(label):
    with pytest.raises(contract.LadderRefused):
        contract.parse_label(label)


def band(i, label, lo, hi, open_low=False, open_high=False):
    return {'band_id': f'b{i}', 'band_index': i, 'band_label': label, 'band_lo': lo, 'band_hi': hi,
            'open_low': open_low, 'open_high': open_high, 'token_yes': f'y{i}', 'token_no': f'n{i}',
            'condition_id': f'c{i}'}


def new_f_ladder():
    """The 19 Dec Fahrenheit form, stored the way ArbDesk4 stores it (hi exclusive)."""
    out = [band(0, '49°F or below', None, 50, open_low=True)]
    for i, a in enumerate(range(50, 60, 2), start=1):
        out.append(band(i, f'{a}°F to {a + 1}°F', a, a + 2))
    out.append(band(6, '60°F or higher', 60, None, open_high=True))
    return out


def test_new_fahrenheit_ladder_becomes_exact_c_intervals():
    lad = contract.ladder(new_f_ladder(), 'F')
    by = {b['bucket']: b for b in lad}
    b = by['52°F to 53°F']
    assert b['lowerC'] == pytest.approx((51.5 - 32) / 1.8) and b['upperC'] == pytest.approx((53.5 - 32) / 1.8)
    # 53.5 F starts the next bucket
    assert by['54°F to 55°F']['lowerC'] == pytest.approx(b['upperC'])
    assert math.isinf(lad[0]['lowerC']) and lad[0]['upperC'] == pytest.approx((49.5 - 32) / 1.8)
    assert math.isinf(lad[-1]['upperC']) and lad[-1]['lowerC'] == pytest.approx((59.5 - 32) / 1.8)


def test_celsius_ladder_and_identity_are_kept():
    rows = [band(0, '9°C or below', None, 10, open_low=True)] + \
           [band(i, f'{t}°C', t, t + 1) for i, t in enumerate(range(10, 15), start=1)] + \
           [band(6, '15°C or higher', 15, None, open_high=True)]
    lad = contract.ladder(list(reversed(rows)), 'C')
    assert [b['band_id'] for b in lad] == [f'b{i}' for i in range(7)]
    assert (lad[1]['lowerC'], lad[1]['upperC']) == (9.5, 10.5)
    assert lad[1]['token_yes'] == 'y1' and lad[1]['token_no'] == 'n1'


def test_stored_bounds_that_disagree_with_the_label_refuse_the_ladder():
    rows = new_f_ladder()
    rows[2] = band(2, '52°F to 53°F', 52, 53)          # stored as if inclusive: wrong
    with pytest.raises(contract.LadderRefused, match='disagree'):
        contract.ladder(rows, 'F')


def test_the_archived_legacy_or_lower_row_is_refused_not_guessed():
    rows = [band(0, '16°F or lower', None, 16, open_low=True), band(1, '17-18°F', 17, 19),
            band(2, '19°F or higher', 19, None, open_high=True)]
    with pytest.raises(contract.LadderRefused):
        contract.ladder(rows, 'F')


def test_gaps_missing_tails_and_unit_conflicts_are_refused():
    rows = new_f_ladder()
    del rows[3]
    with pytest.raises(contract.LadderRefused, match='gap'):
        contract.ladder(rows, 'F')
    with pytest.raises(contract.LadderRefused, match='low tail'):
        contract.ladder(new_f_ladder()[1:], 'F')
    with pytest.raises(contract.LadderRefused, match='unit'):
        contract.ladder(new_f_ladder(), 'C')


# --------------------------------------------------------------------------
# engine gate
# --------------------------------------------------------------------------
def make_engine_dir(tmp_path, body="VERSION='polytherm-weather-v1.1-station-weights'\nINTERFACE=1\n"):
    pkg = tmp_path / 'ptw_engine'
    pkg.mkdir()
    (pkg / '__init__.py').write_text(body)
    files = {'ptw_engine/__init__.py': hashlib.sha256((pkg / '__init__.py').read_bytes()).hexdigest()}
    manifest = {'engine': engine_mod.ENGINE_VERSION, 'interface': 1, 'sourcePin': engine_mod.SOURCE_PIN,
                'files': files}
    (tmp_path / 'MANIFEST.json').write_text(json.dumps(manifest))
    return tmp_path, hashlib.sha256((tmp_path / 'MANIFEST.json').read_bytes()).hexdigest()


def test_engine_refuses_when_not_mounted(monkeypatch):
    monkeypatch.delenv(engine_mod.ROOT_VARIABLE, raising=False)
    with pytest.raises(engine_mod.EngineUnavailable):
        engine_mod.load()


def test_engine_loads_only_the_reviewed_manifest(tmp_path):
    root, digest = make_engine_dir(tmp_path)
    assert engine_mod.load(root, digest).VERSION == engine_mod.ENGINE_VERSION
    with pytest.raises(engine_mod.EngineUnavailable, match='reviewed'):
        engine_mod.load(root, '0' * 64)


def test_a_changed_or_extra_engine_file_is_refused(tmp_path):
    root, digest = make_engine_dir(tmp_path)
    (root / 'ptw_engine' / '__init__.py').write_text("VERSION='x'\n")
    with pytest.raises(engine_mod.EngineUnavailable, match='differs'):
        engine_mod.load(root, digest)


def test_an_unlisted_module_is_refused(tmp_path):
    root, digest = make_engine_dir(tmp_path)
    (root / 'ptw_engine' / 'extra.py').write_text('')
    with pytest.raises(engine_mod.EngineUnavailable, match='differ'):
        engine_mod.load(root, digest)


def test_the_pinned_manifest_hash_is_a_real_digest():
    assert re.fullmatch(r'[0-9a-f]{64}', engine_mod.MANIFEST_SHA256)
    assert engine_mod.MANIFEST_SHA256 != '0' * 64


# --------------------------------------------------------------------------
# clock
# --------------------------------------------------------------------------
def test_the_freeze_is_the_tick_d1_eve_clock():
    src = (ROOT / 'scripts' / 'tick.py').read_text()
    assert re.search(r'"d1_eve":\s*\(-1,\s*18,\s*0\)', src)
    assert runner.FREEZE_LOCAL == (-1, 18, 0)
    mig = next((ROOT / 'supabase' / 'migrations').glob('*_ptw_fitted_weather.sql')).read_text()
    assert "target_date - 1 + time '18:00'" in mig and "interval '75 minutes'" in mig


def test_freeze_is_city_local_across_dst():
    # Kuala Lumpur, no DST: 18:00 MYT on 18 Dec = 10:00Z
    local, utc = runner.freeze_time('2026-12-19', 'Asia/Kuala_Lumpur')
    assert local == dt.datetime(2026, 12, 18, 18) and utc == dt.datetime(2026, 12, 18, 10, tzinfo=dt.timezone.utc)
    # London across the October change: 18:00 BST on 24 Oct = 17:00Z; 18:00 GMT on 25 Oct = 18:00Z
    assert runner.freeze_time('2026-10-25', 'Europe/London')[1].hour == 17
    assert runner.freeze_time('2026-10-26', 'Europe/London')[1].hour == 18
    # Lucknow's half-hour offset
    assert runner.freeze_time('2026-12-19', 'Asia/Kolkata')[1] == dt.datetime(2026, 12, 18, 12, 30, tzinfo=dt.timezone.utc)


def stations():
    return [('kuala_lumpur', 3.13, 101.55, 'Asia/Kuala_Lumpur', 'WMKK'),
            ('nyc', 40.78, -73.87, 'America/New_York', 'KLGA')]


def test_due_only_inside_the_window_and_never_twice():
    now = dt.datetime(2026, 12, 18, 10, 36, tzinfo=dt.timezone.utc)
    todo = runner.due(now, stations(), ['2026-12-19', '2026-12-20'], set())
    assert [(s[0], t) for s, t, _, _ in todo] == [('kuala_lumpur', '2026-12-19')]
    assert runner.due(now, stations(), ['2026-12-19'], {('kuala_lumpur', '2026-12-19')}) == []
    late = dt.datetime(2026, 12, 18, 11, 16, tzinfo=dt.timezone.utc)  # 76 minutes after the freeze
    assert runner.due(late, stations(), ['2026-12-19'], set()) == []


def test_a_late_dec_19_wake_makes_no_forecast():
    now = dt.datetime(2026, 12, 19, 6, 0, tzinfo=dt.timezone.utc)
    assert runner.due(now, stations(), ['2026-12-19'], set()) == []


def test_roster_excludes_incomplete_cities_with_a_reason():
    keep, excluded = runner.roster([
        {'city_key': 'a', 'icao': 'AAAA', 'timezone': 'UTC', 'latitude': 1, 'longitude': 2, 'status': 'active'},
        {'city_key': 'b', 'icao': '', 'timezone': 'UTC', 'latitude': 1, 'longitude': 2, 'status': 'active'},
        {'city_key': 'c', 'icao': 'CCCC', 'timezone': 'Mars/Base', 'latitude': 1, 'longitude': 2, 'status': 'active'},
        {'city_key': 'd', 'icao': 'DDDD', 'timezone': 'UTC', 'latitude': 1, 'longitude': 2, 'status': 'retired'}])
    assert [s[0] for s in keep] == ['a']
    assert {e['city_key'] for e in excluded} == {'b', 'c'}


# --------------------------------------------------------------------------
# cycles
# --------------------------------------------------------------------------
def test_cycles_fall_back_per_station_and_record_every_attempt():
    calls = []

    def get(url):
        calls.append(url)
        n = url.count('%2C') // 2 + 1  # stations in the request
        newest = 'run=2026-12-17T12%3A00' in url
        return [{'ok': not newest, 'max': 30.0} for _ in range(n)] if n > 1 else {'ok': not newest, 'max': 30.0}

    clock = iter([dt.datetime(2026, 12, 18, 10, 36, s, tzinfo=dt.timezone.utc) for s in range(60)])
    sel, receipts = cycles.fetch_day(fake, [s[:4] for s in stations()], dt.date(2026, 12, 18), get,
                                     clock=lambda: next(clock))
    assert set(sel['nyc']) == set(fake.FAMILIES)
    ifs = [r for r in receipts if r['family'] == 'ecmwf_ifs025' and r['city_key'] == 'nyc']
    assert [r['accepted'] for r in ifs] == [False, True] and ifs[1]['fallback'] is True
    assert all('key=' not in r['source_url'].lower() for r in receipts)


def test_a_network_failure_is_a_refused_cycle_not_a_crash():
    def get(url):
        raise TimeoutError('slow')
    sel, receipts = cycles.fetch_day(fake, [stations()[0][:4]], dt.date(2026, 12, 18), get)
    assert sel == {'kuala_lumpur': {}} and receipts and not any(r['accepted'] for r in receipts)


# --------------------------------------------------------------------------
# labels, training, fit, forecast
# --------------------------------------------------------------------------
def c_bands(prefix=''):
    rows = [band(0, '25°C or below', None, 26, open_low=True)] + \
           [band(i, f'{t}°C', t, t + 1) for i, t in enumerate(range(26, 36), start=1)] + \
           [band(11, '36°C or higher', 36, None, open_high=True)]
    for r in rows:
        r['band_id'] = prefix + r['band_id']
    return rows


def packets(maxima):
    return {f: {'ok': True, 'max': m} for f, m in zip(fake.FAMILIES, maxima)}


NOW = dt.datetime(2026, 12, 18, 10, 36, tzinfo=dt.timezone.utc)


def history(days=33, cities=('kuala_lumpur', 'nyc')):
    inputs, markets, bands_by, res = [], [], {}, {}
    st = {s[0]: s for s in stations()}
    for k in range(days):
        d = dt.date(2026, 11, 15) + dt.timedelta(days=k)
        for j, c in enumerate(cities):
            mx = 30 + j + (k % 3)
            inputs.append(dict(runner.input_row(fake, st[c], d, packets((mx, mx + 1, mx - 1)), [], 'forecast',
                                                runner.FORWARD, NOW), input_id=f'i{c}{k}'))
            mid = f'm{c}{k}'
            markets.append({'market_id': mid, 'city_key': c, 'resolution_date': str(d), 'unit': 'C',
                            'resolution_verified_at': (dt.datetime.combine(d + dt.timedelta(days=1), dt.time(8),
                                                                           dt.timezone.utc)).isoformat()})
            bands_by[mid] = c_bands(mid)
            res[mid] = {'resolution_state': 'confirmed', 'winning_band_id': f'{mid}b{mx - 25}'}
    return inputs, markets, bands_by, res


def test_labels_need_a_unique_verified_winner_and_its_verification_time():
    _, markets, bands_by, res = history(days=2)
    res[markets[0]['market_id']] = {'resolution_state': 'disputed', 'winning_band_id': None}
    markets[1] = dict(markets[1], resolution_verified_at=None)
    labels, excluded = runner.labels(fake, markets, bands_by, res)
    assert len(labels) == 2 and {e['reason'] for e in excluded} == {'no unique verified venue winner',
                                                                     'verification time not recorded'}
    lab = labels[('kuala_lumpur', '2026-11-16')]
    assert (lab.lower_c, lab.upper_c) == (30.5, 31.5)


def test_training_uses_d32_to_d2_and_only_labels_verified_before_the_cutoff():
    inputs, markets, bands_by, res = history()
    labels, _ = runner.labels(fake, markets, bands_by, res)
    target = dt.date(2026, 12, 10)  # window 8 Nov .. 8 Dec
    cutoff = dt.datetime(2026, 12, 5, 9, tzinfo=dt.timezone.utc).timestamp()
    rows, excluded, mix = runner.training_rows(fake, inputs, labels, target, cutoff, {'kuala_lumpur', 'nyc'})
    assert max(r.weather.target_date for r in rows) == '2026-12-04'   # verified 5 Dec 08:00Z, an hour before the cutoff
    assert all(r.label.available_at < cutoff for r in rows) and mix == {runner.FORWARD: len(rows)}
    assert any(e['reason'] == 'label verified after the fit cutoff' for e in excluded)
    open_rows, _, _ = runner.training_rows(fake, inputs, labels, target, 1e12, {'kuala_lumpur', 'nyc'})
    assert max(r.weather.target_date for r in open_rows) == '2026-12-08'          # D-2
    late, _, _ = runner.training_rows(fake, inputs, labels, dt.date(2026, 12, 19), 1e12, {'kuala_lumpur', 'nyc'})
    assert min(r.weather.target_date for r in late) == '2026-11-17'                # D-32


def test_a_forward_input_beats_a_backfilled_one_for_the_same_day():
    inputs, markets, bands_by, res = history(days=1, cities=('nyc',))
    back = dict(inputs[0], cycle_policy=runner.BACKFILL, purpose='training_backfill', maxima_c={'x': 1})
    labels, _ = runner.labels(fake, markets, bands_by, res)
    rows, _, mix = runner.training_rows(fake, [back, inputs[0]], labels, dt.date(2026, 11, 25), 1e12, {'nyc'})
    assert mix == {runner.FORWARD: 1}


def fitted():
    inputs, markets, bands_by, res = history()
    labels, lx = runner.labels(fake, markets, bands_by, res)
    record, model = runner.fit(fake, stations(), inputs, labels, lx, dt.date(2026, 12, 19),
                               NOW.timestamp() - 3600, 'f' * 64)
    record['fit_id'] = 'fit-1'
    return record


def test_fit_records_its_panel_and_refuses_thin_history():
    record = fitted()
    assert record['status'] == 'fitted' and record['rows'] == 62 and record['dates'] == 31   # 17 Nov .. 17 Dec, two cities
    inputs, markets, bands_by, res = history(days=5)
    labels, lx = runner.labels(fake, markets, bands_by, res)
    thin, _ = runner.fit(fake, stations(), inputs, labels, lx, dt.date(2026, 12, 19), NOW.timestamp(), 'f' * 64)
    assert thin['status'] == 'refused' and 'Insufficient' in thin['refusal']


def kl_forecast(**over):
    st = stations()[0]
    saved = dict(runner.input_row(fake, st, dt.date(2026, 12, 19), packets((32.0, 33.0, 31.0)), [], 'forecast',
                                  runner.FORWARD, NOW), input_id='in-1')
    args = dict(station=st, target='2026-12-19', market={'market_id': 'mkl', 'unit': 'C'}, bands=c_bands(),
                input_row_saved=saved, fit_record=fitted(), training=None, cutoff=NOW.timestamp(),
                manifest_sha256='f' * 64)
    args.update(over)
    return runner.forecast(fake, **args)


def test_a_d1_eve_forecast_has_the_full_ladder_and_a_modal_pick():
    row = kl_forecast()
    assert row['model'] == 'fitted-weather' and row['block_reason'] is None
    assert abs(sum(row['probs'].values()) - 1) < 1e-9 and len(row['probs']) == 12
    assert row['pick_band_id'] == max(row['probs'], key=row['probs'].get)
    assert row['observed_max_c'] is None and 'not applicable' in row['observation_note']
    assert row['local_freeze_time'] == '2026-12-18T18:00:00'
    assert row['scheduled_at'] == '2026-12-18T10:00:00+00:00'


def test_forecasts_that_cannot_be_made_say_why():
    assert 'started' in kl_forecast(cutoff=dt.datetime(2026, 12, 18, 16, 1, tzinfo=dt.timezone.utc)
                                    .timestamp())['block_reason']
    assert 'single market' in kl_forecast(market=None)['block_reason']
    assert 'ladder refused' in kl_forecast(bands=c_bands()[1:])['block_reason']
    assert 'no fitted state' in kl_forecast(fit_record={'status': 'refused', 'refusal': 'thin'})['block_reason']
    late_fit = dict(fitted(), fit_cutoff=(NOW + dt.timedelta(minutes=1)).isoformat())
    assert 'not older' in kl_forecast(fit_record=late_fit)['block_reason']
    for blocked in (kl_forecast(market=None), kl_forecast(bands=[])):
        assert blocked['model'] == 'missing' and blocked['probs'] is None


def test_a_missing_family_uses_the_subset_fallback_labelled_as_such():
    st = stations()[0]
    part = dict(runner.input_row(fake, st, dt.date(2026, 12, 19),
                                 {f: {'ok': True, 'max': 32.0} for f in fake.FAMILIES[:2]}, [], 'forecast',
                                 runner.FORWARD, NOW), input_id='in-2')
    assert part['complete'] is False
    assert 'training panel' in kl_forecast(input_row_saved=part)['block_reason']
    row = kl_forecast(input_row_saved=part, training=['row'])
    assert row['model'] == fake.SUBSET_VERSION and row['subset_families'] == list(fake.FAMILIES[:2])


# --------------------------------------------------------------------------
# storage reads no prices
# --------------------------------------------------------------------------
def test_the_store_and_runner_never_read_a_price():
    for name in ('store.py', 'runner.py', 'cycles.py', 'contract.py'):
        src = (ROOT / 'scripts' / 'ptw' / name).read_text()
        code = '\n'.join(line for line in src.splitlines() if not line.lstrip().startswith('#'))
        code = re.sub(r'""".*?"""', '', code, flags=re.S)
        for word in ('best_ask', 'best_bid', 'book_snapshots', 'live_capture', 'price', 'favourite', 'quote'):
            assert word not in code, (name, word)


def test_forecast_columns_exist_in_the_migration():
    from ptw import store
    mig = (ROOT / 'supabase' / 'migrations' / '20261224100000_ptw_fitted_weather.sql').read_text()
    retry = (ROOT / 'supabase' / 'migrations' / '20261225090000_ptw_retry_after_refusal.sql').read_text()
    for col in store.FORECAST_COLUMNS + store.INPUT_COLUMNS + store.FIT_COLUMNS + ('detail',):
        assert re.search(rf'^\s+{col}\s', mig, re.M) or re.search(rf'add column if not exists {col}\s', retry), col


# --------------------------------------------------------------------------
# the real private engine, when it is mounted
# --------------------------------------------------------------------------
REAL = os.environ.get(engine_mod.ROOT_VARIABLE)


@pytest.mark.skipif(not REAL, reason='private PolyTherm engine not mounted')
def test_real_engine_end_to_end_with_the_runner():
    eng = engine_mod.load(REAL)
    import numpy as np
    rng = np.random.default_rng(3)
    st = {s[0]: s for s in stations()}
    inputs, markets, bands_by, res = [], [], {}, {}
    for k in range(33):
        d = dt.date(2026, 11, 15) + dt.timedelta(days=k)
        for j, c in enumerate(st):
            truth = 30 + j + rng.normal(0, 1.5)
            row = {'city_key': c, 'target_date': str(d), 'policy_version': runner.POLICY, 'cycle_policy': runner.FORWARD,
                   'complete': True, 'maxima_c': dict(zip(eng.FAMILIES, (truth + .3, truth + .9, truth - .4))),
                   'features': [float(x) for x in rng.normal(0, 1, 11)], 'peak_at': NOW.isoformat(),
                   'source_hashes': ['a', 'b', 'c'], 'input_id': f'{c}{k}'}
            inputs.append(row)
            mid = f'm{c}{k}'
            markets.append({'market_id': mid, 'city_key': c, 'resolution_date': str(d), 'unit': 'C',
                            'resolution_verified_at': (NOW - dt.timedelta(days=2)).isoformat()})
            bands_by[mid] = c_bands(mid)
            res[mid] = {'resolution_state': 'confirmed',
                        'winning_band_id': f'{mid}b{min(11, max(0, int(math.floor(truth + .5)) - 25))}'}
    labels, lx = runner.labels(eng, markets, bands_by, res)
    record, _ = runner.fit(eng, [s for s in stations()], inputs, labels, lx, dt.date(2026, 12, 19),
                           NOW.timestamp() - 60, engine_mod.MANIFEST_SHA256)
    assert record['status'] == 'fitted', record.get('refusal')
    record = json.loads(json.dumps(record))
    record['fit_id'] = 'f1'
    saved = dict(inputs[0], target_date='2026-12-19', input_id='x')
    row = runner.forecast(eng, station=st['kuala_lumpur'], target='2026-12-19', market={'market_id': 'm', 'unit': 'C'},
                          bands=c_bands(), input_row_saved=saved, fit_record=record, training=None,
                          cutoff=NOW.timestamp(), manifest_sha256=engine_mod.MANIFEST_SHA256)
    assert row['model'] == 'fitted-weather' and abs(sum(row['probs'].values()) - 1) < 1e-9
    assert row['pick_band_id'] == max(row['probs'], key=row['probs'].get)


def test_a_label_is_available_only_once_the_verdict_and_the_stamp_both_exist():
    _, markets, bands_by, res = history(days=1, cities=('nyc',))
    mid = markets[0]['market_id']
    res[mid] = dict(res[mid], confirmed_at='2026-11-17T09:00:00+00:00')   # verdict after the 16 Nov stamp
    labels, _ = runner.labels(fake, markets, bands_by, res)
    assert labels[('nyc', '2026-11-15')].available_at == dt.datetime(2026, 11, 17, 9, tzinfo=dt.timezone.utc).timestamp()


# --------------------------------------------------------------------------
# the command line, end to end on an in-memory store
# --------------------------------------------------------------------------
class MemoryStore:
    def __init__(self):
        inputs, markets, bands_by, res = history()
        self._inputs = [dict(r, purpose='forecast') for r in inputs]
        target = {'market_id': 'mkl19', 'city_key': 'kuala_lumpur', 'resolution_date': '2026-12-19', 'unit': 'C',
                  'resolution_verified_at': None}
        self._markets = markets + [target]
        self._bands = dict(bands_by, mkl19=c_bands('mkl19'))
        self._res = res
        self.fits, self.forecasts, self.saved_inputs = [], [], []

    def cities(self):
        return [{'city_key': c, 'icao': icao, 'timezone': z, 'latitude': la, 'longitude': lo, 'status': 'active'}
                for c, la, lo, z, icao in stations()]

    def markets(self, dates):
        return [dict(m) for m in self._markets if str(m['resolution_date']) in set(dates)]

    def bands(self, wanted, ids=True):
        return {i: self._bands[i] if ids else [{k: v for k, v in b.items() if k not in ('condition_id', 'token_yes', 'token_no')}
                                               for b in self._bands[i]] for i in wanted if i in self._bands}

    def resolutions(self, ids):
        return {i: self._res[i] for i in ids if i in self._res}

    def inputs(self, first, last):
        return self._read(first, last, store_mod.TRAINING_COLUMNS)

    def input_status(self, first, last):
        return [r if not r['complete'] else {k: v for k, v in r.items() if k != 'attempts'}
                for r in self._read(first, last, store_mod.STATUS_COLUMNS + ('attempts',))]

    def _read(self, first, last, columns):
        return [{k: r[k] for k in columns if k in r} for r in self._inputs + self.saved_inputs
                if str(first) <= r['target_date'] <= str(last)]

    def fits_for(self, policy, target):
        return sorted((f for f in self.fits if f['fit_for_target'] == target), key=lambda f: f.get('attempt') or 1)

    def fit_for(self, policy, target):
        rows = self.fits_for(policy, target)
        fitted = [f for f in rows if f['status'] == 'fitted']
        return fitted[0] if fitted else (rows[-1] if rows else None)

    def written(self, policy, dates):
        return {(f['city_key'], f['target_date']) for f in self.forecasts}

    def input_for(self, city, target, purpose='forecast'):
        rows = [r for r in self.saved_inputs
                if (r['city_key'], r['target_date'], r['purpose']) == (city, str(target), purpose)]
        return max(rows, key=lambda r: r['attempt']) if rows else None

    def save_input(self, row):
        saved = dict(row, input_id=f'saved{len(self.saved_inputs)}')
        self.saved_inputs.append(saved)
        return saved

    def save_fit(self, record):
        self.fits.append(json.loads(json.dumps(dict(record, fit_id='fit-cli', row_count=record['rows']))))

    def save_forecast(self, row):
        self.forecasts.append(row)


def test_the_command_line_fits_then_freezes_one_due_city(monkeypatch):
    import argparse
    import ptw_run
    store = MemoryStore()
    fit_args = argparse.Namespace(target='2026-12-19', at='2026-12-18T04:36:00Z', dry_run=False)
    assert ptw_run.cmd_fit(fake, store, fit_args, 'f' * 64)['status'] == 'fitted'
    assert ptw_run.cmd_fit(fake, store, fit_args, 'f' * 64)['status'] == 'exists'   # once a day
    assert store.fits[0]['fit_cutoff'] == '2026-12-18T04:36:00+00:00'

    def get(url):
        n = url.count('%2C') // 2 + 1
        return [{'ok': True, 'max': 32.0}] * n if n > 1 else {'ok': True, 'max': 32.0}

    infer_args = argparse.Namespace(at='2026-12-18T10:36:00Z', dry_run=False)
    # Another city's market of the same day: its buckets are not downloaded.
    store._markets.append({'market_id': 'mzz19', 'city_key': 'tokyo', 'resolution_date': '2026-12-19', 'unit': 'C',
                           'resolution_verified_at': None})
    asked, bands = [], store.bands
    monkeypatch.setattr(store, 'bands', lambda wanted, ids=True: asked.extend(wanted) or bands(wanted, ids))
    out = ptw_run.cmd_infer(fake, store, infer_args, 'f' * 64, get=get)
    assert out['due'] == 1 and [f['city_key'] for f in store.forecasts] == ['kuala_lumpur']
    made = store.forecasts[0]
    assert asked == ['mkl19']
    assert made['model'] == 'fitted-weather' and made['market_id'] == 'mkl19' and made['fit_id'] == 'fit-cli'
    assert made['input_id'] == 'saved0' and abs(sum(made['probs'].values()) - 1) < 1e-9
    assert ptw_run.cmd_infer(fake, store, infer_args, 'f' * 64, get=get)['due'] == 0   # never twice


def test_the_command_line_refuses_without_the_engine(monkeypatch, capsys):
    import ptw_run
    monkeypatch.delenv(engine_mod.ROOT_VARIABLE, raising=False)
    assert ptw_run.main(['infer', '--dry-run']) == 0
    assert '"refused"' in capsys.readouterr().out


def test_a_backfill_is_for_settled_past_days_only():
    import argparse
    import ptw_run
    today = dt.datetime.now(dt.timezone.utc).date()
    args = argparse.Namespace(first=str(today - dt.timedelta(days=3)), last=str(today - dt.timedelta(days=1)),
                              dry_run=True)
    with pytest.raises(SystemExit, match='past days'):
        ptw_run.cmd_backfill(fake, MemoryStore(), args, 'f' * 64, get=lambda url: {})


def test_score_and_accuracy_run_without_the_engine(monkeypatch, capsys):
    import common
    import ptw_run
    from ptw import store as store_mod
    logged = []

    class Fake:
        def score(self):
            return 2

        def accuracy(self):
            return {'accuracy': [{'win': 'all', 'split': 'all', 'n': 2}], 'coverage': [], 'reliability': []}

    monkeypatch.delenv(engine_mod.ROOT_VARIABLE, raising=False)
    monkeypatch.setattr(store_mod, 'Store', Fake)
    monkeypatch.setattr(common, 'log_run', lambda *a: logged.append(a))
    assert ptw_run.main(['score']) == 0 and json.loads(capsys.readouterr().out) == {'scored': 2}
    assert logged == [('ptw_score', 'ok', 2, {'scored': 2})]
    assert ptw_run.main(['accuracy']) == 0
    assert json.loads(capsys.readouterr().out)['accuracy'][0]['n'] == 2


def test_the_accuracy_is_scored_the_way_arbdesk4_scores_its_calls():
    acc = (ROOT / 'supabase' / 'migrations' / '20261224110000_ptw_accuracy.sql').read_text()
    ad4 = (ROOT / 'supabase' / 'migrations' / '20260926090000_hit_and_miss_scores_frozen_calls.sql').read_text()
    for rule in ("-ln(greatest(p.p_win, 1e-6))", "case when p.has_winner then 0 else 1 end",
                 "1 - 1.0 / p.n_bands else 1 + 1.0 / p.n_bands"):
        assert rule in acc
    for rule in ("-ln(greatest(p.p_win, 1e-6))", "case when p.ladder_has_winner then 0 else 1 end",
                 "1 - 1.0 / p.n_bands else 1 + 1.0 / p.n_bands"):
        assert rule in ad4
    assert "o.checkpoint = 'd1_eve'" in acc


# --------------------------------------------------------------------------
# catchup: the bounded backfill the tick runs (19 Dec)
# --------------------------------------------------------------------------
def _catchup_args(**k):
    import argparse
    return argparse.Namespace(**{'at': '2026-12-19T21:36:00Z', 'days': 2, 'budget': 35.0, 'workers': 1,
                                 'dry_run': False, **k})


def _record_days(monkeypatch, tried):
    import ptw_run

    def fake_day(eng, st, group, day, have, get, dry, out, deadline=None, monotonic=None, attempt=1):
        tried.append((str(day), group[0][0], attempt))
        return []
    monkeypatch.setattr(ptw_run, '_backfill_day', fake_day)


def _refused(url):
    return {'error': True, 'status': 400, 'reason': 'run not available'}


def _limited(url):
    """20 Dec, 07:36Z on the runner: Open-Meteo's daily limit."""
    return {'error': True, 'status': 429, 'reason': '{"reason":"Daily API request limit exceeded. Please try again"}'}


def test_catchup_takes_the_newest_missing_days_of_tomorrows_window(monkeypatch):
    import ptw_run
    store = MemoryStore()
    store._inputs = []
    tried = []
    _record_days(monkeypatch, tried)
    out = ptw_run.cmd_catchup(fake, store, _catchup_args(), 'f' * 64, get=_refused)
    # tomorrow is 20 Dec: its window is 18 Nov..18 Dec, cut to settled days (..17 Dec)
    assert out['window'] == ['2026-11-18', '2026-12-17']
    assert list(dict.fromkeys(d for d, _, _ in tried)) == ['2026-12-17', '2026-12-16'] and out['missing_days'] == 30
    assert len(tried) == 2 * len(stations()), 'one station-day a call'


def test_catchup_asks_only_for_the_stations_a_day_still_lacks(monkeypatch):
    import ptw_run
    store = MemoryStore()
    store._inputs = [{'city_key': s[0], 'target_date': '2026-12-17', 'purpose': 'training_backfill',
                      'complete': True} for s in stations()]
    store._inputs.append({'city_key': stations()[0][0], 'target_date': '2026-12-16', 'purpose': 'training_backfill',
                          'complete': True})
    tried = []
    _record_days(monkeypatch, tried)
    ptw_run.cmd_catchup(fake, store, _catchup_args(days=1), 'f' * 64, get=_refused)
    assert sorted(c for _, c, _ in tried) == sorted(s[0] for s in stations()[1:])
    assert {d for d, _, _ in tried} == {'2026-12-16'}, 'a full day is skipped; a partial day asks the rest'


def test_catchup_saves_each_station_day_and_leaves_a_cut_one_for_the_next_run():
    """22:36Z, 19 Dec: one whole day ran past the step's 70 s backstop and the
    kill saved nothing. The budget is checked before every request; a finished
    station-day is saved, one the budget cut is not, and is asked again."""
    import ptw_run
    store = MemoryStore()
    store._inputs = []
    n = len(stations())
    assert n >= 2
    t = [0.0]
    asked = []

    def get(url):
        asked.append(url)
        t[0] += 10.0   # every request takes 10 s on this clock
        return _refused(url)
    per_day = sum(len(list(o)) for o in fake.CYCLES.values())   # requests for a station-day the API refuses
    budget = per_day * 10.0 - 1    # room for one whole station-day, not two
    out = ptw_run.cmd_catchup(fake, store, _catchup_args(days=1, budget=budget), 'f' * 64, get=get,
                              monotonic=lambda: t[0])
    assert out['rows'] == 1 and len(store.saved_inputs) == 1, 'the first saved, the cut ones not'
    assert out['stopped'] == f'budget: {n - 1} station-day(s) cut, not saved'
    assert out['requests'] == len(asked) and out['refusals'] and out['left_station_days'] == 30 * n - 1
    # the next run, with time to spare: the cut stations, nothing twice
    again = ptw_run.cmd_catchup(fake, store, _catchup_args(days=1, budget=budget), 'f' * 64, get=get,
                                monotonic=lambda: 0.0)
    assert again['tried'] == ['2026-12-17'] and again['stopped'] is None and again['rows'] == n - 1
    saved = [r['city_key'] for r in store.saved_inputs if r['target_date'] == '2026-12-17']
    assert sorted(saved) == sorted(s[0] for s in stations())


def test_catchup_saves_an_unserved_day_incomplete_so_it_is_never_asked_again():
    import ptw_run
    store = MemoryStore()
    store._inputs = []
    out = ptw_run.cmd_catchup(fake, store, _catchup_args(days=1), 'f' * 64, get=_refused)
    assert out['rows'] == len(stations()) and out['complete'] == 0 and out['stopped'] is None
    assert all(r['purpose'] == 'training_backfill' and r['cycle_policy'] == runner.BACKFILL and not r['complete']
               and r['attempt'] == 1 for r in store.saved_inputs)
    again = ptw_run.cmd_catchup(fake, store, _catchup_args(days=1), 'f' * 64, get=_refused)
    assert again['tried'] == ['2026-12-16'], 'the next run moves on to an older day'


def test_a_rate_limited_or_timed_out_station_day_is_asked_again_as_a_new_attempt():
    """20 Dec, 07:36Z: 144 requests refused by the daily limit, saved as
    incomplete and then counted as done. A transient refusal is now retried,
    as a new row with the next attempt, up to MAX_INPUT_ATTEMPTS in all."""
    import ptw_run
    store = MemoryStore()
    store._inputs = []
    n = len(stations())
    first = ptw_run.cmd_catchup(fake, store, _catchup_args(days=1), 'f' * 64, get=_limited)
    assert first['rows'] == n and first['complete'] == 0
    again = ptw_run.cmd_catchup(fake, store, _catchup_args(days=1), 'f' * 64, get=_limited)
    assert again['tried'] == ['2026-12-17'] and again['retried'] == n, 'the same day, asked again'
    assert {r['attempt'] for r in store.saved_inputs} == {1, 2}
    for _ in range(5):
        ptw_run.cmd_catchup(fake, store, _catchup_args(days=1), 'f' * 64, get=_limited)
    per_key = {}
    for r in store.saved_inputs:
        if r['target_date'] == '2026-12-17':
            per_key[r['city_key']] = max(per_key.get(r['city_key'], 0), r['attempt'])
    assert set(per_key.values()) == {ptw_run.MAX_INPUT_ATTEMPTS}, 'bounded: never past the last attempt'
    timed_out = ptw_run.cmd_catchup(fake, store, _catchup_args(days=1), 'f' * 64,
                                    get=lambda url: {'error': True, 'reason': 'ReadTimeout'})
    assert timed_out['tried'] == ['2026-12-16']


def test_transient_is_a_timeout_a_connection_failure_or_a_rate_limit_only():
    assert cycles.transient({'accepted': False, 'refusal': 'ReadTimeout'})
    assert cycles.transient({'accepted': False, 'refusal': 'ConnectionError'})
    assert cycles.transient({'accepted': False, 'refusal': 'x', 'status': 503})
    assert cycles.transient({'accepted': False, 'refusal': '{"reason":"Daily API request limit exceeded."}'})
    assert not cycles.transient({'accepted': False, 'refusal': 'run not available', 'status': 400})
    assert not cycles.transient({'accepted': False})                      # answered, not usable
    assert not cycles.transient({'accepted': True, 'refusal': 'ReadTimeout'})


def test_a_complete_retry_is_the_row_training_uses(monkeypatch):
    """Attempt 1 refused (incomplete), attempt 2 complete: training takes attempt 2."""
    rows = [{'city_key': 'a', 'target_date': '2026-12-10', 'policy_version': runner.POLICY, 'complete': False,
             'cycle_policy': runner.BACKFILL, 'attempt': 1},
            {'city_key': 'a', 'target_date': '2026-12-10', 'policy_version': runner.POLICY, 'complete': True,
             'cycle_policy': runner.BACKFILL, 'attempt': 2}]
    monkeypatch.setattr(runner, 'weather_of', lambda eng, row: 'weather' if row['complete'] else None)
    for order in (rows, rows[::-1]):
        _, excluded, _ = runner.training_rows(fake, order, {}, '2026-12-20', 1e12, {'a'})
        assert excluded == [{'key': 'a/2026-12-10', 'reason': 'no verified label'}], 'the complete one was chosen'


def test_the_catchup_asks_in_parallel_and_saves_every_station_day():
    import ptw_run
    store = MemoryStore()
    store._inputs = []
    out = ptw_run.cmd_catchup(fake, store, _catchup_args(days=2, workers=6), 'f' * 64, get=_refused)
    assert out['rows'] == 2 * len(stations()) and len(store.saved_inputs) == 2 * len(stations())
    assert len({(r['city_key'], r['target_date']) for r in store.saved_inputs}) == 2 * len(stations())


def test_catchup_dry_run_writes_nothing():
    import ptw_run
    store = MemoryStore()
    store._inputs = []
    out = ptw_run.cmd_catchup(fake, store, _catchup_args(days=1, dry_run=True), 'f' * 64, get=_refused)
    assert out['rows'] == len(stations()) and store.saved_inputs == []


def test_without_a_deadline_nothing_is_cut():
    calls = []
    cycles.fetch_day(fake, [s[:4] for s in stations()[:1]], dt.date(2026, 12, 17),
                     lambda url: calls.append(url) or _refused(url), monotonic=lambda: 1e12)
    assert calls, 'no deadline given, so every cycle is asked'


def _newest_refused(url):
    n = url.count('%2C') // 2 + 1
    newest = 'run=2026-12-17T12%3A00' in url
    return [{'ok': not newest, 'max': 30.0} for _ in range(n)] if n > 1 else {'ok': not newest, 'max': 30.0}


def _plain(receipts):
    return sorted((r['city_key'], r['family'], r['initialization_at'], r['fallback'], r['accepted'],
                   r.get('refusal')) for r in receipts)


def test_by_family_selects_and_records_exactly_what_one_after_another_does():
    group = [s[:4] for s in stations()]
    day = dt.date(2026, 12, 18)
    sel_a, rec_a = cycles.fetch_day(fake, group, day, _newest_refused)
    sel_b, rec_b = cycles.fetch_day_by_family(fake, group, day, _newest_refused)
    assert sel_a == sel_b and _plain(rec_a) == _plain(rec_b)
    assert [r['family'] for r in rec_b] == sorted((r['family'] for r in rec_b), key=list(fake.CYCLES).index)


def test_by_family_asks_the_families_side_by_side():
    """12:38Z and 15:38Z, 20 Dec: infer asked the families one after another
    and was killed at 100 s with nothing saved."""
    import threading
    lock, now, most = threading.Lock(), [0], [0]
    gate = threading.Barrier(len(fake.CYCLES), timeout=5)

    def get(url):
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        try:
            gate.wait()
        except threading.BrokenBarrierError:
            pass
        with lock:
            now[0] -= 1
        return _newest_refused(url)
    cycles.fetch_day_by_family(fake, [s[:4] for s in stations()], dt.date(2026, 12, 18), get)
    assert most[0] == len(fake.CYCLES)


def test_by_family_stops_at_the_deadline_and_records_the_miss():
    calls = []
    group = [s[:4] for s in stations()]
    sel, receipts = cycles.fetch_day_by_family(fake, group, dt.date(2026, 12, 18),
                                               lambda url: calls.append(url) or _newest_refused(url),
                                               deadline=10.0, monotonic=lambda: 11.0)
    assert calls == [] and sel == {s[0]: {} for s in group}
    assert {(r['city_key'], r['family']) for r in receipts} == {(s[0], f) for s in group for f in fake.CYCLES}
    assert all(r['refusal'] == cycles.OUT_OF_TIME and not r['accepted'] for r in receipts)


def test_a_stop_at_the_deadline_keeps_what_was_received():
    ticks = iter([0.0] + [20.0] * 100)   # the first request starts in time, the next does not
    sel, receipts = cycles.fetch_day(fake, [stations()[0][:4]], dt.date(2026, 12, 18), _newest_refused,
                                     cycles={'ecmwf_ifs025': (12, 6, 0)}, deadline=10.0,
                                     monotonic=lambda: next(ticks), on_deadline='stop')
    assert sel == {'kuala_lumpur': {}}
    assert [(r['accepted'], r.get('refusal')) for r in receipts] == [(False, None), (False, cycles.OUT_OF_TIME)]


def test_infer_out_of_time_saves_a_blocked_forecast_not_nothing():
    import argparse
    import ptw_run
    store = MemoryStore()
    fit_args = argparse.Namespace(target='2026-12-19', at='2026-12-18T04:36:00Z', dry_run=False)
    assert ptw_run.cmd_fit(fake, store, fit_args, 'f' * 64)['status'] == 'fitted'
    clock = iter([0.0] + [ptw_run.INFER_BUDGET_S + 1] * 1000)
    infer_args = argparse.Namespace(at='2026-12-18T10:36:00Z', dry_run=False)
    out = ptw_run.cmd_infer(fake, store, infer_args, 'f' * 64, get=_newest_refused,
                            monotonic=lambda: next(clock))
    assert out['due'] == 1 and len(store.forecasts) == 1 and store.forecasts[0]['block_reason']
    saved = store.saved_inputs[0]
    assert not saved['complete'] and all(a['refusal'] == cycles.OUT_OF_TIME for a in saved['attempts'])
    assert ptw_run.cmd_infer(fake, store, infer_args, 'f' * 64, get=_newest_refused)['due'] == 0, \
        'recorded once; a later run never re-asks the freeze'


def test_a_failed_request_is_a_recorded_refusal_for_every_station_in_it():
    """23:36Z, 19 Dec: three 10-station requests timed out and the run said
    `refusals: {}`: an error answer to a multi-station request was dropped."""
    group = [s[:4] for s in stations()[:3]]
    _, receipts = cycles.fetch_day(fake, group, dt.date(2026, 12, 17),
                                   lambda url: {'error': True, 'reason': 'ReadTimeout'})
    assert receipts and all(r['refusal'] == 'ReadTimeout' and not r['accepted'] for r in receipts)
    assert {r['city_key'] for r in receipts} == {s[0] for s in group}


def test_an_exception_is_a_recorded_refusal_too():
    def boom(url):
        raise TimeoutError('slow')
    _, receipts = cycles.fetch_day(fake, [s[:4] for s in stations()[:2]], dt.date(2026, 12, 17), boom)
    assert receipts and all(r['refusal'] == 'TimeoutError' for r in receipts)


def test_a_refused_fit_is_tried_again_only_when_there_is_more_to_learn_from(monkeypatch):
    """20 Dec: the 00:36Z fit for 21 Dec was refused (30 rows, 1 date) and held
    all day while inputs kept arriving. A refusal is now retried on a later run,
    as attempt n+1, only when more usable rows exist; a fitted state is final."""
    import argparse
    import ptw_run
    store = MemoryStore()
    rows = iter([10, 10, 25, 80])

    def fit(eng, stations, inputs, labels, excluded, target, cutoff, manifest):
        n = next(rows)
        rec = {'policy_version': runner.POLICY, 'fit_for_target': str(target), 'rows': n, 'dates': 1, 'cycle_mix': {},
               'status': 'fitted' if n >= 60 else 'refused'}
        if n < 60:
            rec['refusal'] = 'Insufficient verified weather training history'
        return rec, None
    monkeypatch.setattr(runner, 'fit', fit)
    monkeypatch.setattr(ptw_run, '_labels', lambda *a: ({}, []))
    args = argparse.Namespace(at='2026-12-20T00:36:00Z', target=None, dry_run=False)
    first = ptw_run.cmd_fit(fake, store, args, 'f' * 64)
    assert first['status'] == 'refused' and first['attempt'] == 1
    same = ptw_run.cmd_fit(fake, store, args, 'f' * 64)
    assert same['status'] == 'unchanged' and len(store.fits) == 1, 'the same refusal is not written twice'
    more = ptw_run.cmd_fit(fake, store, args, 'f' * 64)
    assert more['status'] == 'refused' and more['attempt'] == 2 and len(store.fits) == 2
    fitted = ptw_run.cmd_fit(fake, store, args, 'f' * 64)
    assert fitted['status'] == 'fitted' and fitted['attempt'] == 3
    assert store.fit_for(runner.POLICY, '2026-12-21')['status'] == 'fitted'
    assert ptw_run.cmd_fit(fake, store, args, 'f' * 64)['status'] == 'exists'


def test_too_many_concurrent_requests_is_transient():
    """10:36Z, 20 Dec, 6 workers: 81 refusals with this body."""
    assert cycles.transient({'accepted': False, 'refusal': '{"error":true,"reason":"Too many concurrent requests"}'})


def test_the_catchup_never_trains_on_an_older_cycle_because_of_a_rate_limit():
    """A fallback cycle is for a run the API does not have. After a transient
    refusal the station-day stops, stays incomplete and is asked again; after
    an answer that the run is not available it still falls back."""
    day = dt.date(2026, 12, 17)
    station = [s[:4] for s in stations()[:1]]
    family, order = next((f, list(o)) for f, o in fake.CYCLES.items() if len(list(o)) > 1)
    asked = []

    def busy(url):
        asked.append(url)
        return {'error': True, 'status': 429, 'reason': '{"reason":"Too many concurrent requests"}'}
    _, receipts = cycles.fetch_day(fake, station, day, busy, stop_on_transient=True)
    per_family = {}
    for r in receipts:
        per_family[r['family']] = per_family.get(r['family'], 0) + 1
    assert set(per_family.values()) == {1}, 'one cycle asked per family, no older one after a rate limit'
    asked.clear()
    _, receipts = cycles.fetch_day(fake, station, day, _refused, stop_on_transient=True)
    assert sum(1 for r in receipts if r['family'] == family) == len(order), 'an unserved run still falls back'
    _, receipts = cycles.fetch_day(fake, station, day, busy)
    assert sum(1 for r in receipts if r['family'] == family) == len(order), 'a forward fetch is unchanged'


# --------------------------------------------------------------------------
# 26 Dec: unanswered requests, cycles saved before the freeze, zones off the hour
# --------------------------------------------------------------------------
KL = ('kuala_lumpur', 3.1, 101.7, 'Asia/Kuala_Lumpur')
GFS = {'gfs_global': (6, 0)}


def _runs(receipts):
    return [(r['initialization_at'][11:13], r['accepted']) for r in receipts]


def test_an_unanswered_cycle_is_asked_again_before_an_older_one():
    answers = iter([TimeoutError(), TimeoutError(), {'ok': True, 'max': 30.0}])

    def get(url):
        a = next(answers)
        if isinstance(a, Exception):
            raise type('ReadTimeout', (Exception,), {})()
        return a
    slept = []
    sel, rec = cycles.fetch_day(fake, [KL], dt.date(2026, 12, 18), get, cycles=GFS, tries=4, sleep=slept.append)
    assert _runs(rec) == [('06', False), ('06', False), ('06', True)] and sel['kuala_lumpur']
    assert slept == [], 'a hang has already cost its own wait'


def test_a_cycle_the_api_answered_is_never_asked_twice():
    urls = []
    cycles.fetch_day(fake, [KL], dt.date(2026, 12, 18), lambda u: urls.append(u) or _refused(u), cycles=GFS, tries=4,
                     sleep=lambda s: None)
    assert len(urls) == len(set(urls)) == 2


def test_the_retries_of_a_cycle_are_bounded_and_a_rate_limit_waits():
    slept = []
    _, rec = cycles.fetch_day(fake, [KL], dt.date(2026, 12, 18), _limited, cycles=GFS, tries=3, sleep=slept.append)
    assert [h for h, _ in _runs(rec)] == ['06'] * 3 + ['00'] * 3 and slept == [1, 2, 1, 2]


def _fitted_store():
    import argparse
    import ptw_run
    store = MemoryStore()
    ptw_run.cmd_fit(fake, store, argparse.Namespace(target='2026-12-19', at='2026-12-18T04:36:00Z', dry_run=False),
                    'f' * 64)
    return store


def _at(when, dry_run=False):
    import argparse
    return argparse.Namespace(at=when, dry_run=dry_run)


def _ok(url):
    n = url.split('latitude=')[1].split('&')[0].count('%2C') + 1
    return [{'ok': True, 'max': 32.0}] * n if n > 1 else {'ok': True, 'max': 32.0}


def _hangs(url):
    raise type('ReadTimeout', (Exception,), {})()


def test_cycles_saved_before_the_freeze_are_used_when_the_freeze_gets_no_answer():
    import ptw_run
    store = _fitted_store()
    ahead = ptw_run.cmd_ahead(fake, store, _at('2026-12-18T08:36:00Z'), 'f' * 64, get=_ok)
    assert ahead['complete'] == ahead['rows'] == 1
    row = store.saved_inputs[0]
    assert (row['purpose'], row['cycle_policy'], row['attempt']) == ('forecast_ahead', runner.AHEAD, 1)
    again = ptw_run.cmd_ahead(fake, store, _at('2026-12-18T09:36:00Z'), 'f' * 64, get=_ok)
    assert again['asked'] == 0, 'a complete input is not asked for again'
    ptw_run.cmd_infer(fake, store, _at('2026-12-18T10:36:00Z'), 'f' * 64, get=_hangs, sleep=lambda s: None)
    made = store.forecasts[0]
    assert made['model'] == 'fitted-weather' and made['input_id'] == row['input_id']
    assert made['input_cycle_policy'] == runner.AHEAD
    missed = store.saved_inputs[1]
    assert missed['purpose'] == 'forecast' and not missed['complete'], 'the miss is still recorded'


def test_an_answer_at_the_freeze_is_always_preferred():
    import ptw_run
    store = _fitted_store()
    ptw_run.cmd_ahead(fake, store, _at('2026-12-18T09:36:00Z'), 'f' * 64, get=_ok)
    ptw_run.cmd_infer(fake, store, _at('2026-12-18T10:36:00Z'), 'f' * 64, get=_ok)
    assert store.forecasts[0]['input_id'] == 'saved1' and store.forecasts[0]['input_cycle_policy'] == runner.FORWARD


def test_ahead_keeps_only_an_input_that_adds_a_family():
    import ptw_run
    store = _fitted_store()
    quiet = dict(sleep=lambda s: None)
    assert ptw_run.cmd_ahead(fake, store, _at('2026-12-18T07:36:00Z'), 'f' * 64, get=_hangs, **quiet)['rows'] == 0
    one = lambda u: _ok(u) if 'gfs' in u else _refused(u)   # noqa: E731
    assert ptw_run.cmd_ahead(fake, store, _at('2026-12-18T08:36:00Z'), 'f' * 64, get=one, **quiet)['rows'] == 1
    assert ptw_run.cmd_ahead(fake, store, _at('2026-12-18T09:36:00Z'), 'f' * 64, get=one, **quiet)['rows'] == 0
    assert ptw_run.cmd_ahead(fake, store, _at('2026-12-18T09:37:00Z'), 'f' * 64, get=_ok, **quiet)['complete'] == 1
    assert [r['attempt'] for r in store.saved_inputs] == [1, 2]
    assert ptw_run.cmd_ahead(fake, store, _at('2026-12-18T10:36:00Z'), 'f' * 64, get=_ok, **quiet)['upcoming'] == 0


def test_ahead_dry_run_writes_nothing():
    import ptw_run
    store = _fitted_store()
    out = ptw_run.cmd_ahead(fake, store, _at('2026-12-18T09:36:00Z', dry_run=True), 'f' * 64, get=_ok)
    assert out['rows'] == 1 and store.saved_inputs == []


def test_best_input_never_trades_a_fuller_freeze_input_for_an_earlier_one():
    two, one = {'maxima_c': {'a': 1, 'b': 1}, 'complete': False}, {'maxima_c': {'a': 1}, 'complete': False}
    assert runner.best_input(two, one) is two and runner.best_input(one, two) is two
    assert runner.best_input(one, dict(one)) is one and runner.best_input(one, None) is one


def test_a_day_the_freeze_missed_is_refilled_for_training():
    import ptw_run
    row = {'city_key': 'a', 'target_date': '2026-12-10', 'purpose': 'forecast', 'complete': False}
    assert ptw_run._work([row])[0] == {('a', '2026-12-10'): 1}
    done = dict(row, purpose='forecast_ahead', complete=True)
    assert ptw_run._work([row, done])[0] == {}
    unusable = dict(row, purpose='training_backfill', attempt=1, attempts=[{'accepted': False}])
    assert ptw_run._work([row, unusable])[0] == {}, 'answered and not usable stays final'
    assert ptw_run._work([row, unusable], {'a'})[0] == {('a', '2026-12-10'): 2}
    assert ptw_run._work([dict(unusable, attempt=4)], {'a'})[0] == {}, 'bounded'


def test_only_a_zone_off_the_hour_is_off_the_hour():
    day = dt.date(2026, 12, 27)
    assert runner.off_the_hour('Asia/Kolkata', day)
    assert not any(runner.off_the_hour(z, day) for z in ('Asia/Tokyo', 'America/New_York', 'Pacific/Auckland'))


def test_a_complete_earlier_input_trains_when_the_freeze_missed(monkeypatch):
    rows = [{'city_key': 'a', 'target_date': '2026-12-10', 'policy_version': runner.POLICY, 'complete': c,
             'cycle_policy': p, 'attempt': 1} for c, p in ((False, runner.FORWARD), (True, runner.BACKFILL),
                                                           (True, runner.AHEAD))]
    seen = []
    monkeypatch.setattr(runner, 'weather_of', lambda eng, row: seen.append(row['cycle_policy']))
    runner.training_rows(fake, rows, {}, '2026-12-20', 1e12, {'a'})
    assert seen == [runner.AHEAD]


def test_the_hourly_reads_ask_for_no_receipt_or_token_a_step_does_not_use(monkeypatch):
    """The free plan caps egress: 5.2 of the 7.3 MB of the 31 Dec 10:36Z tick were these three reads."""
    asked = []

    def rest_all(path, params, *, order):
        asked.append((path, dict(params)))
        return []
    monkeypatch.setattr(store_mod, 'rest_all', rest_all)
    s = store_mod.Store()
    s.inputs('2026-11-30', '2026-12-29')
    s.input_status('2026-11-30', '2026-12-29')
    s.bands(['m'], ids=False)
    s.bands(['m'])
    train, done, missing, slim, full = [p['select'].split(',') for _, p in asked]
    assert not {'*', 'attempts', 'families'} & set(train + done)
    assert 'attempts' in missing and [p.get('complete') for _, p in asked[1:3]] == ['is.true', 'is.false']
    assert set(full) - set(slim) == {'condition_id', 'token_yes', 'token_no'}


def test_the_slim_rows_train_and_label_exactly_as_the_full_ones():
    inputs, markets, bands_by, res = history()
    slim = [{k: r.get(k) for k in store_mod.TRAINING_COLUMNS} for r in inputs]
    bare = {m: [{k: v for k, v in b.items() if k not in ('condition_id', 'token_yes', 'token_no')} for b in bs]
            for m, bs in bands_by.items()}
    full = runner.labels(fake, markets, bands_by, res)
    assert runner.labels(fake, markets, bare, res) == full and full[0]
    cities = {r['city_key'] for r in inputs}
    args = full[0], '2026-12-19', float('inf'), cities
    a, b = runner.training_rows(fake, inputs, *args), runner.training_rows(fake, slim, *args)
    assert repr(a) == repr(b) and a[0]
