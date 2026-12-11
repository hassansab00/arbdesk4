"""Full retained legacy data packets, verified privately; no retirement action.

Before/after source manifests bind every column and row hash. Delta transfers
reuse prior exact bytes only; independent typed PostgreSQL restores every row.
This supplements projected history inputs, not a whole-project database dump.
"""
import argparse
import csv
import datetime as dt
from decimal import Decimal
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import zlib

from archive_files import publish_immutable
from archive_original_sides import verification_environment
from common import rpc, request_deadline
import private_archive_read as reader
import private_archive_snapshot as archive
import private_training as publisher
import mirror_to_repo as mirror

ROOT = 'data/recovery_tables'
CODE_ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT + '/index.json'
TABLES = {'day_max_prediction_entries','paper_orders','paper_accounts','paper_position_settlements',
          'paper_trades','bands','markets','resolution_verdicts'}
MIRROR_SNAPSHOTS = {'paper_accounts','paper_orders','paper_position_settlements','paper_trades'}
MIRROR_WINDOWS = TABLES - MIRROR_SNAPSHOTS
MAX_RAW = 96 * 1024 * 1024
MAX_COMPRESSED = 32 * 1024 * 1024


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def metadata(table):
    return {k:v for k,v in table.items() if k != 'records'}


def validate_manifest(doc):
    if (doc.get('schema') != 2 or doc.get('live_retirement_allowed') is not False
            or set(doc.get('tables',{})) != TABLES
            or dt.datetime.fromisoformat(doc['snapshot_at']).tzinfo is None):
        raise ValueError('Complete dated legacy recovery manifest required')
    for name,item in doc['tables'].items():
        if (item.get('table') != name or type(item.get('rows')) is not int or not 0 <= item['rows'] <= 200000
                or not re.fullmatch('[a-f0-9]{64}',str(item.get('source_sha256','')))
                or not isinstance(item.get('columns'),list) or not item['columns']
                or not isinstance(item.get('primary_key'),list) or not item['primary_key']
                or item.get('row_encoding')!='typed_jsonb_nulls_v1'):
            raise ValueError('Legacy recovery schema or membership is incomplete')


def verify_records(table):
    records = table['records']
    if len(records) != table['rows']:
        raise ValueError('Full recovery row count differs')
    prior, hashes = None, []
    columns = {c['name'] for c in table['columns']}
    for r in records:
        key,raw,digest = r['record_id'],r['payload'],r['sha256']
        value=json.loads(raw) if isinstance(raw,str) else None
        if (not isinstance(key,str) or not isinstance(raw,str) or sha(raw.encode()) != digest
                or prior is not None and prior.encode() >= key.encode() or not isinstance(value,dict)
                or set(value)!= {'row','jsonb_sql_nulls'} or set(value['row']) != columns):
            raise ValueError('Full recovery row bytes, columns or identity order differ')
        prior=key;hashes.append(digest)
    if sha('\n'.join(hashes).encode()) != table['source_sha256']:
        raise ValueError('Full recovery source fingerprint differs')


def read_packet(root,commit,item):
    relative=item['file']
    if (not re.fullmatch(ROOT+r'/packets/[a-f0-9]{64}\.json\.gz',relative)
            or relative != ROOT+'/packets/'+item['sha256']+'.json.gz'
            or type(item.get('bytes')) is not int or not 0 < item['bytes'] <= MAX_COMPRESSED
            or type(item.get('uncompressed_bytes')) is not int or not 0 < item['uncompressed_bytes'] <= MAX_RAW):
        raise ValueError('Bounded recovery packet descriptor required')
    path=archive.checked_path(root,relative)
    reader.verify_file(path,root=root,commit=commit)
    blob=path.read_bytes()
    if len(blob)!=item['bytes'] or sha(blob)!=item['sha256']:
        raise ValueError('Recovery packet differs from its committed receipt')
    decoder=zlib.decompressobj(16+zlib.MAX_WBITS)
    raw=decoder.decompress(blob,MAX_RAW+1)
    if (not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
            or len(raw)!=item['uncompressed_bytes'] or sha(raw)!=item['payload_sha256']):
        raise ValueError('Recovery packet decoded identity differs')
    table=json.loads(raw)
    verify_records(table)
    return table


