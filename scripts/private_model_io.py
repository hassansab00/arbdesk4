"""An explicit storage adapter around unchanged, hash-registered model code.

Only existing root/work arguments and file operations are bound here. Recipe
source files, acceptance gates, source hashes and database release checks are
unchanged. Use this context in isolated worker processes, never a shared server.
"""
from contextlib import contextmanager, ExitStack
import functools
import hashlib
import inspect
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

import private_archive_read as reader
import private_archive_snapshot as archive
import private_model_store as store


@contextmanager
def unavailable():
    """Refuse dynamic candidates while unrelated incumbent work continues."""
    from wxpredict import cycle_registry, current_registry, model_artifacts, private_artifacts
    def refuse(*args, **kwargs):
        raise reader.PrivateArchiveUnavailable('Verified private model storage is unavailable')
    with ExitStack() as stack:
        for module, names in ((cycle_registry, ('registry', 'selected', 'record', 'rollback')),
                              (current_registry, ('state', 'selected', 'record', 'load')),
                              (model_artifacts, ('ensure', 'publish')),
                              (private_artifacts, ('ensure', 'publish'))):
            for name in names:
                stack.enter_context(patch.object(module, name, refuse))
        yield


@contextmanager
def bind(root, commit, *, writer=False, token=None):
    from wxpredict import common, cycle_registry, current_registry, model_artifacts, private_artifacts
    root = Path(root).resolve()
    for relative in store.paths(root, commit, live=not writer):
        reader.verify_file(root / relative, root=root, commit=commit)
    source = Path(common.ROOT).resolve()
    written = {}
    current_commit = [commit]

    def mapped(path):
        path = Path(path).absolute()
        for base in (source, root):
            if path.is_relative_to(base):
                relative = path.relative_to(base).as_posix()
                if store.allowed(relative):
                    return archive.checked_path(root, relative)
        raise ValueError('Model state path is outside private model storage')

    def verify(path):
        path = mapped(path)
        if writer and str(path) in written:
            if hashlib.sha256(path.read_bytes()).hexdigest() != written[str(path)]:
                raise ValueError('Staged private model bytes changed outside the writer')
        else:
            inventory = reader._inventory(str(root), current_commit[0])
            relative = path.relative_to(root).as_posix()
            if not path.exists() and relative not in inventory:
                return path  # Existing registry code handles an absent optional pointer.
            reader.verify_file(path, root=root, commit=current_commit[0])
        return path

    original_read, original_write = cycle_registry.read, cycle_registry.write
    def read(path, default=None):
        return original_read(str(verify(path)), default)

    def write(path, value):
        if not writer:
            raise ValueError('Private model reader cannot write state')
        path = mapped(path)
        result = original_write(str(path), value)
        written[str(path)] = result
        return result

    def private_root(fn):
        signature = inspect.signature(fn)
        @functools.wraps(fn)
        def call(*args, **kwargs):
            bound = signature.bind(*args, **kwargs)
            requested = bound.arguments.get('root')
            if requested is not None and Path(requested).resolve() not in (source, root):
                raise ValueError('Model registry cannot switch to another root')
            bound.arguments['root'] = str(root)
            # selected() has a direct metadata open. Check its exact pointer
            # target before the original lineage/hash checks run.
            if fn is original_selected:
                pointer = cycle_registry.registry(root).get('current')
                if pointer:
                    verify(root / pointer['metadata'])
            elif fn is original_current_selected:
                pointer = current_registry.state(root).get('candidate')
                if pointer:
                    verify(root / pointer['metadata'])
            return fn(*bound.args, **bound.kwargs)
        return call

    original_selected = cycle_registry.selected
    original_current_selected = current_registry.selected
    original_current_ensure, original_current_publish = private_artifacts.ensure, private_artifacts.publish

    def legacy_ensure(meta, root=None, force_remote=False, budget_s=60):
        if not 0 < budget_s <= 60:
            raise ValueError('Invalid candidate download budget')
        return store.read_artifact(root=private_root_path, commit=current_commit[0], meta=meta,
                                   validate=model_artifacts.validate_blob)

    private_root_path = root
    def current_ensure(meta, root=None, force_remote=False, budget_s=10):
        if not 0 < budget_s <= 60:
            raise ValueError('Invalid current artifact budget')
        if writer and force_remote:
            # The unchanged publisher must still read its database artifact
            # back before any registration. Private Git is an additional copy.
            return original_current_ensure(meta, force_remote=True, budget_s=budget_s)
        return store.read_artifact(private_root_path, current_commit[0], meta, private_artifacts.validate, current=True)

    def preserve(path, sha, validate):
        if not writer or not token:
            raise ValueError('Only the private candidate writer may publish weights')
        store.preserve_artifact(root, path, sha, validate)
        store.publish(root, token, stage='artifact')
        current_commit[0] = archive.git(root, 'rev-parse', 'HEAD')
        for key in ('MODEL', 'TRAINING', 'CAPTURE', 'RESEARCH'):
            if os.environ.get('AD4_PRIVATE_' + key + '_ROOT') == str(root):
                os.environ['AD4_PRIVATE_' + key + '_COMMIT'] = current_commit[0]

    def legacy_publish(path, model_id, sha, *, validated=True):
        import re
        if not re.fullmatch(r'wxrd-auto-[0-9]{8}-[a-f0-9]{12}', model_id):
            raise ValueError('Invalid candidate artifact id')
        preserve(path, sha, model_artifacts.validate_blob)
        url = store.PREFIX + sha
        legacy_ensure(dict(asset_url=url, model_sha256=sha), force_remote=True)
        return url

    def current_publish(path, version, expected):
        if not writer or not token:
            raise ValueError('Private model reader cannot publish artifacts')
        url = original_current_publish(path, version, expected)
        preserve(path, expected, private_artifacts.validate)
        store.read_artifact(root, current_commit[0], dict(asset_url=url, model_sha256=expected),
                            private_artifacts.validate, current=True)
        return url

    with ExitStack() as stack:
        stack.enter_context(patch.object(cycle_registry, 'read', read))
        stack.enter_context(patch.object(cycle_registry, 'write', write))
        for mod, names in ((cycle_registry, ('registry', 'selected', 'record', 'rollback')),
                           (current_registry, ('state', 'report_path', 'selected', 'record'))):
            for name in names:
                stack.enter_context(patch.object(mod, name, private_root(getattr(mod, name))))
        stack.enter_context(patch.object(model_artifacts, 'ensure', legacy_ensure))
        stack.enter_context(patch.object(model_artifacts, 'publish', legacy_publish))
        stack.enter_context(patch.object(private_artifacts, 'ensure', current_ensure))
        stack.enter_context(patch.object(private_artifacts, 'publish', current_publish))
        if writer:
            from wxpredict import candidate_cycle, current_cycle, bootstrap_cycle, product_promotion
            for mod, names in ((bootstrap_cycle, ('register',)), (product_promotion, ('publish', 'finish_trial'))):
                for name in names:
                    stack.enter_context(patch.object(mod, name, private_root(getattr(mod, name))))
            # The baseline is copied byte-for-byte from committed source. Its
            # original model loader accepts an explicit metadata path.
            def incumbent():
                selected = cycle_registry.selected()
                if selected:
                    return selected
                path = verify(root / 'data/models/wxrd/wxrd-v3_remaining.json')
                return str(path), original_read(str(path))
            stack.enter_context(patch.object(candidate_cycle, 'incumbent', incumbent))
            for mod, name in ((candidate_cycle, 'fit_and_evaluate'), (current_cycle, 'fit_and_evaluate'),
                              (bootstrap_cycle, 'fit')):
                fn = getattr(mod, name)
                signature = inspect.signature(fn)
                def private_work(fn, signature, work_directory):
                    @functools.wraps(fn)
                    def run(*args, **kwargs):
                        bound = signature.bind(*args, **kwargs)
                        # Weight files outlive the fit call through publication.
                        bound.arguments['work'] = work_directory
                        return fn(*bound.args, **bound.kwargs)
                    return run
                # One worker owns this scratch directory through publication.
                work_directory = stack.enter_context(tempfile.TemporaryDirectory(prefix='ad4-model-work-', dir=root.parent))
                stack.enter_context(patch.object(mod, name, private_work(fn, signature, work_directory)))
        yield
