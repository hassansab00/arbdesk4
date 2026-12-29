"""Continue the verified private mirror; never prune or publish source data.

Append/closed datasets use the existing verified time windows. Snapshot tables
retain changed versions. This is periodic preservation, not change-data capture:
late updates to already closed windows require an explicit reconciliation.
"""
import argparse
from contextlib import contextmanager
import copy
import datetime as dt
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from archive_files import publish_immutable
import mirror_to_repo as mirror
import private_archive_snapshot as private
import private_archive_read as reader
from private_archive_bootstrap import DESTINATION

DEFAULT_TABLES = ('ingest_log', 'prediction_checkpoints', 'resolution_verdicts')
# This source is intentionally absent from the disabled legacy public writer.
TABLES = dict(mirror.TABLES,
              book_snapshots_full={'kind':'append', 'time':'observed_at', 'pk':['snapshot_id']},
              original_side_evidence={'kind':'snapshot', 'pk':['entity', 'record_id']})


def log_preservation(result):
    """Keep existing clock receipts truthful: copying is not retirement."""
    if not (os.environ.get('SUPABASE_URL') and os.environ.get('SUPABASE_SERVICE_KEY')):
        return
    from common import log_run
    tables = result.get('tables', {})
    rows = sum(t.get('rows_exported', 0) for t in tables.values())
    failed = [n for n, t in tables.items() if not t.get('ok')]
    if result.get('definitions', {}).get('ok') is False:
        failed.append('market_definitions')
    if result.get('full_legacy_recovery', {}).get('ok') is False:
        failed.append('full_legacy_recovery')
    log_run('mirror_to_repo', 'ok' if result.get('ok') else 'error', rows,
            {'mode': 'private_preservation', 'tables': len(tables),
             'failed': failed,
             'live_retirement_allowed': False})
    obs = tables.get('weather_observations', {})
    log_run('archive_observations', 'attention' if obs.get('ok') else 'error',
            obs.get('rows_exported', 0), {'mode': 'private_mirror_only',
             'reason': 'Private copies preserved; live retirement remains disabled',
             'live_retirement_allowed': False})


