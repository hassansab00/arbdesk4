"""Private deltas keep original data, verify receipts, and never retire rows."""
import copy
import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

import mirror_to_repo as mirror
import private_archive_incremental as capture
from test_mirror_to_repo import FakeDB, file_rows


@pytest.fixture
def world(tmp_path, monkeypatch):
    root = tmp_path / 'mirror-world'
    root.mkdir()
    db = FakeDB({'ingest_log': [
        {'log_id': str(i), 'logged_at': f'2026-11-{day:02d}T10:00:00+00:00',
         'detail': {'value': i, 'null': None}} for i, day in [(1, 16), (2, 17), (3, 18)]]})
    monkeypatch.setattr(mirror, 'rest', db.rest)
    monkeypatch.setattr(mirror, 'exact_count', db.count)
    monkeypatch.setattr(mirror, 'PAGE', 1)
    return root, db


def manifest(root):
    return json.loads((root / 'data/mirror/manifest.json').read_text())


def test_incremental_windows_never_download_old_rows_again(world):
    root, db = world
    first, paths = capture.export_tables(root, ['ingest_log'], dt.date(2026, 11, 18))
    assert first['ingest_log']['rows_exported'] == 2
    original = {p: (root / p).read_bytes() for p in paths}
    second, added = capture.export_tables(root, ['ingest_log'], dt.date(2026, 11, 19))
    assert second['ingest_log']['rows_exported'] == 1
    assert len(added) == 1
    assert file_rows(root / added[0])[0]['log_id'] == '3'
    for path, data in original.items():
        assert (root / path).read_bytes() == data
    pages = db.pages
    again, files = capture.export_tables(root, ['ingest_log'], dt.date(2026, 11, 19))
    assert again['ingest_log']['state'] == 'up to date' and not files
    assert db.pages == pages


def test_failed_count_cannot_advance_previous_window(world, monkeypatch):
    root, db = world
    capture.export_tables(root, ['ingest_log'], dt.date(2026, 11, 18))
    before = copy.deepcopy(manifest(root)['tables']['ingest_log'])
    monkeypatch.setattr(mirror, 'exact_count', lambda *a: 999)
    result, _ = capture.export_tables(root, ['ingest_log'], dt.date(2026, 11, 19))
    assert not result['ingest_log']['ok']
    assert manifest(root)['tables']['ingest_log'] == before


def test_one_failed_table_keeps_successful_table_and_restores_global_paths(world):
    root, db = world
    old = mirror.ROOT, mirror.MIRROR, mirror.MANIFEST
    results, paths = capture.export_tables(root, ['prediction_checkpoints', 'ingest_log'], dt.date(2026, 11, 19))
    assert not results['prediction_checkpoints']['ok'] and results['ingest_log']['ok']
    assert paths and 'prediction_checkpoints' not in manifest(root)['tables']
    assert (mirror.ROOT, mirror.MIRROR, mirror.MANIFEST) == old


def test_full_csv_column_union_preserves_later_fields_and_json_nulls():
    import csv, io
    rows = list(csv.DictReader(io.StringIO(mirror.to_csv([
        {'id': 1, 'payload': {'missing': None}}, {'id': 2, 'new_column': 'preserve'}]))))
    assert rows[1]['new_column'] == 'preserve'
    assert json.loads(rows[0]['payload']) == {'missing': None}


def test_private_copy_receipts_do_not_claim_retirement_or_hide_table_failure(monkeypatch):
    import common
    calls = []
    monkeypatch.setenv('SUPABASE_URL', 'https://fixture.invalid')
    monkeypatch.setenv('SUPABASE_SERVICE_KEY', 'fixture')
    monkeypatch.setattr(common, 'log_run', lambda *a: calls.append(a))
    capture.log_preservation({'ok': False, 'tables': {
        'weather_observations': {'ok': True, 'rows_exported': 7},
        'other': {'ok': False}}})
    assert [(c[0],c[1]) for c in calls] == [('mirror_to_repo','error'),('archive_observations','attention')]
    assert calls[1][2] == 7 and calls[1][3]['live_retirement_allowed'] is False


def test_verdict_recovery_is_pinned_private_and_does_not_receive_writer_token(tmp_path, monkeypatch):
    from types import SimpleNamespace
    got = {}
    monkeypatch.setenv('AD4_PRIVATE_ARCHIVE_TOKEN', 'fixture-writer-credential')
    monkeypatch.setattr(capture.private, 'git', lambda *a, **k: 'a' * 40)
    def run(command, **kwargs):
        got.update(command=command, **kwargs)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(capture.subprocess, 'run', run)
    assert capture.restore_private_verdicts(tmp_path)
    assert got['command'][-1].endswith('/scripts/restore_verdicts.py')
    assert got['env']['AD4_PRIVATE_ARCHIVE_READ_ROOT'] == str(tmp_path)
    assert got['env']['AD4_PRIVATE_ARCHIVE_READ_COMMIT'] == 'a' * 40
    assert 'AD4_PRIVATE_ARCHIVE_TOKEN' not in got['env']
    assert got['timeout'] == 180


