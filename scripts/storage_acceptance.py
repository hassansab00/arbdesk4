"""Measure capacity separately from a successful archive. Never changes data."""
import datetime as dt
import json
import math


def assess(receipt):
    if isinstance(receipt, list) and len(receipt) == 1:
        receipt = receipt[0]
    if not isinstance(receipt, dict):
        raise ValueError('storage pressure receipt is missing')
    values = {}
    for key in ('db_mb', 'tier_mb', 'high_water_pct', 'target_pct'):
        value = receipt.get(key)
        if isinstance(value, bool) or value is None:
            raise ValueError(f'invalid storage measurement: {key}')
        values[key] = float(value)
        if not math.isfinite(values[key]):
            raise ValueError(f'invalid storage measurement: {key}')
    size, tier = values['db_mb'], values['tier_mb']
    high, target = values['high_water_pct'], values['target_pct']
    if size < 0 or tier <= 0 or not 0 < target < high <= 100:
        raise ValueError('invalid storage budget or measurement')
    return dict(values, pct_of_tier=round(100 * size / tier, 1),
                headroom_mb=round(tier - size, 1),
                target_mb=round(tier * target / 100, 1),
                capacity_ok=size < tier * target / 100,
                measured_at=dt.datetime.now(dt.timezone.utc).isoformat(),
                policy='storage-headroom-acceptance-v1')


LARGEST = 40
# Every public table is read so the receipt can say how much of the database
# they hold: v_storage_report lists public tables only, so what is left of
# db_mb is other schemas (arbdesk_private), materialized views and the system
# catalogs. A read that returns BREAKDOWN_ROWS rows may be cut short, so it
# is refused rather than summed.
BREAKDOWN_ROWS = 1000
BREAKDOWN_VIEW = 'v_storage_report'  # read only (tools/gen_provenance.py maps a literal REST path as a write)
BREAKDOWN_TIMEOUT_S = 20   # the step has 120 s; the receipt's RPC and log take at most 45,
                           # and the three bounded reads below at most 20 each


def largest(rows, limit=LARGEST):
    """The biggest tables from v_storage_report, in MiB, largest first.

    The nightly receipt says how big the database is; this says where the size
    is, which is what any archive, compaction or move has to be planned from.
    A row that is not a measurement is refused rather than shown as zero.
    """
    out = []
    for row in rows or []:
        size, live = row.get('total_bytes'), row.get('approx_rows')
        if (not isinstance(row.get('table_name'), str) or isinstance(size, bool)
                or not isinstance(size, (int, float)) or not math.isfinite(size) or size < 0):
            raise ValueError('invalid table size row')
        entry = {'table': row['table_name'], 'mib': round(size / 1048576, 1),
                 'approx_rows': live if isinstance(live, int) and not isinstance(live, bool) else None}
        # dead_rows is what a rewrite of the table frees (20261215100000);
        # shown only where the view reports it, never guessed as zero.
        dead = row.get('dead_rows')
        if isinstance(dead, int) and not isinstance(dead, bool) and dead >= 0:
            entry['dead_rows'] = dead
        out.append(entry)
    out.sort(key=lambda r: (-r['mib'], r['table']))
    return out if limit is None else out[:limit]


def public_total(rows, db_mb):
    """How much of db_mb the public tables hold, and what is left outside them."""
    largest(rows, limit=None)                      # refuses a row that is not a size
    mib = round(sum(r['total_bytes'] for r in rows or []) / 1048576, 1)
    return {'public_tables': len(rows or []), 'public_tables_mib': mib,
            'outside_public_tables_mib': round(db_mb - mib, 1)}


def read_breakdown():
    """One bounded GET of v_storage_report: no retries, no 90-second read."""
    import common
    response = common._get(f"{common._cfg()['url']}/rest/v1/{BREAKDOWN_VIEW}",
                           headers=common._headers(), timeout=BREAKDOWN_TIMEOUT_S,
                           # '*': dead_rows is read where the view has it
                           params={'select': '*',
                                   'order': 'total_bytes.desc', 'limit': str(BREAKDOWN_ROWS)})
    response.raise_for_status()
    return response.json()


