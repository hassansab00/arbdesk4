"""Full-column private packets survive retries, source drift and offline restore."""
import copy
import csv
import datetime as dt
import gzip
import io
import json

import pytest
import yaml

import private_recovery_tables as recovery
import private_archive_incremental as writer
from test_private_archive_incremental import ready_private
from test_private_archive_snapshot import repos, git
import test_private_archive_snapshot as seed


class Source:
    def __init__(self):
        self.tables={}
        self.downloaded=0
        self.manifests=0
        self.change=False
        self.bad_hash=False
        self.calls=[]
        for name in recovery.TABLES:
            records=[]
            for key in ['a','b']:
                raw='{"row":{"id":"'+key+'","amount":9007199254740993.00000000001,"optional":null},"jsonb_sql_nulls":[]}'
                records.append(dict(record_id=recovery.sha(json.dumps([key]).encode()),sha256=recovery.sha(raw.encode()),payload=raw))
            records.sort(key=lambda r:r['record_id'])
            self.tables[name]=dict(table=name,columns=[dict(name='id',type='text',not_null=True),
                dict(name='amount',type='numeric',not_null=True),dict(name='optional',type='text',not_null=False)],
                primary_key=['id'],row_encoding='typed_jsonb_nulls_v1',records=records,rows=len(records),source_sha256=recovery.sha('\n'.join(r['sha256'] for r in records).encode()))

    def __call__(self,name,args=None):
        self.calls.append((name,args))
        if name=='legacy_recovery_manifest_v1':
            self.manifests+=1
            data={name:recovery.metadata(copy.deepcopy(table)) for name,table in self.tables.items()}
            if self.change and self.manifests%2==0:
                data['paper_orders']['source_sha256']='f'*64
            if self.bad_hash:data['paper_orders']['source_sha256']='f'*64
            return dict(schema=2,snapshot_at=f'2026-12-03T10:{self.manifests:02d}:00+00:00',
                        tables=data,live_retirement_allowed=False)
        assert name=='legacy_recovery_table_v1'
        table=copy.deepcopy(self.tables[args['p_table']])
        for row in table['records']:
            if args['p_known'].get(row['record_id'])==row['sha256']:
                row['payload']=None
            else:self.downloaded+=1
        if self.bad_hash and table['records']:
            table['source_sha256']='f'*64
            table['records'][0]['sha256']='e'*64
        return table


def prepare(repos,monkeypatch):
    monkeypatch.setattr(seed,'REPO',writer.DESTINATION)
    root,remote=ready_private(repos)
    return root,remote,Source()


def test_complete_rows_delta_reuse_and_offline_numeric_restore(repos,monkeypatch):
    root,remote,source=prepare(repos,monkeypatch)
    first=recovery.capture(root,'fixture-private-token',call=source)
    assert first['ok'] and first['tables']==8 and first['rows']==16 and first['downloaded_rows']==16
    assert not first['live_retirement_allowed']
    expected=copy.deepcopy(source.tables)
    tables,doc=recovery.read(root,first['remote_commit'])
    assert tables==expected
    assert recovery.verify_restore(tables)['typed_bidirectional_differences']==0
    old={str(p):p.read_bytes() for p in (root/recovery.ROOT/'packets').glob('*.gz')}
    count=len(source.calls)
    again=recovery.capture(root,'fixture-private-token',call=source)
    assert again['ok'] and again['downloaded_rows']==0 and source.downloaded==16
    assert again['reused_complete_tables']==8
    assert [name for name,args in source.calls[count:]]==['legacy_recovery_manifest_v1','legacy_recovery_manifest_v1']
    assert len(list((root/recovery.ROOT/'packets').glob('*.gz')))==8
    for path,raw in old.items():assert __import__('pathlib').Path(path).read_bytes()==raw
    assert again['remote_commit']==git(remote,'rev-parse','main')
    # Recovery packets never enter either generic application catalog.
    manifest=json.loads((root/writer.private.MIRROR).read_text())
    assert recovery.ROOT not in json.dumps(manifest)


@pytest.mark.parametrize('fault',['change','bad_hash','restore','bound'])
def test_failure_never_advances_the_committed_recovery_index(repos,monkeypatch,fault):
    root,remote,source=prepare(repos,monkeypatch)
    first=recovery.capture(root,'fixture-private-token',call=source)
    old=(root/recovery.INDEX).read_bytes()
    if fault in ('change','bad_hash'):setattr(source,fault,True)
    elif fault=='bound':monkeypatch.setattr(recovery,'MAX_RAW',1)
    else:monkeypatch.setattr(recovery,'verify_restore',lambda _:(_ for _ in ()).throw(ValueError('fixture restore refused')))
    with pytest.raises(ValueError):recovery.capture(root,'fixture-private-token',call=source)
    assert (root/recovery.INDEX).read_bytes()==old
    assert git(remote,'rev-parse','main')==first['remote_commit']


