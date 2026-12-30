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
# Sealed weekly parts (docs/private_original_side_sealed_parts.md). The member
# tables and keys are original_side_seal_members() in
# supabase/migrations/20261213230000_original_side_sealed_registry.sql.
SEALED_DIR = 'data/original_sides/sealed'
SEALED = dict(original_side_calls='call_id', original_side_quotes='attempt_id',
    original_side_evaluations='evaluation_id', original_side_books='snapshot_id',
    original_side_decisions='decision_id', original_side_orders='order_id',
    original_side_execution_events='order_id', original_side_settlements='settlement_id',
    original_side_resolution_receipts='proof_hash', original_side_ledger='entry_id',
    original_side_stage_events='event_id')
SEALED_CALL_TABLES = ('original_side_calls', 'original_side_quotes', 'original_side_decisions',
    'original_side_orders', 'original_side_settlements', 'original_side_stage_events')
SEALING_VARIABLE = 'AD4_ORIGINAL_SIDE_SEALING'
# Design bounds, not measurements: the web reader's limits for one part and
# for the list (web/lib/privateHistory.ts), the registry's calls per part
# (register_original_side_sealed_v1), and plan_original_side_seal_v1's
# refusal of a window newer than four days.
PART_COMPRESSED_LIMIT = 8 * 1024 * 1024
PART_RAW_LIMIT = 32 * 1024 * 1024
SEALED_ENTRY_LIMIT = 5000
SEAL_CALL_LIMIT = 500
SEAL_WAIT_DAYS = 4
# Design choice, not a measurement: each part costs one full restore and one
# commit, so a nightly run seals at most this many and leaves the rest for later.
# 4 from 26 Dec: moving the wait from 8 days to 4 leaves four more days to seal.
SEAL_PARTS_PER_RUN = 4
# Stage D (supabase/migrations/20261218120000_original_side_retire_sealed.sql):
# a registered part's observation-only calls leave the live tables. Only with
# sealing on and AD4_PRIVATE_RETIREMENT on; the database refuses a part
# registered less than 12 hours earlier or whose live rows changed.
RETIREMENT_VARIABLE = 'AD4_PRIVATE_RETIREMENT'
RETIRE_PARTS_PER_RUN = 8
RETIRE_STATES = {'retired', 'already_retired', 'registered_too_recently', 'nothing_retirable'}
UUID = r'[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}'
# Source parts (17 Dec): the unregistered first calls the checkpoint prune
# would take, frozen as the row original_side_projection builds from
# original_side_source, one ISO week per part
# (supabase/migrations/20261217100000_original_side_source_parts.sql). They are
# not original-side evidence the restore gate reconciles, so verify_restore
# never reads them; the web reader reads them for one call and for resolving
# rows, never for the history list.
SOURCES_DIR = 'data/original_sides/sources'
SOURCE_KIND = 'original_side_sources'
SOURCE_TABLES = dict(original_side_calls='call_id')
# Two days after its date (29 Dec; it was 8, the night the checkpoint prune
# takes the row): once a call is in a registered part its bulky context may
# leave (sql/ad4_call_contexts_leave_in_two_days.sql). The sources frozen are
# those dated before today-1, and plan_original_side_source_v1 refuses a newer
# cutoff. Never above the checkpoint_rows keep, or the prune would refuse.
SOURCE_KEEP_DAYS = 1
# Design choices, not measurements. Each call's source is computed once by the
# plan and again by the registration, each in one request whose time is not
# measured, so a part holds at most 250 calls (the registry takes 500). The
# prune refuses the whole range until every first call in it is covered, so a
# run freezes as many parts as fit: at most 20, and none started after 15
# minutes. Each part is one commit and one push; no restore runs.
SOURCE_CALL_LIMIT = 250
SOURCE_PARTS_PER_RUN = 20
SOURCE_SECONDS_PER_RUN = 15 * 60


# The texts of retired calls (20270108100000_retired_calls_texts_leave.sql): up
# to 100 rule texts and 100 ladders a batch.
TEXT_TABLES = ('original_side_rule_receipts', 'original_side_ladder_receipts')
TEXT_BATCHES_PER_RUN = 30


class SealingUnavailable(RuntimeError):
    """The stage A registry functions are not in the database."""


class SourcesUnavailable(RuntimeError):
    """The source part registry functions are not in the database."""


def sealing_on():
    return os.environ.get(SEALING_VARIABLE) == 'on'


def missing_function(error):
    """PostgREST answers an unknown function with 404 / PGRST202."""
    body = getattr(getattr(error, 'response', None), 'text', None) or str(error)
    return 'PGRST202' in body or 'Could not find the function' in body


def _c_order(values):
    # PostgreSQL collate "C": byte order.
    return sorted(values, key=lambda v: v.encode())


