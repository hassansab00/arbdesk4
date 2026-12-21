"""A non-served city validation report stores only what its served report lacks.

The writer (predictive_validation.publish_reports with share) leaves out each
top-level part a non-served report repeats from the served report of the same
city and checkpoint; v_city_prediction_validation puts them back
(sql/ad4_city_validation_trim.sql; tests/database/city-validation-trim.cjs
checks the database side against city_validation_share.py). Here: the stored
form plus the merge is the old full report, JSON text for JSON text.
"""
import copy
import datetime as dt
import json

import pytest

import city_validation_share as share
import predictive_validation as v

NOW = dt.datetime(2026, 10, 17, 12, tzinfo=dt.timezone.utc)
CITIES = [dict(city_key='city', timezone='UTC', display_name='City'),
          dict(city_key='other', timezone='America/New_York', display_name='Other')]


def _call(cid, city, checkpoint, priced_from, **kw):
    return dict(dict(checkpoint_id=cid, city_key=city, target_date='2026-10-16', checkpoint=checkpoint,
        local_decision_time='2026-10-16T12:00:00', decided_at='2026-10-16T12:36:00Z',
        frozen_at='2026-10-16T12:36:00Z', engine_version=cid, priced_from=priced_from,
        probs={'a': .9, 'b': .1}, raw_probs={'a': .8, 'b': .2}, baseline_probs={'a': .1, 'b': .9},
        predictive_context=dict(raw_model_version='wxrd3:v3:checked', band_ids=['a', 'b'],
                                forecast_input=dict(source_model='m', raw_max_c=21.5))), **kw)


def _reports():
    """Real reports: one city served by WXPredict, one by the baseline."""
    calls = [_call('w', 'city', 'noon', 'wxrd3:v3:checked'),
             _call('b', 'other', 'noon', 'corrected-baseline',
                   local_decision_time='2026-10-16T12:00:00', decided_at='2026-10-16T16:36:00Z',
                   frozen_at='2026-10-16T16:36:00Z')]
    facts = [dict(checkpoint_id=c, winner_band_id='b', settled_at='2026-10-17T05:00:00Z',
                  banked_at='2026-10-17T06:00:00Z') for c in ('w', 'b')]
    state = dict(city_key='city', phase='noon', model_version='current', as_of='2026-10-17',
                 validated_through='2026-10-16', params=dict(temperature=1.0, tilt=0.025), version='fit')
    selection = dict(city_key='city', checkpoint='noon', model_version='current', selected='wxrd3',
                     decision='prior', reason='prior', fit_at='2026-10-17T00:00:00Z', train_dates=0,
                     validation_dates=0, validated_through=None, version='select')
    rows = v.collect(calls, facts, [], CITIES, {}, NOW)
    return v.reports(rows, CITIES, [], [state], NOW, 'current', [selection])


def _text(value):
    return share.canonical(value)


def _publish(monkeypatch, rows, prior=(), share_on=True, detail=None):
    batches = []
    touches = []
    monkeypatch.setattr(v, 'upsert_replace',
                        lambda table, batch, key, chunk: batches.append(copy.deepcopy(batch)) or len(batch))
    monkeypatch.setattr(v, 'touch_reports',
                        lambda groups: touches.append(groups) or sum(map(len, groups.values())))
    n = v.publish_reports(rows, prior, detail, share=share_on)
    return n, batches, touches


def _merge_back(written):
    served = {(r['city_key'], r['checkpoint']): r['report'] for r in written if r['scope'] == 'served'}
    return {(r['city_key'], r['checkpoint'], r['scope']):
            {k: x for k, x in share.merged_report(r['report'], served.get((r['city_key'], r['checkpoint']))).items()
             if k != v.REPORT_FINGERPRINT}
            for r in written}


def test_the_stored_reports_merge_back_to_the_full_reports(monkeypatch):
    rows = _reports()
    original = copy.deepcopy(rows)
    detail = {}
    n, batches, _ = _publish(monkeypatch, rows, detail=detail)
    written = [r for b in batches for r in b]
    assert n == len(rows) == 48 and rows == original
    merged = _merge_back(written)
    for row in original:
        assert _text(merged[row['city_key'], row['checkpoint'], row['scope']]) == _text(row['report'])
    # served reports are stored whole; the scope-independent parts are stored once
    assert all(share.SHARED_KEY not in r['report'] for r in written if r['scope'] == 'served')
    noon = {(r['city_key'], r['scope']): r['report'] for r in written if r['checkpoint'] == 'noon'}
    for scope in ('wxrd3', 'wxrd3_raw'):  # 'other' has no fitted state: empty, stored as is
        assert {'learning', 'model_selection'} <= set(noon['city', scope][share.SHARED_KEY])
        assert noon['other', scope]['learning'] == [] and noon['other', scope]['model_selection'] is None
    # where every served call is a WXPredict call the wxrd3 report repeats served
    assert {'capture_timing', 'observed_peak_timing', 'recent_dates'} <= set(noon['city', 'wxrd3'][share.SHARED_KEY])
    # where the baseline served the call, wxrd3 has its own (empty) timing
    assert 'capture_timing' not in noon['other', 'wxrd3'][share.SHARED_KEY]
    assert detail['report_sharing'] == 'on' and detail['report_shared_rows'] > 0
    assert detail['report_payload_bytes'] < detail['report_unshared_row_bytes']
    # a city and checkpoint's rows travel in one request
    for batch in batches:
        keys = {(r['city_key'], r['checkpoint']) for r in batch}
        assert all(sum((r['city_key'], r['checkpoint']) == k for r in written) ==
                   sum((r['city_key'], r['checkpoint']) == k for r in batch) for k in keys)


