"""Read-only bounded private checkout for the live weather capture reader.

No source-data writes, exports, pushes or retention operations. Credentials
remain in process environment; Git diagnostics are never echoed.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess

import requests
import private_archive_read as reader
from private_archive_snapshot import git, git_environment, SnapshotError, SOURCE_ROOT

METADATA = [reader.RECEIPT, reader.INDEX, 'data/mirror/manifest.json']
HISTORY = {'forecasts': 'weather_forecasts', 'forecast_models': 'weather_forecast_models',
           'observations': 'weather_observations', 'books': 'book_snapshots',
           'ladders': 'book_snapshots', 'probabilities': 'band_probabilities',
           'resolution': 'paper_resolution_evidence', 'forecast_skill': 'derived_forecast_skill',
           'model_predictions': 'derived_model_forecast', 'hit_forecasts': 'derived_hit_forecasts',
           'call_record': 'checkpoint_call_record', 'forecast_outcomes': 'fact_forecast_outcome'}
# A dataset the archive may not have written yet: before its first prune the
# private index has no entry, and its reader reads the database alone
# (skill_history, forecast_history, call_record_history and
# forecast_outcome_history refuse if a prune is logged and its file is not
# mounted).
NOT_YET_ARCHIVED = {'forecast_skill', 'model_predictions', 'hit_forecasts', 'call_record', 'forecast_outcomes'}
# The PolyTherm fitted-weather engine (scripts/ptw/engine.py). It is not a
# data file with a row receipt: the engine verifies itself against the
# MANIFEST.json SHA-256 that ArbDesk4 pins, and refuses anything else. Its
# directory is mounted only on request, and its root is offered to the job
# only if a manifest is there; without it every ptw_run.py command refuses.
PTW_ENGINE = 'engines/polytherm_weather'


def ptw_engine_root(root):
    """The mounted engine's directory, or None when the archive has none."""
    path = Path(root) / PTW_ENGINE
    return str(path) if (path / 'MANIFEST.json').is_file() else None


def unix(value):
    return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()


def select_paths(root, commit, first, last):
    reader.verify_file(root / METADATA[2], root=root, commit=commit)
    state = json.loads((root / METADATA[2]).read_text())['tables']['live_capture']
    if unix(state['through']) < last:
        raise ValueError('Private capture mirror has not reached the required boundary')
    paths = []
    for item in state['files']:
        if item.get('from') and unix(item['from']) >= last or unix(item['to']) <= first:
            continue
        name = item['file']
        if not re.fullmatch(r'[A-Za-z0-9_.-]+\.csv\.gz', name):
            raise ValueError('Invalid private capture filename')
        paths.append('data/mirror/live_capture/' + name)
    return sorted(set(paths))


def training_paths(root, commit):
    from private_training import SEED, ROOTS, REQUIRED
    reader.verify_file(root / SEED, root=root, commit=commit)
    inventory = reader._inventory(str(root), commit)
    paths = [p for p in inventory if any(p.startswith(prefix + '/') for prefix in ROOTS)
             or p.startswith('data/mirror/cities/')]
    if not set(REQUIRED).issubset(paths) or not any(p.startswith('data/mirror/cities/') for p in paths):
        raise ValueError('Private training baseline is incomplete')
    if any(not re.fullmatch(r'[A-Za-z0-9_./-]+', p) for p in paths):
        raise ValueError('Invalid private training path')
    return [SEED, *sorted(paths)]