def seal_digest(table, rows):
    """ids, count and digest exactly as original_side_seal_members()."""
    keyed = {}
    for raw in rows:
        key = row_key(table, raw)
        if key in keyed:
            raise ValueError('Sealed part row identity is duplicated')
        keyed[key] = raw
    lines = _c_order(f'{key}:{sha(raw.encode())}' for key, raw in keyed.items())
    return dict(ids=_c_order(keyed), rows=len(keyed), digest=sha('\n'.join(lines).encode()))


def iso_period(day):
    year, week, _ = dt.date.fromisoformat(day).isocalendar()
    return f'{year}-W{week:02d}'


def _check_tables(part, tables, call_tables, label):
    """The contract a sealed part and a source part share: one ISO week, its
    calls, and per table rows that reproduce their own ids, count and digest."""
    calls = part.get('calls') if isinstance(part, dict) else None
    if (not isinstance(part, dict) or part.get('schema') != 1
            or not isinstance(part.get('period'), str) or not re.fullmatch(r'[0-9]{4}-W[0-9]{2}', part['period'])
            or type(part.get('part')) is not int or part['part'] < 1
            or not isinstance(calls, list) or not 1 <= len(calls) <= 500 or len(set(calls)) != len(calls)
            or any(not isinstance(c, str) or not re.fullmatch(UUID, c) for c in calls)
            or not isinstance(part.get('rows'), dict) or set(part['rows']) != set(tables)
            or not isinstance(part.get('manifest'), dict) or set(part['manifest']) != set(tables)):
        raise ValueError(f'{label} contract differs')
    for table, pk in tables.items():
        rows, claimed = part['rows'][table], part['manifest'][table]
        if (not isinstance(rows, list) or len(rows) > 50000 or any(not isinstance(r, str) for r in rows)
                or not isinstance(claimed, dict) or claimed.get('pk', pk) != pk
                or dict(claimed, pk=pk) != dict(seal_digest(table, rows), pk=pk)):
            raise ValueError(f'{label} digest differs')
        if table in call_tables and any(json.loads(r).get('call_id') not in calls for r in rows):
            raise ValueError(f'{label} row belongs to another call')
    return calls


def check_part(part):
    """The part contract the web reader enforces (originalSideEngine.cjs sealedPart)."""
    calls = _check_tables(part, SEALED, SEALED_CALL_TABLES, 'Sealed part')
    days = [json.loads(r).get('target_date') for r in part['rows']['original_side_calls']]
    if len(days) != len(calls) or any(not isinstance(d, str) or iso_period(d) != part['period'] for d in days):
        raise ValueError('Sealed part calls differ from its period')
    return part


def check_source_part(part):
    """The source part contract the web reader enforces (originalSideEngine.cjs
    sourcePart): every call is either one frozen, never registered
    original_side_calls row in the part's ISO week or an unreadable call with
    the error its source raised, never both."""
    calls = _check_tables(part, SOURCE_TABLES, ('original_side_calls',), 'Source part')
    unreadable = part.get('unreadable')
    if (part.get('kind') != SOURCE_KIND or not isinstance(unreadable, list)
            or any(not isinstance(u, dict) or set(u) != {'call_id', 'error'} or not isinstance(u['call_id'], str)
                   or not re.fullmatch(UUID, u['call_id']) or not isinstance(u['error'], str) or not u['error']
                   for u in unreadable)):
        raise ValueError('Source part contract differs')
    rows = [json.loads(r) for r in part['rows']['original_side_calls']]
    readable = [r.get('call_id') for r in rows]
    bad = [u['call_id'] for u in unreadable]
    if len(readable) + len(bad) != len(calls) or set(readable) | set(bad) != set(calls) or set(readable) & set(bad):
        raise ValueError('Source part calls differ from its rows')
    if any(r.get('registered_at') is not None or not isinstance(r.get('target_date'), str)
           or iso_period(r['target_date']) != part['period'] for r in rows):
        raise ValueError('Source part calls differ from its period')
    return part


def part_entry(part, relative, blob, raw):
    """The archive manifest's state.sealed[] entry for one part."""
    return dict(period=part['period'], part=part['part'], file=relative, sha256=sha(blob), bytes=len(blob),
                uncompressed_bytes=len(raw), calls=list(part['calls']),
                rows={t: m['rows'] for t, m in sorted(part['manifest'].items())},
                digests={t: m['digest'] for t, m in sorted(part['manifest'].items())})


