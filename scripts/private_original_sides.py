"""Incremental private original-side evidence, with the original restore gate.

Only immutable rows missing from the last verified snapshot leave the database.
Accounts/orders are frozen again by the existing single-snapshot service RPC.
Old chunks and membership documents stay preserved. Sessions are never exported.
This is a recovery reader, not permission to retire live operational evidence.
"""
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import zlib

import archive_original_sides as original
from archive_files import publish_immutable
from common import rpc
import private_archive_read as reader
import private_archive_snapshot as archive

DATASET = 'original_side_evidence'
SNAPSHOTS = 'data/original_sides/snapshots'
ENTITIES = dict(original_side_owners='owner_id', original_side_rule_receipts='rules_sha256',
    original_side_ladder_receipts='ladder_sha256', original_side_calls='call_id',
    original_side_books='snapshot_id', original_side_quotes='attempt_id',
    original_side_evaluations='evaluation_id', original_side_policies='policy_id',
    original_side_policy_events='event_id', original_side_accounts='account_id',
    original_side_allocation_plans='plan_id', original_side_allocations='allocation_id',
    original_side_decisions='decision_id', original_side_orders='order_id',
    original_side_execution_events='order_id', original_side_resolution_receipts='proof_hash',
    original_side_settlements='settlement_id', original_side_ledger='entry_id',
    original_side_stage_events='event_id')
MUTABLE = {'original_side_accounts', 'original_side_orders'}
CONTINUITY_ENTITY = 'original_side_evaluations'
COLUMNS = ['entity', 'record_id', 'source_sha256', 'source_json']
LEDGER = 'data/original_sides/ledger'
LEDGER_READER = '4d6ef346f6d38fe84c1d22254a03eeaf48241131b38c17b1e8f95b83cc876e3d'
HISTORY = 'data/original_sides/history'
HISTORY_RAW_LIMIT = 128 * 1024 * 1024
HISTORY_COMPRESSED_LIMIT = 32 * 1024 * 1024


def publish_history_bundle(root, document, stamp):
    """One verified private asset for a later SQL reader; never a browser blob."""
    raw = document['payload'].encode()
    if sha(raw) != document['sha256'] or len(raw) > HISTORY_RAW_LIMIT:
        raise ValueError('Private history bundle exceeds its verified input bound')
    blob = gzip.compress(raw, mtime=0)
    if len(blob) > HISTORY_COMPRESSED_LIMIT:
        raise ValueError('Private history bundle exceeds its compressed read bound')
    relative = f'{HISTORY}/{sha(blob)}.json.gz'
    publish_immutable(archive.checked_path(root, relative), blob)
    return dict(file=relative, sha256=sha(blob), bytes=len(blob), uncompressed_bytes=len(raw),
                payload_sha256=document['sha256'], snapshot_at=stamp,
                live_retirement_allowed=False), relative


def read_history(root, commit):
    """Service-only full SQL inputs for all owners, not an owner response.

    Verify the committed single asset before independent SQL restore/read proof.
    Do not expose this through generic archive catalogs or raw download routes.
    """
    root = Path(root).resolve()
    reader.verify_file(root / archive.MIRROR, root=root, commit=commit)
    state = json.loads((root / archive.MIRROR).read_text())['tables'][DATASET]
    item = state.get('history_bundle')
    if (not isinstance(item, dict) or not isinstance(item.get('file'), str)
            or not re.fullmatch(HISTORY + r'/[a-f0-9]{64}\.json\.gz', item['file'])
            or item['file'] != f"{HISTORY}/{item.get('sha256')}.json.gz"
            or item.get('snapshot_at') != state['through'] or item.get('live_retirement_allowed') is not False
            or type(item.get('bytes')) is not int or not 0 < item['bytes'] <= HISTORY_COMPRESSED_LIMIT
            or type(item.get('uncompressed_bytes')) is not int or not 0 < item['uncompressed_bytes'] <= HISTORY_RAW_LIMIT):
        raise ValueError('Complete private history read bundle is not published')
    target = archive.checked_path(root, item['file'])
    reader.verify_file(target, root=root, commit=commit)
    blob = target.read_bytes()
    if len(blob) != item['bytes'] or sha(blob) != item['sha256']:
        raise ValueError('Private history bundle differs from its receipt')
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    raw = decoder.decompress(blob, HISTORY_RAW_LIMIT + 1)
    if (not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
            or len(raw) != item['uncompressed_bytes'] or sha(raw) != item['payload_sha256']):
        raise ValueError('Private history bundle decoded identity differs')
    document = dict(payload=raw.decode(), sha256=sha(raw))
    data = json.loads(document['payload'])
    if 'history' not in data or membership(data['manifest'])['snapshot_at'] != item['snapshot_at']:
        raise ValueError('Private history bundle lacks frozen dependency membership')
    return document


