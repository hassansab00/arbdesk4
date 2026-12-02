"""A cold-input move preserves the shadow's actual inputs or refuses."""
import csv
import gzip
import hashlib
import io
import json
import os
import pathlib
import sys
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from wxpredict import capture_history as history, live_reader as lr


def fixture(tmp_path):
    first, last = history.unix("2026-10-13T00:00:00Z"), history.unix("2026-10-14T00:00:00Z")
    rows = [("hourly", "london|2026-10-13T10:00", "2026-10-13T00:36:00Z", "[12,8,50,200,5,0,1015]"),
            ("hourly", "paris|2026-10-13T10:00", "2026-10-13T00:36:00Z", "[13]"),
            ("books", "all", "2026-10-13T00:36:00Z", "{}")]
    text = io.StringIO(); w = csv.writer(text)
    w.writerow(["kind", "key", "captured_at", "payload"]); w.writerows(rows)
    blob = gzip.compress(text.getvalue().encode(), mtime=0)
    folder = tmp_path / "data/mirror/live_capture"; folder.mkdir(parents=True)
    file = folder / "part.csv.gz"; file.write_bytes(blob)
    state = {"through": "2026-10-14T00:00:00Z", "files": [{"from": "2026-10-13T00:00:00Z",
             "to": "2026-10-14T00:00:00Z", "file": file.name, "rows": len(rows),
             "sha256": hashlib.sha256(blob).hexdigest()}]}
    manifest = folder.parent / "manifest.json"
    manifest.write_text(json.dumps({"tables": {"live_capture": state}}))
    return first, last, rows, file, manifest


def test_moving_rows_to_the_mirror_keeps_identical_known_inputs(tmp_path):
    first, last, rows, _, _ = fixture(tmp_path)
    cold = history.read(first, last, kinds=("hourly",), prefixes={"london|"}, root=tmp_path)
    hot = [("hourly", "london|2026-10-13T10:00", "2026-10-14T00:36:00Z", [12.5,8,50,200,5,0,1015])]
    before, after = lr.Record([rows[0], *hot]), lr.Record([*cold, *hot])
    for at in ("2026-10-13T00:35:00Z", "2026-10-13T12:00:00Z", "2026-10-14T01:00:00Z"):
        assert before.values("hourly", history.unix(at)) == after.values("hourly", history.unix(at))
    assert len(cold) == 1


def test_an_old_manifest_missing_file_or_changed_bytes_refuses(tmp_path):
    first, last, _, file, manifest = fixture(tmp_path)
    with pytest.raises(ValueError, match="boundary"):
        history.read(first, last + 1, root=tmp_path)
    before = file.read_bytes(); file.write_bytes(before + b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        history.read(first, last, root=tmp_path)
    file.unlink()
    with pytest.raises(ValueError, match="file missing"):
        history.read(first, last, root=tmp_path)
    manifest.unlink()
    with pytest.raises(ValueError, match="unavailable"):
        history.read(first, last, root=tmp_path)


def test_the_verified_count_must_match(tmp_path):
    first, last, _, _, manifest = fixture(tmp_path)
    data = json.loads(manifest.read_text()); data["tables"]["live_capture"]["files"][0]["rows"] += 1
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="row count"):
        history.read(first, last, root=tmp_path)


def private_fixture(tmp_path, monkeypatch):
    import private_archive_read as reader
    root = tmp_path / 'private'
    root.mkdir()
    first, last, rows, file, manifest = fixture(root)
    index = root / reader.INDEX
    index.parent.mkdir(parents=True)
    index.write_text('{}')
    files = {}
    for path in (file, manifest, index):
        blob = path.read_bytes()
        files[path.relative_to(root).as_posix()] = {'sha256': hashlib.sha256(blob).hexdigest(), 'bytes': len(blob)}
    (root / reader.RECEIPT).write_text(json.dumps({'destination': {'repo': reader.REPO, 'private': True}, 'files': files}))
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()
    git('init', '-q', '-b', 'main')
    git('config', 'user.name', 'Fixture'); git('config', 'user.email', 'fixture@example.test')
    git('remote', 'add', 'origin', 'https://github.com/' + reader.REPO + '.git')
    git('add', '.'); git('commit', '-qm', 'Private capture fixture')
    commit = git('rev-parse', 'HEAD')
    monkeypatch.setenv('AD4_PRIVATE_CAPTURE_ROOT', str(root))
    monkeypatch.setenv('AD4_PRIVATE_CAPTURE_COMMIT', commit)
    return root, commit, first, last, rows, file, manifest


