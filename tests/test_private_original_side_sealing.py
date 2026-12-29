"""Stage C: nightly sealing of settled original-side calls, off by default.

The fixture database below models the stage A registry and the stage C v2
membership in Python; tests/database/original-side-continuity-v2.cjs proves
the SQL itself. Every restore here runs the real offline PGlite restore.
"""
import copy
import datetime as dt
import gzip
import json

import pytest
import requests

import private_archive_incremental as writer
import private_original_sides as sides
import private_archive_read as reader
from test_private_archive_snapshot import repos, git  # noqa: F401  (fixture)
from test_private_original_sides import ACCOUNT, POLICY, STAMP, Source, prepare

TODAY = dt.date(2026, 12, 1)
PLAN = '77777777-7777-4777-8777-000000000001'
ALLOCATION_PLAN_DAYS = ('2026-11-03', '2026-11-05', '2026-11-10', '2026-11-25')
# Foreign keys between member tables, as in 20261111214539_original_call_side_evidence.sql.
FKS = [('original_side_quotes', 'call_id', 'original_side_calls'),
       ('original_side_quotes', 'snapshot_id', 'original_side_books'),
       ('original_side_evaluations', 'quote_id', 'original_side_quotes'),
       ('original_side_decisions', 'call_id', 'original_side_calls'),
       ('original_side_decisions', 'quote_id', 'original_side_quotes'),
       ('original_side_orders', 'decision_id', 'original_side_decisions'),
       ('original_side_orders', 'call_id', 'original_side_calls'),
       ('original_side_execution_events', 'order_id', 'original_side_orders'),
       ('original_side_settlements', 'call_id', 'original_side_calls'),
       ('original_side_settlements', 'proof_hash', 'original_side_resolution_receipts'),
       ('original_side_ledger', 'settlement_id', 'original_side_settlements')]


def missing(name):
    return requests.HTTPError(f'{name} -> HTTP 404: {{"code":"PGRST202","message":"Could not find the function"}}')


def text(row):
    return json.dumps(row, sort_keys=True)


