"""Verified private model files; model recipes and registered identities stay intact.

The initial copy reads committed source blobs. Every later publication has an
exact path allowlist and a remote readback before another stage can use it.
No file is removed. Existing current-model database publication remains required.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from archive_files import publish_immutable
import private_archive_read as reader
import private_archive_snapshot as archive
import private_training as training

SEED = 'data/private_model_seed.json'
ROOTS = ('data/models/wxrd', 'data/eval/wxpredict/cycles',
         'data/eval/wxpredict/current_forecast', 'data/eval/wxpredict/city_calibration')
REQUIRED = ('data/models/wxrd/auto_registry.json', 'data/models/wxrd/current_registry.json',
            'data/models/wxrd/wxrd-v3_remaining.json')
ARTIFACTS = 'data/models/wxrd/artifacts'
PREFIX = 'archive-private://wxrd/'
CATALOG = 'data/models/wxrd/private-reader-assets.json'


def allowed(relative):
    return any(relative.startswith(p + '/') for p in ROOTS)


def changed_paths(root):
    return training.changed_paths(root, outputs=ROOTS, seed_path=SEED)


def publish(root, token, *, stage='models', exit_ok=True):
    root = Path(root).resolve()
    if stage != 'artifact':
        refresh_reader_catalog(root)
    return training.publish(root, token, changed_paths(root),
                            stage=stage, exit_ok=exit_ok, outputs=ROOTS, seed_path=SEED)


def artifact_path(sha):
    if not isinstance(sha, str) or not re.fullmatch('[a-f0-9]{64}', sha):
        raise ValueError('Invalid private model identity')
    return ARTIFACTS + '/' + sha + '.txt.gz'


def paths(root, commit, *, live=False):
    reader.verify_file(Path(root) / SEED, root=root, commit=commit)
    inventory = reader._inventory(str(Path(root).resolve()), commit)
    if live:
        reader.verify_file(Path(root) / CATALOG, root=root, commit=commit)
        doc = json.loads((Path(root) / CATALOG).read_text())
        selected = doc.get('files')
        if (doc.get('schema') != 1 or not isinstance(selected, list)
                or any(not isinstance(p, str) or not allowed(p) or p not in inventory for p in selected)):
            raise ValueError('Private live model catalog is invalid')
        selected = sorted(set(selected + [CATALOG]))
    else:
        selected = sorted(p for p in inventory if allowed(p))
    if not set(REQUIRED).issubset(selected):
        raise ValueError('Private model baseline is incomplete')
    return [SEED, *selected]


def refresh_reader_catalog(root, serving=None):
    """Live checkouts read active weights/evidence, not every retired model."""
    root = Path(root)
    old = json.loads((root / CATALOG).read_text()) if (root / CATALOG).exists() else {}
    serving = old.get('serving_artifacts', []) if serving is None else serving
    selected = set(REQUIRED)
    for name, pointer_name in ((REQUIRED[0], 'current'), (REQUIRED[1], 'candidate')):
        state = json.loads((root / name).read_text())
        pointer = state.get(pointer_name)
        if not pointer:
            continue
        relative = pointer['metadata']
        metadata = archive.checked_path(root, relative)
        if not allowed(relative):
            raise ValueError('Active model metadata escapes private storage')
        selected.add(relative)
        meta = json.loads(metadata.read_text())
        if meta.get('evaluation_report'):
            selected.add(meta['evaluation_report'])
        for item in meta.get('models') or [meta]:
            if item.get('asset_url'):
                selected.add(artifact_path(item.get('sha256') or item['model_sha256']))
    selected.update(artifact_path(sha) for sha in serving)
    for relative in selected:
        if not allowed(relative) or not archive.checked_path(root, relative).is_file():
            raise ValueError('Active private model reader file is unavailable')
    path = root / CATALOG
    raw = json.dumps(dict(schema=1, files=sorted(selected), serving_artifacts=sorted(set(serving))), sort_keys=True) + '\n'
    if not path.exists() or path.read_text() != raw:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(raw)


def seed(root, source=archive.SOURCE_ROOT):
    root, source = training.outside_source(root, source), Path(source).resolve()
    receipt = training.checked_inventory(root)
    if (root / SEED).exists():
        for path in paths(root, archive.git(root, 'rev-parse', 'HEAD')):
            reader.verify_file(root / path, root=root, commit=archive.git(root, 'rev-parse', 'HEAD'))
        return []
    if any((root / p).exists() for p in ROOTS):
        raise archive.SnapshotError('Unregistered private model files; refusing overwrite')
    if archive.git(source, 'remote', 'get-url', 'origin') not in {
            'https://github.com/hassansab00/arbdesk4', 'https://github.com/hassansab00/arbdesk4.git'}:
        raise archive.SnapshotError('Unexpected committed model source')
    blobs = {}
    for entry in archive.git(source, 'ls-tree', '-r', 'HEAD', '--', *ROOTS).splitlines():
        info, relative = entry.split('\t', 1)
        mode, kind, blob = info.split()
        if mode not in ('100644', '100755') or kind != 'blob' or not allowed(relative):
            raise archive.SnapshotError('Model seed requires regular committed files')
        blobs[relative] = blob
    if not set(REQUIRED).issubset(blobs):
        raise archive.SnapshotError('Committed model seed is incomplete')
    for relative, blob in blobs.items():
        proc = subprocess.run(['git', '-C', str(source), 'cat-file', 'blob', blob],
                              capture_output=True, timeout=180)
        if proc.returncode:
            raise archive.SnapshotError('Committed model blob unavailable')
        target = archive.checked_path(root, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as fh:
            fh.write(proc.stdout)
        training.training_receipt(target)
    (root / SEED).write_text(json.dumps(dict(schema=1, repo='hassansab00/arbdesk4',
        commit=archive.git(source, 'rev-parse', 'HEAD'), source_blobs=blobs), sort_keys=True) + '\n')
    return [*blobs, SEED]


def preserve_artifact(root, path, sha, validate):
    blob = Path(path).read_bytes()
    validate(blob, sha)
    target = archive.checked_path(root, artifact_path(sha))
    # Different gzip encodings can represent the same raw model. Keep the
    # first verified encoding rather than rewriting content-addressed weights.
    if target.exists():
        validate(target.read_bytes(), sha)
    else:
        publish_immutable(target, blob)
    return target


def read_artifact(root, commit, meta, validate, *, current=False):
    from wxpredict import private_artifacts, model_artifacts
    sha, url = meta['model_sha256'], meta['asset_url']
    if current:
        if url != private_artifacts.PREFIX + sha:
            raise ValueError('Current artifacts retain their database identity')
    elif url != PREFIX + sha:
        # Only legacy references already supported by the original reader can
        # resolve to a private copy; no arbitrary network location is accepted.
        import urllib.parse
        parsed = urllib.parse.urlparse(url)
        if (parsed.scheme != 'https' or parsed.netloc != 'github.com'
                or not parsed.path.startswith('/' + model_artifacts.REPO + '/releases/download/')):
            raise ValueError('Invalid private legacy artifact reference')
    target = archive.checked_path(root, artifact_path(sha))
    reader.verify_file(target, root=root, commit=commit)
    validate(target.read_bytes(), sha)
    return str(target)


def seed_artifacts(root, *, include_serving=False):
    """Copy exact existing weights; no metadata rewrites or model selection."""
    from wxpredict import model_artifacts, private_artifacts, common
    references = {}
    for path in (Path(root) / 'data/models/wxrd').rglob('*.json'):
        meta = json.loads(path.read_text())
        for item in meta.get('models') or [meta]:
            if item.get('asset_url'):
                sha = item.get('sha256') or item['model_sha256']
                references[(item['asset_url'], sha)] = dict(asset_url=item['asset_url'], model_sha256=sha)
    serving = None
    if include_serving:
        serving = []
        cities = sorted(common.cities())
        rows = common.ops().rpc('predictive_product_inputs', dict(p_cities=cities))
        for row in rows or []:
            release = row['release']
            if release['kind'] == 'current_forecast':
                meta = release['payload']['metadata']
                references[(meta['asset_url'], meta['model_sha256'])] = meta
                serving.append(meta['model_sha256'])
    for meta in references.values():
        current = meta['asset_url'].startswith(private_artifacts.PREFIX)
        mod = private_artifacts if current else model_artifacts
        target = Path(root) / artifact_path(meta['model_sha256'])
        if target.exists():
            (mod.validate if current else mod.validate_blob)(target.read_bytes(), meta['model_sha256'])
            continue
        path = mod.ensure(meta, force_remote=True)
        preserve_artifact(root, path, meta['model_sha256'], mod.validate if current else mod.validate_blob)
    refresh_reader_catalog(root, serving)
    return len(references)
