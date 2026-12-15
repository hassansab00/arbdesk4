"""Private cold evidence restores exactly and never silently retires live rows."""
import copy
import datetime as dt
import json
import os
import subprocess
import gzip
import hashlib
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
        self.history_fault = None
        self.preserved = {}
        self.registration_failure = False

    def ledger(self, key, amount):
        return dict(entry_id=key, account_id=ACCOUNT, event_key=f'synthetic-funding-{key}', event_type='funding',
                    call_id=None, order_id=None, settlement_id=None, cash_delta=amount, reserved_delta=0,
                    detail={}, recorded_at=STAMP)

    def __call__(self, name, args=None):
        if name == 'register_original_side_preservation_v1':
            if self.registration_failure:
                raise TimeoutError('fixture registration failure')
            assert args['p_proof']['entity'] == sides.CONTINUITY_ENTITY
            for record in args['p_rows']:
                self.preserved[record['record_id']] = record['source_sha256']
            return dict(verified_rows=len(args['p_rows']),live_retirement_allowed=False)
        if name in ('begin_original_side_history_archive', 'begin_original_side_continuity_archive_v1'):
            original = self('begin_original_side_archive')
            hashes = json.loads((sides.original.ROOT / 'tests/fixtures/original_side_reader_contracts.json').read_text())
            tables = ['day_max_prediction_entries', 'paper_orders', 'paper_accounts',
                      'paper_position_settlements', 'paper_trades', 'v_venue_market_resolution', 'bands']
            data = dict(schema=2, snapshot_at=json.loads(original['payload'])['snapshot_at'],
                source_functions=hashes, dependencies={table:dict(count=0,rows=[]) for table in tables},
                owners=sorted({r['owner_id'] for r in self.data['original_side_owners'] + self.data['original_side_accounts']}),
                capacity=dict(bytes=0,limit_bytes=67108864,capture_allowed=True,cold_tier_ready=False,temporary_bridge=True),
                live_retirement_allowed=False,coverage='fixture read dependencies, not whole-table backups')
            if self.history_fault == 'source_hash':data['source_functions'][next(iter(hashes))]='0'*64
            if self.history_fault == 'missing_table':data['dependencies'].pop('bands')
            if self.history_fault == 'unknown_field':data['dependencies']['bands']=dict(count=1,rows=[json.dumps(dict(
                band_id='77777777-7777-4777-8777-777777777777',band_label='synthetic',unexpected='must not disappear'))])
            if self.history_fault == 'snapshot':data['snapshot_at']=STAMP
            if self.history_fault == 'owners':data['owners']=[]
            if self.history_fault == 'capacity':data['capacity']=None
            body = json.dumps(data)
            result = dict(original=original, history=dict(payload=body,sha256=sides.sha(body.encode())))
            if self.history_fault == 'no_history':result.pop('history')
            return result
        if name == 'begin_original_side_archive':
            self.round += 1
            entities = []
            for table, pk in sides.ENTITIES.items():
                rows = sorted(self.data[table], key=lambda r:r[pk])
                key = 'mutable_snapshot' if table in sides.MUTABLE else 'immutable_ids'
                members = [json.dumps(r, sort_keys=True) if table in sides.MUTABLE else str(r[pk]) for r in rows]
                entity = dict(table=table, pk=pk, rows=len(rows), **{key:members})
                if table not in sides.MUTABLE:
                    hashes = {str(r[pk]):sides.sha(json.dumps(r,sort_keys=True).encode()) for r in rows}
                    if table == sides.CONTINUITY_ENTITY:
                        hashes = dict(self.preserved, **hashes)
                        entity['preserved_ids'] = sorted(self.preserved)
                    entity.update(immutable_ids=list(hashes),immutable_sha256=hashes,rows=len(hashes))
                entities.append(entity)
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


