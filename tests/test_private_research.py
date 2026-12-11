"""Private research reads original bytes and the exact latest definition pair."""
import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path
import sys

import pytest

import private_archive_snapshot as archive
import private_archive_read as reader
import private_capture_prepare as prepare
import private_market_definitions as definitions
from test_private_training import world, git
from test_private_market_definitions import producer
sys.path.insert(0, str(archive.SOURCE_ROOT / 'tools'))
from wxpredict import arrival_dataset, live_reader


@pytest.fixture
def research(world, monkeypatch):
    source, private, remote, _ = world
    tables = {}
    receipt = json.loads((private / reader.RECEIPT).read_text())
    for table in ('prediction_checkpoints', 'fact_checkpoint_outcome', 'variant_shadow_checkpoints', 'live_capture'):
        data = gzip.compress(b'checkpoint_id,record\noriginal,"{""exact"":true}"\n', mtime=0)
        relative = f'data/mirror/{table}/fixture.csv.gz'
        path = private / relative;path.parent.mkdir(parents=True);path.write_bytes(data)
        proof = archive.file_receipt(path)
        receipt['files'][relative] = proof
        tables[table] = dict(kind='append', through='2026-12-01T00:00:00+00:00', files=[
            dict(file=path.name, **{'from':None}, to='2026-12-01T00:00:00+00:00',
                 sha256=proof['sha256'], rows=1)])
    for table in ('markets', 'bands'):
        tables[table] = dict(kind='closed', through='2026-11-22', files=[])
    manifest = dict(schema=1, tables=tables)
    (private / archive.MIRROR).write_text(json.dumps(manifest))
    producer(monkeypatch)
    definitions.export(private, manifest, dt.date(2026, 12, 1))
    # A previous nonempty pair remains preserved when a new empty pair is
    # published. The reader must use the pointer, never glob all old files.
    producer(monkeypatch, empty=True)
    definitions.export(private, manifest, dt.date(2026, 12, 1))
    for path in (private / 'data').rglob('*'):
        if path.is_file() and path != private / reader.RECEIPT:
            receipt['files'][path.relative_to(private).as_posix()] = archive.file_receipt(path)
    (private / reader.RECEIPT).write_text(json.dumps(receipt))
    git(private, 'add', '.');git(private, 'commit', '-qm', 'Synthetic private research history')
    commit = git(private, 'rev-parse', 'HEAD')
    monkeypatch.setenv('AD4_PRIVATE_RESEARCH_ROOT', str(private))
    monkeypatch.setenv('AD4_PRIVATE_RESEARCH_COMMIT', commit)
    return source, private, commit


def test_private_mirrors_return_original_frozen_values_and_refuse_public_fallback(research):
    source, private, commit = research
    rows = arrival_dataset.mirrored_rows('prediction_checkpoints', 0, dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc).timestamp())
    assert rows == [dict(checkpoint_id='original', record='{"exact":true}')]
    with pytest.raises(ValueError, match='another mirror root'):
        arrival_dataset.mirrored_rows('prediction_checkpoints', 0, 1, root=str(source))
    (private / 'data/mirror/prediction_checkpoints/fixture.csv.gz').write_bytes(b'changed')
    with pytest.raises(reader.PrivateArchiveUnavailable):
        arrival_dataset.mirrored_rows('prediction_checkpoints', 0, 1)


def test_new_empty_definition_pair_does_not_reanimate_old_rows(research):
    source, private, commit = research
    assert live_reader.read_definitions() == ([], [])
    assert len(list((private / definitions.DIRECTORY).glob('*.gz'))) == 4
    with pytest.raises(ValueError, match='another root'):
        live_reader.read_definitions(str(source))


def test_preparation_selects_exact_pair_and_refuses_an_unreached_boundary(research):
    source, private, commit = research
    now = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    selected = prepare.research_paths(private, commit, 0, now.timestamp())
    pair = definitions.paths(private, commit)
    assert set(pair).issubset(selected)
    assert len(selected) == 7  # Four research mirrors, marker, and exact two files.
    with pytest.raises(ValueError, match='boundary'):
        prepare.research_paths(private, commit, 0, now.timestamp() + 1)