def test_tampered_private_bytes_are_not_reused(repos,monkeypatch):
    root,remote,source=prepare(repos,monkeypatch)
    result=recovery.capture(root,'fixture-private-token',call=source)
    packet=next((root/recovery.ROOT/'packets').glob('*.gz'))
    packet.write_bytes(b'changed')
    with pytest.raises(Exception):recovery.read(root,result['remote_commit'])


def test_changed_full_rows_preserve_both_original_and_new_versions(repos,monkeypatch):
    root,remote,source=prepare(repos,monkeypatch)
    first=recovery.capture(root,'fixture-private-token',call=source)
    original,doc=recovery.read(root,first['remote_commit'])
    asset=doc['packets']['paper_orders']['file']
    raw=(root/asset).read_bytes()
    table=source.tables['paper_orders']
    table['records'][0]['payload']=table['records'][0]['payload'].replace('9007199254740993.00000000001','17.230000000001')
    table['records'][0]['sha256']=recovery.sha(table['records'][0]['payload'].encode())
    table['source_sha256']=recovery.sha('\n'.join(r['sha256'] for r in table['records']).encode())
    second=recovery.capture(root,'fixture-private-token',call=source)
    assert second['downloaded_rows']==1
    current,_=recovery.read(root,second['remote_commit'])
    assert current==source.tables and original!=current
    assert (root/asset).read_bytes()==raw
    assert recovery.verify_restore(current)['verified']


def test_failed_push_does_not_claim_a_new_remote_recovery_snapshot(repos,monkeypatch):
    root,remote,source=prepare(repos,monkeypatch)
    first=recovery.capture(root,'fixture-private-token',call=source)
    original_git=recovery.archive.git
    def fail_push(path,*args,**kwargs):
        if args and args[0]=='push' and '--dry-run' not in args:
            raise recovery.archive.SnapshotError('fixture refused push')
        return original_git(path,*args,**kwargs)
    monkeypatch.setattr(recovery.archive,'git',fail_push)
    with pytest.raises(recovery.archive.SnapshotError,match='refused push'):
        recovery.capture(root,'fixture-private-token',call=source)
    assert git(remote,'rev-parse','main')==first['remote_commit']


def test_existing_serialized_nightly_job_runs_full_recovery_without_new_schedule():
    root=recovery.CODE_ROOT
    doc=yaml.safe_load((root/'.github/workflows/archive_observations.yml').read_text())
    job=doc['jobs']['private_preservation']
    steps=job['steps']
    producer=next(s for s in steps if 'scripts/private_archive_incremental.py' in s.get('run',''))
    assert '--full-legacy-recovery' in producer['run']
    assert job['concurrency']['group']=='ad4-private-archive-writer'
    assert set(doc.get('on',doc.get(True)))=={'workflow_dispatch'}


def test_verified_recovery_reuses_full_mirror_rows_without_redundant_fetches(repos,monkeypatch):
    root,remote,source=prepare(repos,monkeypatch)
    key='11111111-1111-4111-8111-111111111111'
    raw='{"row":{"account_id":"'+key+'","amount":9007199254740993.00000000001,"json_null":null,"sql_null":null},"jsonb_sql_nulls":["sql_null"]}'
    record=dict(record_id=recovery.sha(json.dumps([key]).encode()),payload=raw,sha256=recovery.sha(raw.encode()))
    table=dict(table='paper_accounts',row_encoding='typed_jsonb_nulls_v1',primary_key=['account_id'],rows=1,
        columns=[dict(name='account_id',type='uuid',not_null=True),dict(name='amount',type='numeric',not_null=True),
                 dict(name='json_null',type='jsonb',not_null=False),dict(name='sql_null',type='jsonb',not_null=False)],
        records=[record],source_sha256=recovery.sha(record['sha256'].encode()))
    assert recovery.verify_restore(dict(source.tables,paper_accounts=table))['jsonb_sql_null_bitmap_verified']
    def redundant(*a,**k):pytest.fail('Mirror fetched a table already verified in recovery')
    monkeypatch.setattr(writer.mirror,'read_rows',redundant)
    monkeypatch.setattr(writer.mirror,'exact_count',redundant)
    first=writer.incremental(root,['paper_accounts'],'fixture-private-token',today=dt.date(2026,12,3),recovery_rows={'paper_accounts':table})
    assert first['ok'] and first['tables']['paper_accounts']['rows_exported']==1
    path=next((root/'data/mirror/paper_accounts').glob('*.gz'))
    row=next(csv.DictReader(io.StringIO(gzip.decompress(path.read_bytes()).decode())))
    assert row['amount']=='9007199254740993.00000000001'
    assert row['json_null']=='null' and row['sql_null']==''
    again=writer.incremental(root,['paper_accounts'],'fixture-private-token',today=dt.date(2026,12,3),recovery_rows={'paper_accounts':table})
    assert again['ok'] and again['tables']['paper_accounts']['rows_exported']==0


