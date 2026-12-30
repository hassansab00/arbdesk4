"""The old first calls go to the archive before the checkpoint prune (17 Dec).

freeze_sources writes the unregistered first calls the checkpoint prune would
take into immutable weekly source parts in the private archive, pushes each,
reads it back at the pushed commit and only then registers it. The fixture
database below models plan_original_side_source_v1 and
register_original_side_source_v1 in Python; tests/database/
original-side-source-parts.cjs proves the SQL itself.
"""
import datetime as dt
import gzip
import json

import pytest

import archive_observations as ao
import private_archive_incremental as writer
import private_archive_read as reader
import private_original_sides as sides
from test_private_archive_snapshot import repos, git  # noqa: F401  (fixture)
from test_private_original_side_sealing import SealingSource, TODAY, missing
from test_private_original_sides import STAMP, prepare


def cid(n):
    return f'99999999-0000-4000-8000-{n:012d}'


class SourcesSource(SealingSource):
    """The sealing fixture plus prediction_checkpoints and the source registry."""

    def __init__(self):
        super().__init__()
        self.sources = True
        self.checkpoints = {}
        self.source_parts = {}
        self.source_failures = 0

    def checkpoint(self, n, day, *, first=True, error=None):
        call = cid(n)
        self.checkpoints[call] = dict(day=day, first=first, error=error)
        return call

    def source(self, call):
        """original_side_source: the frozen row, or the error it raises."""
        c = self.checkpoints[call]
        if c['error']:
            raise ValueError(c['error'])
        return json.dumps(dict(call_id=call, city_key=f'city-{call[-4:]}', target_date=c['day'], checkpoint='d1_eve',
                               source_kind='prediction_checkpoints', frozen_at=STAMP, source={'probs': {'b1': 0.6}},
                               identity={'predicted_band_label': '20°C'}, eligibility='entry_window_expired',
                               cutoff_at=None, registered_at=None), sort_keys=True)

    def frozen(self, calls):
        rows, bad = [], []
        for call in calls:
            try:
                rows.append(self.source(call))
            except ValueError as error:
                bad.append(dict(call_id=call, error=str(error)))
        return rows, bad

    def covered(self):
        return {c for p in self.source_parts.values() for c in p['calls']}

    def registered(self):
        return {c['call_id'] for c in self.data['original_side_calls']}

    def unregistered(self, before):
        return [c for c, v in self.checkpoints.items() if v['first'] and dt.date.fromisoformat(v['day']) < before
                and c not in self.registered() and c not in self.covered()]

    def __call__(self, name, args=None):
        if name in ('plan_original_side_source_v1', 'register_original_side_source_v1'):
            self.calls.append(name)
            if not self.sources:
                raise missing(name)
            return getattr(self, name)(args)
        return super().__call__(name, args)

    def plan_original_side_source_v1(self, args):
        before = dt.date.fromisoformat(args['p_before'])
        assert before <= TODAY - dt.timedelta(days=1) and 1 <= args['p_limit'] <= 500, 'source_window_too_recent'
        week = lambda c: (lambda d: d - dt.timedelta(days=d.weekday()))(dt.date.fromisoformat(self.checkpoints[c]['day']))
        open_calls = self.unregistered(before)
        if not open_calls:
            return dict(before=str(before), period=None, calls=[], rows=[], unreadable=[], tables={})
        wk = min(week(c) for c in open_calls)
        calls = sorted((c for c in self.unregistered(min(before, wk + dt.timedelta(days=7))) if week(c) == wk),
                       key=lambda c: (self.checkpoints[c]['day'], c))[:args['p_limit']]
        rows, bad = self.frozen(calls)
        label = sides.iso_period(str(wk))
        number = 1 + max([p['part_number'] for p in self.source_parts.values() if p['period'] == label], default=0)
        return dict(before=str(min(before, wk + dt.timedelta(days=7))), period=label, part_number=number, calls=calls,
                    rows=rows, unreadable=bad,
                    tables=dict(original_side_calls=dict(pk='call_id', **sides.seal_digest('original_side_calls', rows))))

    def register_original_side_source_v1(self, args):
        if self.source_failures:
            self.source_failures -= 1
            raise TimeoutError('fixture source registration failure')
        part = args['p_part']
        if self.remote is not None:
            # Registration may only follow the pushed, matching commit.
            git(self.remote, 'cat-file', '-e', f"main:{part['file']}")
            self.registered_at_remote.append(part['part_sha256'])
        assert part['file'] == f"{sides.SOURCES_DIR}/{part['part_sha256']}.json.gz"
        prior = self.source_parts.get(part['part_sha256'])
        if prior is not None:
            assert (prior['period'], prior['part_number'], sorted(prior['calls']), prior['tables'], prior['unreadable']) == (
                part['period'], part['part_number'], sorted(part['calls']), part['tables'],
                sorted(part['unreadable'], key=lambda u: u['call_id'])), 'source_part_identity_differs'
            return dict(part_sha256=part['part_sha256'], calls=len(prior['calls']), unreadable=len(prior['unreadable']),
                        duplicate=True)
        calls = part['calls']
        assert not set(calls) & self.covered(), 'call_already_in_source_part'
        assert not set(calls) & self.registered(), 'call_already_registered'
        assert all(self.checkpoints[c]['first'] for c in calls), 'call_not_first_unregistered'
        assert {sides.iso_period(self.checkpoints[c]['day']) for c in calls} == {part['period']}, 'source_calls_outside_period'
        assert all(dt.date.fromisoformat(self.checkpoints[c]['day']) <= TODAY - dt.timedelta(days=2) for c in calls), 'too_recent'
        rows, bad = self.frozen(calls)
        actual = sides.seal_digest('original_side_calls', rows)
        assert dict(original_side_calls=dict(rows=actual['rows'], digest=actual['digest'])) == part['tables'], 'digest_differs'
        assert sorted(bad, key=lambda u: u['call_id']) == sorted(part['unreadable'], key=lambda u: u['call_id']), 'digest_differs'
        self.source_parts[part['part_sha256']] = dict(period=part['period'], part_number=part['part_number'], calls=list(calls),
                                                      tables=part['tables'], unreadable=sorted(bad, key=lambda u: u['call_id']))
        return dict(part_sha256=part['part_sha256'], calls=len(calls), unreadable=len(bad), duplicate=False)


