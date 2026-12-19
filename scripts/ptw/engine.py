"""Load the private PolyTherm fitted-weather engine, only if it is the reviewed one.

The engine's source stays in the private archive (docs/polytherm-predictive.md:
the public repository must not hold PolyTherm engine source). ArbDesk4 names
the exact engine it accepts by the SHA-256 of its MANIFEST.json; the manifest
lists the SHA-256 of every file. A changed file, an extra module or another
manifest is refused, so a private edit cannot change forecasts unreviewed.
"""
import hashlib
import importlib
import json
import os
import pathlib
import sys

ENGINE_VERSION = 'polytherm-weather-v1.1-station-weights'
SOURCE_PIN = '296ee12e130a413f9b80a32375c24ab7de18cb59'
INTERFACE = 1
# SHA-256 of engines/polytherm_weather/MANIFEST.json in hassansab00/Arbdesk4-archive-001.
MANIFEST_SHA256 = '89a13908b85fffe1cd08dfc413dcd8741b51117e513ad4506b219d5f48e012c9'
ROOT_VARIABLE = 'AD4_PTW_ENGINE_ROOT'


class EngineUnavailable(RuntimeError):
    """The reviewed private engine is not mounted, or what is mounted is not it."""


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(root, manifest_sha256=None):
    root = pathlib.Path(root).resolve()
    manifest = root / 'MANIFEST.json'
    if not manifest.is_file():
        raise EngineUnavailable('Engine manifest is missing')
    expected = manifest_sha256 or MANIFEST_SHA256
    if _sha(manifest) != expected:
        raise EngineUnavailable('Engine manifest is not the reviewed one')
    meta = json.loads(manifest.read_text())
    if (meta.get('engine'), meta.get('interface'), meta.get('sourcePin')) != (ENGINE_VERSION, INTERFACE, SOURCE_PIN):
        raise EngineUnavailable('Engine version, interface or source pin differs')
    listed = meta.get('files') or {}
    package = root / 'ptw_engine'
    present = {f'ptw_engine/{p.name}' for p in package.iterdir() if p.is_file() and p.suffix in ('.py', '.json')}
    if present != set(listed):
        raise EngineUnavailable('Engine files differ from the manifest')
    for name, digest in listed.items():
        if _sha(root / name) != digest:
            raise EngineUnavailable(f'Engine file {name} differs from the manifest')
    return meta


def load(root=None, manifest_sha256=None):
    """Return the verified `ptw_engine` module."""
    root = root or os.environ.get(ROOT_VARIABLE)
    if not root:
        raise EngineUnavailable(f'{ROOT_VARIABLE} is not set')
    verify(root, manifest_sha256)
    root = str(pathlib.Path(root).resolve())
    stale = [k for k in sys.modules if k == 'ptw_engine' or k.startswith('ptw_engine.')]
    for k in stale:
        del sys.modules[k]
    sys.path.insert(0, root)
    try:
        module = importlib.import_module('ptw_engine')
    finally:
        sys.path.remove(root)
    if getattr(module, 'VERSION', None) != ENGINE_VERSION or getattr(module, 'INTERFACE', None) != INTERFACE:
        raise EngineUnavailable('Loaded engine does not declare the reviewed version')
    return module