def publish_ledger(root, projection, data):
    """Publish only the original SQL's immutable entries, separately by account.

    The offline database has already proved exact rows and financial reads.
    Plans, balances, mutable order state and session credentials are not assets.
    """
    frozen = membership(data['manifest'])
    if (projection.get('schema') != 1 or projection.get('reader_sha256') != LEDGER_READER
            or projection.get('snapshot_at') != frozen['snapshot_at']
            or projection.get('membership_sha256') != data['manifest']['sha256']):
        raise ValueError('Canonical private ledger projection required')
    packets = {p['table']: p['rows'] for p in data['packets']}
    accounts = {r['account_id']: r['owner_id'] for r in map(json.loads, packets['original_side_accounts'])}
    expected = {account: set() for account in accounts}
    for row in map(json.loads, packets['original_side_ledger']):
        expected[row['account_id']].add(str(row['entry_id']))
    selections, paths, seen = [], [], set()
    for account in projection['accounts']:
        key, owner = account['account_id'], account['owner_id']
        if key in seen or key not in accounts or owner != accounts[key]:
            raise ValueError('Private ledger account membership differs')
        seen.add(key)
        entries = account['entries']
        ids = [r['entry_id'] for r in entries]
        if (len(ids) != len(set(ids)) or set(ids) != expected[key]
                or ids != sorted(ids, key=int, reverse=True)):
            raise ValueError('Private ledger entries differ from frozen membership')
        pages = []
        for start in range(0, len(entries), 100):
            group = entries[start:start + 100]
            raw = json.dumps(dict(schema=1, reader_sha256=LEDGER_READER,
                account_id=key, owner_id=owner, entries=group), sort_keys=True, separators=(',', ':')).encode()
            blob = gzip.compress(raw, mtime=0)
            relative = f'{LEDGER}/{sha(blob)}.json.gz'
            publish_immutable(archive.checked_path(root, relative), blob)
            pages.append(dict(file=relative, sha256=sha(blob), bytes=len(blob), rows=len(group),
                              max_id=group[0]['entry_id'], min_id=group[-1]['entry_id']))
            paths.append(relative)
        selections.append(dict(account_id=key, owner_id=owner, entries=len(entries), pages=pages))
    if seen != set(accounts):
        raise ValueError('Private ledger account projection is incomplete')
    index = dict(schema=1, reader_sha256=LEDGER_READER, snapshot_at=frozen['snapshot_at'],
                 membership_sha256=data['manifest']['sha256'], accounts=selections,
                 live_retirement_allowed=False)
    raw = (json.dumps(index, sort_keys=True, separators=(',', ':')) + '\n').encode()
    relative = f'{LEDGER}/index-{sha(raw)}.json'
    publish_immutable(archive.checked_path(root, relative), raw)
    return dict(file=relative, sha256=sha(raw)), [*paths, relative]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def membership(envelope):
    raw = envelope['payload']
    if not isinstance(raw, str) or sha(raw.encode()) != envelope['sha256']:
        raise ValueError('Private original-side membership hash mismatch')
    manifest = json.loads(raw)
    entities = manifest.get('entities')
    if (manifest.get('schema_version') != '20261111214539'
            or manifest.get('sessions') != 'excluded_ephemeral_owner_credentials_reissue_after_restore'
            or not isinstance(entities, list) or len(entities) != len(ENTITIES)):
        raise ValueError('Complete session-free original-side membership required')
    seen = set()
    for entity in entities:
        name = entity['table']
        if name not in ENTITIES or name in seen or entity['pk'] != ENTITIES[name]:
            raise ValueError('Unexpected original-side entity')
        seen.add(name)
        mutable = name in MUTABLE
        key, other = ('mutable_snapshot', 'immutable_ids') if mutable else ('immutable_ids', 'mutable_snapshot')
        members, count = entity.get(key), entity.get('rows')
        if (type(count) is not int or count < 0 or count > (2000 if mutable else 50000)
                or not isinstance(members, list) or len(members) != count or other in entity
                or any(not isinstance(x, str) for x in members)):
            raise ValueError('Invalid original-side membership')
        ids = [row_key(name, x) for x in members] if mutable else members
        if len(set(ids)) != count:
            raise ValueError('Duplicate original-side membership')
        hashes = entity.get('immutable_sha256')
        if hashes is not None and (mutable or not isinstance(hashes, dict) or set(hashes) != set(ids)
                or any(not isinstance(h, str) or not re.fullmatch('[a-f0-9]{64}', h) for h in hashes.values())):
            raise ValueError('Invalid original-side source fingerprints')
        if 'preserved_ids' in entity:
            preserved = entity['preserved_ids']
            if (name != CONTINUITY_ENTITY or not isinstance(preserved, list)
                    or any(not isinstance(k, str) for k in preserved)
                    or len(set(preserved)) != len(preserved) or not set(preserved).issubset(ids)):
                raise ValueError('Invalid original-side preservation receipt membership')
    return manifest