def ready(repos, monkeypatch, *, sealing='on'):  # noqa: F811
    root, remote, _ = prepare(repos, monkeypatch)
    source = SourcesSource()
    monkeypatch.setattr(sides, 'rpc', source)
    source.remote = remote
    # A registered call, so its checkpoint is never frozen.
    source.data['original_side_calls'].append(dict(call_id=cid(9), city_key='registered', target_date='2026-11-03',
        checkpoint='d1_eve', source_kind='prediction_checkpoints', frozen_at=STAMP, source={}, identity={},
        eligibility='unverified', cutoff_at=STAMP, registered_at=STAMP))
    calls = dict(a=source.checkpoint(1, '2026-11-03'), b=source.checkpoint(2, '2026-11-05'),
                 u=source.checkpoint(3, '2026-11-04', error='original_band_unavailable'),
                 later=source.checkpoint(4, '2026-11-03', first=False), n=source.checkpoint(5, '2026-11-10'),
                 o=source.checkpoint(6, '2026-11-23'), t=source.checkpoint(7, '2026-11-30'),
                 registered=source.checkpoint(9, '2026-11-03'))
    if sealing is None:
        monkeypatch.delenv(sides.SEALING_VARIABLE, raising=False)
    else:
        monkeypatch.setenv(sides.SEALING_VARIABLE, sealing)
    return root, remote, source, calls


def run(root):
    return writer.incremental(root, [sides.DATASET], 'fixture-private-token', today=TODAY)


def state(root):
    return json.loads((root / writer.private.MIRROR).read_text())['tables'][sides.DATASET]