def read_parts(root, commit, state, *, key='sealed', directory=SEALED_DIR, check=check_part):
    """Every sealed part the manifest lists, verified at the pinned commit
    (or, with key='source_parts', every source part)."""
    root = Path(root).resolve()
    entries = (state or {}).get(key, [])
    if not isinstance(entries, list) or len(entries) > SEALED_ENTRY_LIMIT:
        raise ValueError('Bounded sealed part list required')
    shas, labels, calls, parts = set(), set(), set(), []
    for entry in entries:
        if (not isinstance(entry, dict) or not isinstance(entry.get('sha256'), str)
                or not re.fullmatch('[a-f0-9]{64}', entry['sha256'])
                or entry.get('file') != f"{directory}/{entry['sha256']}.json.gz"
                or type(entry.get('bytes')) is not int or not 0 < entry['bytes'] <= PART_COMPRESSED_LIMIT
                or type(entry.get('uncompressed_bytes')) is not int
                or not 0 < entry['uncompressed_bytes'] <= PART_RAW_LIMIT):
            raise ValueError('Sealed part has no bounded receipt')
        label = (entry.get('period'), entry.get('part'))
        if entry['sha256'] in shas or label in labels or calls & set(entry.get('calls') or []):
            raise ValueError('Sealed part or call is listed twice')
        shas.add(entry['sha256'])
        labels.add(label)
        calls |= set(entry.get('calls') or [])
        target = archive.checked_path(root, entry['file'])
        reader.verify_file(target, root=root, commit=commit)
        blob = target.read_bytes()
        if len(blob) != entry['bytes'] or sha(blob) != entry['sha256']:
            raise ValueError('Sealed part differs from its receipt')
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        raw = decoder.decompress(blob, PART_RAW_LIMIT + 1)
        if (not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
                or len(raw) != entry['uncompressed_bytes']):
            raise ValueError('Sealed part decoded identity differs')
        part = check(json.loads(raw))
        if part_entry(part, entry['file'], blob, raw) != entry:
            raise ValueError('Sealed part differs from its manifest entry')
        parts.append((entry, part))
    return parts


def _registered_rows(parts, sealed):
    """Rows the registry lets leave the rolling membership, by table and key."""
    committed = {entry['sha256']: (entry, part) for entry, part in parts}
    rows = {}
    for item in (sealed or {}).get('applied', []):
        if item.get('part_sha256') not in committed:
            raise ValueError('Registered sealed part is not committed in the archive')
        entry, part = committed[item['part_sha256']]
        tables = {t: dict(rows=entry['rows'][t], digest=entry['digests'][t]) for t in SEALED}
        if item.get('period') != entry['period'] or item.get('part_number') != entry['part'] or item.get('tables') != tables:
            raise ValueError('Committed sealed part differs from its registration')
        for table, group in part['rows'].items():
            for raw in group:
                rows.setdefault(table, {})[row_key(table, raw)] = raw
    return rows


def _moved_events(keys, archived):
    """The keys whose event moved to the late table with the archived bytes.

    A part's retirement moves each settlement attempt recorded after the part
    was registered, whole, to private_original_side_late_events (append-only).
    Without the function nothing is explained, so the caller refuses.
    """
    try:
        moved = rpc('original_side_late_event_hashes', dict(p_ids=sorted(keys)))
    except Exception as error:
        if not missing_function(error):
            raise
        return set()
    if not isinstance(moved, dict) or not set(moved) <= set(keys):
        raise ValueError('Unexpected late event answer')
    return {key for key, digest in moved.items() if digest == sha(archived[key].encode())}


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


def publish_ledger(root, projection, data, sealed=()):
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
    ledger = {row_key('original_side_ledger', raw): raw for raw in packets['original_side_ledger']}
    # Entries that live only in sealed parts were restored with the rolling rows.
    for _, part in sealed:
        for raw in part['rows']['original_side_ledger']:
            ledger.setdefault(row_key('original_side_ledger', raw), raw)
    for row in map(json.loads, ledger.values()):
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


def verify_restore(document, path, sealed=()):
    """Keep the independent database restore gate on cold reads too.

    `sealed` are committed part files (read_parts verified them); the rolling
    rows and the parts restore as one database.
    """
    path = Path(path)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
        stream.write(json.dumps(document, separators=(',', ':')))
    import subprocess
    command = ['node', str(original.ROOT / 'tools/restore_original_sides.cjs'), str(path)]
    for part in sealed:
        command += ['--sealed', str(part)]
    result = subprocess.run(command, capture_output=True, timeout=300, env=original.verification_environment())
    if result.returncode:
        raise ValueError('Private original-side independent restore refused')
    result = json.loads(result.stdout)
    if (result.get('verified') is not True or result.get('tables') != len(ENTITIES)
            or result.get('sealed_parts', 0) != len(sealed)):
        raise ValueError('Private original-side restore did not verify every entity')
    return result


