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
BREAKDOWN_TIMEOUT_S = 20   # the step has 120 s; the receipt's RPC and log take at most 45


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
    print(json.dumps(report, sort_keys=True))
    if not report['capacity_ok']:
        print(f"::warning::Database is {report['db_mb']} MiB; capacity target is below "
              f"{report['target_mb']} MiB. Archive success does not establish headroom.")
    # Pressure is an open capacity finding, not a reason to stop archiving.
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
