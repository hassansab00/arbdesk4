"""Private recent identities stay paired, exact, and separate from source."""
import datetime as dt
import gzip
import json
from pathlib import Path

import pytest

import mirror_to_repo as mirror
import private_archive_incremental as capture
import private_market_definitions as definitions
from test_mirror_to_repo import FakeDB, file_rows
from test_private_archive_incremental import ready_private
from test_private_archive_snapshot import repos, git
import test_private_archive_snapshot as seed


def producer(monkeypatch, *, empty=False, fail=False, mismatch=False):
    def export(manifest, today, dry_run, *, recovery_rows=None):
        assert not dry_run
        target = Path(mirror.DEFINITIONS)
        rows = {table: [{column: ('synthetic-' + column) for column in columns}]
                for table, columns in definitions.COLUMNS.items()}
        for table in ('markets', 'bands'):
            if not empty:
                (target / (table + '-recent.csv.gz')).write_bytes(
                    gzip.compress(mirror.to_csv(rows[table]).encode(), mtime=0))
            if table == 'markets' and fail:
                raise RuntimeError('fixture second-table failure')
        return {table: 0 if empty else 2 if mismatch else 1 for table in rows}
    monkeypatch.setattr(mirror, 'recent_definitions', export)


def state():
    return {'schema': 1, 'tables': {table: {'kind': 'closed', 'through': '2026-11-10', 'files': []}
                                  for table in definitions.COLUMNS}}


def test_immutable_pair_keeps_previous_bytes_and_an_empty_snapshot_has_no_fake_rows(tmp_path, monkeypatch):
    root = tmp_path / 'private'
    root.mkdir()
    public = tmp_path / 'source'
    public.mkdir()
    sentinel = public / 'keep.txt'
    sentinel.write_text('original')
    monkeypatch.setattr(mirror, 'DEFINITIONS', str(public))
    producer(monkeypatch)
    result, changed = definitions.export(root, state(), dt.date(2026, 11, 19))
    assert result == {'ok': True, 'rows': {'markets': 1, 'bands': 1}}
    old = {path: (root / path).read_bytes() for path in changed if path.endswith('.gz')}
    assert len(old) == 2 and mirror.DEFINITIONS == str(public)
    producer(monkeypatch, empty=True)
    result, added = definitions.export(root, state(), dt.date(2026, 11, 20))
    assert result['rows'] == {'markets': 0, 'bands': 0}
    pointer = json.loads((root / definitions.MARKER).read_text())
    for table, item in pointer['files'].items():
        path = root / item['path']
        assert item['rows'] == 0 and file_rows(path) == []
        assert gzip.decompress(path.read_bytes()).decode().strip().split(',') == definitions.COLUMNS[table]
    for path, raw in old.items():
        assert (root / path).read_bytes() == raw
    assert sorted(p.name for p in public.iterdir()) == ['keep.txt'] and sentinel.read_text() == 'original'


@pytest.mark.parametrize('problem', ['count', 'upstream'])
def test_incomplete_pair_cannot_advance_the_pointer_or_change_source(tmp_path, monkeypatch, problem):
    root = tmp_path / 'private'
    root.mkdir()
    original = mirror.DEFINITIONS
    producer(monkeypatch)
    definitions.export(root, state(), dt.date(2026, 11, 19))
    held = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}
    producer(monkeypatch, fail=problem == 'upstream', mismatch=problem == 'count')
    with pytest.raises((RuntimeError, capture.private.SnapshotError)):
        definitions.export(root, state(), dt.date(2026, 11, 20))
    assert mirror.DEFINITIONS == original
    assert {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()} == held


def network(monkeypatch):
    markets = [dict(market_id='synthetic-market', city_key='fixture', resolution_date='2026-11-18',
                    unit='C', huge_unneeded_payload='x' * 10000)]
    bands = [dict(band_id='synthetic-band', market_id='synthetic-market', band_index=0,
                  **{'markets.resolution_date': '2026-11-18'})]
    db = FakeDB({'markets': markets, 'bands': bands})
    calls = []
    def rest(table, params):
        calls.append((table, list(params)))
        return db.rest(table, params)
    monkeypatch.setattr(mirror, 'rest', rest)
    monkeypatch.setattr(mirror, 'exact_count', db.count)
    return calls


def test_recent_network_reads_request_only_the_serialized_identity_columns(tmp_path, monkeypatch):
    calls = network(monkeypatch)
    monkeypatch.setattr(mirror, 'DEFINITIONS', str(tmp_path / 'definitions'))
    mirror.recent_definitions(state(), dt.date(2026, 11, 19), False)
    for table, params in calls:
        projection = dict(params)['select']
        expected = ','.join(definitions.COLUMNS[table])
        if table == 'bands':
            expected += ',markets!inner(resolution_date)'
        assert projection == expected and '*' not in projection
    assert len(calls) >= 2


def test_private_incremental_pushes_and_verifies_the_definition_pair(repos, monkeypatch):
    monkeypatch.setattr(seed, 'REPO', capture.DESTINATION)
    target, bare = ready_private(repos)
    network(monkeypatch)
    result = capture.incremental(target, ['markets', 'bands'], 'fixture-private-token',
                                 today=dt.date(2026, 11, 19))
    assert result['ok'] and result['definitions']['rows'] == {'markets': 1, 'bands': 1}
    assert not result['live_retirement_allowed']
    commit = git(bare, 'rev-parse', 'main')
    assert result['remote_commit'] == commit
    paths = definitions.paths(target, commit)
    assert len(paths) == 3
    for path in paths:
        assert git(bare, 'rev-parse', 'main:' + path) == git(target, 'hash-object', path)
    marker = json.loads((target / definitions.MARKER).read_text())
    with pytest.raises(capture.reader.PrivateArchiveUnavailable, match='stale'):
        definitions.paths(target, commit, minimum_asof=dt.datetime.fromisoformat(marker['exported_at']) + dt.timedelta(days=1))
    # A new closed-mirror boundary cannot silently use an older definition pair.
    manifest_path = target / capture.private.MIRROR
    manifest = json.loads(manifest_path.read_text())
    manifest['tables']['markets']['through'] = '2026-11-11'
    manifest_path.write_text(json.dumps(manifest))
    receipt_path = target / capture.private.RECEIPT
    receipt = json.loads(receipt_path.read_text())
    receipt['files'][capture.private.MIRROR] = capture.private.file_receipt(manifest_path)
    receipt_path.write_text(json.dumps(receipt))
    git(target, 'add', '.')
    git(target, 'commit', '-qm', 'fixture later mirror boundary')
    with pytest.raises(capture.reader.PrivateArchiveUnavailable, match='boundary'):
        definitions.paths(target, git(target, 'rev-parse', 'HEAD'))


def test_failed_definitions_fail_the_run_and_preserve_the_committed_pair(repos, monkeypatch):
    monkeypatch.setattr(seed, 'REPO', capture.DESTINATION)
    target, bare = ready_private(repos)
    network(monkeypatch)
    first = capture.incremental(target, ['markets', 'bands'], 'fixture-private-token',
                                today=dt.date(2026, 11, 19))
    assert first['ok']
    kept = {p: (target / p).read_bytes() for p in definitions.paths(target, first['remote_commit'])}
    producer(monkeypatch, fail=True)
    result = capture.incremental(target, ['markets', 'bands'], 'fixture-private-token',
                                 today=dt.date(2026, 11, 19))
    assert not result['ok'] and not result['definitions']['ok']
    assert result['remote_commit'] == git(bare, 'rev-parse', 'main')
    assert {p: (target / p).read_bytes() for p in kept} == kept