def export(root, manifest, today):
    """Keep exact immutable chunks, re-freeze mutable rows, then restore and publish."""
    root = Path(root).resolve()
    if root.is_relative_to(archive.SOURCE_ROOT) or archive.SOURCE_ROOT.is_relative_to(root):
        raise ValueError('Original-side evidence must stay outside public source')
    old = manifest['tables'].get(DATASET)
    commit = archive.git(root, 'rev-parse', 'HEAD')
    previous, selections, prior_rows = {}, {name: [] for name in ENTITIES}, {}
    files = [] if old is None else list(old['files'])
    # Committed sealed parts stay listed and restore with the rolling rows.
    parts = read_parts(root, commit, old) if old is not None and 'sealed' in old else []
    if old is not None:
        prior, doc = _document(root, old, commit=commit)
        for packet in json.loads(prior['payload'])['packets']:
            prior_rows[packet['table']] = {row_key(packet['table'], raw): raw for raw in packet['rows']}
            if packet['table'] not in MUTABLE:
                previous[packet['table']] = prior_rows[packet['table']]
                selections[packet['table']] = doc['entities'][packet['table']]
    frozen, downloaded, gone = None, 0, {}

    def cached_call(name, args=None):
        nonlocal frozen, downloaded
        if name == 'begin_original_side_archive':
            snapshot = None
            if sealing_on():
                try:
                    snapshot = rpc('begin_original_side_continuity_archive_v2')
                except Exception as error:
                    if not missing_function(error):
                        raise
            if snapshot is None:
                snapshot = rpc('begin_original_side_continuity_archive_v1')
            envelope = dict(snapshot['original'], history=snapshot['history'])
            frozen = membership(envelope)
            # Only v2 lets a row leave the rolling membership, and only into a
            # committed part whose registration matches, with the same bytes.
            sealed = _registered_rows(parts, snapshot['sealed']) if 'sealed' in snapshot else None
            for entity in frozen['entities']:
                table = entity['table']
                if table in MUTABLE:
                    members = {row_key(table, raw) for raw in entity['mutable_snapshot']}
                else:
                    hashes = entity.get('immutable_sha256')
                    if hashes is None:
                        raise ValueError('Current immutable source fingerprints required')
                    members = set(entity['immutable_ids'])
                if table in MUTABLE and sealed is None:
                    continue
                left = set(prior_rows.get(table, {})) - members
                unexplained = {key for key in left if sealed is None
                               or (sealed.get(table) or {}).get(key) != prior_rows[table][key]}
                if unexplained and sealed is not None and table == 'original_side_stage_events':
                    unexplained -= _moved_events(unexplained, prior_rows[table])
                if unexplained:
                    raise ValueError('Previously preserved original-side source membership disappeared')
                if table not in MUTABLE:
                    gone[table] = left
                    for key, raw in previous.get(table, {}).items():
                        if key not in left and sha(raw.encode()) != hashes[key]:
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
        original.export(bundle, call=cached_call, ledger_output=ledger_output,
                        sealed=[archive.checked_path(root, entry['file']) for entry, _ in parts])
        document = json.loads(bundle.read_text())
        data = json.loads(document['payload'])
        ledger_projection = json.loads(ledger_output.read_text())
    # All source pages, account/ledger reconciliation and exact database
    # restore succeeded before any file or catalog pointer can be published.
    stamp = frozen['snapshot_at']
    if not isinstance(stamp, str) or dt.datetime.fromisoformat(stamp).tzinfo is None:
        raise ValueError('Original-side frozen timestamp required')
    registered = {x['file']: x for x in files}
    # A chunk holding a row that moved into a sealed part is not selected
    # again; its other rows are written into new chunks. The old chunk stays.
    for name, left in gone.items():
        if left:
            kept, covered = [], set()
            for filename in selections[name]:
                keys = {row['record_id'] for row in _chunk(root, registered[filename])}
                if not keys & left:
                    kept.append(filename)
                    covered |= keys
            selections[name] = kept
            previous[name] = {k: v for k, v in previous[name].items() if k in covered}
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
    if old is not None and 'sealed' in old:
        state['sealed'] = old['sealed']
    if old is not None and 'source_parts' in old:
        state['source_parts'] = old['source_parts']
    restored, _ = _document(root, state)
    # Exact raw JSON row strings and original frozen membership must match
    # before the shared manifest selects this snapshot.
    if json.loads(restored['payload']) != data:
        raise ValueError('Private original-side reconstruction differs from its verified bundle')
    state['ledger'], ledger_paths = publish_ledger(root, ledger_projection, data, parts)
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
    state = json.loads((root / archive.MIRROR).read_text())['tables'][DATASET]
    parts = read_parts(root, commit, state)
    with tempfile.TemporaryDirectory(prefix='ad4-preservation-proof-') as scratch:
        verify_restore(document, Path(scratch) / 'verified.json',
                       sealed=[archive.checked_path(root, entry['file']) for entry, _ in parts])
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


