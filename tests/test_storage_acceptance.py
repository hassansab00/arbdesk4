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


def test_the_receipt_says_how_much_lies_outside_the_public_tables(monkeypatch, capsys):
    """v_storage_report lists public tables only; the rest of db_mb is other
    schemas, materialized views and the catalogs, and the receipt says how much."""
    import common
    rows = [{'table_name': f't{i}', 'total_bytes': 1048576 * (i + 1), 'approx_rows': i} for i in range(50)]
    monkeypatch.setattr(common, 'rpc', lambda *a, **k: receipt(2000))
    monkeypatch.setattr(storage, 'read_breakdown', lambda: rows)
    monkeypatch.setattr(common, 'log_run', lambda *args: None)
    assert storage.main() == 0
    printed = json.loads(capsys.readouterr().out.splitlines()[0])
    assert len(printed['largest_tables']) == storage.LARGEST == 40
    assert printed['largest_tables'][0] == {'table': 't49', 'mib': 50.0, 'approx_rows': 49}
    assert printed['public_tables'] == 50 and printed['public_tables_mib'] == 1275.0
    assert printed['outside_public_tables_mib'] == 725.0


def test_a_breakdown_that_may_be_cut_short_is_not_summed(monkeypatch, capsys):
    import common
    rows = [{'table_name': f't{i}', 'total_bytes': 1} for i in range(storage.BREAKDOWN_ROWS)]
    monkeypatch.setattr(common, 'rpc', lambda *a, **k: receipt(2000))
    monkeypatch.setattr(storage, 'read_breakdown', lambda: rows)
    monkeypatch.setattr(common, 'log_run', lambda *args: None)
    assert storage.main() == 0
    printed = json.loads(capsys.readouterr().out.splitlines()[0])
    assert printed['largest_tables'] is None and 'cut short' in printed['largest_tables_error']
    assert 'public_tables_mib' not in printed


def test_dead_rows_are_shown_where_the_view_reports_them():
    rows = [{'table_name': 'trades_observed', 'total_bytes': 454 * 1048576,
             'approx_rows': 78656, 'dead_rows': 1200000},
            {'table_name': 'old_view_row', 'total_bytes': 1048576, 'approx_rows': 3}]
    top = storage.largest(rows)
    assert top[0] == {'table': 'trades_observed', 'mib': 454.0, 'approx_rows': 78656,
                      'dead_rows': 1200000}
    assert 'dead_rows' not in top[1]          # not reported is not shown as zero


def test_the_receipt_names_what_lies_outside_the_public_tables(monkeypatch, capsys):
    import common
    seen = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return [{'schema_name': 'cron', 'relation_name': 'job_run_details',
                     'kind': 'table', 'total_bytes': 90 * 1048576},
                    {'schema_name': 'public', 'relation_name': 'mv_calibration',
                     'kind': 'materialized view', 'total_bytes': 1048576}]
    monkeypatch.setattr(common, '_cfg', lambda: {'url': 'https://db.example', 'key': 'k'})
    monkeypatch.setattr(common, '_headers', lambda: {})
    monkeypatch.setattr(common, '_get', lambda url, **kw: seen.append((url, kw)) or Response())
    monkeypatch.setattr(common, 'rpc', lambda *a, **k: receipt(2000))
    monkeypatch.setattr(storage, 'read_breakdown', lambda: [])
    monkeypatch.setattr(storage, 'read_report_weight', lambda: None)
    monkeypatch.setattr(storage, 'read_index_space', lambda: None)
    monkeypatch.setattr(common, 'log_run', lambda *args: None)
    assert storage.main() == 0
    printed = json.loads(capsys.readouterr().out.splitlines()[0])
    assert printed['largest_outside_public'] == [
        {'relation': 'cron.job_run_details', 'kind': 'table', 'mib': 90.0},
        {'relation': 'public.mv_calibration', 'kind': 'materialized view', 'mib': 1.0}]
    (url, kw), = seen
    assert url.endswith('/rest/v1/v_storage_outside_public')
    assert kw['timeout'] <= 20


def test_an_unreadable_outside_list_never_changes_the_verdict(monkeypatch, capsys):
    import common
    calls = []
    def fail(*a, **k):
        raise TimeoutError('unavailable')
    monkeypatch.setattr(common, 'rpc', lambda *a, **k: receipt(400))
    monkeypatch.setattr(storage, 'read_breakdown', lambda: [])
    monkeypatch.setattr(storage, 'read_outside', fail)
    monkeypatch.setattr(common, 'log_run', lambda *args: calls.append(args))
    assert storage.main() == 0
    assert calls[0][1] == 'ok'
    printed = json.loads(capsys.readouterr().out.splitlines()[0])
    assert printed['largest_outside_public'] is None
    assert 'TimeoutError' in printed['largest_outside_public_error']


def test_the_outside_view_is_read_only_and_service_role_only():
    from pathlib import Path
    sql = (Path(__file__).resolve().parents[1]
           / 'supabase/migrations/20261215100000_storage_receipt_says_what_a_rewrite_frees.sql').read_text().lower()
    for word in ('delete from', 'truncate', 'drop table', 'drop view', 'vacuum (', 'update public'):
        assert word not in sql
    assert 'revoke all on public.v_storage_outside_public from public, anon, authenticated' in sql
    assert 'grant select on public.v_storage_outside_public to service_role' in sql


