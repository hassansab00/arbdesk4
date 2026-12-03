import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_app_packages_exact_original_postgres_declarations():
    spec = importlib.util.spec_from_file_location('original_reader_generator', ROOT / 'tools/gen_original_side_reader.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert json.loads((ROOT / 'web/lib/server/originalSideSql.json').read_text()) == module.build()


def test_embedded_engine_stays_out_of_browser_components():
    for path in (ROOT / 'web').rglob('*.tsx'):
        if 'node_modules' in path.parts or '.next' in path.parts or '.route-test' in path.parts:
            continue
        text = path.read_text()
        assert 'privateHistory' not in text
        assert 'originalSideEngine' not in text
        assert '@electric-sql/pglite' not in text