def test_old_first_calls_are_frozen_pushed_read_back_then_registered(repos, monkeypatch):  # noqa: F811
    root, remote, source, c = ready(repos, monkeypatch)
    restores = []
    real_restore = sides.verify_restore
    monkeypatch.setattr(sides, 'verify_restore', lambda *a, **k: restores.append(k.get('sealed', ())) or real_restore(*a, **k))
    result = run(root)
    sources = result['original_side_sources']
    assert result['ok'] and sources['ok'] and sources['state'] == 'frozen'
    assert [(p['period'], p['part'], p['calls'], p['unreadable']) for p in sources['parts']] == [
        ('2026-W45', 1, 3, 1), ('2026-W46', 1, 1, 0), ('2026-W48', 1, 1, 0)]
    assert result['remote_commit'] == git(remote, 'rev-parse', 'main') == sources['remote_commit']
    assert source.registered_at_remote == [p['sha256'] for p in sources['parts']], 'registered only after its push'
    entries = state(root)['source_parts']
    assert [e['calls'] for e in entries] == [[c['a'], c['u'], c['b']], [c['n']], [c['o']]]
    assert source.covered() == {c['a'], c['b'], c['u'], c['n'], c['o']}
    assert c['later'] not in source.covered() and c['registered'] not in source.covered(), 'only unregistered first calls'
    assert c['t'] not in source.covered(), 'yesterday is too recent'
    for entry, part in sides.read_source_parts(root, result['remote_commit'], state(root)):
        assert (root / entry['file']).read_bytes() == gzip.compress(
            json.dumps(part, sort_keys=True, separators=(',', ':')).encode(), mtime=0)
        assert entry['file'].startswith(sides.SOURCES_DIR + '/') and part['kind'] == sides.SOURCE_KIND
    first = sides.read_source_parts(root, result['remote_commit'], state(root))[0][1]
    assert first['unreadable'] == [dict(call_id=c['u'], error='original_band_unavailable')]
    assert [json.loads(r)['call_id'] for r in first['rows']['original_side_calls']] == [c['a'], c['b']]
    assert all(json.loads(r)['registered_at'] is None for r in first['rows']['original_side_calls'])
    assert not any(str(p).find('/sources/') >= 0 for group in restores for p in group), 'the restore gate never reads source parts'

    # The next night: nothing left, every committed part registered again
    # idempotently, and the export keeps the list.
    source.calls.clear()
    again = run(root)
    assert again['ok'] and again['original_side_sources']['state'] == 'nothing_to_freeze'
    assert again['original_side_sources']['registered_again'] == 0
    assert source.calls.count('register_original_side_source_v1') == 3
    assert state(root)['source_parts'] == entries, 'the nightly export carries the source parts forward'
    assert len(source.checkpoints) == 8, 'no live row is removed'


def test_a_run_is_bounded_and_the_next_continues(repos, monkeypatch):  # noqa: F811
    root, remote, source, c = ready(repos, monkeypatch)
    monkeypatch.setattr(sides, 'SOURCE_PARTS_PER_RUN', 1)
    monkeypatch.setattr(sides, 'SOURCE_CALL_LIMIT', 2)
    first = run(root)
    assert first['ok'] and [(p['period'], p['part'], p['calls']) for p in first['original_side_sources']['parts']] == [('2026-W45', 1, 2)]
    second = run(root)
    assert [(p['period'], p['part'], p['calls']) for p in second['original_side_sources']['parts']] == [('2026-W45', 2, 1)]
    monkeypatch.setattr(sides, 'SOURCE_SECONDS_PER_RUN', -1)
    stopped = run(root)
    assert stopped['ok'] and stopped['original_side_sources']['state'] == 'nothing_to_freeze', 'no part starts after the time bound'
    assert len(state(root)['source_parts']) == 2


def test_registration_waits_for_the_push_and_retries_idempotently(repos, monkeypatch):  # noqa: F811
    root, remote, source, c = ready(repos, monkeypatch)
    source.source_failures = 2   # both attempts of the first part's registration
    failed = run(root)
    assert not failed['ok'] and not failed['original_side_sources']['ok']
    assert failed['original_side_sealing']['ok'], 'a source failure never undoes the sealing'
    assert not source.source_parts and failed['remote_commit'] == git(remote, 'rev-parse', 'main')
    entry, = state(root)['source_parts']
    git(remote, 'cat-file', '-e', f"main:{entry['file']}")
    retry = run(root)
    assert retry['ok'] and retry['original_side_sources']['registered_again'] == 1
    assert list(source.source_parts)[0] == entry['sha256']
    assert [p['period'] for p in retry['original_side_sources']['parts']] == ['2026-W46', '2026-W48']


@pytest.mark.parametrize('variable', [None, 'off'])
def test_off_without_sealing(repos, monkeypatch, variable):  # noqa: F811
    root, remote, source, _ = ready(repos, monkeypatch, sealing=variable)
    result = run(root)
    assert result['ok'] and 'original_side_sources' not in result
    assert not {'plan_original_side_source_v1', 'register_original_side_source_v1'} & set(source.calls)
    assert 'source_parts' not in state(root) and not (root / sides.SOURCES_DIR).exists()


def test_unavailable_without_the_functions_changes_nothing(repos, monkeypatch):  # noqa: F811
    root, remote, source, _ = ready(repos, monkeypatch)
    source.sources = False
    commits = int(git(remote, 'rev-list', '--count', 'main'))
    result = run(root)
    assert result['ok'] and result['original_side_sources']['state'] == 'sources_unavailable'
    assert 'source_parts' not in state(root) and not (root / sides.SOURCES_DIR).exists()
    assert int(git(remote, 'rev-list', '--count', 'main')) == commits + 1, 'only the export commit'
    assert 'register_original_side_source_v1' not in source.calls