def research_paths(root, commit, first, last):
    """Only the retained first-call inputs and labels required by research."""
    from private_market_definitions import MARKER
    reader.verify_file(root / METADATA[2], root=root, commit=commit)
    reader.verify_file(root / MARKER, root=root, commit=commit)
    state = json.loads((root / METADATA[2]).read_text())['tables']
    selected = [MARKER]
    for table in ('prediction_checkpoints', 'fact_checkpoint_outcome', 'variant_shadow_checkpoints', 'live_capture'):
        if unix(state[table]['through']) < last:
            raise ValueError('Private research mirror has not reached its evaluation boundary')
        for item in state[table]['files']:
            if item.get('from') and unix(item['from']) >= last or unix(item['to']) <= first:
                continue
            name = item['file']
            if not re.fullmatch(r'[A-Za-z0-9_.-]+\.csv\.gz', name):
                raise ValueError('Invalid private research filename')
            selected.append('data/mirror/' + table + '/' + name)
    for table in ('markets', 'bands'):
        for item in state[table]['files']:
            name = item['file']
            if not re.fullmatch(r'[A-Za-z0-9_.-]+\.csv\.gz', name):
                raise ValueError('Invalid private definition mirror filename')
            selected.append('data/mirror/' + table + '/' + name)
    definitions = json.loads((root / MARKER).read_text())['files']
    for table in ('markets', 'bands'):
        path = definitions[table]['path']
        if not re.fullmatch(r'data/training/market_definitions/' + table + r'-[a-f0-9]{64}\.csv\.gz', path):
            raise ValueError('Invalid private definition pair path')
        selected.append(path)
    return selected


def checkpoint_paths(root, commit, tables, first):
    """The private mirror's files of `tables` decided from `first` on: what
    checkpoint_history reads for the days the database no longer holds. A
    table in checkpoint_history.WHOLE_HISTORY (its reader reads every day
    there is) gets every file, whatever `first`."""
    from checkpoint_history import SOURCES, WHOLE_HISTORY
    if not tables or len(set(tables)) != len(tables) or any(t not in SOURCES for t in tables):
        raise ValueError('Select distinct checkpoint tables')
    reader.verify_file(root / METADATA[2], root=root, commit=commit)
    state = json.loads((root / METADATA[2]).read_text())['tables']
    selected = []
    for table in tables:
        for item in state[table]['files']:
            if table not in WHOLE_HISTORY and unix(item['to']) <= first:
                continue
            name = item['file']
            if not re.fullmatch(r'[A-Za-z0-9_.-]+\.csv\.gz', name):
                raise ValueError('Invalid private checkpoint mirror filename')
            selected.append('data/mirror/' + table + '/' + name)
    return selected