def evaluation_fixture(source):
    call = '44444444-4444-4444-8444-444444444444'
    quote = '55555555-5555-4555-8555-555555555555'
    key = '66666666-6666-4666-8666-666666666666'
    source.data['original_side_calls'] = [dict(call_id=call,city_key='fixture',target_date='2026-12-01',
        checkpoint='d1_eve',source_kind='prediction_checkpoints',frozen_at=STAMP,source={},
        identity={},eligibility='unverified',cutoff_at=STAMP,registered_at=STAMP)]
    source.data['original_side_quotes'] = [dict(attempt_id=quote,call_id=call,side='YES',quote_kind='missing',
        status='blocked',reason='fixture_missing',requested_at=STAMP,received_at=STAMP,receipt={},snapshot_id=None)]
    source.data[sides.CONTINUITY_ENTITY] = [dict(evaluation_id=key,quote_id=quote,
        calculation_version='fixture',stake=10,result={},created_at=STAMP)]
    return key


def test_committed_leaf_receipts_allow_replay_without_missing_live_duplicates(repos, monkeypatch, tmp_path):
    root, remote, source = prepare(repos, monkeypatch)
    key = evaluation_fixture(source)
    first = run(root)
    assert first['ok'] and first['original_side_preservation']['verified_rows'] == 1
    assert source.preserved[key] == sides.sha(json.dumps(source.data[sides.CONTINUITY_ENTITY][0],sort_keys=True).encode())
    expected = copy.deepcopy(source.data)
    source.data[sides.CONTINUITY_ENTITY] = []
    repeated = run(root)
    assert repeated['ok'] and repeated['original_side_preservation']['verified_rows'] == 0
    document = sides.read(root, repeated['remote_commit'])
    assert decoded(document) == expected
    assert sides.verify_restore(document, tmp_path/'leaf.json')['verified']
    assert not repeated['live_retirement_allowed']


def test_registration_failure_retains_the_remote_copy_and_retries_idempotently(repos, monkeypatch):
    root, remote, source = prepare(repos, monkeypatch)
    evaluation_fixture(source)
    source.registration_failure = True
    failed = run(root)
    assert not failed['ok'] and failed['tables'][sides.DATASET]['ok']
    assert failed['remote_commit'] == git(remote,'rev-parse','main')
    assert not failed['original_side_preservation']['ok']
    assert decoded(sides.read(root,failed['remote_commit'])) == source.data
    source.registration_failure = False
    retry = run(root)
    assert retry['ok'] and retry['original_side_preservation']['verified_rows'] == 1


def test_registration_does_not_run_before_the_remote_commit_matches(repos, monkeypatch):
    root, remote, source = prepare(repos, monkeypatch)
    evaluation_fixture(source)
    original_git = writer.private.git
    def fail_push(path,*args,**kwargs):
        if args and args[0] == 'push' and '--dry-run' not in args:
            raise writer.private.SnapshotError('fixture refused push')
        return original_git(path,*args,**kwargs)
    monkeypatch.setattr(writer.private,'git',fail_push)
    with pytest.raises(writer.private.SnapshotError,match='refused push'):
        run(root)
    assert not source.preserved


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
    compact = sides.read_history(root, result['remote_commit'])
    assert json.loads(compact['payload']) == json.loads(document['payload'])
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
    assert verified['history_reads']['verified'] and verified['history_reads']['dependency_tables']==7
    compact_result = sides.verify_restore(compact, tmp_path / 'history-inputs.json')
    assert compact_result['history_reads'] == verified['history_reads']
    assert launches==['node','node'] and all(os.environ[name]=='fixture-credential' for name in credentials)
    assert (tmp_path / 'cold.json').stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):sides.verify_restore(document, tmp_path / 'cold.json')