def read(root,commit):
    root=Path(root).resolve()
    reader.verify_file(root/INDEX,root=root,commit=commit)
    index=json.loads((root/INDEX).read_text())
    if index.get('schema')!=1 or index.get('live_retirement_allowed') is not False:
        raise ValueError('Private legacy recovery index required')
    relative=index['snapshot']['file']
    if relative != ROOT+'/snapshots/'+index['snapshot']['sha256']+'.json':
        raise ValueError('Private legacy recovery snapshot path differs')
    target=archive.checked_path(root,relative)
    reader.verify_file(target,root=root,commit=commit)
    raw=target.read_bytes()
    if sha(raw)!=index['snapshot']['sha256']:
        raise ValueError('Private legacy recovery snapshot differs')
    doc=json.loads(raw)
    if doc.get('schema')!=1 or doc.get('live_retirement_allowed') is not False:
        raise ValueError('Private legacy recovery snapshot contract differs')
    validate_manifest(doc['source'])
    checked=dt.datetime.fromisoformat(doc['checked_at'])
    if checked.tzinfo is None or checked<dt.datetime.fromisoformat(doc['source']['snapshot_at']):
        raise ValueError('Legacy recovery check timestamp differs')
    if set(doc.get('packets',{})) != TABLES:
        raise ValueError('Complete legacy recovery packet membership required')
    tables={name:read_packet(root,commit,item) for name,item in doc['packets'].items()}
    if any(metadata(tables[name]) != item for name,item in doc['source']['tables'].items()):
        raise ValueError('Recovery packet does not match frozen source membership')
    return tables,doc


def verify_restore(tables):
    with tempfile.TemporaryDirectory(prefix='ad4-full-recovery-') as scratch:
        target=Path(scratch)/'tables.json'
        with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as stream:
            json.dump(dict(schema=2,tables=tables),stream,separators=(',',':'))
        result=subprocess.run(['node',str(CODE_ROOT/'tools/restore_legacy_tables.cjs'),str(target)],
            capture_output=True,env=verification_environment(),timeout=300)
        if result.returncode:
            raise ValueError('Independent full legacy typed restore refused')
        proof=json.loads(result.stdout)
        if proof.get('verified') is not True or proof.get('tables') != len(TABLES):
            raise ValueError('Independent full legacy typed restore incomplete')
        return proof


def _json_exact(value):
    if isinstance(value,Decimal):
        if not value.is_finite():raise ValueError('Non-finite recovery JSON number')
        return str(value)
    if isinstance(value,dict):
        return '{'+','.join(json.dumps(k)+':'+_json_exact(v) for k,v in value.items())+'}'
    if isinstance(value,list):return '['+','.join(_json_exact(v) for v in value)+']'
    return json.dumps(value,ensure_ascii=False)


def window_rows(tables, name, *, lower, upper, columns=None):
    """Select a mirror window from the same verified snapshot, including its joins."""
    spec = mirror.TABLES[name]
    table = tables[name]
    if (name not in MIRROR_WINDOWS or spec['kind'] not in ('append', 'closed')
            or table['table'] != name or table['primary_key'] != spec['pk']
            or spec.get('source') or spec.get('via') not in (None, 'markets')):
        raise ValueError('Unsupported verified mirror window')
    verify_records(table)
    fields = {col['name']: col['type'] for col in table['columns']}
    if columns is not None and not set(columns).issubset(fields):
        raise ValueError('Verified market definition columns are incomplete')

    append = spec['kind'] == 'append'
    if append and upper is None:
        raise ValueError('Verified append window requires a cutoff')
    parse = dt.datetime.fromisoformat if append else dt.date.fromisoformat
    start = parse(lower) if lower is not None else None
    end = parse(upper) if upper is not None else None
    if spec.get('via') == 'markets':
        markets = tables['markets']
        if markets['table'] != 'markets' or markets['primary_key'] != ['market_id']:
            raise ValueError('Verified parent markets are incomplete')
        verify_records(markets)
        market_dates = {row['market_id']: row['resolution_date']
                        for row in (json.loads(r['payload'])['row'] for r in markets['records'])}
    else:
        market_dates = None

    selected = []
    for record in table['records']:
        packet = json.loads(record['payload'], parse_float=Decimal)
        row = packet['row']
        value = (market_dates.get(row['market_id']) if market_dates is not None
                 else row[spec['time'] if append else spec['date']])
        if value is None:
            continue
        date = parse(value)
        if append:
            in_window = (start is None or date >= start) and date < end
        else:
            in_window = (start is None or date > start) and (end is None or date <= end)
        if not in_window:
            continue
        key = tuple(dt.datetime.fromisoformat(row[col]) if fields[col] == 'timestamp with time zone'
                    else row[col] for col in spec['pk'])
        nulls = set(packet['jsonb_sql_nulls'])
        values = {col: _json_exact(row[col]) if fields[col] == 'jsonb' and col not in nulls else row[col]
                  for col in (columns if columns is not None else fields)}
        selected.append((key, values))
    return [row for _, row in sorted(selected, key=lambda item: item[0])]


