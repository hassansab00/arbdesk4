"""Private cold evidence restores exactly and never silently retires live rows."""
import copy
import datetime as dt
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

import private_archive_incremental as writer
import private_original_sides as sides
import private_archive_read as reader
from test_private_archive_incremental import ready_private
from test_private_archive_snapshot import repos, git
import test_private_archive_snapshot as seed

STAMP = '2026-12-01T10:00:00+00:00'
OWNER = '11111111-1111-4111-8111-111111111111'
POLICY = '22222222-2222-4222-8222-222222222222'
ACCOUNT = '33333333-3333-4333-8333-333333333333'


class Source:
    def __init__(self):
        self.data = {name: [] for name in sides.ENTITIES}
        self.data['original_side_owners'] = [dict(owner_id=OWNER, created_at=STAMP)]
        self.data['original_side_policies'] = [dict(policy_id=POLICY, owner_id=OWNER, config={}, created_at=STAMP)]
        self.data['original_side_accounts'] = [dict(account_id=ACCOUNT, owner_id=OWNER, policy_id=POLICY,
            starting_cash=10.25, cash=10.25, reserved_cash=0, activated_at=STAMP)]
        self.data['original_side_ledger'] = [self.ledger(1, 10.25)]
        self.data['original_side_books'] = [dict(snapshot_id=f'synthetic-book-{i:03d}', depth_hash=f'depth-{i}',
            token_id=f'token-{i}', observed_at=STAMP, received_at=STAMP,
            payload=dict(levels=[dict(price='0.2200', size='1.250000')], optional=None)) for i in range(32)]
        self.downloaded = 0
        self.pages = 0
        self.bad_page = False
        self.bad_hash = False
        self.round = 0

    def ledger(self, key, amount):
        return dict(entry_id=key, account_id=ACCOUNT, event_key=f'synthetic-funding-{key}', event_type='funding',
                    call_id=None, order_id=None, settlement_id=None, cash_delta=amount, reserved_delta=0,
                    detail={}, recorded_at=STAMP)

    def __call__(self, name, args=None):
        if name == 'begin_original_side_archive':
            self.round += 1
            entities = []
            for table, pk in sides.ENTITIES.items():
                rows = sorted(self.data[table], key=lambda r:r[pk])
                key = 'mutable_snapshot' if table in sides.MUTABLE else 'immutable_ids'
                members = [json.dumps(r, sort_keys=True) if table in sides.MUTABLE else str(r[pk]) for r in rows]
                entities.append(dict(table=table, pk=pk, rows=len(rows), **{key:members}))
            raw = json.dumps(dict(schema_version='20261111214539', snapshot_at=f'2026-12-01T10:{self.round:02d}:00+00:00',
                                  entities=entities, sessions='excluded_ephemeral_owner_credentials_reissue_after_restore'))
            return dict(payload=raw, sha256='f'*64 if self.bad_hash else sides.sha(raw.encode()))
        assert name == 'read_original_side_archive_rows'
        self.pages += 1
        assert len(args['p_ids']) <= 25
        table, pk = args['p_table'], sides.ENTITIES[args['p_table']]
        rows = [json.dumps(r, sort_keys=True) for r in self.data[table] if str(r[pk]) in args['p_ids']]
        self.downloaded += len(rows)
        if self.bad_page and rows:
            rows.append(rows[0])
        return rows


def prepare(repos, monkeypatch):
    monkeypatch.setattr(seed, 'REPO', writer.DESTINATION)
    root, remote = ready_private(repos)
    source = Source()
    monkeypatch.setattr(sides, 'rpc', source)
    return root, remote, source


def run(root):
    return writer.incremental(root, [sides.DATASET], 'fixture-private-token', today=dt.date(2026,12,1))


def decoded(document):
    data = json.loads(document['payload'])
    return {p['table']: [json.loads(r) for r in p['rows']] for p in data['packets']}