class SealingSource(Source):
    """The existing fixture database plus the stage A registry and v2."""

    def __init__(self):
        super().__init__()
        self.stage_a = True
        self.v2 = True
        self.sealable = set()
        self.parts = {}
        self.calls = []
        self.register_failures = 0
        self.remote = None
        self.registered_at_remote = []

    def members(self, calls):
        calls = set(calls)
        d = self.data
        quotes = [q for q in d['original_side_quotes'] if q['call_id'] in calls]
        orders = {o['order_id'] for o in d['original_side_orders'] if o['call_id'] in calls}
        proofs = {s['proof_hash'] for s in d['original_side_settlements'] if s['call_id'] in calls}
        pick = dict(
            original_side_calls=lambda r: r['call_id'] in calls,
            original_side_quotes=lambda r: r['call_id'] in calls,
            original_side_evaluations=lambda r: r['quote_id'] in {q['attempt_id'] for q in quotes},
            original_side_books=lambda r: r['snapshot_id'] in {q['snapshot_id'] for q in quotes},
            original_side_decisions=lambda r: r['call_id'] in calls,
            original_side_orders=lambda r: r['call_id'] in calls,
            original_side_execution_events=lambda r: r['order_id'] in orders,
            original_side_settlements=lambda r: r['call_id'] in calls,
            original_side_resolution_receipts=lambda r: r['proof_hash'] in proofs,
            original_side_ledger=lambda r: r['call_id'] in calls or r['order_id'] in orders,
            original_side_stage_events=lambda r: r['call_id'] in calls)
        return {t: dict(pk=pk, **sides.seal_digest(t, [text(r) for r in d[t] if pick[t](r)]))
                for t, pk in sides.SEALED.items()}

    def week(self, call):
        day = dt.date.fromisoformat(next(c['target_date'] for c in self.data['original_side_calls'] if c['call_id'] == call))
        return day - dt.timedelta(days=day.weekday())

    def sealed_calls(self):
        return {c for p in self.parts.values() for c in p['calls']}

    def __call__(self, name, args=None):
        self.calls.append(name)
        if name in ('plan_original_side_seal_v1', 'register_original_side_sealed_v1') and not self.stage_a:
            raise missing(name)
        # The source part registry (20261217100000) is absent here;
        # tests/test_private_original_side_sources.py models it.
        if name in ('plan_original_side_source_v1', 'register_original_side_source_v1'):
            raise missing(name)
        if name == 'begin_original_side_continuity_archive_v2':
            if not self.v2:
                raise missing(name)
            return self.v2_membership()
        if name == 'plan_original_side_seal_v1':
            before = dt.date.fromisoformat(args['p_before'])
            # from four days old since 20261231110000
            assert before <= TODAY - dt.timedelta(days=4) and 1 <= args['p_limit'] <= 500
            dates = {c['call_id']: c['target_date'] for c in self.data['original_side_calls']}
            # by day since 20261231050000: a day old enough leaves before its week is whole
            open_calls = [c for c in self.sealable if c not in self.sealed_calls() and dates[c] < str(before)]
            if not open_calls:
                return dict(before=str(before), period=None, calls=[], tables={}, live_retirement_allowed=False)
            week = min(self.week(c) for c in open_calls)
            calls = sorted((c for c in open_calls if self.week(c) == week), key=lambda c: (dates[c], c))[:args['p_limit']]
            label = sides.iso_period(str(week))
            number = 1 + max([p['part_number'] for p in self.parts.values() if p['period'] == label], default=0)
            return dict(before=str(min(week + dt.timedelta(days=7), before)), period=label, part_number=number, calls=calls,
                        tables=self.members(calls), live_retirement_allowed=False)
        if name == 'register_original_side_sealed_v1':
            if self.register_failures:
                self.register_failures -= 1
                raise TimeoutError('fixture registration failure')
            part = args['p_part']
            if self.remote is not None:
                # Registration may only follow the pushed, matching commit.
                git(self.remote, 'cat-file', '-e', f"main:{part['file']}")
                self.registered_at_remote.append(part['part_sha256'])
            claimed = {t: dict(rows=v['rows'], digest=v['digest']) for t, v in part['tables'].items()}
            prior = self.parts.get(part['part_sha256'])
            if prior is not None:
                assert (prior['period'], prior['part_number'], prior['tables'], sorted(prior['calls'])) == (
                    part['period'], part['part_number'], claimed, sorted(part['calls'])), 'sealed_part_identity_differs'
                return dict(part_sha256=part['part_sha256'], calls=len(prior['calls']), duplicate=True,
                            live_retirement_allowed=False)
            assert not set(part['calls']) & self.sealed_calls(), 'call_already_sealed'
            assert set(part['calls']) <= self.sealable, 'call_not_sealable'
            actual = {t: dict(rows=v['rows'], digest=v['digest']) for t, v in self.members(part['calls']).items()}
            assert actual == claimed, 'sealed_part_digest_differs'
            self.parts[part['part_sha256']] = dict(period=part['period'], part_number=part['part_number'],
                                                   tables=actual, calls=list(part['calls']))
            return dict(part_sha256=part['part_sha256'], calls=len(part['calls']), duplicate=False,
                        live_retirement_allowed=False)
        return super().__call__(name, args)

    def v2_membership(self):
        result = self('begin_original_side_continuity_archive_v1')
        applied, drops = [], {}
        for key, part in sorted(self.parts.items(), key=lambda p: (p[1]['period'], p[1]['part_number'])):
            members = self.members(part['calls'])
            if {t: dict(rows=v['rows'], digest=v['digest']) for t, v in members.items()} != part['tables']:
                continue
            applied.append(dict(part_sha256=key, period=part['period'], part_number=part['part_number'],
                                tables=part['tables']))
            for table, item in members.items():
                drops.setdefault(table, set()).update(item['ids'])
        moved = True
        while moved:
            moved = False
            for child, column, parent in FKS:
                pk = sides.ENTITIES[child]
                held = {str(r[column]) for r in self.data[child]
                        if str(r[pk]) not in drops.get(child, set()) and r[column] is not None}
                if drops.get(parent, set()) & held:
                    drops[parent] -= held
                    moved = True
        original = json.loads(result['original']['payload'])
        for entity in original['entities']:
            gone = drops.get(entity['table'], set())
            if 'mutable_snapshot' in entity:
                entity['mutable_snapshot'] = [r for r in entity['mutable_snapshot']
                                              if sides.row_key(entity['table'], r) not in gone]
                entity['rows'] = len(entity['mutable_snapshot'])
            else:
                entity['immutable_ids'] = [k for k in entity['immutable_ids'] if k not in gone]
                entity['immutable_sha256'] = {k: v for k, v in entity['immutable_sha256'].items() if k not in gone}
                entity['rows'] = len(entity['immutable_ids'])
                if 'preserved_ids' in entity:
                    entity['preserved_ids'] = [k for k in entity['preserved_ids'] if k not in gone]
        raw = json.dumps(original)
        return dict(result, original=dict(payload=raw, sha256=sides.sha(raw.encode())),
                    sealed=dict(applied=applied, changed=[]))


