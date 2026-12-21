"""Historical workers mount complete pinned datasets without changing their math."""
import copy
import gzip
import json
import os
import subprocess
import sys

import pytest

import private_archive_read as reader
import private_archive_snapshot as archive
import private_capture_prepare as prepare
from test_private_training import world, git


@pytest.fixture
def history(world):
    source, root, remote, _ = world
    index = dict(datasets={})
    receipt = json.loads((root / reader.RECEIPT).read_text())
    for name, table in prepare.HISTORY.items():
        relative = f'data/archive/{name}/{name}-2026-10-01-to-2026-10-01.csv.gz'
        path = root / relative
        path.parent.mkdir(parents=True)
        columns = ('city_key,model,run_at,observed_at,for_date,forecast_max_c\n'
                   'synthetic,original,2026-10-01T00:00:00+00:00,2026-10-01T01:00:00+00:00,2026-10-01,10.25\n')
        if name in ('books', 'ladders'):
            columns = ('snapshot_id,band_id,observed_at,best_ask,raw_book,no_book\n'
                       '123,synthetic,2026-10-01T01:00:00+00:00,0.22,,\n')
        path.write_bytes(gzip.compress(columns.encode(), mtime=0))
        receipt['files'][relative] = archive.file_receipt(path)
        index['datasets'][name] = dict(table=table, rows_archived=1, assets=[dict(asset=path.name, rows=1)])
    (root / reader.INDEX).write_text(json.dumps(index))
    receipt['files'][reader.INDEX] = archive.file_receipt(root / reader.INDEX)
    (root / reader.RECEIPT).write_text(json.dumps(receipt))
    git(root, 'add', '.');git(root, 'commit', '-qm', 'Synthetic complete historical archives')
    return root, git(root, 'rev-parse', 'HEAD')


def test_selects_complete_datasets_without_shortening_the_original_history(history):
    root, commit = history
    selected = prepare.history_paths(root, commit, ['forecasts', 'forecast_models'])
    assert len(selected) == 2
    assert all('/forecast' in p for p in selected)
    assert len(prepare.history_paths(root, commit, list(prepare.HISTORY))) == len(prepare.HISTORY) == 12
    for bad in ([], ['forecasts', 'forecasts'], ['original_side_evidence'], ['../forecasts']):
        with pytest.raises(ValueError):prepare.history_paths(root, commit, bad)


def test_a_dataset_never_archived_yet_mounts_nothing_and_any_other_missing_one_refuses(history):
    """forecast_skill (19 Dec), model_predictions and hit_forecasts (22 Dec),
    call_record (23 Dec) and forecast_outcomes (26 Dec) have no index entry
    until their first prune;
    their readers then read the database alone. A missing established dataset
    is still a refusal."""
    root, commit = history
    index = json.loads((root / reader.INDEX).read_text())
    del index['datasets']['forecast_skill']
    del index['datasets']['model_predictions']
    del index['datasets']['hit_forecasts']
    del index['datasets']['call_record']
    del index['datasets']['forecast_outcomes']
    del index['datasets']['probabilities']
    (root / reader.INDEX).write_text(json.dumps(index))
    receipt = json.loads((root / reader.RECEIPT).read_text())
    receipt['files'][reader.INDEX] = archive.file_receipt(root / reader.INDEX)
    (root / reader.RECEIPT).write_text(json.dumps(receipt))
    git(root, 'add', '.');git(root, 'commit', '-qm', 'Synthetic index before the first skill and forecast prunes')
    commit = git(root, 'rev-parse', 'HEAD')
    selected = prepare.history_paths(root, commit, ['forecasts', 'forecast_skill', 'model_predictions', 'hit_forecasts',
                                                    'call_record', 'forecast_outcomes'])
    assert selected == ['data/archive/forecasts/forecasts-2026-10-01-to-2026-10-01.csv.gz']
    with pytest.raises(KeyError):prepare.history_paths(root, commit, ['forecasts', 'probabilities'])


@pytest.mark.parametrize('fault', ['table', 'row_receipt', 'total', 'traversal', 'duplicate'])
def test_refuses_incomplete_or_incorrect_historical_membership(history, fault):
    root, commit = history
    index = json.loads((root / reader.INDEX).read_text())
    dataset = index['datasets']['forecasts']
    if fault == 'table':dataset['table'] = 'another_source'
    elif fault == 'row_receipt':dataset['assets'][0]['rows'] = 2
    elif fault == 'total':dataset['rows_archived'] = 2
    elif fault == 'traversal':dataset['assets'][0]['asset'] = '../other.csv.gz'
    else:dataset['assets'].append(copy.deepcopy(dataset['assets'][0]))
    (root / reader.INDEX).write_text(json.dumps(index))
    receipt = json.loads((root / reader.RECEIPT).read_text())
    receipt['files'][reader.INDEX] = archive.file_receipt(root / reader.INDEX)
    (root / reader.RECEIPT).write_text(json.dumps(receipt))
    git(root, 'add', '.');git(root, 'commit', '-qm', 'Synthetic incorrect membership')
    with pytest.raises(ValueError):prepare.history_paths(root, git(root, 'rev-parse', 'HEAD'), ['forecasts'])


