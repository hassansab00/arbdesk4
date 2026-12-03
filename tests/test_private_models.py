"""Private model I/O retains original model identity and publication ordering."""
import base64
from contextlib import nullcontext
import gzip
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

import private_archive_read as reader
import private_model_store as store
from private_model_io import bind, unavailable
from test_private_training import world, git
sys.path.insert(0, str(store.archive.SOURCE_ROOT / 'tools'))
from wxpredict import common, current_model, current_registry, cycle_registry, model_artifacts, private_artifacts


@pytest.fixture
def models(world, monkeypatch):
    source, private, remote, _ = world
    raw = b'explicit synthetic model weights for storage testing'
    sha = hashlib.sha256(raw).hexdigest()
    blob = gzip.compress(raw, mtime=0)
    candidate = 'data/models/wxrd/candidates/wxrd-auto-20261119-' + sha[:12] + '.json'
    meta = dict(version='wxrd-auto-20261119-' + sha[:12], model_sha256=sha,
                asset_url='https://github.com/hassansab00/arbdesk4/releases/download/fixture/model.txt.gz',
                fit_last='2026-10-15')
    data = {store.REQUIRED[0]: dict(schema=1, paused=False, history=[]),
            store.REQUIRED[1]: dict(schema=1, paused=False, changes_serving=False, history=[]),
            store.REQUIRED[2]: dict(version='synthetic-baseline', fit_last='2026-10-01'),
            candidate: meta}
    encoded = (json.dumps(meta)+'\n').encode()
    data[store.REQUIRED[0]]['current'] = dict(schema=1, variant='wxrd_auto', metadata=candidate,
        metadata_sha256=hashlib.sha256(encoded).hexdigest(), model_sha256=sha)
    for relative, doc in data.items():
        path = source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encoded if relative == candidate else json.dumps(doc).encode())
    git(source, 'add', '.');git(source, 'commit', '-qm', 'Synthetic committed model lineage')
    weights = source.parent / 'weights.txt.gz';weights.write_bytes(blob)
    monkeypatch.setattr(model_artifacts, 'ensure', lambda *a, **k: str(weights))
    store.seed(private, source)
    store.seed_artifacts(private)
    store.publish(private, 'fixture')
    monkeypatch.setattr(common, 'ROOT', str(source))
    return source, private, remote, sha, meta, weights


def test_private_seed_keeps_committed_identities_and_is_verified_before_reuse(models):
    source, private, remote, sha, meta, weights = models
    assert store.seed(private, source) == []
    assert store.publish(str(private), 'fixture') == 0
    assert git(source, 'status', '--porcelain') == ''
    assert (private / store.artifact_path(sha)).read_bytes() == weights.read_bytes()
    assert git(private, 'rev-parse', 'HEAD') == git(remote, 'rev-parse', 'HEAD')
    marker = json.loads((private / store.SEED).read_text())
    for relative, blob in marker['source_blobs'].items():
        assert git(private, 'hash-object', relative) == blob


def test_private_reader_uses_exact_private_pointer_and_never_downloads_public_weights(models, monkeypatch):
    source, private, remote, sha, meta, _ = models
    def refuse(*a, **k):
        raise AssertionError('Public artifact network access is forbidden')
    monkeypatch.setattr(model_artifacts.requests, 'get', refuse)
    original = current_registry.selected
    with bind(private, git(private, 'rev-parse', 'HEAD')):
        selected, value = cycle_registry.selected()
        assert Path(selected).is_relative_to(private) and value == meta
        assert model_artifacts.ensure(meta) == str(private / store.artifact_path(sha))
        assert current_registry.selected() is None
        with pytest.raises(ValueError, match='cannot write'):
            cycle_registry.record(dict(night='2026-12-01', decision='wait'))
    assert current_registry.selected is original
    assert git(source, 'status', '--porcelain') == ''


def test_private_model_tampering_and_wrong_commit_fail_before_read(models):
    _, private, _, sha, meta, _ = models
    commit = git(private, 'rev-parse', 'HEAD')
    with pytest.raises(reader.PrivateArchiveUnavailable):
        with bind(private, '0' * 40):
            pass
    path = private / store.artifact_path(sha)
    path.write_bytes(gzip.compress(b'different weights', mtime=0))
    with pytest.raises(reader.PrivateArchiveUnavailable):
        with bind(private, commit):
            pass


