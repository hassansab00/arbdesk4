import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

import private_training as training
import private_archive_read as reader
import private_capture_prepare  # import before fixtures replace the writer's Git helper


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()


def init(root, origin):
    root.mkdir()
    git(root, 'init', '-q', '-b', 'main')
    git(root, 'config', 'user.name', 'Fixture')
    git(root, 'config', 'user.email', 'fixture@example.test')
    git(root, 'remote', 'add', 'origin', origin)


@pytest.fixture
def world(tmp_path, monkeypatch):
    source, private, remote = (tmp_path / n for n in ('source', 'private', 'remote.git'))
    init(source, 'https://github.com/hassansab00/arbdesk4.git')
    blob = gzip.compress(b'key,value\noriginal,1\n', mtime=0)
    for path in training.REQUIRED:
        p = source / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(blob)
    git(source, 'add', '.'); git(source, 'commit', '-qm', 'Original training')
    init(private, 'https://github.com/' + reader.REPO + '.git')
    files = {}
    for name, data in [(reader.INDEX, b'{}'), ('data/mirror/manifest.json', b'{"tables":{}}')]:
        path = private / name
        path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(data)
        files[name] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
    (private / reader.RECEIPT).write_text(json.dumps({'destination': {'repo': reader.REPO, 'private': True}, 'files': files}))
    git(private, 'add', '.'); git(private, 'commit', '-qm', 'Private baseline')
    subprocess.check_call(['git', 'clone', '--quiet', '--bare', str(private), str(remote)])
    original = training.archive.git
    def local_git(root, *args, **kwargs):
        if args[0] == 'fetch':
            return original(root, 'fetch', '--quiet', str(remote), 'refs/heads/main')
        if args[0] == 'push':
            return original(root, 'push', str(remote), 'HEAD:refs/heads/main')
        return original(root, *args, **kwargs)
    monkeypatch.setattr(training.archive, 'git', local_git)
    monkeypatch.setattr(training.archive, 'validate_destination', lambda *a, **k: {'branch': 'main'})
    return source, private, remote, blob


def test_seed_uses_only_committed_blobs_and_keeps_source_bytes(world):
    source, private, _, original = world
    path = source / training.REQUIRED[0]
    path.write_bytes(b'uncommitted change')
    (source / 'data/training/previous_runs/untracked.csv.gz').write_bytes(b'untracked')
    paths = training.seed(private, source)
    assert (private / training.REQUIRED[0]).read_bytes() == original
    assert not (private / 'data/training/previous_runs/untracked.csv.gz').exists()
    assert path.read_bytes() == b'uncommitted change'
    assert set(paths) == {*training.REQUIRED, training.SEED}


def test_seed_publishes_and_then_verifies_remote_reader_before_reuse(world):
    source, private, remote, _ = world
    before = git(source, 'rev-parse', 'HEAD')
    paths = training.seed(private, source)
    assert training.publish(private, 'fixture', paths) == len(paths)
    assert git(private, 'rev-parse', 'HEAD') == git(remote, 'rev-parse', 'HEAD')
    assert training.seed(private, source) == []
    assert git(source, 'rev-parse', 'HEAD') == before
    assert git(source, 'status', '--porcelain') == ''
    receipt = json.loads((private / reader.RECEIPT).read_text())
    assert receipt['live_retirement_allowed'] is False
    assert receipt['files'][training.REQUIRED[0]]['rows'] == 1
    (private / training.REQUIRED[0]).write_bytes(b'tampered')
    with pytest.raises(reader.PrivateArchiveUnavailable):
        training.seed(private, source)


def test_seed_never_overwrites_an_unregistered_private_tree(world):
    source, private, _, _ = world
    p = private / training.REQUIRED[0]; p.parent.mkdir(parents=True); p.write_bytes(b'keep')
    with pytest.raises(training.archive.SnapshotError, match='overwrite'):
        training.seed(private, source)
    assert p.read_bytes() == b'keep'


@pytest.mark.parametrize('change', ['delete', 'unexpected', 'symlink'])
def test_publication_refuses_deleted_unexpected_or_symlink_paths(world, change):
    source, private, _, _ = world
    paths = training.seed(private, source); training.publish(private, 'fixture', paths)
    p = private / training.REQUIRED[0]
    if change == 'delete': p.unlink()
    elif change == 'unexpected': (private / 'unexpected.txt').write_text('refuse')
    else:
        p.unlink(); p.symlink_to(source / training.REQUIRED[0])
    with pytest.raises(training.archive.SnapshotError):
        training.changed_paths(private)