def test_actual_historical_readers_use_private_bytes_and_reject_a_tampered_cold_file(history):
    root, commit = history
    env = dict(os.environ, AD4_PRIVATE_ARCHIVE_READ_ROOT=str(root), AD4_PRIVATE_ARCHIVE_READ_COMMIT=commit)
    for name in ('SUPABASE_URL', 'SUPABASE_SERVICE_KEY', 'AD4_PRIVATE_ARCHIVE_TOKEN'):
        env.pop(name, None)
    code = '''
import datetime as dt
import weather_history as wh
import book_history as books
import private_archive_read as reader
from pathlib import Path
assert wh.ROOT == __import__('os').environ['AD4_PRIVATE_ARCHIVE_READ_ROOT']
rows=wh.archived('forecasts',None,'2026-10-02')
assert len(rows)==1 and rows[0]['forecast_max_c']==10.25
path=wh.archive_files('books')[0][2]
assert books.newest_in_file(path,'synthetic',dt.datetime(2026,10,2,tzinfo=dt.timezone.utc))[1]['best_ask']==0.22
file=Path(wh.archive_files('forecasts')[0][2]);file.write_bytes(b'changed')
try:wh.archived('forecasts',None,'2026-10-02')
except reader.PrivateArchiveUnavailable:pass
else:raise AssertionError('Modified private file was not refused')
'''
    subprocess.run([sys.executable, '-c', code], env=env, check=True, capture_output=True)


def test_a_history_only_mount_holds_the_listed_datasets_and_nothing_live(history, tmp_path, monkeypatch):
    """Jobs that only read archived history mount just those datasets: no live
    capture files are selected, no capture rows are counted, and the result
    tells --github-env not to point the capture reader at this mount."""
    from types import SimpleNamespace
    root, commit = history
    monkeypatch.setattr(prepare.requests, 'get', lambda *a, **k: SimpleNamespace(status_code=200, json=lambda: {
        'full_name': prepare.reader.REPO, 'private': True, 'visibility': 'private', 'default_branch': 'main'}))
    original = prepare.git
    commands = []
    def local_git(dest, *args, **kwargs):
        commands.append(args)
        if args[0] == 'fetch':
            return original(dest, 'fetch', '--quiet', str(root), 'HEAD', **kwargs)
        return original(dest, *args, **kwargs)
    monkeypatch.setattr(prepare, 'git', local_git)
    monkeypatch.setattr(prepare, 'select_paths', lambda *a: pytest.fail('live capture is not selected'))
    mount = tmp_path / 'mount'
    result = prepare.prepare(mount, 'fixture-credential', history=['forecasts', 'forecast_models'], history_only=True)
    assert result['history_only'] is True and result['commit'] == commit
    assert result['files'] == 2 and result['rows'] == 0
    assert not (result['training'] or result['models'] or result['research'])
    checked_out = {p.parent.name for p in (mount / 'data/archive').rglob('*.csv.gz')}
    assert checked_out == {'forecasts', 'forecast_models'}
    assert not any(c[0] in ('push', 'commit') for c in commands)
    assert not any('fixture-credential' in str(c) for c in commands)
    for bad in (dict(history=()), dict(history=['forecasts'], include_training=True),
                dict(history=['forecasts'], include_models=True),
                dict(history=['forecasts'], include_research=True)):
        with pytest.raises(ValueError, match='history-only'):
            prepare.prepare(tmp_path / 'refused', 'fixture-credential', history_only=True, **bad)


def test_history_only_writes_only_the_archive_reader_environment(history, tmp_path, monkeypatch):
    root, commit = history
    out = tmp_path / 'github_env'
    monkeypatch.setenv('GITHUB_ENV', str(out))
    monkeypatch.setattr(prepare, 'prepare', lambda *a, **k: {
        'root': str(root), 'commit': commit, 'files': 2, 'rows': 0, 'training': False, 'models': False,
        'research': False, 'history': list(k['history']), 'history_only': k['history_only']})
    monkeypatch.setattr(sys, 'argv', ['private_capture_prepare.py', '--private-root', str(tmp_path / 'm'),
                                      '--history-only', '--with-history', 'forecasts,forecast_models', '--github-env'])
    assert prepare.main() in (0, None)
    written = out.read_text()
    assert 'AD4_PRIVATE_ARCHIVE_READ_ROOT=' + str(root) in written
    assert 'AD4_PRIVATE_ARCHIVE_READ_COMMIT=' + commit in written
    assert 'AD4_PRIVATE_CAPTURE' not in written
