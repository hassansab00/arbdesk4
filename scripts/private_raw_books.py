"""Preserve complete retained raw-book windows, including later corrections.

Source fingerprints reconcile every closed UTC day; only changed days download
payloads. Before/after manifests must agree. Prior revisions stay in private Git.
This never deletes source records or claims recovery of already-retired history.

A day the books archive has retired (at or before the newest logged books
prune, ingest_log job archive_books, `archived_through`) keeps the revision
preserved before the prune took its rows: since 21 Dec the prune can take a
whole day (sql/ad4_books_prices_edges_history.sql), and the rows it took are
in data/archive/books. Such a day's source may shrink or vanish; it may not
grow or show a key outside the preserved range. A day after the cut that
vanishes still refuses.
"""
import copy
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
from pathlib import Path
import re

from archive_files import publish_immutable
from common import rest, rpc
_LIVE_RPC = rpc                    # the database itself, not a test's source
import private_archive_read as reader
import private_archive_snapshot as archive

DATASET = 'book_snapshots_full'
POLICY = 'retained-raw-books-reconciled-v1'
FIELDS = ('snapshot_id', 'band_id', 'observed_at', 'source_sha256', 'source_json')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def validate_manifest(doc, today, *, with_hash=True):
    if (doc.get('schema') != 1 or doc.get('before') != str(today)
            or doc.get('unassigned_rows') != 0 or not isinstance(doc.get('windows'), list)):
        raise ValueError('Raw book source boundary is incomplete')
    seen = set()
    for window in doc['windows']:
        day = dt.date.fromisoformat(window['day'])
        if (day >= today or day in seen or type(window.get('rows')) is not int or window['rows'] <= 0
                or type(window.get('first_id')) is not int or type(window.get('last_id')) is not int
                or window['first_id'] > window['last_id']
                or with_hash and not re.fullmatch('[a-f0-9]{64}', str(window.get('source_sha256', '')))):
            raise ValueError('Invalid raw book source window')
        seen.add(day)


def source_manifest(call, today):
    doc = call('raw_book_archive_days_v1', dict(p_before=str(today)))
    validate_manifest(doc, today, with_hash=False)
    windows = []
    for summary in doc['windows']:
        window = call('raw_book_archive_day_v1', dict(p_day=summary['day']))
        if any(window.get(k) != summary[k] for k in ('day','rows','first_id','last_id')):
            raise ValueError('Raw book day changed during fingerprint capture')
        windows.append(window)
    doc = dict(doc, windows=windows)
    validate_manifest(doc, today)
    return doc


def window_blob(window, call):
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out, fieldnames=FIELDS, lineterminator='\n')
    writer.writeheader()
    # Start at the already-fingerprinted minimum key. Otherwise a late day
    # can scan every older primary-key entry before reaching its first page.
    after = window['first_id'] - 1 if window['first_id'] > -(2**63) else None
    hashes = []
    while len(hashes) < window['rows']:
        page = call('raw_book_archive_page_v1', dict(p_day=window['day'], p_last_id=window['last_id'],
                                                   p_after=after, p_limit=250))
        if not isinstance(page, list) or not page or len(page) > 250:
            raise ValueError('Raw book page is missing, oversized or incomplete')
        for item in page:
            identity, payload, expected = item['snapshot_id'], item['payload'], item['sha256']
            if (type(identity) is not int or after is not None and identity <= after
                    or not window['first_id'] <= identity <= window['last_id']
                    or not isinstance(payload, str) or sha(payload.encode()) != expected):
                raise ValueError('Raw book page identity/hash mismatch')
            row = json.loads(payload)
            observed = dt.datetime.fromisoformat(row['observed_at'].replace('Z','+00:00'))
            if (row['snapshot_id'] != identity or observed.tzinfo is None
                    or str(observed.astimezone(dt.timezone.utc).date()) != window['day']):
                raise ValueError('Raw book row differs from its UTC source window')
            writer.writerow(dict(snapshot_id=identity, band_id=row.get('band_id'), observed_at=row['observed_at'],
                                 source_sha256=expected, source_json=payload))
            hashes.append(expected)
            after = identity
    if (len(hashes) != window['rows'] or after != window['last_id']
            or sha('\n'.join(hashes).encode()) != window['source_sha256']):
        raise ValueError('Raw book window differs from its complete source fingerprint')
    return gzip.compress(out.getvalue().encode(), mtime=0)


def retired_through():
    """The newest logged books prune's `archived_through` day, or None."""
    log = rest('ingest_log', [('select', 'detail'), ('job', 'eq.archive_books'), ('status', 'eq.ok'),
                              ('detail->>archived_through', 'not.is.null'),
                              ('order', 'finished_at.desc'), ('limit', '1')])
    return str(log[0]['detail']['archived_through'])[:10] if log else None