def settled_call(source, n, day, book):
    """One fully settled, filled call that won: the account gains 1."""
    ids = {k: f'{i}{n:07d}-0000-4000-8000-{n:012d}' for i, k in enumerate(
        ['call', 'quote', 'evaluation', 'allocation', 'decision', 'order', 'settlement'], start=1)}
    d = source.data
    plan = f'{PLAN[:-2]}{ALLOCATION_PLAN_DAYS.index(day):02d}'
    if not any(p['plan_id'] == plan for p in d['original_side_allocation_plans']):
        d['original_side_allocation_plans'].append(dict(plan_id=plan, account_id=ACCOUNT, policy_id=POLICY, target_date=day,
            available_settled_cash=10, allocation_per_slot=2, rounding_remainder=0, frozen_at=STAMP))
    if not any(b['snapshot_id'] == book for b in d['original_side_books']):
        d['original_side_books'].append(dict(snapshot_id=book, depth_hash='d', token_id='t', observed_at=STAMP,
                                             received_at=STAMP, payload={}))
    d['original_side_calls'].append(dict(call_id=ids['call'], city_key=f'city-{n}', target_date=day, checkpoint='d1_eve',
        source_kind='prediction_checkpoints', frozen_at=STAMP, source={}, identity={}, eligibility='unverified',
        cutoff_at=STAMP, registered_at=STAMP))
    d['original_side_quotes'].append(dict(attempt_id=ids['quote'], call_id=ids['call'], side='YES', quote_kind='direct',
        status='captured', reason=None, requested_at=STAMP, received_at=STAMP, receipt={}, snapshot_id=book))
    d['original_side_evaluations'].append(dict(evaluation_id=ids['evaluation'], quote_id=ids['quote'],
        calculation_version='fixture', stake=10, result={}, created_at=STAMP))
    d['original_side_allocations'].append(dict(allocation_id=ids['allocation'], plan_id=plan, city_key=f'city-{n}',
        checkpoint='d1_eve', timezone='UTC', side='YES', reserved_amount=0))
    d['original_side_decisions'].append(dict(decision_id=ids['decision'], allocation_id=ids['allocation'],
        account_id=ACCOUNT, policy_id=POLICY, call_id=ids['call'], side='YES', quote_id=ids['quote'],
        model_prob_yes=0.5, selected_side_probability=0.5, snapshot={}, decided_at=STAMP))
    d['original_side_orders'].append(dict(order_id=ids['order'], command_key=ids['order'].replace('-4000-', '-4001-'),
        account_id=ACCOUNT, decision_id=ids['decision'], allocation_id=ids['allocation'], call_id=ids['call'],
        band_id=ids['order'].replace('-4000-', '-4002-'), token_id='t', side='YES', action='BUY',
        strategy_id='s15_original_bucket_sides', shares=4, limit_price=0.5, cash_ceiling=2, share_step=0.01,
        max_book_age_seconds=120, requested_at=STAMP, expires_at=STAMP, status='filled', lease_token=None,
        lease_until=None, result={'shares': '4'}, private_side=True))
    d['original_side_execution_events'].append(dict(order_id=ids['order'], result={'shares': '4'}, recorded_at=STAMP))
    d['original_side_resolution_receipts'].append(dict(proof_hash=f'proof-{n}', condition_id='c', evidence={},
                                                       received_at=STAMP))
    d['original_side_settlements'].append(dict(settlement_id=ids['settlement'], call_id=ids['call'],
        proof_hash=f'proof-{n}', state='verified_binary', payout_yes=1, payout_no=0, evidence={}, received_at=STAMP))
    d['original_side_ledger'] += [
        dict(source.ledger(100 + 2 * n, -2), event_key=f'fill:{n}', event_type='fill', call_id=ids['call'],
             order_id=ids['order']),
        dict(source.ledger(101 + 2 * n, 3), event_key=f'settle:{n}', event_type='settlement_payout',
             call_id=ids['call'], order_id=ids['order'], settlement_id=ids['settlement'])]
    d['original_side_accounts'][0]['cash'] += 1
    d['original_side_stage_events'].append(dict(event_id=200 + n, call_id=ids['call'], account_id=ACCOUNT,
        allocation_id=ids['allocation'], stage='settlement_attempt', reason='verified', recorded_at=STAMP))
    return ids['call']


