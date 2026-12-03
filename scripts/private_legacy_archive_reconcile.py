"""Copy missing exact committed legacy archives to the private destination.

This reconciles the original archive catalog after the initial private seed.
It never exports database rows, overwrites retained bytes or retires live data.
"""
import argparse
import copy
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess

from archive_files import publish_immutable
import private_archive_read as reader
import private_archive_snapshot as archive
import private_training as publisher

OUTPUTS = ('data/archive', 'data/reader_proofs')


def blob(source, object_id):
    process = subprocess.run(['git', '-C', str(source), 'cat-file', 'blob', object_id],
                             capture_output=True, timeout=180)
    if process.returncode:
        raise archive.SnapshotError('Committed legacy source blob is unavailable')
    return process.stdout


def reconcile(root, token, source_commit, *, source=archive.SOURCE_ROOT):
    root, source = Path(root).resolve(), Path(source).resolve()
    if root.is_relative_to(source) or source.is_relative_to(root):
        raise archive.SnapshotError('Keep private legacy archives outside source')
    if not re.fullmatch(r'[a-f0-9]{40}', source_commit):
        raise archive.SnapshotError('An exact legacy source commit is required')
    if archive.git(source, 'remote', 'get-url', 'origin') not in {
            'https://github.com/hassansab00/arbdesk4', 'https://github.com/hassansab00/arbdesk4.git'}:
        raise archive.SnapshotError('Unexpected legacy source repository')
    # A sparse Actions checkout may be shallow and hold only its current
    # commit. Fetch the exact source snapshot without moving its HEAD.
    present = subprocess.run(['git', '-C', str(source), 'cat-file', '-t', source_commit],
                             capture_output=True, timeout=30)
    if present.returncode or present.stdout.strip() != b'commit':
        archive.git(source, 'fetch', '--quiet', '--depth=1', '--filter=blob:none', 'origin', source_commit)
    if archive.git(source, 'rev-parse', source_commit + '^{commit}') != source_commit:
        raise archive.SnapshotError('Exact committed legacy source snapshot is unavailable')
    archive.validate_destination(root, reader.REPO, token)
    private_commit = archive.git(root, 'rev-parse', 'HEAD')
    reader.verify_file(root / reader.INDEX, root=root, commit=private_commit)
    current = json.loads((root / reader.INDEX).read_text())
    entries = {}
    for line in archive.git(source, 'ls-tree', '-r', source_commit, '--', 'data/archive', reader.INDEX).splitlines():
        info, path = line.split('\t', 1)
        mode, kind, object_id = info.split()
        if kind != 'blob' or mode not in ('100644', '100755'):
            raise archive.SnapshotError('Legacy source requires regular committed blobs')
        entries[path] = object_id
    source_index = json.loads(blob(source, entries[reader.INDEX]))
    datasets = source_index.get('datasets')
    if not isinstance(datasets, dict) or not datasets:
        raise archive.SnapshotError('Committed legacy source catalog is missing')
    proposed = copy.deepcopy(current)
    proposed.setdefault('datasets', {})
    additions = []
    # Validate the complete plan, including all common exact bytes, first.
    for name, dataset in datasets.items():
        if not re.fullmatch(r'[a-z][a-z0-9_]*', name):
            raise archive.SnapshotError('Invalid legacy dataset namespace')
        target = proposed['datasets'].setdefault(name, dict(dataset, assets=[], rows_archived=0))
        if target.get('table') != dataset.get('table'):
            raise archive.SnapshotError('Private and committed legacy source tables differ')
        prior = {item['asset']: item for item in target['assets']}
        if len(prior) != len(target['assets']):
            raise archive.SnapshotError('Duplicate private legacy asset')
        seen, source_rows = set(), 0
        for item in dataset['assets']:
            filename, count = item['asset'], item['rows']
            if (not isinstance(filename, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+\.csv\.gz', filename)
                    or filename in seen or type(count) is not int or count < 0):
                raise archive.SnapshotError('Invalid committed legacy asset')
            seen.add(filename)
            source_rows += count
            relative = f'data/archive/{name}/{filename}'
            object_id = entries[relative]
            path = archive.checked_path(root, relative)
            selected = copy.deepcopy(item)
            if filename in prior:
                reader.verify_file(path, root=root, commit=private_commit)
                if (prior[filename]['rows'] == count
                        and archive.git(root, 'hash-object', relative) == object_id):
                    continue
                # A later public source file can share an earlier private
                # export's name. Preserve BOTH exact revisions, never replace.
                selected['source_asset'] = filename
                selected['source_blob'] = object_id
                filename = 'source-' + object_id + '-' + filename
                selected['asset'] = filename
                relative = f'data/archive/{name}/{filename}'
                path = archive.checked_path(root, relative)
                target['coverage'] = ('Stored legacy revisions; row totals count version occurrences. '
                                      'Consumers must select or deduplicate original row identities.')
                if filename in prior:
                    reader.verify_file(path, root=root, commit=private_commit)
                    if prior[filename]['rows'] != count or archive.git(root, 'hash-object', relative) != object_id:
                        raise archive.SnapshotError('Preserved source revision differs from its original Git identity')
                    continue
            raw = blob(source, object_id)
            if 'gzip_bytes' in item and len(raw) != item['gzip_bytes']:
                raise archive.SnapshotError('Committed legacy asset size differs from its catalog')
            if path.exists() and path.read_bytes() != raw:
                raise archive.SnapshotError('Unregistered private legacy bytes would be overwritten')
            additions.append((relative, raw, count, object_id))
            target['assets'].append(selected)
        if dataset.get('rows_archived') != source_rows:
            raise archive.SnapshotError('Committed legacy source membership is incomplete')
        target['rows_archived'] = sum(a['rows'] for a in target['assets'])
    for relative, raw, count, object_id in additions:
        path = archive.checked_path(root, relative)
        publish_immutable(path, raw)
        receipt = archive.file_receipt(path)
        if receipt['rows'] != count or archive.git(root, 'hash-object', relative) != object_id:
            raise archive.SnapshotError('Copied legacy archive does not match exact committed rows/bytes')
    if not additions:
        return dict(ok=True, files_imported=0, rows_imported=0, remote_commit=private_commit,
                    live_retirement_allowed=False)
    (root / reader.INDEX).write_text(json.dumps(proposed, sort_keys=True, indent=2) + '\n')
    stamp = dt.datetime.now(dt.timezone.utc)
    relative = 'data/reader_proofs/legacy-reconciliation-' + stamp.strftime('%Y%m%dT%H%M%S%fZ') + '.json'
    proof = dict(schema=1, source_repo='hassansab00/arbdesk4', source_commit=source_commit,
                 parent_private_commit=private_commit, live_retirement_allowed=False,
                 imported=[dict(path=p, source_blob=s, rows=n) for p, _, n, s in additions])
    publish_immutable(archive.checked_path(root, relative),
                      (json.dumps(proof, sort_keys=True, indent=2) + '\n').encode())
    paths = publisher.changed_paths(root, outputs=OUTPUTS, seed_path=reader.INDEX)
    publisher.publish(root, token, paths, stage='legacy-archive-reconciliation',
                      outputs=OUTPUTS, seed_path=reader.INDEX)
    commit = archive.git(root, 'rev-parse', 'HEAD')
    reader.verify_file(root / reader.INDEX, root=root, commit=commit)
    for path, _, _, _ in additions:
        reader.verify_file(root / path, root=root, commit=commit)
    return dict(ok=True, files_imported=len(additions), rows_imported=sum(n for _, _, n, _ in additions),
                remote_commit=commit, live_retirement_allowed=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-root', required=True)
    parser.add_argument('--source-commit', required=True)
    args = parser.parse_args()
    try:
        root = Path(args.private_root).resolve()
        source = archive.SOURCE_ROOT.resolve()
        token = os.environ.get('AD4_PRIVATE_ARCHIVE_TOKEN', '')
        if not token or root.exists() or root.is_relative_to(source) or source.is_relative_to(root):
            raise archive.SnapshotError('Require a fresh private destination outside source')
        process = subprocess.run(['git', 'clone', '--depth', '1', '--no-tags',
            'https://github.com/' + reader.REPO + '.git', str(root)],
            env=archive.git_environment(reader.REPO, token), capture_output=True, timeout=600)
        if process.returncode:
            raise archive.SnapshotError('Private reconciliation clone failed')
        result = reconcile(root, token, args.source_commit)
    except Exception as exc:
        # Only our fixed diagnostic messages are safe for public job logs.
        reason = str(exc) if isinstance(exc, (archive.SnapshotError, reader.PrivateArchiveUnavailable)) else type(exc).__name__
        print(json.dumps(dict(ok=False, reason=reason,
                              live_retirement_allowed=False)))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