def export(root, manifest, today, *, call=None, retired=None):
    if call is None:
        call = rpc
        if retired is None and call is _LIVE_RPC:
            retired = retired_through()
    root = Path(root).resolve()
    before = source_manifest(call, today)
    prior = manifest['tables'].get(DATASET, {})
    prior_windows = prior.get('source_windows', {})
    selected, staged, total = [], [], 0
    commit = archive.git(root, 'rev-parse', 'HEAD')
    source_days = {w['day'] for w in before['windows']}
    # A day the books archive retired keeps the revision preserved before its
    # rows left; they are in data/archive/books.
    frozen = {day for day in prior_windows if retired is not None and day <= retired}
    kept_windows = {}

    def keep(window):
        existing = next((f for f in prior.get('files', []) if f.get('source_day') == window['day']), None)
        if existing is None:
            raise ValueError('Raw book source fingerprint has no registered file')
        if existing.get('rows') != window['rows'] or existing.get('source_sha256') != window['source_sha256']:
            raise ValueError('Raw book file differs from its registered source window')
        relative = f'data/mirror/{DATASET}/' + existing['file']
        reader.verify_file(root / relative, root=root, commit=commit)
        selected.append(existing)
        kept_windows[window['day']] = copy.deepcopy(window)

    # A missing source window cannot erase an earlier preserved window. This
    # exporter never authorizes or assumes any independent retention action.
    if set(prior_windows) - source_days - frozen:
        raise ValueError('A previously preserved raw source window disappeared')
    for day in sorted(frozen - source_days):
        keep(prior_windows[day])
    for window in before['windows']:
        if window['day'] in frozen and prior_windows[window['day']] != window:
            was = prior_windows[window['day']]
            if (window['rows'] > was['rows'] or window['first_id'] < was['first_id']
                    or window['last_id'] > was['last_id']):
                raise ValueError('A retired raw book day gained rows outside its preserved window')
            keep(was)
            continue
        if prior_windows.get(window['day']) == window:
            keep(window)
            continue
        blob = window_blob(window, call)
        filename = f'raw-books-{window["day"]}-{window["source_sha256"]}.csv.gz'
        relative = f'data/mirror/{DATASET}/' + filename
        existing_path = archive.checked_path(root, relative)
        if existing_path.exists():
            reader.verify_file(existing_path, root=root, commit=commit)
            original = existing_path.read_bytes()
            if gzip.decompress(original) != gzip.decompress(blob):
                raise ValueError('Raw book source identity has conflicting preserved bytes')
            # Keep the first verified gzip encoding even across runtime changes.
            blob = original
        upper = str(dt.date.fromisoformat(window['day']) + dt.timedelta(days=1)) + 'T00:00:00+00:00'
        selected.append(dict(file=filename, rows=window['rows'], sha256=sha(blob), source_day=window['day'],
            source_sha256=window['source_sha256'], **{'from':window['day']+'T00:00:00+00:00','to':upper}))
        staged.append((relative, blob))
        kept_windows[window['day']] = copy.deepcopy(window)
        total += window['rows']
    after = source_manifest(call, today)
    if before != after:
        raise ValueError('Raw book source changed during preservation; prior snapshot retained')
    for relative, blob in staged:
        publish_immutable(archive.checked_path(root, relative), blob)
    selected.sort(key=lambda f: f['source_day'])
    manifest['tables'][DATASET] = dict(kind='append', policy=POLICY,
        through=str(today)+'T00:00:00+00:00', files=selected,
        source_windows=dict(sorted(kept_windows.items())),
        coverage='all retained dated raw rows before cutoff; a day the books archive retired keeps '
                 'its last revision preserved before the prune; excludes already-retired history',
        live_retirement_allowed=False)
    return total, 'reconciled full retained raw windows'


def rows(root, commit, *, first=None, last=None, band_ids=None):
    """Complete stored raw rows, from the exact selected window revisions."""
    root = Path(root).resolve()
    reader.verify_file(root / archive.MIRROR, root=root, commit=commit)
    state = json.loads((root / archive.MIRROR).read_text())['tables'][DATASET]
    if state.get('policy') != POLICY:
        raise ValueError('Private raw book policy is unavailable')
    for asset in state['files']:
        day = asset['source_day']
        if first is not None and day < first or last is not None and day > last:
            continue
        expected = f'raw-books-{day}-{asset["source_sha256"]}.csv.gz'
        if asset['file'] != expected:
            raise ValueError('Raw book asset differs from its source identity')
        path = archive.checked_path(root, f'data/mirror/{DATASET}/' + asset['file'])
        reader.verify_file(path, root=root, commit=commit)
        blob = path.read_bytes()
        if sha(blob) != asset['sha256']:
            raise ValueError('Raw book mirror asset hash mismatch')
        text = gzip.decompress(blob).decode()
        previous = csv.field_size_limit()
        hashes, result = [], []
        try:
            csv.field_size_limit(max(previous, len(text)))
            for record in csv.DictReader(io.StringIO(text)):
                if sha(record['source_json'].encode()) != record['source_sha256']:
                    raise ValueError('Raw book source row hash mismatch')
                row = json.loads(record['source_json'])
                if str(row['snapshot_id']) != record['snapshot_id'] or str(row.get('band_id') or '') != record['band_id']:
                    raise ValueError('Raw book row identity mismatch')
                hashes.append(record['source_sha256'])
                if band_ids is None or row.get('band_id') in band_ids:
                    result.append(row)
        finally:
            csv.field_size_limit(previous)
        if len(hashes) != asset['rows'] or sha('\n'.join(hashes).encode()) != asset['source_sha256']:
            raise ValueError('Raw book source window count/hash mismatch')
        yield from result