def test_real_restore_incremental_reuse_mutable_versions_and_remote_cold_read(repos, monkeypatch, tmp_path):
    root, remote, source = prepare(repos, monkeypatch)
    result = run(root)
    assert result['ok'] and result['remote_commit'] == git(remote, 'rev-parse', 'main')
    assert not result['live_retirement_allowed']
    assert source.downloaded == 35
    original_rows = copy.deepcopy(source.data)
    assert decoded(sides.read(root, result['remote_commit'])) == original_rows
    before = {p: p.read_bytes() for p in (root / 'data/mirror' / sides.DATASET).iterdir()}
    repeated = run(root)
    assert repeated['ok'] and repeated['tables'][sides.DATASET]['rows_exported'] == 0
    assert source.downloaded == 35
    source.data['original_side_ledger'].append(source.ledger(2, 1.5))
    source.data['original_side_accounts'][0]['cash'] = 11.75
    source.data['original_side_books'].append(dict(source.data['original_side_books'][0], snapshot_id='synthetic-new'))
    result = run(root)
    assert result['ok'] and result['tables'][sides.DATASET]['rows_exported'] == 2
    document = sides.read(root, result['remote_commit'])
    assert decoded(document) == source.data
    for path, raw in before.items():
        assert path.read_bytes() == raw
    snapshot = json.loads((root / writer.private.MIRROR).read_text())['tables'][sides.DATASET]
    assert snapshot['live_retirement_allowed'] is False
    # The independent recovery path needs neither database nor writer credentials.
    def unavailable(*a, **k):pytest.fail('Cold reader attempted a database call')
    monkeypatch.setattr(sides, 'rpc', unavailable)
    credentials=('SUPABASE_URL','SUPABASE_SERVICE_KEY','SUPABASE_SERVICE_ROLE_KEY',
                 'AD4_PRIVATE_ARCHIVE_TOKEN','AD4_PRIVATE_ARCHIVE_READ_TOKEN','GH_TOKEN','GITHUB_TOKEN')
    for name in credentials:
        monkeypatch.setenv(name,'fixture-credential')
    actual_run=subprocess.run
    launches=[]
    def offline_run(command,**kwargs):
        assert command[0]=='node'
        assert 'PATH' in kwargs['env'] and not any(name in kwargs['env'] for name in credentials)
        launches.append(command[0])
        return actual_run(command,**kwargs)
    monkeypatch.setattr(subprocess,'run',offline_run)
    verified = sides.verify_restore(document, tmp_path / 'cold.json')
    assert verified['verified'] and verified['tables'] == 19 and verified['rows'] == 38
    assert verified['ledger_reads']['accounts']==1 and verified['ledger_reads']['entries']==2
    assert launches==['node'] and all(os.environ[name]=='fixture-credential' for name in credentials)
    assert (tmp_path / 'cold.json').stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):sides.verify_restore(document, tmp_path / 'cold.json')


@pytest.mark.parametrize('fault', ['bad_page', 'bad_hash', 'disappeared', 'unbalanced', 'unknown_field'])
def test_refused_source_never_selects_an_unverified_snapshot(repos, monkeypatch, fault):
    root, remote, source = prepare(repos, monkeypatch)
    assert run(root)['ok']
    before = json.loads((root / writer.private.MIRROR).read_text())['tables'][sides.DATASET]
    files = {p: p.read_bytes() for p in (root / 'data/mirror' / sides.DATASET).iterdir()}
    source.data['original_side_books'].append(dict(source.data['original_side_books'][0], snapshot_id='synthetic-new'))
    if fault == 'disappeared':source.data['original_side_books'].pop(0)
    elif fault == 'unbalanced':source.data['original_side_accounts'][0]['cash'] += 1
    elif fault == 'unknown_field':source.data['original_side_books'][-1]['unexpected'] = 'must not be lost'
    else:setattr(source, fault, True)
    result = run(root)
    assert result['ok'] is False and result['tables'][sides.DATASET]['ok'] is False
    assert json.loads((root / writer.private.MIRROR).read_text())['tables'][sides.DATASET] == before
    assert {p: p.read_bytes() for p in (root / 'data/mirror' / sides.DATASET).iterdir()} == files


def test_cold_reader_and_incremental_cache_refuse_tampered_bytes(repos, monkeypatch):
    root, remote, source = prepare(repos, monkeypatch)
    result = run(root)
    asset = next((root / 'data/mirror' / sides.DATASET).glob('*.gz'))
    asset.write_bytes(b'altered')
    with pytest.raises(reader.PrivateArchiveUnavailable):sides.read(root, result['remote_commit'])
    with pytest.raises(writer.private.SnapshotError, match='uncommitted'):
        run(root)


def test_recovery_namespace_is_private_and_existing_clocks_install_the_restore_runtime():
    assert sides.DATASET in writer.TABLES and sides.DATASET not in writer.mirror.TABLES
    root = Path(__file__).resolve().parents[1]
    for filename, job in [('archive_observations.yml', 'private_preservation'), ('private_archive_incremental.yml', 'preserve')]:
        workflow = yaml.safe_load((root / '.github/workflows' / filename).read_text())
        body = json.dumps(workflow['jobs'][job])
        assert 'supabase/migrations' in body and 'tests/database' in body
        assert 'setup-node@v4' in body and 'npm ci --prefix tests/database --ignore-scripts' in body
        assert workflow['jobs'][job]['concurrency']['group'] == 'ad4-private-archive-writer'