def build_part(plan, data):
    """One week's part from rows the rolling export already verified.

    Every row comes from the restored rolling bundle and must reproduce the
    live registry's ids, count and digest for its table (both directions:
    no planned row missing, no other row added, identical bytes).
    """
    if (not isinstance(plan, dict) or plan.get('live_retirement_allowed') is not False
            or not isinstance(plan.get('tables'), dict) or set(plan['tables']) != set(SEALED)):
        raise ValueError('Bounded sealed part plan required')
    source = {p['table']: {row_key(p['table'], raw): raw for raw in p['rows']} for p in data['packets']}
    rows, manifest = {}, {}
    for table, pk in SEALED.items():
        claimed = plan['tables'][table]
        if not isinstance(claimed, dict) or claimed.get('pk') != pk or not isinstance(claimed.get('ids'), list):
            raise ValueError('Bounded sealed part plan required')
        if any(key not in source.get(table, {}) for key in claimed['ids']):
            raise ValueError('Sealed part rows are not in the verified rolling export')
        group = [source[table][key] for key in claimed['ids']]
        actual = seal_digest(table, group)
        if actual != {k: claimed.get(k) for k in ('ids', 'rows', 'digest')}:
            raise ValueError('Rolling rows differ from the live digest of the sealed calls')
        rows[table], manifest[table] = group, dict(pk=pk, **actual)
    part = check_part(dict(schema=1, period=plan.get('period'), part=plan.get('part_number'),
                           calls=plan.get('calls'), rows=rows, manifest=manifest))
    raw = json.dumps(part, sort_keys=True, separators=(',', ':')).encode()
    return part, raw, gzip.compress(raw, mtime=0)


def _register(entry):
    """Registration verifies the part against live rows; an identical retry
    returns the existing registration and writes nothing."""
    part = dict(part_sha256=entry['sha256'], period=entry['period'], part_number=entry['part'],
                file=entry['file'], bytes=entry['bytes'], calls=entry['calls'],
                tables={t: dict(rows=entry['rows'][t], digest=entry['digests'][t]) for t in SEALED})
    for attempt in (1, 2):
        try:
            response = rpc('register_original_side_sealed_v1', dict(p_part=part))
            break
        except Exception as error:
            if missing_function(error):
                raise SealingUnavailable() from None
            if attempt == 2:
                raise
    if (not isinstance(response, dict) or response.get('part_sha256') != entry['sha256']
            or response.get('calls') != len(entry['calls']) or response.get('live_retirement_allowed') is not False):
        raise ValueError('Sealed part registration did not verify the part')
    return response


def _plan(before, data):
    """The oldest week's next part of days old enough to seal, halved until it
    fits the reader."""
    limit = SEAL_CALL_LIMIT
    while True:
        try:
            plan = rpc('plan_original_side_seal_v1', dict(p_before=before.isoformat(), p_limit=limit))
        except Exception as error:
            if missing_function(error):
                raise SealingUnavailable() from None
            raise
        if not isinstance(plan, dict) or plan.get('live_retirement_allowed') is not False:
            raise ValueError('Bounded sealed part plan required')
        if plan.get('period') is None:
            return None
        part, raw, blob = build_part(plan, data)
        if len(raw) <= PART_RAW_LIMIT and len(blob) <= PART_COMPRESSED_LIMIT:
            return part, raw, blob
        if limit == 1:
            raise ValueError('One sealed call exceeds the part read bound')
        limit //= 2