@pytest.mark.parametrize('fault', ['bad_page', 'bad_hash', 'disappeared', 'unbalanced', 'unknown_field', 'changed_immutable'])
def test_refused_source_never_selects_an_unverified_snapshot(repos, monkeypatch, fault):
    root, remote, source = prepare(repos, monkeypatch)
    assert run(root)['ok']
    before = json.loads((root / writer.private.MIRROR).read_text())['tables'][sides.DATASET]
    files = {p: p.read_bytes() for p in (root / 'data/mirror' / sides.DATASET).iterdir()}
    source.data['original_side_books'].append(dict(source.data['original_side_books'][0], snapshot_id='synthetic-new'))
    if fault == 'disappeared':source.data['original_side_books'].pop(0)
    elif fault == 'unbalanced':source.data['original_side_accounts'][0]['cash'] += 1
    elif fault == 'unknown_field':source.data['original_side_books'][-1]['unexpected'] = 'must not be lost'
    elif fault == 'changed_immutable':source.data['original_side_books'][0]['payload']['levels'][0]['price'] = '0.3300'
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


def test_canonical_account_assets_preserve_precision_membership_and_private_receipts(repos, monkeypatch):
    root, remote, source = prepare(repos, monkeypatch)
    actual_export = sides.original.export
    def checked_export(*args, **kwargs):
        try:
            return actual_export(*args, **kwargs)
        except subprocess.CalledProcessError as error:
            pytest.fail(error.stderr.decode())
    monkeypatch.setattr(sides.original, 'export', checked_export)
    # Fixture-only zero-net micro amounts, multiple pages, and bigint IDs
    # above JavaScript's safe integer range; original cash stays 10.25.
    for n in range(202):
        source.data['original_side_ledger'].append(source.ledger(9007199254740993 + n,
            0.000001 if n % 2 else -0.000001))
    source.data['original_side_ledger'] += [source.ledger(9223372036854775806, 0.000001),
                                          source.ledger(9223372036854775807, -0.000001)]
    second = '44444444-4444-4444-8444-444444444444'
    other = '55555555-5555-4555-8555-555555555555'
    policy = '66666666-6666-4666-8666-666666666666'
    source.data['original_side_owners'].append(dict(owner_id=other, created_at=STAMP))
    source.data['original_side_policies'].append(dict(policy_id=policy, owner_id=other, config={}, created_at=STAMP))
    source.data['original_side_accounts'].append(dict(source.data['original_side_accounts'][0],
        account_id=second, owner_id=other, policy_id=policy))
    source.data['original_side_ledger'].append(dict(source.ledger(2, 10.25), account_id=second))
    result = run(root)
    assert result['ok']
    state = json.loads((root / writer.private.MIRROR).read_text())['tables'][sides.DATASET]
    pointer = state['ledger']
    index_path = root / pointer['file']
    reader.verify_file(index_path, root=root, commit=result['remote_commit'])
    index = json.loads(index_path.read_text())
    assert sides.sha(index_path.read_bytes()) == pointer['sha256']
    assert index['reader_sha256'] == sides.LEDGER_READER
    assert index['snapshot_at'] == state['through'] and not index['live_retirement_allowed']
    counts = {}
    for account in index['accounts']:
        entries = []
        for page in account['pages']:
            path = root / page['file']
            reader.verify_file(path, root=root, commit=result['remote_commit'])
            assert sides.sha(path.read_bytes()) == page['sha256']
            packet = json.loads(gzip.decompress(path.read_bytes()))
            assert packet['owner_id'] == account['owner_id'] and packet['account_id'] == account['account_id']
            assert packet['reader_sha256'] == sides.LEDGER_READER
            assert set(packet) == {'schema', 'owner_id', 'account_id', 'reader_sha256', 'entries'}
            assert len(packet['entries']) == page['rows']
            entries.extend(packet['entries'])
        counts[account['account_id']] = len(entries)
        assert len(entries) == account['entries']
        assert [e['entry_id'] for e in entries] == sorted(
            [str(e['entry_id']) for e in source.data['original_side_ledger'] if e['account_id'] == account['account_id']],
            key=int, reverse=True)
        if account['account_id'] == ACCOUNT:
            assert len(account['pages']) == 3
            assert entries[0]['entry_id'] == '9223372036854775807'
            assert entries[0]['cash_delta'] == '-0.000001'
    assert counts == {ACCOUNT:205, second:1}
    # These are owner-scoped read assets, not generic raw mirror previews.
    assert 'original_side_evidence' not in writer.mirror.TABLES