def test_receipt_changes_or_unreceipted_manifest_refuse_before_export(tmp_path, monkeypatch):
    root = tmp_path
    p = root / capture.private.RECEIPT
    p.parent.mkdir(parents=True)
    p.write_text('{}\n')
    monkeypatch.setattr(capture.reader, '_git', lambda *a: b'other\n')
    with pytest.raises(capture.private.SnapshotError, match='committed'):
        capture.checked_inventory(root)
    monkeypatch.setattr(capture.reader, '_git', lambda *a: p.read_bytes())
    with pytest.raises(capture.private.SnapshotError, match='destination'):
        capture.checked_inventory(root)


def test_invalid_table_or_private_root_never_starts_export(tmp_path, monkeypatch):
    export = Mock()
    monkeypatch.setattr(capture, 'export_tables', export)
    for tables in ([], ['ingest_log', 'ingest_log'], ['unknown']):
        with pytest.raises(capture.private.SnapshotError):
            capture.incremental(tmp_path, tables, 'fixture')
    export.assert_not_called()
    monkeypatch.delenv('AD4_PRIVATE_ARCHIVE_TOKEN', raising=False)
    assert capture.main(['--private-root', str(tmp_path / 'new')]) == 1
    export.assert_not_called()


def test_old_archive_clock_can_never_run_retirement_or_public_export():
    root = Path(__file__).resolve().parents[1]
    old = yaml.safe_load((root / '.github/workflows/archive_observations.yml').read_text())
    assert old['jobs']['archive']['if'] == '${{ false }}'
    steps = old['jobs']['private_preservation']['steps']
    mirror = next(i for i,s in enumerate(steps) if 'private_archive_incremental.py' in s.get('run',''))
    training = next(i for i,s in enumerate(steps) if 'private_training.py' in s.get('run',''))
    assert '--tables all' in steps[mirror]['run']
    assert mirror < training
    assert "archive_only != 'true'" in steps[training]['if']
    assert old['jobs']['private_preservation']['timeout-minutes'] == 50
    assert '--restore-verdicts' in steps[mirror]['run']
    workflow = (root / '.github/workflows/private_archive_incremental.yml').read_text()
    assert 'group: ad4-private-archive-writer' in workflow
    assert 'contents: read' in workflow
    assert 'upload-artifact' not in workflow
    assert 'git push' not in workflow
    assert '--commit' not in workflow and '--prune' not in workflow

# Real local Git remotes exercise commit/push/fetch and the pinned reader;
# only network destinations and Supabase responses are fixtures.
from test_private_archive_snapshot import repos as repos, catalogs, git
import test_private_archive_snapshot as seed


def ready_private(repos):
    source, target, bare, meta, network = repos
    git(target, 'remote', 'set-url', 'origin', f'https://github.com/{capture.DESTINATION}.git')
    meta['full_name'] = capture.DESTINATION
    catalogs(target)
    receipt = {'schema': 1, 'destination': {'repo': capture.DESTINATION, 'private': True},
               'files': capture.private.verify_catalogs(target),
               'private_readers_verified': False, 'live_retirement_allowed': False}
    (target / capture.private.RECEIPT).write_text(json.dumps(receipt) + '\n')
    git(target, 'add', '.')
    git(target, 'commit', '-qm', 'verified seed')
    capture.private.git(target, 'push', 'origin', 'HEAD:refs/heads/main')
    return target, bare


def test_real_remote_preserves_seed_and_new_bytes_then_reads_pinned_receipt(repos, world, monkeypatch):
    monkeypatch.setattr(seed, "REPO", capture.DESTINATION)
    target, bare = ready_private(repos)
    old = {str(p.relative_to(target)): p.read_bytes() for p in (target / 'data').rglob('*.gz')}
    result = capture.incremental(target, ['ingest_log'], 'fixture-private-token', today=dt.date(2026, 11, 18))
    assert result['ok'] and result['verified_new_files'] == 1
    assert result['remote_commit'] == git(bare, 'rev-parse', 'main')
    assert result['live_retirement_allowed'] is False
    for path, data in old.items():
        assert (target / path).read_bytes() == data
    receipt = json.loads((target / capture.private.RECEIPT).read_text())
    assert receipt['files']['data/archive/observations/seed.csv.gz']['rows'] == 1
    assert not receipt['private_readers_verified']
    assert not receipt['live_retirement_allowed']
    again = capture.incremental(target, ['ingest_log'], 'fixture-private-token', today=dt.date(2026, 11, 18))
    assert again['ok'] and again['verified_new_files'] == 0
    assert again['tables']['ingest_log']['rows_exported'] == 0


def test_remote_push_failure_cannot_claim_verified_export(repos, world, monkeypatch):
    monkeypatch.setattr(seed, "REPO", capture.DESTINATION)
    target, bare = ready_private(repos)
    before = git(bare, 'rev-parse', 'main')
    original = capture.private.git
    def fail(root, *args, **kwargs):
        if args[0] == 'push' and '--dry-run' not in args:
            raise capture.private.SnapshotError('fixture push refused')
        return original(root, *args, **kwargs)
    monkeypatch.setattr(capture.private, 'git', fail)
    with pytest.raises(capture.private.SnapshotError, match='push refused'):
        capture.incremental(target, ['ingest_log'], 'fixture-private-token', today=dt.date(2026, 11, 18))
    assert git(bare, 'rev-parse', 'main') == before
