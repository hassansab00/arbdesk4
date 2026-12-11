"""Preserve complete recent market identities as immutable private snapshots.

Closed market/band mirrors deliberately lag their changing days. The original
research reader also needs the newer fixed definitions. A committed pointer
names one complete pair; old snapshots remain present, including when the new
pair is empty. These are identity joins, never reconstructed forecast inputs.
"""
import datetime as dt
import gzip
import json
import os
from pathlib import Path
import tempfile

from archive_files import publish_immutable
import mirror_to_repo as mirror
import private_archive_read as reader
import private_archive_snapshot as archive

MARKER = 'data/private_market_definitions.json'
DIRECTORY = 'data/training/market_definitions'
COLUMNS = {'markets': mirror.MARKET_DEFINITION, 'bands': mirror.BAND_DEFINITION}


def export(root, manifest, today, *, recovery_rows=None):
    root = Path(root).resolve()
    assets = {}
    changed = []
    previous = mirror.DEFINITIONS
    # The existing producer must not write to its source-checkout default.
    with tempfile.TemporaryDirectory(prefix='ad4-definitions-', dir=root.parent) as staged:
        mirror.DEFINITIONS = staged
        try:
            counts = mirror.recent_definitions(manifest, today, False, recovery_rows=recovery_rows)
        finally:
            mirror.DEFINITIONS = previous
        prepared = []
        for table, columns in COLUMNS.items():
            path = Path(staged) / (table + '-recent.csv.gz')
            if counts[table] == 0:
                path.write_bytes(gzip.compress((','.join(columns) + '\n').encode(), mtime=0))
            proof = archive.file_receipt(path)
            if proof['rows'] != counts[table]:
                raise archive.SnapshotError('Recent definition count differs from its verified file')
            relative = f'{DIRECTORY}/{table}-{proof["sha256"]}.csv.gz'
            prepared.append((relative, path.read_bytes()))
            assets[table] = dict(path=relative, **proof)
        # Validate both files before advancing the pair's pointer.
        for relative, raw in prepared:
            dest = archive.checked_path(root, relative)
            existed = dest.exists()
            publish_immutable(dest, raw)
            if not existed:
                changed.append(relative)
    doc = dict(schema=1, exported_at=dt.datetime.now(dt.timezone.utc).isoformat(),
               mirror_through={t: manifest['tables'].get(t, {}).get('through') for t in COLUMNS},
               files=assets)
    marker = archive.checked_path(root, MARKER)
    marker.parent.mkdir(parents=True, exist_ok=True)
    temporary = marker.with_suffix('.tmp')
    try:
        temporary.write_text(json.dumps(doc, sort_keys=True, indent=2) + '\n')
        os.replace(temporary, marker)
    finally:
        if temporary.exists():
            temporary.unlink()
    return dict(ok=True, rows=counts), [*changed, MARKER]


def paths(root, commit, *, minimum_asof=None):
    """Verify a complete registered pair before a private reader switches."""
    root = Path(root).resolve()
    reader.verify_file(root / MARKER, root=root, commit=commit)
    reader.verify_file(root / archive.MIRROR, root=root, commit=commit)
    doc = json.loads((root / MARKER).read_text())
    if doc.get('schema') != 1 or set(doc.get('files', {})) != set(COLUMNS):
        raise reader.PrivateArchiveUnavailable('Private recent market definition pair is incomplete')
    captured = dt.datetime.fromisoformat(doc['exported_at'].replace('Z', '+00:00'))
    if (captured.tzinfo is None
            or captured > dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=5)
            or minimum_asof is not None and captured < minimum_asof):
        raise reader.PrivateArchiveUnavailable('Private recent market definitions are stale')
    manifest = json.loads((root / archive.MIRROR).read_text())
    inventory = reader._inventory(str(root), commit)
    out = []
    for table in COLUMNS:
        if doc['mirror_through'].get(table) != manifest['tables'].get(table, {}).get('through'):
            raise reader.PrivateArchiveUnavailable('Private recent definitions precede the current mirror boundary')
        item = doc['files'][table]
        relative = f'{DIRECTORY}/{table}-{item.get("sha256")}.csv.gz'
        if item.get('path') != relative or inventory.get(relative) != {k: item.get(k) for k in ('sha256', 'bytes', 'rows')}:
            raise reader.PrivateArchiveUnavailable('Private definition pair differs from its committed receipt')
        reader.verify_file(root / relative, root=root, commit=commit)
        if archive.file_receipt(root / relative) != inventory[relative]:
            raise reader.PrivateArchiveUnavailable('Private definition row count differs from its receipt')
        out.append(relative)
    return [MARKER, *out]