def ready(repos, monkeypatch, *, sealing='on'):  # noqa: F811
    root, remote, _ = prepare(repos, monkeypatch)
    source = SealingSource()
    monkeypatch.setattr(sides, 'rpc', source)
    source.remote = remote
    calls = [settled_call(source, 1, '2026-11-03', 'shared-book'), settled_call(source, 2, '2026-11-05', 'book-2'),
             settled_call(source, 3, '2026-11-10', 'book-3'), settled_call(source, 4, '2026-11-25', 'shared-book')]
    source.sealable = set(calls[:3])
    if sealing is None:
        monkeypatch.delenv(sides.SEALING_VARIABLE, raising=False)
    else:
        monkeypatch.setenv(sides.SEALING_VARIABLE, sealing)
    return root, remote, source, calls


def run(root):
    return writer.incremental(root, [sides.DATASET], 'fixture-private-token', today=TODAY)


def state(root):
    return json.loads((root / writer.private.MIRROR).read_text())['tables'][sides.DATASET]


def union(root, commit):
    """Rolling rows plus every sealed part, as one set of row texts per table."""
    rows = {p['table']: set(p['rows']) for p in json.loads(sides.read(root, commit)['payload'])['packets']}
    for _, part in sides.read_parts(root, commit, state(root)):
        for table, group in part['rows'].items():
            rows[table] |= set(group)
    return rows


def expected(source):
    return {table: {text(r) for r in rows} for table, rows in source.data.items()}


def part_files(root):
    return [root / e['file'] for e in state(root).get('sealed', [])]


@pytest.mark.parametrize('variable', [None, 'off', 'ON'])
def test_sealing_off_behaves_exactly_as_before(repos, monkeypatch, variable):  # noqa: F811
    root, remote, source, _ = ready(repos, monkeypatch, sealing=variable)
    first = run(root)
    second = run(root)
    assert first['ok'] and second['ok'] and 'original_side_sealing' not in first and 'original_side_sealing' not in second
    assert set(source.calls) == {'begin_original_side_continuity_archive_v1', 'begin_original_side_archive',
                                 'read_original_side_archive_rows', 'register_original_side_preservation_v1'}
    assert 'sealed' not in state(root) and not (root / sides.SEALED_DIR).exists()
    assert sorted(first) == sorted(second) == ['live_retirement_allowed', 'ok', 'original_side_preservation',
                                               'remote_commit', 'tables', 'verified_new_files']
    assert union(root, second['remote_commit']) == expected(source)