OUTSIDE_VIEW = 'v_storage_outside_public'  # read only
OUTSIDE_LARGEST = 15


def read_outside():
    """The largest relations outside the public tables, in MiB, largest first.

    One bounded GET, like the breakdown. It names what outside_public_tables_mib
    is made of: materialized views, private schemas, pg_cron's and pg_net's
    tables and the catalogs.
    """
    import common
    response = common._get(f"{common._cfg()['url']}/rest/v1/{OUTSIDE_VIEW}",
                           headers=common._headers(), timeout=BREAKDOWN_TIMEOUT_S,
                           params={'select': 'schema_name,relation_name,kind,total_bytes',
                                   'order': 'total_bytes.desc', 'limit': str(OUTSIDE_LARGEST)})
    response.raise_for_status()
    out = []
    for row in response.json():
        size = row.get('total_bytes')
        if (isinstance(size, bool) or not isinstance(size, (int, float))
                or not math.isfinite(size) or size < 0):
            raise ValueError('invalid relation size row')
        out.append({'relation': f"{row.get('schema_name')}.{row.get('relation_name')}",
                    'kind': row.get('kind'), 'mib': round(size / 1048576, 1)})
    return out


INDEX_VIEW = 'v_storage_indexes'  # read only
INDEX_ROWS = 1000
INDEX_LARGEST = 40


def index_space(rows):
    """Where the index space is, in MiB: the total, the part no scan has used
    since the statistics were last reset and that backs no constraint, and the
    largest indexes with their scan counts. It names candidates; it drops
    nothing, and a count of 0 is only since the last statistics reset."""
    total = unused = 0
    largest = []
    for row in rows or []:
        size, scans = row.get('index_bytes'), row.get('scans')
        for value in (size, scans):
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or value < 0):
                raise ValueError('invalid index size row')
        total += size
        if scans == 0 and not row.get('backs_constraint') and not row.get('is_unique'):
            unused += size
        if len(largest) < INDEX_LARGEST:
            largest.append({'index': f"{row.get('schema_name')}.{row.get('index_name')}",
                            'table': row.get('table_name'), 'mib': round(size / 1048576, 1),
                            'scans': scans, 'unique': bool(row.get('is_unique')),
                            'constraint': bool(row.get('backs_constraint'))})
    return {'indexes': len(rows or []), 'index_mib': round(total / 1048576, 1),
            'unscanned_plain_index_mib': round(unused / 1048576, 1),
            'largest_indexes': largest}


def read_index_space():
    """One bounded GET of every index, largest first, like the breakdown."""
    import common
    response = common._get(f"{common._cfg()['url']}/rest/v1/{INDEX_VIEW}",
                           headers=common._headers(), timeout=BREAKDOWN_TIMEOUT_S,
                           params={'select': '*', 'order': 'index_bytes.desc',
                                   'limit': str(INDEX_ROWS)})
    response.raise_for_status()
    rows = response.json()
    if len(rows) >= INDEX_ROWS:
        raise ValueError(f'{len(rows)} indexes: the total would be cut short')
    return index_space(rows)


# The stored rows, not the view: since 24 Dec a non-served report stores only
# what differs from its served report and the view puts the rest back
# (sql/ad4_city_validation_trim.sql), so the view would weigh what the table
# no longer stores. Read only; anon, authenticated and service_role may read it.
REPORT_WEIGHT_TABLE = 'derived_city_prediction_validation'
REPORT_WEIGHT_CHECKPOINT = 'noon'   # one checkpoint of eight: 48 cities x 3 scopes
REPORT_WEIGHT_ROWS = 400
REPORT_WEIGHT_KEYS = 12


