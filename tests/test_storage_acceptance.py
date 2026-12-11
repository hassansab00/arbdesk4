import json

import pytest
import storage_acceptance as storage


def receipt(size):
    return dict(db_mb=size, tier_mb=500, high_water_pct=92, target_pct=85)


@pytest.mark.parametrize('size,ok', [(400, True), (425, False), (450, False), (610.4, False)])
def test_success_requires_actual_target_headroom(size, ok):
    report = storage.assess(receipt(size))
    assert report['capacity_ok'] is ok
    assert report['headroom_mb'] == pytest.approx(500-size)


@pytest.mark.parametrize('value', [None, {}, [], [receipt(400), receipt(610)],
                                  receipt(float('nan')), receipt(float('inf')),
                                  dict(receipt(400), tier_mb=0),
                                  dict(receipt(400), target_pct=95),
                                  dict(receipt(400), db_mb=True)])
def test_unmeasured_or_invalid_capacity_cannot_be_healthy(value):
    with pytest.raises((ValueError, TypeError)):
        storage.assess(value)


def test_pressure_is_recorded_without_blocking_the_archive(monkeypatch, capsys):
    import common
    calls = []
    monkeypatch.setattr(common, 'rpc', lambda *a, **k: receipt(610.4))
    monkeypatch.setattr(storage, 'read_breakdown', lambda: [])
    monkeypatch.setattr(common, 'log_run', lambda *args: calls.append(args))
    assert storage.main() == 0
    assert calls[0][0:2] == ('storage_acceptance', 'attention')
    assert '::warning::' in capsys.readouterr().out


def test_the_receipt_says_where_the_size_is(monkeypatch, capsys):
    import common
    calls, asked = [], []
    rows = [{'table_name': 'small', 'total_bytes': 1048576, 'approx_rows': 10},
            {'table_name': 'trades_observed', 'total_bytes': 600 * 1048576, 'approx_rows': 900000}]
    monkeypatch.setattr(common, 'rpc', lambda *a, **k: receipt(610.4))
    monkeypatch.setattr(storage, 'read_breakdown', lambda: asked.append(1) or rows)
    monkeypatch.setattr(common, 'log_run', lambda *args: calls.append(args))
    assert storage.main() == 0
    assert asked == [1]
    assert 'largest_tables' not in calls[0][3]      # the logged verdict is unchanged
    printed = json.loads(capsys.readouterr().out.splitlines()[0])
    top = printed['largest_tables']
    assert [r['table'] for r in top] == ['trades_observed', 'small']
    assert top[0] == {'table': 'trades_observed', 'mib': 600.0, 'approx_rows': 900000}


def test_an_unreadable_breakdown_never_changes_the_capacity_verdict(monkeypatch, capsys):
    import common
    calls = []
    def fail(*a, **k):
        raise TimeoutError('unavailable')
    monkeypatch.setattr(common, 'rpc', lambda *a, **k: receipt(400))
    monkeypatch.setattr(storage, 'read_breakdown', fail)
    monkeypatch.setattr(common, 'log_run', lambda *args: calls.append(args))
    assert storage.main() == 0
    assert calls[0][1] == 'ok' and calls[0][3]['capacity_ok'] is True
    printed = json.loads(capsys.readouterr().out.splitlines()[0])
    assert printed['largest_tables'] is None and 'TimeoutError' in printed['largest_tables_error']


@pytest.mark.parametrize('row', [{'table_name': 'x', 'total_bytes': None},
                                 {'table_name': 'x', 'total_bytes': True},
                                 {'table_name': 'x', 'total_bytes': float('nan')},
                                 {'table_name': None, 'total_bytes': 1},
                                 {'table_name': 'x', 'total_bytes': -1}])
def test_a_size_that_is_not_a_measurement_is_not_shown_as_one(row):
    with pytest.raises(ValueError):
        storage.largest([row])


def test_unreadable_capacity_is_an_error_not_a_success(monkeypatch):
    import common
    calls = []
    def fail(*a, **k):
        raise TimeoutError('unavailable')
    monkeypatch.setattr(common, 'rpc', fail)
    monkeypatch.setattr(common, 'log_run', lambda *args: calls.append(args))
    with pytest.raises(TimeoutError):
        storage.main()
    assert calls[0][1] == 'error' and calls[0][3]['capacity_ok'] is None


def test_the_breakdown_is_one_short_request(monkeypatch):
    import common
    seen = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return [{'table_name': 't', 'total_bytes': 1048576}]
    monkeypatch.setattr(common, '_cfg', lambda: {'url': 'https://db.example', 'key': 'k'})
    monkeypatch.setattr(common, '_headers', lambda: {})
    monkeypatch.setattr(common, '_get', lambda url, **kw: seen.append((url, kw)) or Response())
    assert storage.largest(storage.read_breakdown())[0]['mib'] == 1.0
    (url, kw), = seen
    assert url.endswith('/rest/v1/v_storage_report')
    assert kw['timeout'] == storage.BREAKDOWN_TIMEOUT_S <= 20