def history_paths(root, commit, datasets):
    """Complete selected legacy datasets; never truncate a reader's history."""
    if not datasets or len(set(datasets)) != len(datasets) or any(x not in HISTORY for x in datasets):
        raise ValueError('Select distinct supported historical archive datasets')
    reader.verify_file(root / reader.INDEX, root=root, commit=commit)
    index = json.loads((root / reader.INDEX).read_text())['datasets']
    inventory = reader._inventory(str(root.resolve()), commit)
    selected = []
    for name in datasets:
        if name not in index and name in NOT_YET_ARCHIVED:
            continue
        dataset = index[name]
        if dataset.get('table') != HISTORY[name] or not isinstance(dataset.get('assets'), list):
            raise ValueError('Private historical dataset differs from its reader contract')
        seen, rows = set(), 0
        for asset in dataset['assets']:
            filename, count = asset['asset'], asset['rows']
            if (not isinstance(filename, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+\.csv\.gz', filename)
                    or filename in seen or type(count) is not int or count < 0):
                raise ValueError('Invalid private historical asset')
            seen.add(filename)
            relative = f'data/archive/{name}/{filename}'
            if inventory.get(relative, {}).get('rows') != count:
                raise ValueError('Private historical asset lacks its exact row receipt')
            selected.append(relative)
            rows += count
        if dataset.get('rows_archived') != rows:
            raise ValueError('Private historical dataset membership is incomplete')
    return sorted(selected)


def prepare(root, token, now=None, include_training=False, include_models=False, include_research=False, history=(),
            history_only=False, checkpoints=(), include_ptw_engine=False):
    """Check out and verify a sparse private mount.

    `history_only` mounts the listed archive datasets and nothing else: no
    live capture files, so a job that reads only archived history does not
    depend on the capture mirror being current, and its readers of live
    capture are not switched to the mirror.
    """
    if history_only and (not history or include_training or include_models or include_research or checkpoints
                         or include_ptw_engine):
        raise ValueError('A history-only mount lists its datasets and nothing else')
    root = Path(root).resolve()
    source = SOURCE_ROOT.resolve()
    if not token:
        raise ValueError('Private archive runtime credential is required')
    if root.exists() or root.is_relative_to(source) or source.is_relative_to(root):
        raise ValueError('Use a new private directory outside source')
    # Unlike the writer preflight, this path requires only Contents read.
    response = requests.get('https://api.github.com/repos/' + reader.REPO,
        headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json'},
        timeout=20, allow_redirects=False)
    if response.status_code != 200:
        raise ValueError('Private capture repository is unavailable')
    meta = response.json()
    if meta.get('full_name') != reader.REPO or meta.get('private') is not True or meta.get('visibility') != 'private':
        raise ValueError('Private capture destination identity failed')
    branch = meta.get('default_branch')
    if not isinstance(branch, str) or not branch:
        raise ValueError('Private capture branch is missing')
    env = git_environment(reader.REPO, token)
    root.mkdir(parents=True, mode=0o700)
    git(root, 'init', '--quiet', env=env)
    git(root, 'remote', 'add', 'origin', 'https://github.com/' + reader.REPO + '.git', env=env)
    git(root, 'check-ref-format', '--branch', branch, env=env)
    git(root, 'config', 'remote.origin.promisor', 'true', env=env)
    git(root, 'config', 'remote.origin.partialclonefilter', 'blob:none', env=env)
    git(root, 'fetch', '--quiet', '--depth=1', '--filter=blob:none', 'origin', 'refs/heads/' + branch, env=env)
    metadata = list(METADATA)
    if include_training:
        metadata.append('data/private_training_seed.json')
    if include_models:
        metadata.append('data/private_model_seed.json')
        from private_model_store import CATALOG, REQUIRED
        metadata.extend([CATALOG, *REQUIRED])
    if include_research:
        metadata.append('data/private_market_definitions.json')
    git(root, 'sparse-checkout', 'set', '--no-cone', *['/' + p for p in metadata], env=env)
    git(root, 'checkout', '--quiet', '--detach', 'FETCH_HEAD', env=env)
    commit = git(root, 'rev-parse', 'HEAD', env=env)
    now = now or dt.datetime.now(dt.timezone.utc)
    # 40h input history plus 6h shadow retry; 72h includes setup/UTC rollover.
    first = (now - dt.timedelta(hours=72)).timestamp()
    last = (now.replace(hour=0, minute=0, second=0, microsecond=0) - dt.timedelta(days=1)).timestamp()
    paths = [] if history_only else select_paths(root, commit, first, last)
    if include_training:
        paths.extend(training_paths(root, commit))
    if include_models:
        from private_model_store import paths as model_paths
        paths.extend(model_paths(root, commit, live=True))
    if include_research:
        # The recipe uses a 60-day fit plus 14-day holdout and a dated
        # forward window. 120 days includes their original call margins.
        paths.extend(research_paths(root, commit, (now - dt.timedelta(days=120)).timestamp(),
                                    now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()))
    if history:
        paths.extend(history_paths(root, commit, history))
    if checkpoints:
        from checkpoint_history import MIRROR_DAYS
        paths.extend(checkpoint_paths(root, commit, list(checkpoints),
                                      (now - dt.timedelta(days=MIRROR_DAYS)).timestamp()))
    paths = sorted(set(paths))
    engine = ['/' + PTW_ENGINE + '/'] if include_ptw_engine else []
    git(root, 'sparse-checkout', 'set', '--no-cone', *['/' + p for p in [*METADATA, *paths]], *engine, env=env)
    for path in paths:
        reader.verify_file(root / path, root=root, commit=commit)
    if include_research:
        from private_market_definitions import paths as definitions
        definitions(root, commit, minimum_asof=now - dt.timedelta(hours=36))
    if history_only:
        return {'root': str(root), 'commit': commit, 'files': len(paths), 'rows': 0,
                'training': False, 'models': False, 'research': False,
                'history': list(history), 'history_only': True}
    # Parse/count exactly the rows the serving reader will see, before opt-in.
    from wxpredict import capture_history
    previous = {k: os.environ.get(k) for k in ('AD4_PRIVATE_CAPTURE_ROOT', 'AD4_PRIVATE_CAPTURE_COMMIT')}
    try:
        os.environ.update(AD4_PRIVATE_CAPTURE_ROOT=str(root), AD4_PRIVATE_CAPTURE_COMMIT=commit)
        rows = capture_history.read(first, last)
    finally:
        for k, v in previous.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return {'root': str(root), 'commit': commit, 'files': len(paths), 'rows': len(rows),
            'training': include_training, 'models': include_models, 'research': include_research,
            'history': list(history), 'checkpoints': list(checkpoints),
            'ptw_engine': ptw_engine_root(root) if include_ptw_engine else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-root', required=True)
    parser.add_argument('--github-env', action='store_true')
    parser.add_argument('--with-training', action='store_true')
    parser.add_argument('--with-models', action='store_true')
    parser.add_argument('--with-research', action='store_true')
    parser.add_argument('--with-history', default='', help='Complete comma-separated historical datasets, not a shortened window')
    parser.add_argument('--with-checkpoints', default='',
                        help='Comma-separated checkpoint tables whose recent private mirror files to mount')
    parser.add_argument('--with-ptw-engine', action='store_true',
                        help='Also mount engines/polytherm_weather; offered to the job only if its manifest exists')
    parser.add_argument('--history-only', action='store_true',
                        help='Mount only the --with-history datasets; set only the archive reader')
    args = parser.parse_args()
    try:
        result = prepare(args.private_root, os.environ.get('AD4_PRIVATE_ARCHIVE_TOKEN', ''),
                         include_training=args.with_training, include_models=args.with_models,
                         include_research=args.with_research,
                         history=args.with_history.split(',') if args.with_history else (),
                         history_only=args.history_only,
                         checkpoints=args.with_checkpoints.split(',') if args.with_checkpoints else (),
                         include_ptw_engine=args.with_ptw_engine)
        if args.github_env:
            if any('\n' in (result.get(k) or '') or '\r' in (result.get(k) or '')
                   for k in ('root', 'commit', 'ptw_engine')):
                raise ValueError('Invalid environment path')
            with open(os.environ['GITHUB_ENV'], 'a') as fh:
                if not result.get('history_only'):
                    fh.write('AD4_PRIVATE_CAPTURE_ROOT=' + result['root'] + '\nAD4_PRIVATE_CAPTURE_COMMIT=' + result['commit'] + '\n')
                if result['training']:
                    fh.write('AD4_PRIVATE_TRAINING_ROOT=' + result['root'] + '\nAD4_PRIVATE_TRAINING_COMMIT=' + result['commit'] + '\n')
                if result['history']:
                    fh.write('AD4_PRIVATE_ARCHIVE_READ_ROOT=' + result['root'] + '\nAD4_PRIVATE_ARCHIVE_READ_COMMIT=' + result['commit'] + '\n')
                if result.get('checkpoints'):
                    fh.write('AD4_PRIVATE_CHECKPOINT_ROOT=' + result['root'] + '\nAD4_PRIVATE_CHECKPOINT_COMMIT=' + result['commit'] + '\n')
                if result.get('ptw_engine'):
                    fh.write('AD4_PTW_ENGINE_ROOT=' + result['ptw_engine'] + '\n')
                for kind in ('models', 'research'):
                    if result[kind]:
                        name = 'MODEL' if kind == 'models' else 'RESEARCH'
                        fh.write('AD4_PRIVATE_' + name + '_ROOT=' + result['root'] + '\nAD4_PRIVATE_' + name + '_COMMIT=' + result['commit'] + '\n')
        # Internal object identifiers and row payloads stay out of public logs.
        summary = {'ok': True, 'files_verified': result['files'], 'rows_checked': result['rows']}
        if args.with_ptw_engine:
            summary['ptw_engine_mounted'] = bool(result.get('ptw_engine'))
        print(json.dumps(summary))
        return 0
    except (SnapshotError, reader.PrivateArchiveUnavailable, ValueError, KeyError, OSError, requests.RequestException, subprocess.SubprocessError):
        print(json.dumps({'ok': False, 'reason': 'Private capture preparation refused; no reader switch or retention change'}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