def window_packet(name, types, rows):
    primary_key = writer.mirror.TABLES[name]['pk']
    records = []
    for row in rows:
        raw = json.dumps(dict(row=row, jsonb_sql_nulls=[]))
        key = json.dumps([row[col] for col in primary_key])
        records.append(dict(record_id=recovery.sha(key.encode()), payload=raw,
                            sha256=recovery.sha(raw.encode())))
    records.sort(key=lambda record: record['record_id'])
    return dict(table=name, primary_key=primary_key, rows=len(records), records=records,
                columns=[dict(name=col, type=kind) for col, kind in types.items()],
                source_sha256=recovery.sha('\n'.join(r['sha256'] for r in records).encode()))


def test_append_window_keeps_exact_utc_boundaries_and_refuses_bad_packets(repos, monkeypatch):
    root, _, _ = prepare(repos, monkeypatch)
    name = 'day_max_prediction_entries'
    rows = [dict(city_key=city, target_date='2026-12-02', created_at=stamp) for city, stamp in (
        ('earlier', '2026-12-01T23:59:59.999999+00:00'),
        ('included', '2026-12-02T02:00:00+02:00'),
        ('later', '2026-12-02T19:00:00-05:00'),
    )]
    packet = window_packet(name, dict(city_key='text', target_date='date',
                                     created_at='timestamp with time zone'), rows)
    lower = '2026-12-02T00:00:00+00:00'
    upper = '2026-12-03T00:00:00+00:00'
    assert recovery.window_rows({name: packet}, name, lower=lower, upper=upper) == [rows[1]]
    monkeypatch.setattr(writer.mirror, 'read_rows', lambda *a: pytest.fail('Unexpected live read'))
    monkeypatch.setattr(writer.mirror, 'exact_count', lambda *a: pytest.fail('Unexpected live count'))
    result = writer.incremental(root, [name], 'fixture-private-token', today=dt.date(2026, 12, 3),
                                recovery_rows={name: packet})
    assert result['ok'] and result['tables'][name]['rows_exported'] == 2
    before = json.loads((root / writer.private.MIRROR).read_text())['tables'][name]
    packet['records'][0]['sha256'] = '0' * 64
    result = writer.incremental(root, [name], 'fixture-private-token', today=dt.date(2026, 12, 4),
                                recovery_rows={name: packet})
    assert not result['ok']
    assert json.loads((root / writer.private.MIRROR).read_text())['tables'][name] == before


def test_closed_mirrors_and_recent_definitions_share_the_verified_market_join(repos, monkeypatch):
    import private_market_definitions as definitions

    root, _, _ = prepare(repos, monkeypatch)
    today = dt.date(2026, 12, 10)
    cutoff = today - dt.timedelta(days=writer.mirror.CLOSED_AFTER_DAYS)
    keys = ['closed', 'recent', 'undated', 'orphan']
    market_types = dict.fromkeys(definitions.COLUMNS['markets'], 'text')
    band_types = dict.fromkeys(definitions.COLUMNS['bands'], 'text')
    markets = [dict.fromkeys(market_types) | dict(market_id=key, resolution_date=date) for key, date in (
        ('closed', cutoff.isoformat()), ('recent', (cutoff + dt.timedelta(days=1)).isoformat()),
        ('undated', None),
    )]
    bands = [dict.fromkeys(band_types) | dict(band_id=f'band-{key}', market_id=key) for key in keys]
    packets = {'markets': window_packet('markets', market_types, markets),
               'bands': window_packet('bands', band_types, bands)}
    monkeypatch.setattr(writer.mirror, 'read_rows', lambda *a: pytest.fail('Unexpected live read'))
    monkeypatch.setattr(writer.mirror, 'exact_count', lambda *a: pytest.fail('Unexpected live count'))
    result = writer.incremental(root, ['markets', 'bands'], 'fixture-private-token', today=today,
                                recovery_rows=packets)
    assert result['ok']
    for table, pk, expected in [('markets', 'market_id', 'closed'), ('bands', 'band_id', 'band-closed')]:
        assert result['tables'][table]['rows_exported'] == 1
        state = json.loads((root/writer.private.MIRROR).read_text())['tables'][table]
        assert state['through'] == cutoff.isoformat()
        asset = root/'data/mirror'/table/state['files'][-1]['file']
        assert next(csv.DictReader(io.StringIO(gzip.decompress(asset.read_bytes()).decode())))[pk] == expected
    recent = definitions.paths(root, result['remote_commit'])
    for path, pk, expected in zip(recent[1:], ('market_id', 'band_id'), ('recent', 'band-recent')):
        rows = list(csv.DictReader(io.StringIO(gzip.decompress((root/path).read_bytes()).decode())))
        assert [row[pk] for row in rows] == [expected]