def test_private_capture_parity_and_no_global_reader_switch(tmp_path, monkeypatch):
    root, commit, first, last, rows, _, _ = private_fixture(tmp_path, monkeypatch)
    import private_capture_prepare as prep
    assert prep.select_paths(root, commit, first, last) == ['data/mirror/live_capture/part.csv.gz']
    assert history.read(first, last, root=tmp_path / 'stale-public') == rows
    assert history.read(first, last, kinds=['hourly'], prefixes=['london|']) == [rows[0]]
    assert not os.environ.get('AD4_PRIVATE_ARCHIVE_READ_ROOT')


@pytest.mark.parametrize('target', ['payload', 'manifest', 'commit', 'receipt'])
def test_private_capture_refuses_tampering_without_public_fallback(tmp_path, monkeypatch, target):
    import private_archive_read as reader
    root, _, first, last, _, file, manifest = private_fixture(tmp_path, monkeypatch)
    if target == 'payload':
        file.write_bytes(file.read_bytes() + b'tampered')
    elif target == 'manifest':
        manifest.write_text('{}')
    elif target == 'receipt':
        (root / reader.RECEIPT).write_text('{}')
    else:
        monkeypatch.setenv('AD4_PRIVATE_CAPTURE_COMMIT', '0' * 40)
    with pytest.raises(reader.PrivateArchiveUnavailable):
        history.read(first, last, root=tmp_path / 'public')


def test_prepare_fetches_only_metadata_and_selected_files_and_restores_environment(tmp_path, monkeypatch):
    import datetime as dt
    from types import SimpleNamespace
    import private_capture_prepare as prep
    root, _, _, _, _, _, _ = private_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(prep.requests, 'get', lambda *a, **k: SimpleNamespace(status_code=200, json=lambda: {
        'full_name': prep.reader.REPO, 'private': True, 'visibility': 'private', 'default_branch': 'main'}))
    original = prep.git
    commands = []
    def local_git(dest, *args, **kwargs):
        commands.append(args)
        if args[0] == 'fetch':
            return original(dest, 'fetch', '--quiet', str(root), 'main', **kwargs)
        return original(dest, *args, **kwargs)
    monkeypatch.setattr(prep, 'git', local_git)
    before = {k: os.environ.get(k) for k in ('AD4_PRIVATE_CAPTURE_ROOT', 'AD4_PRIVATE_CAPTURE_COMMIT')}
    result = prep.prepare(tmp_path / 'checkout', 'fixture-credential', dt.datetime(2026, 10, 15, 12, tzinfo=dt.timezone.utc))
    assert result['files'] == 1 and result['rows'] == 3
    assert {k: os.environ.get(k) for k in before} == before
    assert not any(c[0] in ('push', 'commit') for c in commands)
    assert not any('fixture-credential' in str(c) for c in commands)


def test_production_capture_and_historical_mounts_fail_closed():
    import yaml
    for name in ('pipeline_intraday.yml', 'tick.yml'):
        doc = yaml.safe_load((ROOT / '.github/workflows' / name).read_text())
        job = next(iter(doc['jobs'].values()))
        assert job['env']['AD4_PRIVATE_CAPTURE_COMMIT'] == 'unavailable'
        assert 'runner.' not in job['env']['AD4_PRIVATE_CAPTURE_ROOT']
        assert job['env']['AD4_PRIVATE_ARCHIVE_READ_ROOT'] == job['env']['AD4_PRIVATE_CAPTURE_ROOT']
        assert job['env']['AD4_PRIVATE_ARCHIVE_READ_COMMIT'] == 'unavailable'
        steps = job['steps']
        i = next(i for i,s in enumerate(steps) if s.get('name') == 'Prepare verified private weather captures')
        assert '--github-env' in steps[i]['run'] and '--with-history forecasts' in steps[i]['run']
        assert steps[i]['timeout-minutes'] == 2
        assert not steps[i].get('continue-on-error')
        assert i < next(j for j,s in enumerate(steps) if 'scripts/tick.py' in s.get('run','') or 'scripts/probability_engine.py' in s.get('run',''))