def test_pinned_web_ledger_reader_matches_the_actual_canonical_sql():
    root = Path(__file__).resolve().parents[1]
    sql = (root / 'supabase/migrations/20261111214539_original_call_side_evidence.sql').read_text()
    start = sql.index('create or replace function public.read_original_side_ledger(')
    end = sql.index('\nend $$;', start) + len('\nend $$;')
    assert hashlib.sha256(sql[start:end].encode()).hexdigest() == sides.LEDGER_READER
    assert sides.LEDGER_READER in (root / 'web/lib/privateLedger.ts').read_text()


@pytest.mark.parametrize('fault', ['source_hash','missing_table','unknown_field','snapshot','owners','capacity','no_history'])
def test_invalid_history_inputs_cannot_advance_private_evidence_window(repos, monkeypatch, fault):
    root, remote, source = prepare(repos, monkeypatch)
    assert run(root)['ok']
    before = json.loads((root / writer.private.MIRROR).read_text())['tables'][sides.DATASET]
    source.history_fault = fault
    result = run(root)
    assert not result['ok'] and not result['tables'][sides.DATASET]['ok']
    assert json.loads((root / writer.private.MIRROR).read_text())['tables'][sides.DATASET] == before


def test_original_recovery_without_new_history_inputs_remains_readable(repos, monkeypatch, tmp_path):
    root, remote, source = prepare(repos, monkeypatch)
    result = run(root)
    document = sides.read(root, result['remote_commit'])
    data = json.loads(document['payload'])
    data.pop('history')
    body = json.dumps(data, separators=(',', ':'))
    prior = dict(payload=body, sha256=sides.sha(body.encode()))
    verified = sides.verify_restore(prior, tmp_path / 'old-version.json')
    assert verified['verified'] and verified['tables'] == 19
    assert 'history_reads' not in verified


def test_compact_history_read_refuses_changed_committed_bytes(repos, monkeypatch):
    root, remote, source = prepare(repos, monkeypatch)
    result = run(root)
    state = json.loads((root / writer.private.MIRROR).read_text())['tables'][sides.DATASET]
    (root / state['history_bundle']['file']).write_bytes(b'changed fixture')
    with pytest.raises(reader.PrivateArchiveUnavailable):
        sides.read_history(root, result['remote_commit'])


@pytest.mark.parametrize('limit', ['HISTORY_RAW_LIMIT','HISTORY_COMPRESSED_LIMIT'])
def test_compact_history_bounds_cannot_publish_partial_read_input(repos, monkeypatch, limit):
    root, remote, source = prepare(repos, monkeypatch)
    result = run(root)
    document = sides.read_history(root, result['remote_commit'])
    before = {p:p.read_bytes() for p in (root / sides.HISTORY).iterdir()}
    monkeypatch.setattr(sides, limit, 1)
    with pytest.raises(ValueError, match='bound'):
        sides.publish_history_bundle(root, document, STAMP)
    assert {p:p.read_bytes() for p in (root / sides.HISTORY).iterdir()} == before


def test_the_nightly_preservation_job_receives_the_sealing_switch():
    """Sealing runs inside the nightly clock's private_preservation job, so the
    repository variable has to reach that job's environment, as it reaches the
    standalone incremental workflow; off (unset) it seals nothing."""
    root = Path(__file__).resolve().parents[1]
    for filename, job in [('archive_observations.yml', 'private_preservation'),
                          ('private_archive_incremental.yml', 'preserve')]:
        workflow = yaml.safe_load((root / '.github/workflows' / filename).read_text())
        env = workflow['jobs'][job]['env']
        assert env['AD4_ORIGINAL_SIDE_SEALING'] == '${{ vars.AD4_ORIGINAL_SIDE_SEALING }}'
    incremental = (root / 'scripts/private_archive_incremental.py').read_text()
    assert "os.environ.get('AD4_ORIGINAL_SIDE_SEALING') == 'on'" in incremental