def report_weight(rows, checkpoint=REPORT_WEIGHT_CHECKPOINT):
    """What fills the city validation reports, for one checkpoint, in KiB.

    derived_city_prediction_validation is rebuilt every night, so it is trimmed
    rather than archived; a trim has to be planned from which parts of the
    report are big. Sizes are compact JSON text before Postgres compresses it,
    so they say which parts are big, not exactly what the table stores. The
    rows are the stored ones, so a non-served report's parts that its served
    report holds for it (named in _shared_with_served) weigh nothing here.
    """
    by_key, by_scope, total = {}, {}, 0
    for row in rows or []:
        report, scope = row.get('report'), row.get('scope')
        if not isinstance(report, dict) or not isinstance(scope, str):
            raise ValueError('invalid city validation report row')
        for key, value in report.items():
            size = len(json.dumps(value, separators=(',', ':'), ensure_ascii=False,
                                  allow_nan=False).encode('utf-8'))
            by_key[key] = by_key.get(key, 0) + size
            by_scope[scope] = by_scope.get(scope, 0) + size
            total += size
    largest_keys = sorted(by_key.items(), key=lambda kv: (-kv[1], kv[0]))[:REPORT_WEIGHT_KEYS]
    return {'checkpoint': checkpoint, 'rows': len(rows or []),
            'json_kib': round(total / 1024, 1),
            'by_scope_kib': {k: round(v / 1024, 1) for k, v in sorted(by_scope.items())},
            'largest_keys_kib': [{'key': k, 'kib': round(v / 1024, 1),
                                  'share_pct': round(100 * v / total, 1) if total else None}
                                 for k, v in largest_keys]}


def read_report_weight():
    """One bounded GET of one checkpoint's reports, like the breakdown."""
    import common
    response = common._get(f"{common._cfg()['url']}/rest/v1/{REPORT_WEIGHT_TABLE}",
                           headers=common._headers(), timeout=BREAKDOWN_TIMEOUT_S,
                           params={'select': 'scope,report',
                                   'checkpoint': f'eq.{REPORT_WEIGHT_CHECKPOINT}',
                                   'limit': str(REPORT_WEIGHT_ROWS)})
    response.raise_for_status()
    rows = response.json()
    if len(rows) >= REPORT_WEIGHT_ROWS:
        raise ValueError(f'{len(rows)} reports: the weight would be cut short')
    return report_weight(rows)


def main():
    from common import rpc, log_run
    try:
        report = assess(rpc('storage_pressure', timeout=15))
    except Exception as exc:
        log_run('storage_acceptance', 'error', 0,
                {'error': f'{type(exc).__name__}: {exc}'[:300], 'capacity_ok': None})
        raise
    log_run('storage_acceptance', 'ok' if report['capacity_ok'] else 'attention', 0, dict(report))
    # Where the size is, printed after the verdict is logged. Best effort, one
    # request bounded to BREAKDOWN_TIMEOUT_S (the step has two minutes): an
    # unreadable breakdown never changes or outlasts the capacity receipt, and
    # it is said rather than left out silently.
    try:
        rows = read_breakdown()
        if len(rows) >= BREAKDOWN_ROWS:
            raise ValueError(f'{len(rows)} tables: the public total would be cut short')
        report['largest_tables'] = largest(rows)
        report.update(public_total(rows, report['db_mb']))
    except Exception as exc:
        report['largest_tables'] = None
        report['largest_tables_error'] = f'{type(exc).__name__}: {exc}'[:200]
    try:
        report['largest_outside_public'] = read_outside()
    except Exception as exc:
        report['largest_outside_public'] = None
        report['largest_outside_public_error'] = f'{type(exc).__name__}: {exc}'[:200]
    try:
        report['index_space'] = read_index_space()
    except Exception as exc:
        report['index_space'] = None
        report['index_space_error'] = f'{type(exc).__name__}: {exc}'[:200]
    try:
        report['city_validation_report_weight'] = read_report_weight()
    except Exception as exc:
        report['city_validation_report_weight'] = None
        report['city_validation_report_weight_error'] = f'{type(exc).__name__}: {exc}'[:200]
    print(json.dumps(report, sort_keys=True))
    if not report['capacity_ok']:
        print(f"::warning::Database is {report['db_mb']} MiB; capacity target is below "
              f"{report['target_mb']} MiB. Archive success does not establish headroom.")
    # Pressure is an open capacity finding, not a reason to stop archiving.
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