def restore_private_verdicts(root):
    """Run the existing append-only recovery against verified private files."""
    env = dict(os.environ)
    env.pop('AD4_PRIVATE_ARCHIVE_TOKEN', None)
    env.update(AD4_PRIVATE_ARCHIVE_READ_ROOT=str(root),
               AD4_PRIVATE_ARCHIVE_READ_COMMIT=private.git(root, 'rev-parse', 'HEAD'))
    try:
        proc = subprocess.run([sys.executable, str(private.SOURCE_ROOT / 'scripts' / 'restore_verdicts.py')],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
        ok = proc.returncode == 0
    except subprocess.TimeoutExpired:
        ok = False
    if not ok:
        from common import log_run
        log_run('restore_verdicts', 'error', 0, {'reason': 'Private archived-verdict restoration failed'})
    return ok


@contextmanager
def mirror_root(root):
    original = mirror.ROOT, mirror.MIRROR, mirror.MANIFEST
    mirror.ROOT = str(root)
    mirror.MIRROR = str(root / 'data/mirror')
    mirror.MANIFEST = str(root / private.MIRROR)
    try:
        yield
    finally:
        mirror.ROOT, mirror.MIRROR, mirror.MANIFEST = original


def checked_inventory(root):
    """Trust only the committed snapshot receipt and exact manifest bytes."""
    raw = private.checked_path(root, private.RECEIPT).read_bytes()
    if raw != reader._git(root, 'show', f'HEAD:{private.RECEIPT}'):
        raise private.SnapshotError('Snapshot receipt differs from its committed version')
    receipt = json.loads(raw)
    dest = receipt.get('destination', {})
    if dest.get('repo') != DESTINATION or dest.get('private') is not True:
        raise private.SnapshotError('Snapshot belongs to another destination')
    proof = receipt.get('files', {}).get(private.MIRROR)
    manifest_path = private.checked_path(root, private.MIRROR)
    data = manifest_path.read_bytes()
    if not proof or hashlib.sha256(data).hexdigest() != proof.get('sha256') or len(data) != proof.get('bytes'):
        raise private.SnapshotError('Mirror manifest lacks a matching committed receipt')
    return receipt


def export_tables(root, names, today, recovery_rows=None):
    """A refused table cannot advance its window or hide successful tables."""
    from private_recovery_tables import MIRROR_SNAPSHOTS, MIRROR_WINDOWS, mirror_snapshot, mirror_window

    results, changed = {}, []
    with mirror_root(root):
        manifest = mirror.load_manifest()
        for name in names:
            before = copy.deepcopy(manifest['tables'].get(name))
            try:
                if recovery_rows is not None and name in MIRROR_SNAPSHOTS:
                    count, state = mirror_snapshot(name, recovery_rows[name], manifest, today)
                elif recovery_rows is not None and name in MIRROR_WINDOWS:
                    count, state = mirror_window(name, recovery_rows, manifest, today)
                elif name == 'book_snapshots_full':
                    from private_raw_books import export
                    count, state = export(root, manifest, today)
                elif name == 'original_side_evidence':
                    from private_original_sides import export
                    count, state, extra = export(root, manifest, today)
                    changed.extend(extra)
                else:
                    count, state = mirror.mirror_one(name, TABLES[name], manifest, today, False)
                current = manifest['tables'][name]
                old = {x['file'] for x in (before or {}).get('files', [])}
                for item in current.get('files', []):
                    if item['file'] in old:
                        continue
                    relative = f'data/mirror/{name}/{item["file"]}'
                    actual = private.file_receipt(private.checked_path(root, relative))
                    if actual['sha256'] != item['sha256'] or actual['rows'] != item['rows']:
                        raise private.SnapshotError('New mirror file does not match its receipt')
                    changed.append(relative)
                results[name] = {'ok': True, 'rows_exported': count, 'state': state,
                                 'through': current.get('through')}
            except Exception:
                # Do not leak URLs, headers or provider error bodies in public logs.
                if before is None:
                    manifest['tables'].pop(name, None)
                else:
                    manifest['tables'][name] = before
                results[name] = {'ok': False, 'reason': 'export or verification failed; window retained'}
        mirror.save_manifest(manifest)
    return results, changed


def commit_private(root, token, manifest, changed, message):
    """Commit, push and verify one follow-up change to the private mirror.

    Writes the manifest and the receipt, pushes, checks the remote commit is
    this one with these bytes, and verifies every changed file through the
    pinned reader before returning that commit. Nothing is ever removed.
    """
    root = Path(root).resolve()
    destination = private.validate_destination(root, DESTINATION, token, require_clean=False)
    env = private.git_environment(DESTINATION, token)
    receipt = checked_inventory(root)
    with mirror_root(root):
        mirror.save_manifest(manifest)
    paths = [*changed, private.MIRROR]
    for relative in paths:
        receipt['files'][relative] = private.file_receipt(private.checked_path(root, relative))
    receipt['private_readers_verified'] = False
    receipt['live_retirement_allowed'] = False
    (root / private.RECEIPT).write_text(json.dumps(receipt, sort_keys=True, indent=2) + '\n')
    paths.append(private.RECEIPT)
    private.git(root, 'add', '--', *paths, env=env)
    private.git(root, '-c', 'user.name=ArbDesk4 archive', '-c',
                'user.email=archive@users.noreply.github.com', 'commit', '-m', message, env=env)
    private.git(root, 'push', 'origin', f'HEAD:refs/heads/{destination["branch"]}', env=env)
    private.git(root, 'fetch', '--quiet', 'origin', f'refs/heads/{destination["branch"]}', env=env)
    remote = private.git(root, 'rev-parse', 'FETCH_HEAD')
    if remote != private.git(root, 'rev-parse', 'HEAD') or private.git(root, 'diff', '--name-only', 'HEAD', 'FETCH_HEAD', '--', *paths):
        raise private.SnapshotError('Remote private commit differs from the exported files')
    for relative in [private.MIRROR, *changed]:
        reader.verify_file(root / relative, root=root, commit=remote)
    return remote


def incremental(root, names, token, *, today=None, recovery_rows=None):
    root = Path(root).resolve()
    if not names or len(set(names)) != len(names) or any(n not in TABLES for n in names):
        raise private.SnapshotError('Select distinct supported mirror tables')
    destination = private.validate_destination(root, DESTINATION, token)
    env = private.git_environment(DESTINATION, token)
    private.git(root, 'fetch', '--quiet', 'origin', f'refs/heads/{destination["branch"]}', env=env)
    start = private.git(root, 'rev-parse', 'HEAD')
    if start != private.git(root, 'rev-parse', 'FETCH_HEAD'):
        raise private.SnapshotError('Private checkout is stale; use a fresh checkout')
    receipt = checked_inventory(root)
    started = dt.datetime.now(dt.timezone.utc)
    results, changed = export_tables(root, names, today or started.date(), recovery_rows=recovery_rows)
    definitions = None
    if {'markets', 'bands'}.issubset(names):
        from private_market_definitions import export
        from private_recovery_tables import window_rows

        recovered = partial(window_rows, recovery_rows) if recovery_rows is not None else None
        try:
            definitions, files = export(root, json.loads((root / private.MIRROR).read_text()),
                                        today or started.date(), recovery_rows=recovered)
            changed.extend(files)
        except Exception:
            definitions = {'ok': False, 'reason': 'Recent market definitions were not completely verified'}
    paths = [*changed, private.MIRROR]
    for relative in paths:
        receipt['files'][relative] = private.file_receipt(private.checked_path(root, relative))
    # This receipt does not grant any consumer a right to retire its live rows.
    receipt['private_readers_verified'] = False
    receipt['live_retirement_allowed'] = False
    receipt['incremental_updated_at'] = started.isoformat()
    report = {'schema': 1, 'started_at': started.isoformat(), 'parent_private_commit': start,
              'source_commit': private.git(private.SOURCE_ROOT, 'rev-parse', 'HEAD'),
              'repo': DESTINATION, 'tables': results, 'live_retirement_allowed': False,
              'coverage': 'existing mirror windows; not change-data capture or all-table coverage'}
    if definitions is not None:
        report['definitions'] = definitions
    run_path = f'data/reader_proofs/incremental-{started.strftime("%Y%m%dT%H%M%S%fZ")}.json'
    publish_immutable(root / run_path, (json.dumps(report, sort_keys=True, indent=2) + '\n').encode())
    (root / private.RECEIPT).write_text(json.dumps(receipt, sort_keys=True, indent=2) + '\n')
    paths.extend([private.RECEIPT, run_path])
    private.validate_destination(root, DESTINATION, token, require_clean=False)
    private.git(root, 'add', '--', *paths, env=env)
    private.git(root, '-c', 'user.name=ArbDesk4 archive', '-c',
                'user.email=archive@users.noreply.github.com', 'commit', '-m',
                'Preserve private incremental mirror; no live retirement', env=env)
    private.git(root, 'push', 'origin', f'HEAD:refs/heads/{destination["branch"]}', env=env)
    private.git(root, 'fetch', '--quiet', 'origin', f'refs/heads/{destination["branch"]}', env=env)
    remote = private.git(root, 'rev-parse', 'FETCH_HEAD')
    if remote != private.git(root, 'rev-parse', 'HEAD') or private.git(root, 'diff', '--name-only', 'HEAD', 'FETCH_HEAD', '--', *paths):
        raise private.SnapshotError('Remote private commit differs from the exported files')
    # Exercise the pinned production Python verification path on every new file.
    import private_archive_read as reader
    previous = {k: os.environ.get(k) for k in ('AD4_PRIVATE_ARCHIVE_READ_ROOT', 'AD4_PRIVATE_ARCHIVE_READ_COMMIT')}
    try:
        os.environ.update(AD4_PRIVATE_ARCHIVE_READ_ROOT=str(root), AD4_PRIVATE_ARCHIVE_READ_COMMIT=remote)
        for relative in [private.MIRROR, *changed]:
            reader.verify_file(root / relative)
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    result = dict(ok=all(r['ok'] for r in results.values()) and (definitions is None or definitions['ok']),
                  remote_commit=remote, tables=results, verified_new_files=len(changed),
                  live_retirement_allowed=False)
    if definitions is not None:
        result['definitions'] = definitions
    if results.get('original_side_evidence', {}).get('ok'):
        from private_original_sides import register_preserved
        try:
            result['original_side_preservation'] = register_preserved(root, remote)
        except Exception:
            result['original_side_preservation'] = dict(ok=False,
                reason='Committed evidence retained; source receipt registration failed', live_retirement_allowed=False)
            result['ok'] = False
    # Off unless AD4_ORIGINAL_SIDE_SEALING is on; then a run without the
    # stage A functions reports sealing_unavailable and changes nothing.
    if results.get('original_side_evidence', {}).get('ok') and os.environ.get('AD4_ORIGINAL_SIDE_SEALING') == 'on':
        from private_original_sides import seal
        pushed = [remote]
        def publish(manifest, files):
            pushed.append(commit_private(root, token, manifest, files,
                                         'Seal settled original-side calls privately; no live retirement'))
            return pushed[-1]
        try:
            sealing = seal(root, remote, today or started.date(), publish)
        except Exception:
            sealing = dict(ok=False, live_retirement_allowed=False,
                reason='Sealing refused; committed parts retained and registered again on the next run')
        result['remote_commit'] = pushed[-1]
        result['original_side_sealing'] = sealing
        result['ok'] = result['ok'] and sealing['ok']
        # The unregistered first calls the checkpoint prune would take go to
        # the archive first; this job runs before private_retirement. Its own
        # failure never undoes the sealing above.
        from private_original_sides import freeze_sources
        def publish_sources(manifest, files):
            pushed.append(commit_private(root, token, manifest, files,
                                         'Freeze old original-side call sources privately; no live retirement'))
            return pushed[-1]
        try:
            sources = freeze_sources(root, pushed[-1], today or started.date(), publish_sources)
        except Exception:
            sources = dict(ok=False,
                reason='Source freezing refused; committed parts retained and registered again on the next run')
        result['remote_commit'] = pushed[-1]
        result['original_side_sources'] = sources
        result['ok'] = result['ok'] and sources['ok']
        # Off unless AD4_PRIVATE_RETIREMENT is on too: then the observation-
        # only calls of parts an earlier run registered leave the live tables.
        from private_original_sides import retire_sealed
        try:
            retirement = retire_sealed(root, pushed[-1], today or started.date())
        except Exception:
            retirement = dict(ok=False,
                reason='Retirement refused before any part; sealed parts retained')
        result['original_side_retirement'] = retirement
        result['ok'] = result['ok'] and retirement['ok']
        # Then the rule texts and ladders no live call names any more.
        from private_original_sides import retire_texts
        try:
            texts = retire_texts(root, pushed[-1])
        except Exception:
            texts = dict(ok=False, reason='Text retirement refused; every text is retained live or in the archive')
        result['original_side_texts'] = texts
        result['ok'] = result['ok'] and texts['ok']
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-root', required=True)
    parser.add_argument('--tables', default=','.join(DEFAULT_TABLES))
    parser.add_argument('--restore-verdicts', action='store_true')
    parser.add_argument('--full-legacy-recovery', action='store_true',
                        help='Verify full retained legacy packets and reuse matching mirror snapshots')
    args = parser.parse_args(argv)
    try:
        root = Path(args.private_root).resolve()
        token = os.environ.get('AD4_PRIVATE_ARCHIVE_TOKEN', '')
        if not token or root.exists() or root.is_relative_to(private.SOURCE_ROOT) or private.SOURCE_ROOT.is_relative_to(root):
            raise private.SnapshotError('Require a runtime token and a new private root outside source')
        env = private.git_environment(DESTINATION, token)
        process = subprocess.run(['git', 'clone', '--depth', '1', '--no-tags',
                                  f'https://github.com/{DESTINATION}.git', str(root)],
                                 env=env, capture_output=True, timeout=600)
        if process.returncode:
            raise private.SnapshotError('Private clone failed; no export ran')
        restored = True
        if args.restore_verdicts:
            private.validate_destination(root, DESTINATION, token)
            restored = restore_private_verdicts(root)
        names = sorted(TABLES) if args.tables == 'all' else args.tables.split(',')
        recovery_rows,recovery_result=None,None
        if args.full_legacy_recovery:
            from private_recovery_tables import capture,read
            try:
                recovery_result=capture(root,token)
                recovery_rows,_=read(root,recovery_result['remote_commit'])
            except Exception:
                recovery_result=dict(ok=False,reason='Complete legacy recovery refused; other mirror exports still attempted',
                                     live_retirement_allowed=False)
        result = incremental(root, names, token, recovery_rows=recovery_rows)
        if recovery_result is not None:
            result['full_legacy_recovery']=recovery_result
            result['ok']=result['ok'] and recovery_result['ok']
        if args.tables == 'all':
            log_preservation(result)
        result['restore_verdicts_ok'] = restored
        result['ok'] = result['ok'] and restored
    except Exception:
        if args.tables == 'all':
            log_preservation({'ok': False})
        print(json.dumps({'ok': False, 'reason': 'Private incremental run failed; inspect private receipts. No retirement ran.',
                          'live_retirement_allowed': False}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return int(not result['ok'])


if __name__ == '__main__':
    sys.exit(main())