def row_key(entity, raw):
    if entity not in ENTITIES or not isinstance(raw, str):
        raise ValueError('Unexpected original-side row')
    row = json.loads(raw)
    key = row.get(ENTITIES[entity]) if isinstance(row, dict) else None
    if type(key) not in (str, int) or not str(key):
        raise ValueError('Original-side row identity required')
    return str(key)


def _chunk(root, item, *, commit=None):
    name = item['file']
    if not re.fullmatch(r'original-side-[a-f0-9]{64}\.csv\.gz', name):
        raise ValueError('Unexpected private evidence asset')
    path = archive.checked_path(root, f'data/mirror/{DATASET}/{name}')
    if commit:
        reader.verify_file(path, root=root, commit=commit)
    blob = path.read_bytes()
    if sha(blob) != item['sha256']:
        raise ValueError('Private evidence chunk checksum mismatch')
    raw = gzip.decompress(blob)
    if name != f'original-side-{sha(raw)}.csv.gz':
        raise ValueError('Private evidence chunk identity mismatch')
    prior = csv.field_size_limit()
    try:
        csv.field_size_limit(max(prior, len(raw)))
        records = csv.DictReader(io.StringIO(raw.decode()), strict=True)
        if records.fieldnames != COLUMNS:
            raise ValueError('Private evidence chunk schema mismatch')
        rows = list(records)
    finally:
        csv.field_size_limit(prior)
    if len(rows) != item['rows']:
        raise ValueError('Private evidence chunk row count mismatch')
    for row in rows:
        if (set(row) != set(COLUMNS) or sha(row['source_json'].encode()) != row['source_sha256']
                or row_key(row['entity'], row['source_json']) != row['record_id']):
            raise ValueError('Private original-side row differs from its receipt')
    return rows


def _document(root, state, *, commit=None):
    latest = state['latest']
    path = latest['file']
    if not re.fullmatch(SNAPSHOTS + r'/[a-f0-9]{64}\.json', path):
        raise ValueError('Unexpected original-side snapshot path')
    target = archive.checked_path(root, path)
    if commit:
        reader.verify_file(target, root=root, commit=commit)
    raw = target.read_bytes()
    if sha(raw) != latest['sha256'] or path != f'{SNAPSHOTS}/{sha(raw)}.json':
        raise ValueError('Private original-side snapshot checksum mismatch')
    doc = json.loads(raw)
    if doc.get('schema') != 1 or doc.get('live_retirement_allowed') is not False:
        raise ValueError('Unexpected original-side recovery contract')
    manifest = membership(doc['manifest'])
    if set(doc.get('entities', {})) != set(ENTITIES):
        raise ValueError('Private original-side snapshot is incomplete')
    assets = {x['file']: x for x in state['files']}
    if len(assets) != len(state['files']):
        raise ValueError('Duplicate original-side asset')
    packets = []
    for entity in manifest['entities']:
        name = entity['table']
        rows = {}
        paths = doc['entities'][name]
        if not isinstance(paths, list) or len(paths) != len(set(paths)):
            raise ValueError('Invalid original-side chunk membership')
        for filename in paths:
            for row in _chunk(root, assets[filename], commit=commit):
                key = row['record_id']
                if row['entity'] != name or key in rows:
                    raise ValueError('Unexpected or duplicate original-side row')
                rows[key] = row['source_json']
        members = entity.get('immutable_ids')
        if members is None:
            frozen = {row_key(name, raw): raw for raw in entity['mutable_snapshot']}
            if rows != frozen:
                raise ValueError('Original-side mutable projection differs from its frozen snapshot')
            members = list(frozen)
        if set(rows) != set(members) or len(rows) != entity['rows']:
            raise ValueError('Original-side frozen membership differs from its private chunks')
        if 'immutable_sha256' in entity and any(sha(raw.encode()) != entity['immutable_sha256'][key]
                                               for key, raw in rows.items()):
            raise ValueError('Original-side frozen source fingerprints differ from private chunks')
        packets.append(dict(table=name, rows=[rows[k] for k in members]))
    data = dict(manifest=doc['manifest'], packets=packets)
    if 'history' in doc:
        data['history'] = doc['history']
    body = json.dumps(data, separators=(',', ':'))
    return dict(payload=body, sha256=sha(body.encode())), doc


