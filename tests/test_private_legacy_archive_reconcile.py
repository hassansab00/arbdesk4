"""Missing committed archive assets are copied exactly and prior files stay intact."""
import gzip
import json

import pytest

import private_legacy_archive_reconcile as repair
import private_archive_read as reader
import private_archive_snapshot as archive
from test_private_training import world, git


def source_asset(source, name='forecasts-2026-11-15-to-2026-11-15.csv.gz', *, count=1):
    relative='data/archive/forecasts/'+name
    path=source/relative
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(gzip.compress(b'city_key,for_date,value\nsynthetic,2026-11-15,10.25\n',mtime=0))
    index=source/reader.INDEX
    index.parent.mkdir(parents=True,exist_ok=True)
    index.write_text(json.dumps(dict(datasets=dict(forecasts=dict(table='weather_forecasts',rows_archived=count,
        assets=[dict(asset=name,rows=count,gzip_bytes=path.stat().st_size)])))))
    git(source,'add','.')
    git(source,'commit','-qm','Synthetic source archive')
    return relative,git(source,'rev-parse','HEAD')


def test_missing_asset_is_exact_and_remote_reader_reuses_it_without_rewriting(world):
    source,root,remote,_=world
    relative,commit=source_asset(source)
    raw=(source/relative).read_bytes()
    result=repair.reconcile(root,'fixture-credential',commit,source=source)
    assert result['ok'] and result['files_imported']==1 and result['rows_imported']==1
    assert result['live_retirement_allowed'] is False
    assert result['remote_commit']==git(remote,'rev-parse','HEAD')
    assert (root/relative).read_bytes()==raw
    reader.verify_file(root/relative,root=root,commit=result['remote_commit'])
    first=git(root,'rev-parse','HEAD')
    again=repair.reconcile(root,'fixture-credential',commit,source=source)
    assert again['files_imported']==0 and git(root,'rev-parse','HEAD')==first
    assert (source/relative).read_bytes()==raw


def test_a_later_source_revision_keeps_both_complete_files_and_is_repeatable(world):
    source,root,remote,_=world
    relative,commit=source_asset(source)
    repair.reconcile(root,'fixture-credential',commit,source=source)
    prior=(root/relative).read_bytes()
    changed=gzip.compress(b'city_key,for_date,value\nsynthetic,2026-11-15,99\nsynthetic-two,2026-11-15,22\n',mtime=0)
    (source/relative).write_bytes(changed)
    index=json.loads((source/reader.INDEX).read_text())
    dataset=index['datasets']['forecasts']
    dataset['rows_archived']=2
    dataset['assets'][0].update(rows=2,gzip_bytes=len(changed))
    (source/reader.INDEX).write_text(json.dumps(index))
    git(source,'add','.');git(source,'commit','-qm','Synthetic later complete source')
    current=git(source,'rev-parse','HEAD')
    result=repair.reconcile(root,'fixture-credential',current,source=source)
    assert result['ok'] and result['files_imported']==1 and result['rows_imported']==2
    assert (root/relative).read_bytes()==prior
    dataset=json.loads((root/reader.INDEX).read_text())['datasets']['forecasts']
    assert len(dataset['assets'])==2 and dataset['rows_archived']==3
    revision=next(a for a in dataset['assets'] if a.get('source_asset'))
    assert revision['source_asset']==relative.split('/')[-1]
    assert (root/'data/archive/forecasts'/revision['asset']).read_bytes()==changed
    again=repair.reconcile(root,'fixture-credential',current,source=source)
    assert again['files_imported']==0
    assert (root/relative).read_bytes()==prior


def test_wrong_row_membership_never_advances_private_catalog_or_remote(world):
    source,root,remote,_=world
    relative,commit=source_asset(source,count=2)
    index=(root/reader.INDEX).read_bytes()
    head=git(remote,'rev-parse','HEAD')
    with pytest.raises(archive.SnapshotError,match='rows/bytes'):
        repair.reconcile(root,'fixture-credential',commit,source=source)
    assert (root/reader.INDEX).read_bytes()==index
    assert git(remote,'rev-parse','HEAD')==head


@pytest.mark.parametrize('bad',['main','../main','f'*39])
def test_exact_source_commit_is_required_before_any_copy(world,bad):
    source,root,remote,_=world
    with pytest.raises(archive.SnapshotError,match='exact'):
        repair.reconcile(root,'fixture-credential',bad,source=source)