def test_the_receipt_says_what_fills_the_city_validation_reports():
    rows = [{'scope': 'served', 'report': {'learning': ['x' * 1000], 'city': 'a'}},
            {'scope': 'wxrd3', 'report': {'learning': ['x' * 1000], 'city': 'a'}}]
    weight = storage.report_weight(rows)
    assert weight['checkpoint'] == 'noon' and weight['rows'] == 2
    top = weight['largest_keys_kib'][0]
    assert top['key'] == 'learning' and top['kib'] == round(2 * 1006 / 1024, 1)
    assert top['share_pct'] > 99
    assert set(weight['by_scope_kib']) == {'served', 'wxrd3'}


@pytest.mark.parametrize('row', [{'scope': 'served', 'report': None}, {'scope': None, 'report': {}}])
def test_a_report_row_that_is_not_one_is_refused(row):
    with pytest.raises(ValueError):
        storage.report_weight([row])


def test_the_report_weight_is_one_short_read_of_one_checkpoint(monkeypatch):
    import common
    seen = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return [{'scope': 'served', 'report': {'city': 'a'}}]
    monkeypatch.setattr(common, '_cfg', lambda: {'url': 'https://db.example', 'key': 'k'})
    monkeypatch.setattr(common, '_headers', lambda: {})
    monkeypatch.setattr(common, '_get', lambda url, **kw: seen.append((url, kw)) or Response())
    assert storage.read_report_weight()['rows'] == 1
    (url, kw), = seen
    # the stored rows: the view puts shared parts back and would hide the trim
    assert url.endswith('/rest/v1/derived_city_prediction_validation')
    assert kw['params']['checkpoint'] == 'eq.noon' and kw['timeout'] <= 20


def test_an_unreadable_report_weight_never_changes_the_verdict(monkeypatch, capsys):
    import common
    monkeypatch.setattr(common, 'rpc', lambda *a, **k: receipt(400))
    monkeypatch.setattr(storage, 'read_breakdown', lambda: [])
    monkeypatch.setattr(storage, 'read_outside', lambda: [])
    monkeypatch.setattr(storage, 'read_report_weight', lambda: (_ for _ in ()).throw(TimeoutError('slow')))
    monkeypatch.setattr(common, 'log_run', lambda *args: None)
    assert storage.main() == 0
    printed = json.loads(capsys.readouterr().out.splitlines()[0])
    assert printed['capacity_ok'] is True and printed['city_validation_report_weight'] is None
    assert printed['city_validation_report_weight_error'].startswith('TimeoutError')


def test_the_receipt_says_where_the_index_space_is():
    rows = [{'schema_name': 'public', 'table_name': 'bands', 'index_name': 'bands_pkey',
             'index_bytes': 4 * 1048576, 'scans': 0, 'is_unique': True, 'backs_constraint': True},
            {'schema_name': 'public', 'table_name': 'bands', 'index_name': 'bands_city',
             'index_bytes': 2 * 1048576, 'scans': 0, 'is_unique': False, 'backs_constraint': False},
            {'schema_name': 'public', 'table_name': 'edges', 'index_name': 'edges_band',
             'index_bytes': 1048576, 'scans': 12, 'is_unique': False, 'backs_constraint': False}]
    space = storage.index_space(rows)
    assert space['indexes'] == 3 and space['index_mib'] == 7.0
    # unique and constraint indexes are never counted as unused
    assert space['unscanned_plain_index_mib'] == 2.0
    assert space['largest_indexes'][0] == {'index': 'public.bands_pkey', 'table': 'bands',
                                           'mib': 4.0, 'scans': 0, 'unique': True,
                                           'constraint': True}


@pytest.mark.parametrize('row', [{'index_bytes': None, 'scans': 0},
                                 {'index_bytes': 1, 'scans': -1},
                                 {'index_bytes': True, 'scans': 0}])
def test_an_index_row_that_is_not_a_measurement_is_refused(row):
    with pytest.raises(ValueError):
        storage.index_space([row])


def test_an_unreadable_index_list_never_changes_the_verdict(monkeypatch, capsys):
    import common
    monkeypatch.setattr(common, 'rpc', lambda *a, **k: receipt(400))
    monkeypatch.setattr(storage, 'read_breakdown', lambda: [])
    monkeypatch.setattr(storage, 'read_outside', lambda: [])
    monkeypatch.setattr(storage, 'read_report_weight', lambda: None)
    monkeypatch.setattr(storage, 'read_index_space', lambda: (_ for _ in ()).throw(TimeoutError('slow')))
    monkeypatch.setattr(common, 'log_run', lambda *args: None)
    assert storage.main() == 0
    printed = json.loads(capsys.readouterr().out.splitlines()[0])
    assert printed['capacity_ok'] is True and printed['index_space'] is None
    assert printed['index_space_error'].startswith('TimeoutError')


def test_the_index_view_is_read_only_and_service_role_only():
    from pathlib import Path
    sql = (Path(__file__).resolve().parents[1]
           / 'supabase/migrations/20261227115000_daily_rewrite_rounds.sql').read_text().lower()
    view = sql.split('create or replace view public.v_storage_indexes', 1)[1]
    for word in ('delete from', 'truncate', 'drop ', 'update public'):
        assert word not in view
    assert 'revoke all on public.v_storage_indexes from public, anon, authenticated' in sql
    assert 'grant select on public.v_storage_indexes to service_role' in sql
