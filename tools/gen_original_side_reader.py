"""Package unchanged canonical SQL for the Node-only historical reader."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = ['arbdesk_private.original_side_calculate', 'arbdesk_private.original_side_quote_usable',
         'arbdesk_private.original_side_owner_valid', 'arbdesk_private.original_side_projection',
         'public.read_original_side_call', 'public.read_original_side_history']


def build():
    sql = (ROOT / 'supabase/migrations/20261111214539_original_call_side_evidence.sql').read_text()
    functions = []
    for name in NAMES:
        marker = 'create or replace function ' + name + '('
        assert sql.count(marker) == 1
        start = sql.index(marker)
        end = sql.index('$$;', sql.index('as $$', start) + 5) + 3
        functions.append(sql[start:end])
    return dict(ddl=sql[:sql.index('-- This feature never feeds')], functions=functions,
                fingerprints=json.loads((ROOT / 'tests/fixtures/original_side_reader_contracts.json').read_text()))


if __name__ == '__main__':
    path = ROOT / 'web/lib/server/originalSideSql.json'
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(build(), indent=2) + '\n')