def mirror_window(name, tables, manifest, today):
    spec = mirror.TABLES[name]
    state = manifest['tables'].setdefault(name, dict(kind=spec['kind'], files=[]))
    if state['kind'] != spec['kind']:
        raise ValueError('Mirror window kind differs')
    window = mirror.window(spec, state, today)
    if window is None:
        return 0, 'up to date'
    _, lower, upper = window
    rows = window_rows(tables, name, lower=lower, upper=upper)
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec='microseconds')
    count, _ = mirror.publish_window(name, state, rows, lower, upper, now)
    return count, 'window reused from independently verified full recovery'


def mirror_snapshot(name,table,manifest,today):
    """Reuse a verified complete snapshot; never fetch the same raw table twice.

    JSONB cells retain exact numeric text, including nested decimals. Financial
    recovery still uses the typed packets, not generic CSV display projections.
    """
    spec=mirror.TABLES[name]
    if (name not in MIRROR_SNAPSHOTS or spec['kind']!='snapshot' or spec.get('where')
            or table['table']!=name or table['primary_key']!=spec['pk']):
        raise ValueError('Verified complete mirror snapshot scope required')
    verify_records(table)
    rows=[]
    for r in table['records']:
        packet=json.loads(r['payload'],parse_float=Decimal)
        rows.append((packet['row'],set(packet['jsonb_sql_nulls'])))
    rows.sort(key=lambda pair:tuple(pair[0][key] for key in spec['pk']))
    state=manifest['tables'].setdefault(name,dict(kind='snapshot',files=[]))
    if state['kind']!='snapshot':raise ValueError('Mirror snapshot kind differs')
    if not rows:return 0,'empty'
    text=io.StringIO(newline='')
    fields=[c['name'] for c in table['columns']]
    csv_writer=csv.DictWriter(text,fieldnames=fields,lineterminator='\n')
    csv_writer.writeheader()
    for row,nulls in rows:
        values={c['name']:(_json_exact(row[c['name']]) if c['type']=='jsonb' and c['name'] not in nulls else row[c['name']])
                for c in table['columns']}
        csv_writer.writerow(values)
    raw=text.getvalue();digest=sha(raw.encode())
    if digest==state.get('content_sha256'):return 0,'unchanged verified recovery snapshot'
    now=dt.datetime.now(dt.timezone.utc)
    filename=name+'-'+today.isoformat()+'.csv.gz'
    if (Path(mirror.MIRROR)/name/filename).exists():
        filename=name+'-'+today.isoformat()+'T'+now.strftime('%H%M%S%f')+'Z-'+digest+'.csv.gz'
    path,blob=mirror.write_file(name,filename,raw)
    mirror.read_back(path,len(rows))
    state['files'].append(dict(file=filename,rows=len(rows),sha256=sha(blob),
        exported_at=now.isoformat()))
    state['content_sha256']=digest
    return len(rows),'snapshot reused from independently verified full recovery'


def capture(root,token,*,call=rpc):
    with request_deadline(time.monotonic()+240):
        return _capture(root,token,call=call)