def test_a_lost_push_does_not_advance_remote_snapshot(world, monkeypatch):
    source, private, remote, _ = world
    old = git(remote, 'rev-parse', 'HEAD')
    paths = training.seed(private, source)
    actual = training.archive.git
    def fail(root, *args, **kwargs):
        if args[0] == 'push': raise training.archive.SnapshotError('push refused')
        return actual(root, *args, **kwargs)
    monkeypatch.setattr(training.archive, 'git', fail)
    with pytest.raises(training.archive.SnapshotError): training.publish(private, 'fixture', paths)
    assert git(remote, 'rev-parse', 'HEAD') == old


def test_writer_refuses_source_root():
    with pytest.raises(training.archive.SnapshotError):
        training.outside_source(training.archive.SOURCE_ROOT / 'private')


def test_failed_stage_preserves_partial_work_before_next_stage(world, monkeypatch):
    source, private, remote, _ = world
    actual_seed = training.seed
    monkeypatch.setattr(training, 'seed', lambda root: actual_seed(root, source))
    actual_run = subprocess.run
    calls = []
    first = 'data/training/ensembles/partial.csv.gz'
    def run(command, **kwargs):
        if command[0] != sys.executable:
            return actual_run(command, **kwargs)
        name = command[-1]
        if calls:
            # The previous stage must already be reachable at remote HEAD.
            assert git(remote, 'cat-file', '-e', 'HEAD:' + first) == ''
        calls.append(name)
        relative = first if name == 'forecasts' else 'data/training/ensembles/next.csv.gz'
        p = private / relative; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(gzip.compress(b'key,value\nretained,2\n', mtime=0))
        return SimpleNamespace(returncode=1 if name == 'forecasts' else 0)
    monkeypatch.setattr(training.subprocess, 'run', run)
    result = training.train(private, 'fixture', ['forecasts', 'ensembles'])
    assert result['ok'] is False
    assert not result['stages']['forecasts']['ok'] and result['stages']['ensembles']['ok']
    assert calls == ['forecasts', 'ensembles']
    assert git(source, 'status', '--porcelain') == ''


def test_a_bad_output_stops_before_any_later_stage(world, monkeypatch):
    source, private, remote, _ = world
    actual_seed = training.seed
    monkeypatch.setattr(training, 'seed', lambda root: actual_seed(root, source))
    actual_run = subprocess.run
    calls = []
    def run(command, **kwargs):
        if command[0] != sys.executable:
            return actual_run(command, **kwargs)
        calls.append(command[-1])
        p = private / 'data/training/ensembles/incomplete.csv.gz'
        p.parent.mkdir(parents=True, exist_ok=True);p.write_bytes(b'not a gzip')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(training.subprocess, 'run', run)
    with pytest.raises(training.archive.SnapshotError):
        training.train(private, 'fixture', ['forecasts', 'ensembles'])
    assert calls == ['forecasts']
    with pytest.raises(subprocess.CalledProcessError):
        git(remote, 'cat-file', '-e', 'HEAD:data/training/ensembles/incomplete.csv.gz')


@pytest.mark.parametrize('name', list(training.STAGES))
def test_existing_producers_are_bound_to_private_paths(world, monkeypatch, name):
    source, private, _, _ = world
    sys.path.insert(0, str(training.archive.SOURCE_ROOT / 'tools'))
    from wxpredict import common, fetch_obs, market_update, forward_audit, day_review
    import honest_record, ensemble_record
    modules = {'forecasts': honest_record, 'ensembles': ensemble_record,
               'stations': fetch_obs, 'markets': market_update,
               'audit': forward_audit, 'review': day_review}
    # Restore mutable producer constants when the test ends.
    for attr in ('DIR', 'BEST_MATCH_FILE', 'MODELS_FILE', 'HOURLY_FILE'):
        monkeypatch.setattr(honest_record, attr, getattr(honest_record, attr))
    monkeypatch.setattr(ensemble_record, 'FILE', ensemble_record.FILE)
    def check(argv):
        assert common.DATA_ROOT == str(private)
        if name == 'forecasts':
            assert Path(honest_record.BEST_MATCH_FILE).is_relative_to(private)
            assert Path(honest_record.HOURLY_FILE).is_relative_to(private)
        if name == 'ensembles': assert Path(ensemble_record.FILE).is_relative_to(private)
        if name == 'audit': assert argv[0] == '--out' and Path(argv[1]).is_relative_to(private)
        return {'points_written': 1} if name == 'markets' else 0
    monkeypatch.setattr(modules[name], 'main', check)
    old = common.DATA_ROOT
    try:
        assert training.run_stage(name, private) == 0
    finally:
        common.use_root(old)


