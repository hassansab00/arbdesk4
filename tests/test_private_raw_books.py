"""Full retained books reconcile late rows and revisions without losing old files."""
import copy
import datetime as dt
import hashlib
import json

import pytest

import private_archive_incremental as capture
import private_raw_books as books
import private_archive_read as reader
from test_private_archive_incremental import ready_private
from test_private_archive_snapshot import repos, git
import test_private_archive_snapshot as seed


class Source:
    def __init__(self):
        self.data = [dict(snapshot_id=i, band_id='synthetic-band', observed_at='2026-11-17T10:00:00+00:00',
            bid_levels=[dict(price='0.2200', size='1.25')], ask_levels=None, extra=dict(index=i))
            for i in range(-1, 299)]
        self.pages = 0
        self.corrupt = False
        self.change_during_copy = False

    def encoded(self, row):
        payload = json.dumps(row, sort_keys=True)
        return dict(snapshot_id=row['snapshot_id'], payload=payload, sha256=books.sha(payload.encode()))

    def __call__(self, name, args):
        if name in ('raw_book_archive_days_v1', 'raw_book_archive_day_v1'):
            encoded = [self.encoded(r) for r in sorted(self.data, key=lambda x:x['snapshot_id'])]
            windows = []
            if encoded:
                windows = [dict(day='2026-11-17', rows=len(encoded), first_id=encoded[0]['snapshot_id'],
                    last_id=encoded[-1]['snapshot_id'], source_sha256=books.sha('\n'.join(r['sha256'] for r in encoded).encode()))]
            if name == 'raw_book_archive_day_v1':
                return windows[0]
            return dict(schema=1, before=args['p_before'], unassigned_rows=0,
                        windows=[{k:v for k,v in w.items() if k != 'source_sha256'} for w in windows])
        assert name == 'raw_book_archive_page_v1'
        self.pages += 1
        rows = [self.encoded(r) for r in sorted(self.data, key=lambda x:x['snapshot_id'])
                if (args['p_after'] is None or r['snapshot_id'] > args['p_after']) and r['snapshot_id'] <= args['p_last_id']]
        page = rows[:args['p_limit']]
        if self.corrupt and page:
            page[0]['sha256'] = 'f' * 64
        if self.change_during_copy:
            self.data[0]['extra']['concurrent'] = True
        return page


def test_full_windows_are_incremental_but_reconcile_late_and_corrected_rows(repos, monkeypatch):
    monkeypatch.setattr(seed, 'REPO', capture.DESTINATION)
    target, remote = ready_private(repos)
    source = Source();monkeypatch.setattr(books, 'rpc', source)
    before_source = copy.deepcopy(source.data)
    result = capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))
    assert result['ok'] and not result['live_retirement_allowed']
    assert result['tables'][books.DATASET]['rows_exported'] == 300 and source.pages == 2
    commit = git(remote, 'rev-parse', 'main')
    assert result['remote_commit'] == commit
    assert list(books.rows(target, commit)) == sorted(before_source, key=lambda r:r['snapshot_id'])
    old = {str(p):p.read_bytes() for p in (target / 'data/mirror' / books.DATASET).glob('*.gz')}
    repeat = capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))
    assert repeat['ok'] and repeat['tables'][books.DATASET]['rows_exported'] == 0 and source.pages == 2
    # A backdated insert and corrected payload in an already closed window
    # must both be preserved, without overwriting the prior complete revision.
    late = copy.deepcopy(source.data[-1]);late['snapshot_id'] = 1000
    source.data.append(late);source.data[3]['extra']['correction'] = 'retained'
    result = capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))
    assert result['ok'] and result['tables'][books.DATASET]['rows_exported'] == 301
    commit = result['remote_commit']
    assert list(books.rows(target, commit)) == sorted(source.data, key=lambda r:r['snapshot_id'])
    assert list(books.rows(target, commit, band_ids={'missing'})) == []
    assert len(list((target / 'data/mirror' / books.DATASET).glob('*.gz'))) == 2
    for path, data in old.items():
        assert __import__('pathlib').Path(path).read_bytes() == data


@pytest.mark.parametrize('fault', ['corrupt', 'concurrent', 'disappeared'])
def test_a_refused_window_never_advances_its_previous_manifest_or_deletes_files(repos, monkeypatch, fault):
    monkeypatch.setattr(seed, 'REPO', capture.DESTINATION)
    target, remote = ready_private(repos)
    source = Source();monkeypatch.setattr(books, 'rpc', source)
    result = capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))
    original = json.loads((target / capture.private.MIRROR).read_text())['tables'][books.DATASET]
    files = {str(p):p.read_bytes() for p in (target / 'data/mirror' / books.DATASET).glob('*.gz')}
    source.data[0]['extra']['revision'] = True
    source.corrupt = fault == 'corrupt';source.change_during_copy = fault == 'concurrent'
    if fault == 'disappeared':source.data = []
    result = capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))
    assert not result['ok'] and not result['tables'][books.DATASET]['ok']
    assert json.loads((target / capture.private.MIRROR).read_text())['tables'][books.DATASET] == original
    assert {str(p):p.read_bytes() for p in (target / 'data/mirror' / books.DATASET).glob('*.gz')} == files


