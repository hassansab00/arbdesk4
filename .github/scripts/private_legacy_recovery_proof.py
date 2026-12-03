"""Bounded runner acceptance; print counts/digests only, never private rows."""
import csv
from decimal import Decimal
import gzip
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
from urllib.parse import urlsplit

import common
import private_archive_incremental as writer
import private_archive_read as reader
import private_recovery_tables as recovery

stage='setup'
reads=[]
phase='first'
selected=sorted(recovery.MIRROR_SNAPSHOTS)


def observe(response,*args,**kwargs):
    path=urlsplit(response.url).path
    if '/rest/v1/' in path:
        name=path.rsplit('/',1)[-1]
        if name.startswith('legacy_recovery_') or name in selected:
            reads.append(dict(phase=phase,endpoint=name,status=response.status_code,decoded_body_bytes=len(response.content)))


def check_mirrors(root,commit,tables):
    reader.verify_file(root/writer.private.MIRROR,root=root,commit=commit)
    manifest=json.loads((root/writer.private.MIRROR).read_text())
    checked=0
    for name in selected:
        table=tables[name]
        if not table['rows']:continue
        packet=manifest['tables'][name]['files'][-1]
        path=root/'data/mirror'/name/packet['file']
        reader.verify_file(path,root=root,commit=commit)
        raw=gzip.decompress(path.read_bytes()).decode()
        prior=csv.field_size_limit()
        try:
            csv.field_size_limit(max(prior,len(raw)))
            rows=list(csv.DictReader(io.StringIO(raw)))
        finally:csv.field_size_limit(prior)
        assert len(rows)==table['rows'],'mirror_count_differs'
        expected={}
        for r in table['records']:
            item=json.loads(r['payload'],parse_float=Decimal)
            expected[tuple(str(item['row'][k]) for k in table['primary_key'])]=item
        seen=set()
        for row in rows:
            key=tuple(row[k] for k in table['primary_key'])
            assert key not in seen and key in expected,'mirror_identity_differs'
            seen.add(key)
            item=expected[key]
            for col in table['columns']:
                field,kind=col['name'],col['type']
                value=item['row'][field]
                cell=row[field]
                if kind=='jsonb' and field not in item['jsonb_sql_nulls']:
                    assert json.loads(cell,parse_float=Decimal)==value,'mirror_json_value_differs'
                elif value is None:assert cell=='','mirror_sql_null_differs'
                elif kind=='numeric' and not isinstance(value,str):assert Decimal(cell)==value,'mirror_numeric_differs'
                elif kind in ('integer','bigint','smallint'):assert int(cell)==value,'mirror_integer_differs'
                elif kind=='boolean':assert cell==str(value),'mirror_boolean_differs'
                else:assert cell==str(value),'mirror_text_differs'
            checked+=1
        assert len(seen)==len(expected),'mirror_membership_differs'
    return checked


try:
    common._session().hooks['response'].append(observe)
    root=Path(os.environ['RUNNER_TEMP'])/'ad4-full-legacy-proof'
    stage='first_preservation'
    assert writer.main(['--private-root',str(root),'--tables',','.join(selected),'--full-legacy-recovery'])==0,'first_preservation_refused'
    commit=writer.private.git(root,'rev-parse','HEAD')
    first,first_doc=recovery.read(root,commit)
    stage='first_mirror_equivalence'
    first_mirror_rows=check_mirrors(root,commit,first)
    phase='repeat'
    stage='repeat_recovery'
    repeated=recovery.capture(root,os.environ['AD4_PRIVATE_ARCHIVE_TOKEN'])
    assert repeated['ok'] and repeated['live_retirement_allowed'] is False
    current,current_doc=recovery.read(root,repeated['remote_commit'])
    unchanged=first_doc['source']['tables']==current_doc['source']['tables']
    if unchanged:
        assert repeated['downloaded_rows']==0 and repeated['reused_complete_tables']==8,'duplicate_transfer_for_unchanged_source'
        assert len([r for r in reads if r['phase']=='repeat'])==2,'unchanged_source_used_more_than_two_manifest_reads'
    stage='repeat_mirror_preservation'
    mirrored=writer.incremental(root,selected,os.environ['AD4_PRIVATE_ARCHIVE_TOKEN'],recovery_rows=current)
    assert mirrored['ok'] and mirrored['live_retirement_allowed'] is False
    commit=mirrored['remote_commit']
    stage='repeat_mirror_equivalence'
    repeat_mirror_rows=check_mirrors(root,commit,current)
    assert not [r for r in reads if r['endpoint'] in selected],'redundant_raw_mirror_table_fetch'
    stage='offline_restore'
    child_env={k:os.environ[k] for k in ('PATH','HOME','LANG','LC_ALL') if k in os.environ}
    child_env.update(PYTHONPATH='scripts',TZ='UTC',AD4_COLD_ROOT=str(root),AD4_COLD_COMMIT=commit)
    child=textwrap.dedent('''
        import json,os,requests
        from pathlib import Path
        import common
        def unavailable(*a,**k):raise AssertionError('offline_recovery_attempted_network')
        common.rpc=unavailable
        requests.sessions.Session.request=unavailable
        import private_recovery_tables as recovery
        tables,doc=recovery.read(Path(os.environ['AD4_COLD_ROOT']),os.environ['AD4_COLD_COMMIT'])
        result=recovery.verify_restore(tables)
        assert result['verified'] and result['tables']==8 and result['jsonb_sql_null_bitmap_verified']
        print(json.dumps(dict(cold_reader_verified=True,tables=result['tables'],rows=result['rows'],typed_differences=result['typed_bidirectional_differences'])))
    ''')
    subprocess.run([sys.executable,'-c',child],env=child_env,check=True,timeout=360)
    print(json.dumps(dict(verified=True,source_commit=writer.private.git(writer.private.SOURCE_ROOT,'rev-parse','HEAD'),
        private_commit=commit,tables=8,rows=sum(t['rows'] for t in current.values()),
        first_mirror_rows=first_mirror_rows,repeat_mirror_rows=repeat_mirror_rows,
        unchanged_source=unchanged,repeat_downloaded_rows=repeated['downloaded_rows'],reused_complete_tables=repeated['reused_complete_tables'],
        transport=reads,transport_scope='decoded HTTP response bodies, not monthly billable egress',
        redundant_raw_mirror_fetches=0,live_retirement_allowed=False)))
except Exception as error:
    response=getattr(error,'response',None)
    print(json.dumps(dict(verified=False,stage=stage,error_class=type(error).__name__,http_status=getattr(response,'status_code',None),
                         last_rpc=reads[-1] if reads else None)))
    raise SystemExit(1)