def test_without_sharing_every_report_is_stored_whole_as_before(monkeypatch):
    rows = _reports()
    detail = {}
    _, batches, _ = _publish(monkeypatch, rows, share_on=False, detail=detail)
    written = {(r['city_key'], r['checkpoint'], r['scope']): r for b in batches for r in b}
    assert len(written) == len(rows)
    for row in rows:
        stored = dict(written[row['city_key'], row['checkpoint'], row['scope']]['report'])
        fingerprint = stored.pop(v.REPORT_FINGERPRINT)
        assert stored == row['report'] and share.SHARED_KEY not in stored
        # the fingerprint of a whole report is the one the table already holds
        assert fingerprint == v._fingerprint(row['report'])
    assert detail['report_sharing'] == 'off' and detail['report_shared_rows'] == 0


def test_json_text_decides_not_python_equality():
    served = {'a': {'x': 1.0}, 'b': [True], 'c': {'y': 1}, 'd': [], 'e': {}, 'f': 'same', 'g': [0.0]}
    other = {'a': {'x': 1}, 'b': [1], 'c': {'y': 1}, 'd': [], 'e': {}, 'f': 'same', 'g': [-0.0], 'h': [1]}
    stored = share.stored_report(other, served)
    assert stored[share.SHARED_KEY] == ['c']
    assert _text(share.merged_report(stored, served)) == _text(other)
    assert share.stored_report(other, None) == other
    with pytest.raises(ValueError, match='shared parts'):
        share.stored_report({share.SHARED_KEY: []}, served)


def test_an_unchanged_group_is_only_touched_and_one_change_rewrites_the_group(monkeypatch):
    rows = [dict(r, as_of='2026-10-17T12:00:00+00:00') for r in _reports()]
    _, batches, _ = _publish(monkeypatch, rows)
    written = [r for b in batches for r in b]
    prior = [dict(city_key=r['city_key'], checkpoint=r['checkpoint'], scope=r['scope'], as_of=r['as_of'],
                  payload_fingerprint=r['report'][v.REPORT_FINGERPRINT]) for r in written]
    later = [dict(r, as_of='2026-10-17T18:00:00+00:00') for r in copy.deepcopy(rows)]
    n, batches, touches = _publish(monkeypatch, later, prior)
    assert not batches and n == 48 and sum(map(len, touches[0].values())) == 48
    # a change in the served report alone: its whole group is written, in one
    # request, and the non-served rows' stored text follows the new served one
    changed = copy.deepcopy(later)
    served = next(r for r in changed if r['city_key'] == 'city' and r['checkpoint'] == 'noon' and r['scope'] == 'served')
    served['report']['model_selection']['reason'] = 'refit'
    _, batches, touches = _publish(monkeypatch, changed, prior)
    assert len(batches) == 1 and {(r['city_key'], r['checkpoint']) for r in batches[0]} == {('city', 'noon')}
    assert len(batches[0]) == 3 and sum(map(len, touches[0].values())) == 45
    merged = _merge_back(batches[0])
    for row in changed:
        if (row['city_key'], row['checkpoint']) == ('city', 'noon'):
            assert _text(merged[row['city_key'], row['checkpoint'], row['scope']]) == _text(row['report'])
    # an older run never overwrites any row of a group whose served row is newer
    newer = [dict(p, as_of='2026-10-18T00:00:00+00:00') if p['scope'] == 'served' else p for p in prior]
    detail = {}
    _, batches, _ = _publish(monkeypatch, changed, newer, detail=detail)
    assert not batches and detail['report_newer_rows_preserved'] == 48


def test_a_group_too_big_for_one_request_is_written_whole_non_served_first(monkeypatch):
    # each report's own part is a third of a request, so even shared the
    # three do not fit in one; each alone does
    rows = [dict(city_key='c', checkpoint='noon', scope=s,
                 report=dict(shared={'evidence': 'same'}, own={'scope': s, 'x': s[0] * (v.REPORT_BATCH_BYTES // 3)}))
            for s in ('served', 'wxrd3', 'wxrd3_raw')]
    detail = {}
    _, batches, _ = _publish(monkeypatch, rows, detail=detail)
    written = [r for b in batches for r in b]
    assert [r['scope'] for r in written] == ['wxrd3', 'wxrd3_raw', 'served']
    assert all(share.SHARED_KEY not in r['report'] for r in written)
    assert detail['report_whole_groups'] == 1 and detail['report_shared_rows'] == 0
    assert all(len(json.dumps(b).encode('utf-8')) <= v.REPORT_BATCH_BYTES for b in batches)
    # shared, the same group fits in one request
    small = [dict(r, report=dict(r['report'], own={'scope': r['scope']})) for r in rows]
    _, batches, _ = _publish(monkeypatch, small)
    assert len(batches) == 1 and all(share.SHARED_KEY in r['report'] for r in batches[0][1:])


def test_the_writer_shares_only_once_the_database_says_it_merges(monkeypatch):
    import common
    seen = []
    monkeypatch.setattr(common, 'rpc', lambda fn, params=None, timeout=120: seen.append(fn) or True)
    assert v.sharing_ready() is True and seen == ['city_validation_trim_ready']
    monkeypatch.setattr(common, 'rpc', lambda *a, **kw: {'not': 'a yes'})
    assert v.sharing_ready() is False
