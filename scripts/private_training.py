"""Preserve the existing nightly training producers in the private archive.

Each stage publishes and verifies before the next starts. A failed stage
remains failed even when its valid partial output can be preserved. Never
push source, change model rules, prune, or infer missing frozen calls.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys

import private_archive_snapshot as archive
import private_archive_read as reader
from private_archive_incremental import checked_inventory

SEED = 'data/private_training_seed.json'
ROOTS = ('data/training/previous_runs', 'data/training/ensembles',
         'data/training/wxpredict', 'data/training/market_history',
         'data/training/market_history_nightly')
OUTPUTS = (*ROOTS, 'data/eval/wxpredict/forward')
REQUIRED = ('data/training/previous_runs/best_match_daily.csv.gz',
            'data/training/previous_runs/models_daily.csv.gz',
            'data/training/wxpredict/station_daily.csv.gz',
            'data/training/market_history/events.csv.gz')
STAGES = {'forecasts': 660, 'ensembles': 420, 'stations': 300,
          'markets': 240, 'audit': 180, 'review': 300}


def outside_source(root, source=archive.SOURCE_ROOT):
    root, source = Path(root).resolve(), Path(source).resolve()
    if root.is_relative_to(source) or source.is_relative_to(root):
        raise archive.SnapshotError('Training data must stay outside source')
    return root


def allowed(path):
    return any(path.startswith(p + '/') for p in OUTPUTS)


def training_receipt(path):
    if path.suffix == '.json':
        json.loads(path.read_text())
    return archive.file_receipt(path)


def seed(root, source=archive.SOURCE_ROOT):
    """First seed uses committed blobs, never untracked/working-tree bytes."""
    root, source = outside_source(root, source), Path(source).resolve()
    receipt = checked_inventory(root)
    commit = archive.git(root, 'rev-parse', 'HEAD')
    if (root / SEED).exists():
        reader.verify_file(root / SEED, root=root, commit=commit)
        for relative in receipt['files']:
            if allowed(relative):
                reader.verify_file(root / relative, root=root, commit=commit)
        return []
    if any((root / p).exists() for p in ROOTS):
        raise archive.SnapshotError('Unregistered private training history; refusing overwrite')
    if archive.git(source, 'remote', 'get-url', 'origin') not in {
            'https://github.com/hassansab00/arbdesk4', 'https://github.com/hassansab00/arbdesk4.git'}:
        raise archive.SnapshotError('Unexpected training seed source')
    source_commit = archive.git(source, 'rev-parse', 'HEAD')
    entries = archive.git(source, 'ls-tree', '-r', 'HEAD', '--', *ROOTS).splitlines()
    blobs = {}
    for entry in entries:
        info, path = entry.split('\t', 1)
        mode, kind, blob = info.split()
        if mode not in ('100644', '100755') or kind != 'blob' or not allowed(path):
            raise archive.SnapshotError('Training seed must contain regular allowed files')
        blobs[path] = blob
    if not set(REQUIRED).issubset(blobs):
        raise archive.SnapshotError('Committed training seed lacks required baseline files')
    for relative, blob in blobs.items():
        raw = subprocess.run(['git', '-C', str(source), 'cat-file', 'blob', blob],
                             capture_output=True, timeout=180)
        if raw.returncode:
            raise archive.SnapshotError('Committed training blob is unavailable')
        # cat-file addresses the Git blob itself, not a mutable pathname.
        dest = archive.checked_path(root, relative)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open('xb') as fh:
            fh.write(raw.stdout)
        training_receipt(dest)
    (root / SEED).write_text(json.dumps({'schema': 1, 'repo': 'hassansab00/arbdesk4',
        'commit': source_commit, 'source_blobs': blobs}, sort_keys=True) + '\n')
    return [*blobs, SEED]


def changed_paths(root, *, outputs=OUTPUTS, seed_path=SEED):
    changed = archive.git(root, 'diff', '--name-only', 'HEAD').splitlines()
    changed += archive.git(root, 'ls-files', '--others', '--exclude-standard').splitlines()
    for path in changed:
        if path != seed_path and not any(path.startswith(p + '/') for p in outputs):
            raise archive.SnapshotError('Training stage changed an unexpected path')
        if not archive.checked_path(root, path).is_file():
            raise archive.SnapshotError('Training stage removed a preserved file')
    return sorted(set(changed))


def publish(root, token, paths, stage='seed', exit_ok=True, *, outputs=OUTPUTS, seed_path=SEED):
    """A verified current remote head is required for every publication."""
    destination = archive.validate_destination(root, reader.REPO, token, require_clean=False)
    env = archive.git_environment(reader.REPO, token)
    archive.git(root, 'fetch', '--quiet', 'origin', 'refs/heads/' + destination['branch'], env=env)
    if archive.git(root, 'rev-parse', 'HEAD') != archive.git(root, 'rev-parse', 'FETCH_HEAD'):
        raise archive.SnapshotError('Private training checkout became stale')
    if sorted(paths) != changed_paths(root, outputs=outputs, seed_path=seed_path):
        raise archive.SnapshotError('Training publication does not cover exactly its changes')
    if not paths:
        return 0
    # Receipt must still be the committed receipt until all outputs validate.
    receipt = checked_inventory(root)
    for relative in paths:
        receipt['files'][relative] = training_receipt(archive.checked_path(root, relative))
    receipt.update(private_readers_verified=False, live_retirement_allowed=False,
                   training_updated_at=dt.datetime.now(dt.timezone.utc).isoformat(),
                   training_source_commit=archive.git(archive.SOURCE_ROOT, 'rev-parse', 'HEAD'),
                   training_last_stage=stage, training_stage_exit_ok=exit_ok)
    (root / archive.RECEIPT).write_text(json.dumps(receipt, sort_keys=True, indent=2) + '\n')
    archive.git(root, 'add', '--', *paths, archive.RECEIPT, env=env)
    archive.git(root, '-c', 'user.name=ArbDesk4 archive', '-c',
        'user.email=archive@users.noreply.github.com', 'commit', '-m',
        'Preserve private training stage; no live retirement', env=env)
    archive.git(root, 'push', 'origin', 'HEAD:refs/heads/' + destination['branch'], env=env)
    archive.git(root, 'fetch', '--quiet', 'origin', 'refs/heads/' + destination['branch'], env=env)
    remote = archive.git(root, 'rev-parse', 'FETCH_HEAD')
    if remote != archive.git(root, 'rev-parse', 'HEAD'):
        raise archive.SnapshotError('Remote training commit differs')
    for path in paths:
        reader.verify_file(root / path, root=root, commit=remote)
    return len(paths)


def run_stage(name, root):
    """Only existing producer code; bind its data paths to the private tree."""
    root = outside_source(root)
    if archive.git(root, 'remote', 'get-url', 'origin') != 'https://github.com/' + reader.REPO + '.git':
        raise archive.SnapshotError('Unexpected private stage root')
    sys.path.insert(0, str(archive.SOURCE_ROOT / 'tools'))
    from wxpredict import common
    common.use_root(str(root))
    if name == 'forecasts':
        import honest_record as mod
        mod.DIR = str(root / 'data/training/previous_runs')
        mod.BEST_MATCH_FILE = str(Path(mod.DIR) / 'best_match_daily.csv.gz')
        mod.MODELS_FILE = str(Path(mod.DIR) / 'models_daily.csv.gz')
        mod.HOURLY_FILE = str(Path(mod.DIR) / 'best_match_hourly_day1_utc.csv.gz')
        return mod.main([])
    if name == 'ensembles':
        import ensemble_record as mod
        mod.FILE = str(root / 'data/training/ensembles/ensemble_daily.csv.gz')
        return mod.main([])
    if name == 'stations':
        from wxpredict import fetch_obs
        return fetch_obs.main(['update'])
    if name == 'markets':
        from wxpredict import market_update
        # Its CLI deliberately calls main() without sys.exit: the return
        # value is a report dictionary, not a process exit code.
        market_update.main([])
        return 0
    if name == 'audit':
        # forward_audit reads 35 days; the database keeps 7. The older days
        # come from this clone's verified mirror (scripts/checkpoint_history.py).
        os.environ['AD4_PRIVATE_CHECKPOINT_ROOT'] = str(root)
        os.environ['AD4_PRIVATE_CHECKPOINT_COMMIT'] = archive.git(root, 'rev-parse', 'HEAD')
        from wxpredict import forward_audit
        return forward_audit.main(['--out', str(root / 'data/eval/wxpredict/forward' /
                                    (dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d') + '.json'))])
    if name == 'review':
        from wxpredict import day_review
        return day_review.main([])
    raise ValueError('Unknown training stage')


def train(root, token, names):
    root = outside_source(root)
    assert_source_clean()
    archive.validate_destination(root, reader.REPO, token)
    added = seed(root)
    if added:
        publish(root, token, added)
    results = {}
    for name in names:
        try:
            proc = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                '--private-root', str(root), '--stage', name],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=STAGES[name])
            ok = proc.returncode == 0
        except subprocess.TimeoutExpired:
            ok = False
        assert_source_clean()
        # A publication failure stops, rather than running on unverified data.
        files = publish(root, token, changed_paths(root), stage=name, exit_ok=ok)
        results[name] = {'ok': ok, 'files_preserved': files}
    return {'ok': all(r['ok'] for r in results.values()), 'stages': results,
            'live_retirement_allowed': False}


def assert_source_clean():
    if archive.git(archive.SOURCE_ROOT, 'status', '--porcelain', '--untracked-files=all',
                   '--', *OUTPUTS):
        raise archive.SnapshotError('Training producer changed public source data')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-root', required=True)
    parser.add_argument('--stages', default=','.join(STAGES))
    parser.add_argument('--stage', choices=STAGES, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.stage:
            return run_stage(args.stage, args.private_root) or 0
        names = args.stages.split(',')
        if not names or len(set(names)) != len(names) or any(n not in STAGES for n in names):
            raise ValueError('Select distinct known stages')
        result = train(args.private_root, os.environ.get('AD4_PRIVATE_ARCHIVE_TOKEN', ''), names)
        print(json.dumps(result))
        return int(not result['ok'])
    except Exception:
        print(json.dumps({'ok': False, 'reason': 'Private training refused; previous commits retained',
                          'live_retirement_allowed': False}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