def read(root, commit):
    """Reconstruct the complete existing restore format from pinned private files.

    Service/operator recovery use only: this contains all owners' evidence.
    It must not be sent through an individual owner's application session.
    """
    root = Path(root).resolve()
    reader.verify_file(root / archive.MIRROR, root=root, commit=commit)
    state = json.loads((root / archive.MIRROR).read_text())['tables'][DATASET]
    return _document(root, state, commit=commit)[0]


def verify_restore(document, path):
    """Keep the independent database restore gate on cold reads too."""
    path = Path(path)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
        stream.write(json.dumps(document, separators=(',', ':')))
    import subprocess
    result = subprocess.run(['node', str(original.ROOT / 'tools/restore_original_sides.cjs'), str(path)],
                            capture_output=True, timeout=300, env=original.verification_environment())
    if result.returncode:
        raise ValueError('Private original-side independent restore refused')
    result = json.loads(result.stdout)
    if result.get('verified') is not True or result.get('tables') != len(ENTITIES):
        raise ValueError('Private original-side restore did not verify every entity')
    return result


def export(root, manifest, today):
    """Keep exact immutable chunks, re-freeze mutable rows, then restore and publish."""
    root = Path(root).resolve()
    if root.is_relative_to(archive.SOURCE_ROOT) or archive.SOURCE_ROOT.is_relative_to(root):
        raise ValueError('Original-side evidence must stay outside public source')
    old = manifest['tables'].get(DATASET)
    commit = archive.git(root, 'rev-parse', 'HEAD')
    previous, selections = {}, {name: [] for name in ENTITIES}
    files = [] if old is None else list(old['files'])
    if old is not None:
        prior, doc = _document(root, old, commit=commit)
        for packet in json.loads(prior['payload'])['packets']:
            if packet['table'] not in MUTABLE:
                previous[packet['table']] = {row_key(packet['table'], raw): raw for raw in packet['rows']}
                selections[packet['table']] = doc['entities'][packet['table']]
    frozen, downloaded = None, 0

    def cached_call(name, args=None):
        nonlocal frozen, downloaded
        if name == 'begin_original_side_archive':
            snapshot = rpc('begin_original_side_continuity_archive_v1')
            envelope = dict(snapshot['original'], history=snapshot['history'])
            frozen = membership(envelope)
            for entity in frozen['entities']:
                if entity['table'] not in MUTABLE:
                    hashes = entity.get('immutable_sha256')
                    if hashes is None:
                        raise ValueError('Current immutable source fingerprints required')
                    if not set(previous.get(entity['table'], {})).issubset(entity['immutable_ids']):
                        raise ValueError('Previously preserved original-side source membership disappeared')
                    for key, raw in previous.get(entity['table'], {}).items():
                        if sha(raw.encode()) != hashes[key]:
                            raise ValueError('Preserved immutable source bytes changed')
            return envelope
        if name != 'read_original_side_archive_rows' or frozen is None:
            raise ValueError('Unexpected original-side archive request')
        entity, ids = args['p_table'], args['p_ids']
        cache = previous.get(entity, {})
        missing = [key for key in ids if key not in cache]
        fresh = rpc(name, dict(p_table=entity, p_ids=missing)) if missing else []
        mapping = {row_key(entity, raw): raw for raw in fresh}
        if len(mapping) != len(fresh) or set(mapping) != set(missing):
            raise ValueError('Original-side page does not match exact frozen membership')
        source_hashes = next(e['immutable_sha256'] for e in frozen['entities'] if e['table'] == entity)
        if any(sha(raw.encode()) != source_hashes[key] for key, raw in mapping.items()):
            raise ValueError('Original-side page differs from frozen source fingerprints')
        downloaded += len(fresh)
        return [cache[key] if key in cache else mapping[key] for key in ids]

    with tempfile.TemporaryDirectory(prefix='ad4-private-original-side-') as scratch:
        bundle = Path(scratch) / 'verified.json'
        ledger_output = Path(scratch) / 'ledger.json'
        original.export(bundle, call=cached_call, ledger_output=ledger_output)
        document = json.loads(bundle.read_text())
        data = json.loads(document['payload'])
        ledger_projection = json.loads(ledger_output.read_text())
    # All source pages, account/ledger reconciliation and exact database
    # restore succeeded before any file or catalog pointer can be published.
    stamp = frozen['snapshot_at']
    if not isinstance(stamp, str) or dt.datetime.fromisoformat(stamp).tzinfo is None:
        raise ValueError('Original-side frozen timestamp required')
    registered = {x['file']: x for x in files}
    for packet in data['packets']:
        name = packet['table']
        rows = [raw for raw in packet['rows'] if name in MUTABLE or row_key(name, raw) not in previous.get(name, {})]
        if name in MUTABLE:
            selections[name] = []
        for start in range(0, len(rows), 25):
            text = io.StringIO(newline='')
            writer = csv.DictWriter(text, fieldnames=COLUMNS, lineterminator='\n')
            writer.writeheader()
            group = rows[start:start + 25]
            for raw in group:
                writer.writerow(dict(entity=name, record_id=row_key(name, raw),
                                     source_sha256=sha(raw.encode()), source_json=raw))
            raw = text.getvalue().encode()
            filename = f'original-side-{sha(raw)}.csv.gz'
            path = archive.checked_path(root, f'data/mirror/{DATASET}/{filename}')
            if filename not in registered:
                blob = gzip.compress(raw, mtime=0)
                if path.exists():
                    if gzip.decompress(path.read_bytes()) != raw:
                        raise ValueError('Existing private evidence encoding differs')
                else:
                    publish_immutable(path, blob)
                item = dict(file=filename, rows=len(group), sha256=sha(path.read_bytes()), exported_at=stamp)
                registered[filename] = item
                files.append(item)
            _chunk(root, registered[filename])
            selections[name].append(filename)
    doc = dict(schema=1, manifest=data['manifest'], entities=selections, live_retirement_allowed=False)
    if 'history' not in data:
        raise ValueError('Private history dependency snapshot required')
    doc['history'] = data['history']
    raw = (json.dumps(doc, sort_keys=True, separators=(',', ':')) + '\n').encode()
    relative = f'{SNAPSHOTS}/{sha(raw)}.json'
    publish_immutable(archive.checked_path(root, relative), raw)
    state = dict(kind='snapshot', files=files, through=stamp,
                 latest=dict(file=relative, sha256=sha(raw)),
                 coverage='incremental immutable evidence plus versioned frozen account/order projections; sessions excluded',
                 live_retirement_allowed=False)
    restored, _ = _document(root, state)
    # Exact raw JSON row strings and original frozen membership must match
    # before the shared manifest selects this snapshot.
    if json.loads(restored['payload']) != data:
        raise ValueError('Private original-side reconstruction differs from its verified bundle')
    state['ledger'], ledger_paths = publish_ledger(root, ledger_projection, data)
    state['history_bundle'], history_path = publish_history_bundle(root, document, stamp)
    manifest['tables'][DATASET] = state
    return downloaded, 'independently restored private original-side snapshot', [relative, *ledger_paths, history_path]