def test_sealing_builds_deterministic_parts_restores_exactly_and_shrinks_rolling(repos, monkeypatch, tmp_path):  # noqa: F811
    root, remote, source, calls = ready(repos, monkeypatch)
    before = expected(source)
    result = run(root)
    sealing = result['original_side_sealing']
    assert result['ok'] and sealing['ok'] and sealing['state'] == 'sealed'
    assert [(p['period'], p['part'], p['calls']) for p in sealing['parts']] == [('2026-W45', 1, 2), ('2026-W46', 1, 1)]
    assert result['remote_commit'] == git(remote, 'rev-parse', 'main') == sealing['remote_commit']
    assert source.registered_at_remote == [p['sha256'] for p in sealing['parts']]
    entries = state(root)['sealed']
    assert [e['calls'] for e in entries] == [calls[:2], calls[2:3]]
    # The same rows give the same bytes: rebuilding from the committed rolling rows reproduces each file.
    data = json.loads(sides.read(root, result['remote_commit'])['payload'])
    for entry, (_, part) in zip(entries, sides.read_parts(root, result['remote_commit'], state(root))):
        plan = dict(period=entry['period'], part_number=entry['part'], calls=entry['calls'],
                    tables={t: dict(m) for t, m in part['manifest'].items()}, live_retirement_allowed=False)
        _, raw, blob = sides.build_part(plan, data)
        assert sides.sha(blob) == entry['sha256'] and (root / entry['file']).read_bytes() == blob
        assert json.loads(gzip.decompress(blob)) == part and set(part['rows']) == set(sides.SEALED)
    # Rolling still holds everything on the sealing night; the union is the source, both ways.
    assert union(root, result['remote_commit']) == before

    # Next night: v2 leaves the sealed rows out of the rolling bundle, except a
    # book that the unsealed call 4 still references.
    source.calls.clear()
    again = run(root)
    assert again['ok'] and again['original_side_sealing']['state'] == 'nothing_sealable'
    assert 'begin_original_side_continuity_archive_v2' in source.calls
    rolling = {p['table']: p['rows'] for p in json.loads(sides.read(root, again['remote_commit'])['payload'])['packets']}
    sealed_ids = set(calls[:3])
    assert not [r for r in rolling['original_side_calls'] if json.loads(r)['call_id'] in sealed_ids]
    assert not [r for r in rolling['original_side_orders'] if json.loads(r)['call_id'] in sealed_ids]
    assert not [r for r in rolling['original_side_ledger'] if json.loads(r)['call_id'] in sealed_ids]
    assert {json.loads(r)['snapshot_id'] for r in rolling['original_side_books']} >= {'shared-book'}
    assert not {json.loads(r)['snapshot_id'] for r in rolling['original_side_books']} & {'book-2', 'book-3'}
    assert union(root, again['remote_commit']) == before
    document = sides.read(root, again['remote_commit'])
    restored = sides.verify_restore(document, tmp_path / 'union.json', sealed=part_files(root))
    assert restored['verified'] and restored['rows'] == sum(map(len, before.values()))
    assert restored['sealed_parts'] == 2 and restored['ledger_reads']['entries'] == len(source.data['original_side_ledger'])
    # The rolling bundle alone no longer reconciles the account: parts are required.
    with pytest.raises(ValueError, match='restore refused'):
        sides.verify_restore(document, tmp_path / 'rolling-only.json')
    assert not again['live_retirement_allowed'] and all(not e.get('live_retirement_allowed') for e in entries)
    assert len(source.data['original_side_calls']) == 4, 'no live row is removed'


def test_registration_waits_for_the_pushed_commit_and_retries_idempotently(repos, monkeypatch):  # noqa: F811
    root, remote, source, calls = ready(repos, monkeypatch)
    source.register_failures = 2  # both attempts of the first part's registration
    failed = run(root)
    assert not failed['ok'] and failed['tables'][sides.DATASET]['ok'] and not failed['original_side_sealing']['ok']
    assert not source.parts and failed['remote_commit'] == git(remote, 'rev-parse', 'main')
    entry, = state(root)['sealed']
    git(remote, 'cat-file', '-e', f"main:{entry['file']}")
    retry = run(root)
    assert retry['ok'] and retry['original_side_sealing']['registered_again'] == 1
    assert list(source.parts)[0] == entry['sha256']
    assert [p['period'] for p in retry['original_side_sealing']['parts']] == ['2026-W46']
    # Registering an already registered part again changes nothing.
    assert sides._register(entry)['duplicate'] is True


def test_no_registration_when_the_push_does_not_match(repos, monkeypatch):  # noqa: F811
    root, remote, source, calls = ready(repos, monkeypatch)
    original_git = writer.private.git
    pushes = []
    def refuse_second_push(path, *args, **kwargs):
        if args and args[0] == 'push' and '--dry-run' not in args:
            pushes.append(args)
            if len(pushes) == 2:
                raise writer.private.SnapshotError('fixture refused push')
        return original_git(path, *args, **kwargs)
    monkeypatch.setattr(writer.private, 'git', refuse_second_push)
    result = run(root)
    assert not result['ok'] and not result['original_side_sealing']['ok']
    assert not source.parts and 'register_original_side_sealed_v1' not in source.calls
    assert result['tables'][sides.DATASET]['ok'] and result['original_side_preservation']['ok']