def _capture(root,token,*,call):
    root=Path(root).resolve()
    archive.validate_destination(root,reader.REPO,token)
    commit=archive.git(root,'rev-parse','HEAD')
    previous={};previous_doc=None
    if (root/INDEX).exists():
        previous,previous_doc=read(root,commit)
    before=call('legacy_recovery_manifest_v1')
    validate_manifest(before)
    tables={};downloaded=0;reused=set()
    for name in sorted(TABLES):
        cached_table=previous.get(name)
        if cached_table is not None and metadata(cached_table)==before['tables'][name]:
            tables[name]=cached_table
            reused.add(name)
            continue
        prior={r['record_id']:r for r in previous.get(name,{}).get('records',[])}
        current=call('legacy_recovery_table_v1',dict(p_table=name,p_known={k:r['sha256'] for k,r in prior.items()},p_payload=True))
        if metadata(current)!=before['tables'][name]:
            raise ValueError('Full recovery source changed during capture')
        for r in current['records']:
            if r.get('payload') is None:
                cached=prior.get(r['record_id'])
                if cached is None or cached['sha256']!=r['sha256']:
                    raise ValueError('Recovery delta has no exact cached source row')
                r['payload']=cached['payload']
            else:
                downloaded+=1
        verify_records(current)
        tables[name]=current
    after=call('legacy_recovery_manifest_v1')
    validate_manifest(after)
    if (before['tables']!=after['tables']
            or dt.datetime.fromisoformat(after['snapshot_at'])<dt.datetime.fromisoformat(before['snapshot_at'])):
        raise ValueError('Full recovery source changed before verification')
    proof=verify_restore(tables)
    packets={};staged=[]
    for name,table in tables.items():
        if name in reused:
            packets[name]=previous_doc['packets'][name]
            continue
        raw=json.dumps(table,sort_keys=True,separators=(',',':')).encode()
        if len(raw)>MAX_RAW:
            raise ValueError('Full recovery packet exceeds its decoded bound')
        blob=gzip.compress(raw,mtime=0)
        if len(blob)>MAX_COMPRESSED:
            raise ValueError('Full recovery packet exceeds its compressed bound')
        relative=ROOT+'/packets/'+sha(blob)+'.json.gz'
        packets[name]=dict(file=relative,sha256=sha(blob),bytes=len(blob),
                           uncompressed_bytes=len(raw),payload_sha256=sha(raw))
        staged.append((relative,blob))
    snapshot=dict(schema=1,source=before,checked_at=after['snapshot_at'],packets=packets,
        verification=proof,live_retirement_allowed=False,
        coverage='full retained rows and column types; independently restored data, not a whole-project schema dump')
    raw=(json.dumps(snapshot,sort_keys=True,separators=(',',':'))+'\n').encode()
    relative=ROOT+'/snapshots/'+sha(raw)+'.json'
    for path,blob in staged:
        publish_immutable(archive.checked_path(root,path),blob)
    publish_immutable(archive.checked_path(root,relative),raw)
    index=dict(schema=1,snapshot=dict(file=relative,sha256=sha(raw)),live_retirement_allowed=False)
    (root/INDEX).write_text(json.dumps(index,sort_keys=True)+'\n')
    paths=publisher.changed_paths(root,outputs=(ROOT,),seed_path=INDEX)
    publisher.publish(root,token,paths,stage='legacy-full-row-recovery',outputs=(ROOT,),seed_path=INDEX)
    final=archive.git(root,'rev-parse','HEAD')
    restored,_=read(root,final)
    if restored!=tables:
        raise ValueError('Committed full recovery packets differ from independently restored inputs')
    return dict(ok=True,remote_commit=final,tables=len(tables),rows=proof['rows'],
                downloaded_rows=downloaded,reused_complete_tables=len(reused),live_retirement_allowed=False)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-root',required=True)
    args=parser.parse_args(argv)
    try:
        result=capture(Path(args.private_root),os.environ.get('AD4_PRIVATE_ARCHIVE_TOKEN',''))
    except Exception:
        print(json.dumps(dict(ok=False,reason='Full retained legacy recovery refused; prior remote snapshot retained',
                              live_retirement_allowed=False)))
        return 1
    print(json.dumps(result,sort_keys=True))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