def seal(root, commit, today, publish):
    """Seal old settled calls into immutable weekly parts; never retire a row.

    Off unless AD4_ORIGINAL_SIDE_SEALING is `on`. Without the stage A
    functions this reports sealing_unavailable and changes nothing. Each part
    is built from the verified rolling rows, restored together with the rolling
    bundle and every committed part, committed and pushed by `publish(manifest,
    paths) -> remote commit`, read back at that commit, and only then
    registered. A part committed by a run whose registration failed is
    registered again (idempotently) by the next run.
    """
    if not sealing_on():
        return dict(ok=True, state='off', live_retirement_allowed=False)
    root = Path(root).resolve()
    document = read(root, commit)
    data = json.loads(document['payload'])
    manifest = json.loads((root / archive.MIRROR).read_text())
    state = manifest['tables'][DATASET]
    parts = read_parts(root, commit, state)
    sealed, registered = [], 0
    try:
        for entry, _ in parts:
            registered += not _register(entry)['duplicate']
        for _ in range(SEAL_PARTS_PER_RUN):
            planned = _plan(today - dt.timedelta(days=SEAL_WAIT_DAYS), data)
            if planned is None:
                break
            part, raw, blob = planned
            relative = f'{SEALED_DIR}/{sha(blob)}.json.gz'
            if any(e['sha256'] == sha(blob) or (e['period'], e['part']) == (part['period'], part['part'])
                   or set(e['calls']) & set(part['calls']) for e, _ in parts):
                raise ValueError('A committed sealed part overlaps the next planned part')
            publish_immutable(archive.checked_path(root, relative), blob)
            entry = part_entry(part, relative, blob, raw)
            files = [archive.checked_path(root, e['file']) for e, _ in parts] + [archive.checked_path(root, relative)]
            # The rolling rows and every part restore as one database that
            # holds exactly the union of their rows (EXCEPT ALL both ways in
            # the restore); the new part adds no row the rolling bundle lacks.
            expected = {p['table']: {row_key(p['table'], r) for r in p['rows']} for p in data['packets']}
            for _, held in [*parts, (entry, part)]:
                for table, group in held['rows'].items():
                    expected[table] |= {row_key(table, r) for r in group}
            with tempfile.TemporaryDirectory(prefix='ad4-original-side-seal-') as scratch:
                result = verify_restore(document, Path(scratch) / 'sealed.json', sealed=files)
            if result['rows'] != sum(map(len, expected.values())) or result['sealed_parts'] != len(files):
                raise ValueError('Rolling rows and sealed parts do not restore to the source rows')
            state['sealed'] = [*state.get('sealed', []), entry]
            manifest['tables'][DATASET] = state
            commit = publish(manifest, [relative])
            # Read back from the pushed commit before the database may count it.
            if [e for e, _ in read_parts(root, commit, state)] != state['sealed']:
                raise ValueError('Pushed sealed parts differ from the manifest')
            _register(entry)
            parts.append((entry, part))
            sealed.append(dict(period=part['period'], part=part['part'], calls=len(part['calls']),
                               sha256=entry['sha256'], bytes=entry['bytes']))
    except SealingUnavailable:
        if sealed:
            raise
        return dict(ok=True, state='sealing_unavailable', live_retirement_allowed=False,
                    reason='Stage A sealing functions are not in the database; nothing changed')
    return dict(ok=True, state='sealed' if sealed else 'nothing_sealable', parts=sealed,
                registered_again=registered, remote_commit=commit, live_retirement_allowed=False)


def _retire(entry, commit):
    """One part's observation-only calls leave the live tables; a retry
    returns the earlier result and removes nothing."""
    part = dict(part_sha256=entry['sha256'], private_commit=commit, file=entry['file'], bytes=entry['bytes'])
    try:
        response = rpc('retire_original_side_sealed_v1', dict(p_part=part))
    except Exception as error:
        if missing_function(error):
            raise SealingUnavailable() from None
        raise
    if (not isinstance(response, dict) or response.get('part_sha256') != entry['sha256']
            or response.get('state') not in RETIRE_STATES):
        raise ValueError('Sealed part retirement did not answer for the part')
    if response['state'] in ('retired', 'already_retired'):
        deleted = response.get('deleted')
        if (type(response.get('retired_calls')) is not int or type(response.get('kept_calls')) is not int
                or response['retired_calls'] + response['kept_calls'] != len(entry['calls'])
                or not isinstance(deleted, dict) or set(deleted) - set(entry['rows'])
                or any(type(n) is not int or not 0 <= n <= entry['rows'][t] for t, n in deleted.items())):
            raise ValueError('Sealed part retirement removed rows the part does not hold')
    return response


def retire_sealed(root, commit, today=None):
    """Remove the live rows of registered sealed parts' observation-only calls.

    Off unless AD4_ORIGINAL_SIDE_SEALING and AD4_PRIVATE_RETIREMENT are both
    `on`. Every part the manifest lists is read back and verified at the
    pushed commit first; the database then refuses a part registered less than
    12 hours earlier or whose live rows no longer match its registration, and
    keeps every call the paper desk traded. At most RETIRE_PARTS_PER_RUN parts
    retire per run. Without the stage D function this reports
    retirement_unavailable and changes nothing.
    """
    if not sealing_on() or os.environ.get(RETIREMENT_VARIABLE) != 'on':
        return dict(ok=True, state='off')
    root = Path(root).resolve()
    manifest = json.loads((root / archive.MIRROR).read_text())
    parts = read_parts(root, commit, manifest['tables'][DATASET])
    retired, waiting, removed = [], 0, {}
    try:
        for entry, _ in parts:
            if len(retired) >= RETIRE_PARTS_PER_RUN:
                break
            response = _retire(entry, commit)
            if response['state'] == 'registered_too_recently':
                waiting += 1
            elif response['state'] == 'retired':
                retired.append(dict(period=entry['period'], part=entry['part'], calls=response['retired_calls'],
                                    kept=response['kept_calls'], sha256=entry['sha256']))
                for table, n in response['deleted'].items():
                    removed[table] = removed.get(table, 0) + n
    except SealingUnavailable:
        if retired:
            raise
        return dict(ok=True, state='retirement_unavailable',
                    reason='The stage D retirement function is not in the database; nothing removed')
    except Exception as error:
        # Each part retires in its own transaction: report what did, and which
        # named refusal stopped it (its name only, never row content).
        named = re.search(r'\b(sealed_part|retired?|kept)_[a-z_]{3,60}\b', str(error))
        return dict(ok=False, state='stopped', parts=retired, rows_removed=removed, waiting=waiting,
                    refused=named.group(0) if named else type(error).__name__,
                    stopped_at=dict(period=entry['period'], part=entry['part']),
                    private_commit=commit, reason='Retirement stopped at a part; the parts listed were retired')
    return dict(ok=True, state='retired' if retired else 'nothing_to_retire', parts=retired,
                rows_removed=removed, waiting=waiting, private_commit=commit)