def test_private_training_reader_retains_values_and_names_its_actual_history(world, monkeypatch):
    source, private, _, _ = world
    paths = training.seed(private, source); training.publish(private, 'fixture', paths)
    sys.path.insert(0, str(training.archive.SOURCE_ROOT / 'tools'))
    from wxpredict import common, decision_inputs
    import honest_record
    commit = git(private, 'rev-parse', 'HEAD')
    monkeypatch.setenv('AD4_PRIVATE_TRAINING_ROOT', str(private))
    monkeypatch.setenv('AD4_PRIVATE_TRAINING_COMMIT', commit)
    old = common.DATA_ROOT
    common.use_root(str(private))
    try:
        assert list(common.read_csv(private / training.REQUIRED[0])) == [{'key':'original','value':'1'}]
        assert honest_record.read_rows(private / training.REQUIRED[0]) == [['original','1']]
        with pytest.raises(ValueError, match='cannot write'):
            honest_record.write_rows(str(private / training.REQUIRED[0]), ['key','value'], [])
        assert decision_inputs.history_identity()[0] == commit
        assert decision_inputs.history_location() == {'history_repo': reader.REPO}
        with pytest.raises(reader.PrivateArchiveUnavailable):
            list(common.read_csv(source / training.REQUIRED[0]))
        p = private / training.REQUIRED[0]; p.write_bytes(b'changed')
        with pytest.raises(reader.PrivateArchiveUnavailable): list(common.read_csv(p))
    finally:
        common.use_root(old)


def test_private_training_paths_require_seed_and_complete_baseline(world):
    source, private, _, _ = world
    import private_capture_prepare as prepare
    paths = training.seed(private, source); training.publish(private, 'fixture', paths)
    # This fixture has no city mirror and cannot silently use public cities.
    with pytest.raises(ValueError, match='incomplete'):
        prepare.training_paths(private, git(private, 'rev-parse', 'HEAD'))


def test_a_truncated_audit_json_is_not_published(world):
    source, private, remote, _ = world
    paths = training.seed(private, source); training.publish(private, 'fixture', paths)
    before = git(remote, 'rev-parse', 'HEAD')
    p = private / 'data/eval/wxpredict/forward/incomplete.json'
    p.parent.mkdir(parents=True);p.write_text('{"partial":')
    with pytest.raises(json.JSONDecodeError):
        training.publish(private, 'fixture', training.changed_paths(private))
    assert git(remote, 'rev-parse', 'HEAD') == before


def test_ensemble_defaults_follow_the_bound_private_file(world, monkeypatch):
    import ensemble_record
    _, private, _, _ = world
    target = private / 'data/training/ensembles/ensemble_daily.csv.gz'
    monkeypatch.setattr(ensemble_record, 'FILE', str(target))
    row = ['kept'] * len(ensemble_record.HEADER)
    ensemble_record.write_rows([row])
    assert target.exists() and ensemble_record.read_rows() == [row]


def test_public_source_data_changes_are_rejected(monkeypatch):
    monkeypatch.setattr(training.archive, 'git', lambda *a, **k: ' M data/training/ensembles/ensemble_daily.csv.gz')
    with pytest.raises(training.archive.SnapshotError, match='public source'):
        training.assert_source_clean()


def test_daily_station_learning_prepares_private_inputs_before_ingest_and_learning():
    import yaml
    doc = yaml.safe_load((training.archive.SOURCE_ROOT / '.github/workflows/pipeline_daily.yml').read_text())
    job = doc['jobs']['daily']
    assert job['env']['AD4_PRIVATE_TRAINING_COMMIT'] == 'unavailable'
    steps = job['steps']
    prep = next(i for i,s in enumerate(steps) if s.get('name') == 'Prepare verified private station-learning inputs')
    ingest = next(i for i,s in enumerate(steps) if 'scripts/forecast_nightly.py' in s.get('run',''))
    learning = next(i for i,s in enumerate(steps) if 'scripts/strategy_learn.py' in s.get('run',''))
    assert prep < ingest < learning
    assert job['env']['AD4_PRIVATE_ARCHIVE_READ_COMMIT'] == 'unavailable'
    assert '--with-history forecasts,forecast_models,observations,books,ladders,probabilities,resolution' in steps[prep]['run']
    assert '--with-training' in steps[prep]['run']
    assert "evidence_only != true" in steps[prep]['if']
