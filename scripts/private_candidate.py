"""Preserve the existing candidate stages privately, with no new schedule."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys
import traceback

import private_archive_snapshot as archive
import private_model_store as store
import private_training as training

STAGES = {'city': ('scripts/predictive_validation.py', []),
          'bootstrap_plan': ('tools/wxpredict/bootstrap_cycle.py', ['--plan']),
          'plan': ('tools/wxpredict/candidate_cycle.py', ['--plan']),
          'current_plan': ('tools/wxpredict/current_cycle.py', ['--plan']),
          'bootstrap_fit': ('tools/wxpredict/bootstrap_cycle.py', []),
          'fit': ('tools/wxpredict/candidate_cycle.py', []),
          'current_fit': ('tools/wxpredict/current_cycle.py', [])}


def activate(root):
    root = training.outside_source(root)
    commit = archive.git(root, 'rev-parse', 'HEAD')
    # ARCHIVE_READ too: the candidate stages read archived forecasts through
    # weather_history, and this full clone holds every archived dataset.
    # CHECKPOINT: predictive_validation reads the checkpoint days the database
    # no longer holds from this clone's mirror (scripts/checkpoint_history.py).
    for key in ('MODEL', 'TRAINING', 'CAPTURE', 'RESEARCH', 'ARCHIVE_READ', 'CHECKPOINT'):
        os.environ['AD4_PRIVATE_' + key + '_ROOT'] = str(root)
        os.environ['AD4_PRIVATE_' + key + '_COMMIT'] = commit
    sys.path.insert(0, str(archive.SOURCE_ROOT / 'tools'))
    from wxpredict import common
    common.use_root(str(root))
    return commit


def assert_source_clean():
    if archive.git(archive.SOURCE_ROOT, 'status', '--porcelain', '--untracked-files=all', '--', *store.ROOTS):
        raise archive.SnapshotError('Candidate worker changed public source data')


def stage(root, name, token):
    """One isolated process binds paths; original functions retain all gates."""
    commit = activate(root)
    from private_model_io import bind
    from private_market_definitions import paths as definitions
    definitions(root, commit, minimum_asof=dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=36))
    with bind(root, commit, writer=True, token=token):
        if name == 'city':
            import predictive_validation as mod
            original = mod.ROOT
            try:
                mod.ROOT = Path(root)
                mod.run()
            finally:
                mod.ROOT = original
            return 0
        from wxpredict import bootstrap_cycle, candidate_cycle, current_cycle
        modules = {'bootstrap_plan': bootstrap_cycle, 'bootstrap_fit': bootstrap_cycle,
                   'plan': candidate_cycle, 'fit': candidate_cycle,
                   'current_plan': current_cycle, 'current_fit': current_cycle}
        entry, args = STAGES[name]
        sys.argv = [entry, *args]
        if name.startswith('bootstrap_'):
            return modules[name].main() or 0
        return modules[name].main(args) or 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-root', required=True)
    parser.add_argument('--seed', action='store_true')
    parser.add_argument('--stage', choices=STAGES)
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        root = training.outside_source(args.private_root)
        token = os.environ.get('AD4_PRIVATE_ARCHIVE_TOKEN', '')
        if not token:
            raise ValueError('Private candidate credential is required')
        assert_source_clean()
        if args.seed and not root.exists():
            proc = subprocess.run(['git', 'clone', '--quiet', '--depth', '1', '--no-tags',
                'https://github.com/' + store.reader.REPO + '.git', str(root)],
                env=archive.git_environment(store.reader.REPO, token), capture_output=True, timeout=600)
            if proc.returncode:
                raise archive.SnapshotError('Private model clone failed')
        if args.worker:
            result = stage(root, args.stage, token)
            from private_input_encoding import preserve_receipt
            preserve_receipt(root)
            return result
        archive.validate_destination(root, store.reader.REPO, token)
        if args.seed:
            store.seed(root)
            # The initial seed remains unpublished until all referenced
            # weights are privately preserved with their original identities.
            activate(root)
            store.seed_artifacts(root, include_serving=True)
            files = store.publish(root, token, stage='model_seed')
            print(json.dumps(dict(ok=True, files_preserved=files, live_retirement_allowed=False)))
            return 0
        if args.stage is None:
            raise ValueError('Select the existing candidate stage')
        proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--private-root', str(root),
            '--stage', args.stage, '--worker'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        assert_source_clean()
        if proc.returncode:
            # Only the adapter's fixed-shape diagnostic is public. Producer
            # reports, exception messages and private data stay out of logs.
            try:
                diagnostic = json.loads(proc.stdout.strip().splitlines()[-1])
                if diagnostic.get('private_candidate_diagnostic') is True:
                    print(json.dumps({k: diagnostic[k] for k in ('error_type', 'source_frames')}))
            except (ValueError, IndexError, KeyError):
                pass
        if proc.returncode == 0 and args.stage in ('current_plan', 'current_fit'):
            activate(root)
            store.seed_artifacts(root, include_serving=True)
        files = store.publish(root, token, stage=args.stage, exit_ok=proc.returncode == 0)
        print(json.dumps(dict(ok=proc.returncode == 0, files_preserved=files, live_retirement_allowed=False)))
        return int(proc.returncode != 0)
    except Exception as exc:
        if args.worker:
            print(json.dumps(dict(private_candidate_diagnostic=True, error_type=type(exc).__name__,
                source_frames=[dict(file=Path(f.filename).name, function=f.name, line=f.lineno)
                               for f in traceback.extract_tb(exc.__traceback__)])))
            return 1
        print(json.dumps(dict(ok=False, reason='Private candidate stage refused; prior verified files retained',
                              live_retirement_allowed=False)))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