def register_preserved(root, commit):
    """Record verified committed leaf evidence, never authority to remove data.

    Reconstruct and independently restore the remotely pinned complete bundle
    before service registration. Ledger and other operational tables are never
    submitted. Failed/partial registration is safe and idempotent on retry.
    """
    root = Path(root).resolve()
    document = read(root, commit)
    with tempfile.TemporaryDirectory(prefix='ad4-preservation-proof-') as scratch:
        verify_restore(document, Path(scratch) / 'verified.json')
    state = json.loads((root / archive.MIRROR).read_text())['tables'][DATASET]
    data = json.loads(document['payload'])
    entity = next(e for e in membership(data['manifest'])['entities'] if e['table'] == CONTINUITY_ENTITY)
    preserved = set(entity.get('preserved_ids', []))
    records = [dict(record_id=row_key(CONTINUITY_ENTITY, raw), source_sha256=sha(raw.encode()))
        for packet in data['packets'] if packet['table'] == CONTINUITY_ENTITY
        for raw in packet['rows'] if row_key(CONTINUITY_ENTITY, raw) not in preserved]
    proof = dict(repo=reader.REPO, private_commit=commit, entity=CONTINUITY_ENTITY,
                 snapshot_sha256=state['latest']['sha256'])
    total = 0
    for start in range(0, len(records), 100):
        group = records[start:start + 100]
        response = rpc('register_original_side_preservation_v1', dict(p_proof=proof, p_rows=group))
        if (not isinstance(response, dict) or response.get('verified_rows') != len(group)
                or response.get('live_retirement_allowed') is not False):
            raise ValueError('Private source registration did not verify bounded membership')
        total += len(group)
    return dict(ok=True, verified_rows=total, live_retirement_allowed=False)