def test_raw_reader_refuses_altered_private_bytes(repos, monkeypatch):
    monkeypatch.setattr(seed, 'REPO', capture.DESTINATION)
    target, remote = ready_private(repos)
    monkeypatch.setattr(books, 'rpc', Source())
    result = capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))
    asset = next((target / 'data/mirror' / books.DATASET).glob('*.gz'))
    asset.write_bytes(b'changed')
    with pytest.raises(reader.PrivateArchiveUnavailable):
        list(books.rows(target, result['remote_commit']))


def test_full_raw_source_is_private_only():
    assert books.DATASET in capture.TABLES and books.DATASET not in capture.mirror.TABLES


def test_returning_to_a_preserved_source_revision_keeps_its_original_encoding(repos, monkeypatch):
    monkeypatch.setattr(seed, 'REPO', capture.DESTINATION)
    target, remote = ready_private(repos)
    source = Source();monkeypatch.setattr(books, 'rpc', source)
    original_rows = copy.deepcopy(source.data)
    capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))
    original_path = next((target / 'data/mirror' / books.DATASET).glob('*.gz'))
    original_bytes = original_path.read_bytes()
    compress = books.gzip.compress
    monkeypatch.setattr(books.gzip, 'compress', lambda data, **kw:compress(data, mtime=1))
    source.data[0]['extra']['revision'] = True
    assert capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))['ok']
    source.data = original_rows
    result = capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))
    assert result['ok'] and original_path.read_bytes() == original_bytes
    assert list(books.rows(target, result['remote_commit'])) == sorted(original_rows, key=lambda r:r['snapshot_id'])


@pytest.mark.parametrize('change', ['vanished', 'shrank', 'stripped'])
def test_a_retired_day_keeps_the_revision_preserved_before_its_rows_left(repos, monkeypatch, change):
    """Since 21 Dec the books archive can take a whole UTC day of books (the
    closing books too). A day at or before its newest logged cut keeps its last
    preserved revision; the rows that left are in data/archive/books."""
    monkeypatch.setattr(seed, 'REPO', capture.DESTINATION)
    target, remote = ready_private(repos)
    source = Source();monkeypatch.setattr(books, 'rpc', source);monkeypatch.setattr(books, '_LIVE_RPC', source)
    original = copy.deepcopy(source.data)
    monkeypatch.setattr(books, 'retired_through', lambda: None)
    assert capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))['ok']
    files = {str(p):p.read_bytes() for p in (target / 'data/mirror' / books.DATASET).glob('*.gz')}
    if change == 'vanished':
        source.data = []
    elif change == 'shrank':
        source.data = source.data[:50]
    else:
        source.data[5]['bid_levels'] = None
    monkeypatch.setattr(books, 'retired_through', lambda: '2026-11-17')
    result = capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))
    assert result['ok'] and result['tables'][books.DATASET]['rows_exported'] == 0
    assert list(books.rows(target, result['remote_commit'])) == sorted(original, key=lambda r:r['snapshot_id'])
    assert {str(p):p.read_bytes() for p in (target / 'data/mirror' / books.DATASET).glob('*.gz')} == files


@pytest.mark.parametrize('fault', ['grew', 'not_retired'])
def test_a_retired_day_may_not_grow_and_a_live_day_may_not_vanish(repos, monkeypatch, fault):
    monkeypatch.setattr(seed, 'REPO', capture.DESTINATION)
    target, remote = ready_private(repos)
    source = Source();monkeypatch.setattr(books, 'rpc', source);monkeypatch.setattr(books, '_LIVE_RPC', source)
    monkeypatch.setattr(books, 'retired_through', lambda: None)
    assert capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))['ok']
    original = json.loads((target / capture.private.MIRROR).read_text())['tables'][books.DATASET]
    if fault == 'grew':
        late = copy.deepcopy(source.data[-1]);late['snapshot_id'] = 1000;source.data.append(late)
        monkeypatch.setattr(books, 'retired_through', lambda: '2026-11-17')
    else:
        source.data = []
        monkeypatch.setattr(books, 'retired_through', lambda: '2026-11-16')
    result = capture.incremental(target, [books.DATASET], 'fixture-private-token', today=dt.date(2026,11,19))
    assert not result['ok'] and not result['tables'][books.DATASET]['ok']
    assert json.loads((target / capture.private.MIRROR).read_text())['tables'][books.DATASET] == original