def test_new_weights_are_remote_verified_before_registering_private_lineage(models):
    source, private, remote, _, _, _ = models
    raw = b'synthetic next candidate'
    sha = hashlib.sha256(raw).hexdigest()
    path = source.parent / 'next.txt.gz';path.write_bytes(gzip.compress(raw, mtime=0))
    with bind(private, git(private, 'rev-parse', 'HEAD'), writer=True, token='fixture'):
        url = model_artifacts.publish(path, 'wxrd-auto-20261201-' + sha[:12], sha)
        assert url == store.PREFIX + sha
        assert git(remote, 'cat-file', '-e', 'HEAD:' + store.artifact_path(sha)) == ''
        meta = dict(version='wxrd-auto-20261201-'+sha[:12], model_sha256=sha, asset_url=url)
        cycle_registry.record(dict(night='2026-12-01', decision='accept shadow'), meta)
        assert cycle_registry.selected()[1] == meta
    store.publish(private, 'fixture')
    with bind(private, git(private, 'rev-parse', 'HEAD')):
        assert cycle_registry.selected()[1] == meta
    assert git(source, 'status', '--porcelain') == ''


def test_current_publication_keeps_database_readback_and_original_reference(models, monkeypatch):
    source, private, remote, _, _, _ = models
    raw = b'synthetic private current model'
    sha = hashlib.sha256(raw).hexdigest()
    path = source.parent / 'current.txt.gz';blob = gzip.compress(raw, mtime=0);path.write_bytes(blob)
    calls = []
    def rpc(name, args):
        calls.append(name)
        if name == 'read_current_forecast_artifact':
            return dict(model_sha256=sha, compressed=base64.b64encode(blob).decode(),
                        compressed_sha256=hashlib.sha256(blob).hexdigest())
    monkeypatch.setattr(common, 'ops', lambda: SimpleNamespace(rpc=rpc, request_deadline=lambda *a: nullcontext()))
    with bind(private, git(private, 'rev-parse', 'HEAD'), writer=True, token='fixture'):
        url = private_artifacts.publish(path, 'synthetic-current', sha)
        assert url == private_artifacts.PREFIX + sha
        assert calls == ['register_current_forecast_artifact', 'read_current_forecast_artifact']
        assert git(remote, 'cat-file', '-e', 'HEAD:' + store.artifact_path(sha)) == ''
        assert private_artifacts.ensure(dict(asset_url=url, model_sha256=sha)) == str(private / store.artifact_path(sha))
        assert len(calls) == 2  # Ordinary reads do not download the database artifact again.


def test_failed_artifact_push_cannot_register_a_new_pointer(models, monkeypatch):
    _, private, remote, sha, meta, weights = models
    before = git(remote, 'rev-parse', 'HEAD')
    actual = store.archive.git
    def fail(root, *args, **kwargs):
        if args[0] == 'push':
            raise store.archive.SnapshotError('Fixture push failed')
        return actual(root, *args, **kwargs)
    # A distinct artifact makes this a genuine remote publication attempt.
    raw = b'synthetic push refusal';sha = hashlib.sha256(raw).hexdigest()
    weights.write_bytes(gzip.compress(raw, mtime=0))
    monkeypatch.setattr(store.archive, 'git', fail)
    with bind(private, before, writer=True, token='fixture'):
        with pytest.raises(store.archive.SnapshotError):
            model_artifacts.publish(weights, 'wxrd-auto-20261201-'+sha[:12], sha)
    assert git(remote, 'rev-parse', 'HEAD') == before
    assert git(remote, 'show', 'HEAD:' + cycle_registry.REGISTRY) == git(private, 'show', 'HEAD:' + cycle_registry.REGISTRY)


def test_adapter_preserves_registered_source_fingerprints(models):
    _, private, _, _, _, _ = models
    before = current_model.source_hashes()
    # source_hashes resolves its code directory, independently of data roots.
    with bind(private, git(private, 'rev-parse', 'HEAD'), writer=True, token='fixture'):
        assert current_model.source_hashes() == before
    assert current_model.source_hashes() == before


def test_unavailable_private_state_cannot_fall_back_to_a_public_candidate(models):
    source, private, _, _, _, _ = models
    original = cycle_registry.selected
    with unavailable():
        with pytest.raises(reader.PrivateArchiveUnavailable):
            cycle_registry.selected(str(source))
        with pytest.raises(reader.PrivateArchiveUnavailable):
            current_registry.selected(str(source))
    assert cycle_registry.selected is original