def test_a_tampered_or_missing_source_part_is_refused(repos, monkeypatch):  # noqa: F811
    root, remote, source, c = ready(repos, monkeypatch)
    first = run(root)
    assert first['ok']
    entry = state(root)['source_parts'][0]
    path = root / entry['file']
    path.write_bytes(gzip.compress(b'{}', mtime=0))
    with pytest.raises(reader.PrivateArchiveUnavailable):
        sides.read_source_parts(root, first['remote_commit'], state(root))
    path.unlink()
    with pytest.raises(reader.PrivateArchiveUnavailable):
        sides.read_source_parts(root, first['remote_commit'], state(root))


def test_the_source_part_contract(monkeypatch):
    rows = [json.dumps(dict(call_id=cid(1), target_date='2026-11-03', registered_at=None), sort_keys=True)]
    plan = dict(period='2026-W45', part_number=1, calls=[cid(1), cid(2)], rows=rows,
                unreadable=[dict(call_id=cid(2), error='original_band_unavailable')],
                tables=dict(original_side_calls=dict(pk='call_id', **sides.seal_digest('original_side_calls', rows))))
    part, raw, blob = sides.build_source_part(plan)
    assert json.loads(gzip.decompress(blob)) == part and json.loads(raw) == part
    bad_digest = dict(plan, tables=dict(original_side_calls=dict(plan['tables']['original_side_calls'], digest='0' * 64)))
    with pytest.raises(ValueError, match='live digest'):
        sides.build_source_part(bad_digest)

    def broken(**change):
        p = json.loads(json.dumps(part))
        p.update(change)
        return p
    registered = [json.dumps(dict(call_id=cid(1), target_date='2026-11-03', registered_at=STAMP), sort_keys=True)]
    other_week = [json.dumps(dict(call_id=cid(1), target_date='2026-11-10', registered_at=None), sort_keys=True)]
    for p, error in [
        (broken(kind='sealed'), 'contract differs'),
        (broken(unreadable=[dict(call_id=cid(2))]), 'contract differs'),
        (broken(unreadable=[]), 'differ from its rows'),
        (broken(unreadable=[dict(call_id=cid(1), error='x'), dict(call_id=cid(2), error='x')]), 'differ from its rows'),
        (broken(calls=[cid(1)]), 'differ from its rows'),
        (broken(rows=dict(original_side_calls=registered),
                manifest=dict(original_side_calls=dict(pk='call_id', **sides.seal_digest('original_side_calls', registered)))), 'period'),
        (broken(rows=dict(original_side_calls=other_week),
                manifest=dict(original_side_calls=dict(pk='call_id', **sides.seal_digest('original_side_calls', other_week)))), 'period'),
        (broken(rows=dict(original_side_calls=registered)), 'digest differs'),
        (broken(rows=dict(original_side_calls=rows, original_side_quotes=[])), 'contract differs'),
    ]:
        with pytest.raises(ValueError, match=error):
            sides.check_source_part(p)
    with pytest.raises(ValueError):
        sides.check_part(part)   # a source part is not a sealed part
    monkeypatch.setattr(sides, 'PART_RAW_LIMIT', 1)
    monkeypatch.setattr(sides, 'rpc', lambda name, args: plan)
    with pytest.raises(ValueError, match='exceeds the part read bound'):
        sides._plan_sources(TODAY - dt.timedelta(days=7))


def test_the_cutoff_is_the_checkpoint_prune_s():
    spec = ao.TABLES['checkpoint_rows']
    assert spec['prune_rpc'] == 'prune_prediction_checkpoints'
    # frozen no later than the night the prune takes the row; since 29 Dec two
    # days after the date, so the context may leave (call_contexts_leave_in_two_days)
    assert sides.SOURCE_KEEP_DAYS == 1 <= spec['keep_days'] == spec['min_keep_days']
    assert sides.SOURCE_CALL_LIMIT <= 500, 'register_original_side_source_v1 takes at most 500 calls'
    text = (sides.original.ROOT / 'scripts/private_archive_incremental.py').read_text()
    assert text.index('freeze_sources(') > text.index('seal(root'), 'sources freeze in the preservation job, after sealing'
    workflow = (sides.original.ROOT / '.github/workflows/archive_observations.yml').read_text()
    assert workflow.index('private_archive_incremental.py') < workflow.index('private_retirement:'), 'before the prune'