def retire_texts(root, commit):
    """Remove the rule texts and ladders no live call names, once the archive
    holds them (20270108100000_retired_calls_texts_leave.sql).

    Off unless sealing and retirement are both on. The rolling archive is read
    back and verified at the pushed commit; a text is handed over only when the
    archived row has the hash of the live one, and the database checks that
    hash and that no live call names it before anything leaves.
    """
    if not sealing_on() or os.environ.get(RETIREMENT_VARIABLE) != 'on':
        return dict(ok=True, state='off')
    root = Path(root).resolve()
    held, removed = None, 0
    for _ in range(TEXT_BATCHES_PER_RUN):
        try:
            plan = rpc('plan_original_side_texts_v1', dict(p_limit=100))
        except Exception as error:
            if missing_function(error):
                return dict(ok=True, state='retirement_unavailable', removed=removed)
            raise
        texts = plan.get('texts') if isinstance(plan, dict) and plan.get('schema') == 1 else None
        if not isinstance(texts, list) or len(texts) > 200:
            raise ValueError('Bounded text plan required')
        if not texts:
            break
        if held is None:
            document = read(root, commit)
            held = {(p['table'], row_key(p['table'], raw)): sha(raw.encode())
                    for p in json.loads(document['payload'])['packets'] if p['table'] in TEXT_TABLES for raw in p['rows']}
        rows = [dict(entity=t['entity'], record_id=t['record_id'], source_sha256=t['source_sha256']) for t in texts
                if held.get((t['entity'], t['record_id'])) == t['source_sha256']]
        if len(rows) != len(texts):
            raise ValueError('A live text is not in the archive as it is live')
        response = rpc('retire_original_side_texts_v1', dict(p_commit=commit, p_rows=rows))
        if (not isinstance(response, dict) or type(response.get('removed')) is not int
                or not 0 <= response['removed'] <= len(rows)):
            raise ValueError('Text retirement did not answer for its rows')
        removed += response['removed']
        if not response['removed']:
            break
    return dict(ok=True, state='retired' if removed else 'nothing_to_retire', removed=removed, private_commit=commit)


def build_source_part(plan):
    """One week's source part from the plan's own row texts, checked against
    the digest the database computed for them."""
    tables = plan.get('tables') if isinstance(plan, dict) else None
    if (not isinstance(plan, dict) or not isinstance(tables, dict) or set(tables) != set(SOURCE_TABLES)
            or not isinstance(plan.get('rows'), list) or not isinstance(plan.get('unreadable'), list)):
        raise ValueError('Bounded source part plan required')
    rows = plan['rows']
    if any(not isinstance(r, str) for r in rows):
        raise ValueError('Bounded source part plan required')
    actual = seal_digest('original_side_calls', rows)
    claimed = tables['original_side_calls']
    if not isinstance(claimed, dict) or {k: claimed.get(k) for k in ('pk', 'ids', 'rows', 'digest')} != dict(pk='call_id', **actual):
        raise ValueError('Source rows differ from the live digest of the planned calls')
    part = check_source_part(dict(schema=1, kind=SOURCE_KIND, period=plan.get('period'), part=plan.get('part_number'),
                                  calls=plan.get('calls'), rows=dict(original_side_calls=rows),
                                  manifest=dict(original_side_calls=dict(pk='call_id', **actual)),
                                  unreadable=plan['unreadable']))
    raw = json.dumps(part, sort_keys=True, separators=(',', ':')).encode()
    return part, raw, gzip.compress(raw, mtime=0)