@pytest.mark.parametrize('fault', ['tampered', 'missing', 'changed_row', 'unregistered'])
def test_missing_or_tampered_parts_are_refused(repos, monkeypatch, tmp_path, fault):  # noqa: F811
    root, remote, source, calls = ready(repos, monkeypatch)
    first = run(root)
    assert first['ok']
    entry = state(root)['sealed'][0]
    path = root / entry['file']
    if fault in ('tampered', 'missing'):
        if fault == 'tampered':
            path.write_bytes(gzip.compress(b'{}', mtime=0))
        else:
            path.unlink()
        with pytest.raises(reader.PrivateArchiveUnavailable):
            sides.read_parts(root, first['remote_commit'], state(root))
        with pytest.raises(writer.private.SnapshotError, match='uncommitted'):
            run(root)
        assert len(source.parts) == 2
        return
    if fault == 'changed_row':
        # A part whose own digests hold but whose row differs from the rolling row.
        part = json.loads(gzip.decompress(path.read_bytes()))
        row = json.loads(part['rows']['original_side_orders'][0])
        row['shares'] = 5
        part['rows']['original_side_orders'][0] = text(row)
        part['manifest']['original_side_orders'] = dict(pk='order_id', **sides.seal_digest(
            'original_side_orders', part['rows']['original_side_orders']))
        changed = tmp_path / 'changed.json.gz'
        changed.write_bytes(gzip.compress(json.dumps(part).encode(), mtime=0))
        with pytest.raises(ValueError, match='restore refused'):
            sides.verify_restore(sides.read(root, first['remote_commit']), tmp_path / 'changed.json', sealed=[changed])
        return
    else:
        # The database lists a registered part that the archive does not hold.
        source.parts['f' * 64] = dict(next(iter(source.parts.values())), period='2026-W40')
    before = copy.deepcopy(state(root))
    refused = run(root)
    assert not refused['ok'] and not refused['tables'][sides.DATASET]['ok']
    assert 'original_side_sealing' not in refused
    if fault == 'unregistered':
        assert state(root) == before


def test_sealing_unavailable_without_the_stage_a_functions_changes_nothing(repos, monkeypatch):  # noqa: F811
    root, remote, source, _ = ready(repos, monkeypatch)
    source.stage_a = source.v2 = False
    commits = int(git(remote, 'rev-list', '--count', 'main'))
    result = run(root)
    assert result['ok'] and result['original_side_sealing']['state'] == 'sealing_unavailable'
    assert result['remote_commit'] == git(remote, 'rev-parse', 'main')
    assert int(git(remote, 'rev-list', '--count', 'main')) == commits + 1, 'only the export commit'
    assert 'sealed' not in state(root) and not (root / sides.SEALED_DIR).exists()
    assert 'begin_original_side_continuity_archive_v1' in source.calls
    assert 'register_original_side_sealed_v1' not in source.calls


@pytest.mark.parametrize('answer', ['same_bytes', 'other_bytes', 'missing_row', 'no_function', 'extra_key'])
def test_an_archived_attempt_leaves_only_with_proof_it_moved_whole(repos, monkeypatch, answer):  # noqa: F811
    """29 Dec: a retired part's late settlement attempts moved to the late
    table after the export had archived them, and the next export refused."""
    root, _, source, calls = ready(repos, monkeypatch)
    assert run(root)['ok']
    late = dict(event_id=900, call_id=calls[0], account_id=None, allocation_id=None, stage='settlement_attempt',
                reason='late', recorded_at=STAMP)
    source.data['original_side_stage_events'].append(late)
    second = run(root)
    assert second['ok'] and text(late) in union(root, second['remote_commit'])['original_side_stage_events']
    before = state(root)

    source.data['original_side_stage_events'].remove(late)
    asked = []

    def rpc(name, args=None):
        if name != 'original_side_late_event_hashes':
            return source(name, args)
        asked.append(args['p_ids'])
        if answer == 'no_function':
            raise missing(name)
        digest = sides.sha(text(late).encode())
        return dict(same_bytes={'900': digest}, other_bytes={'900': '0' * 64}, missing_row={},
                    extra_key={'900': digest, '901': digest})[answer]
    monkeypatch.setattr(sides, 'rpc', rpc)
    third = run(root)
    assert asked == [['900']]
    if answer == 'same_bytes':
        assert third['ok'], third
        assert text(late) not in union(root, third['remote_commit'])['original_side_stage_events']
        # The file that archived it is still listed.
        assert {f['file'] for f in before['files']} <= {f['file'] for f in state(root)['files']}
    else:
        assert not third['ok'] and state(root) == before


def test_a_row_of_another_table_is_never_explained_by_the_late_table(repos, monkeypatch):  # noqa: F811
    root, _, source, _ = ready(repos, monkeypatch)
    assert run(root)['ok']
    source.data['original_side_books'].pop()
    assert not run(root)['ok']
    assert 'original_side_late_event_hashes' not in source.calls