def _plan_sources(before):
    """The oldest week's next source part, halved until it fits the reader."""
    limit = SOURCE_CALL_LIMIT
    while True:
        try:
            plan = rpc('plan_original_side_source_v1', dict(p_before=before.isoformat(), p_limit=limit))
        except Exception as error:
            if missing_function(error):
                raise SourcesUnavailable() from None
            raise
        if not isinstance(plan, dict):
            raise ValueError('Bounded source part plan required')
        if plan.get('period') is None:
            return None
        part, raw, blob = build_source_part(plan)
        if len(raw) <= PART_RAW_LIMIT and len(blob) <= PART_COMPRESSED_LIMIT:
            return part, raw, blob
        if limit == 1:
            raise ValueError('One source call exceeds the part read bound')
        limit //= 2


def _register_source(entry, part):
    """Registration recomputes every row live; an identical retry returns the
    existing registration and writes nothing."""
    request = dict(part_sha256=entry['sha256'], period=entry['period'], part_number=entry['part'],
                   file=entry['file'], bytes=entry['bytes'], calls=entry['calls'], unreadable=part['unreadable'],
                   tables={t: dict(rows=entry['rows'][t], digest=entry['digests'][t]) for t in SOURCE_TABLES})
    for attempt in (1, 2):
        try:
            response = rpc('register_original_side_source_v1', dict(p_part=request))
            break
        except Exception as error:
            if missing_function(error):
                raise SourcesUnavailable() from None
            if attempt == 2:
                raise
    if (not isinstance(response, dict) or response.get('part_sha256') != entry['sha256']
            or response.get('calls') != len(entry['calls']) or response.get('unreadable') != len(part['unreadable'])):
        raise ValueError('Source part registration did not verify the part')
    return response


def read_source_parts(root, commit, state):
    """Every source part the manifest lists, verified at the pinned commit."""
    return read_parts(root, commit, state, key='source_parts', directory=SOURCES_DIR, check=check_source_part)


def freeze_sources(root, commit, today, publish, *, clock=None):
    """Freeze the unregistered first calls the checkpoint prune would take into
    immutable weekly source parts before the prune runs; never remove a row.

    Runs with sealing (AD4_ORIGINAL_SIDE_SEALING `on`). Without the registry
    functions this reports sources_unavailable and changes nothing. Each part
    is the plan's rows checked against the database's digest, committed and
    pushed by `publish(manifest, paths) -> remote commit`, read back at that
    commit, and only then registered; registration recomputes every row live.
    A part committed by a run whose registration failed is registered again
    (idempotently) by the next run. Once registered, a call no longer holds
    prune_prediction_checkpoints.
    """
    if not sealing_on():
        return dict(ok=True, state='off')
    import time
    clock = clock or time.monotonic
    started = clock()
    root = Path(root).resolve()
    manifest = json.loads((root / archive.MIRROR).read_text())
    state = manifest['tables'][DATASET]
    parts = read_source_parts(root, commit, state)
    sealed_calls = {c for e in state.get('sealed', []) for c in e.get('calls', [])}
    frozen, registered = [], 0
    try:
        for entry, part in parts:
            registered += not _register_source(entry, part)['duplicate']
        for _ in range(SOURCE_PARTS_PER_RUN):
            if clock() - started > SOURCE_SECONDS_PER_RUN:
                break
            planned = _plan_sources(today - dt.timedelta(days=SOURCE_KEEP_DAYS))
            if planned is None:
                break
            part, raw, blob = planned
            relative = f'{SOURCES_DIR}/{sha(blob)}.json.gz'
            if any(e['sha256'] == sha(blob) or (e['period'], e['part']) == (part['period'], part['part'])
                   or set(e['calls']) & set(part['calls']) for e, _ in parts) or sealed_calls & set(part['calls']):
                raise ValueError('A committed part overlaps the next planned source part')
            publish_immutable(archive.checked_path(root, relative), blob)
            entry = part_entry(part, relative, blob, raw)
            state['source_parts'] = [*state.get('source_parts', []), entry]
            manifest['tables'][DATASET] = state
            commit = publish(manifest, [relative])
            # Read back from the pushed commit before the database may count it.
            if [e for e, _ in read_source_parts(root, commit, state)] != state['source_parts']:
                raise ValueError('Pushed source parts differ from the manifest')
            _register_source(entry, part)
            parts.append((entry, part))
            frozen.append(dict(period=part['period'], part=part['part'], calls=len(part['calls']),
                               unreadable=len(part['unreadable']), sha256=entry['sha256'], bytes=entry['bytes']))
    except SourcesUnavailable:
        if frozen:
            raise
        return dict(ok=True, state='sources_unavailable',
                    reason='Source part functions are not in the database; nothing changed')
    return dict(ok=True, state='frozen' if frozen else 'nothing_to_freeze', parts=frozen,
                registered_again=registered, remote_commit=commit)
