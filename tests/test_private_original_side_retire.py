"""Stage D: the nightly writer removes the live rows of registered sealed parts'
observation-only calls (scripts/private_original_sides.py retire_sealed,
supabase/migrations/20261218120000_original_side_retire_sealed.sql).

The database's own checks (12 hours since registration, live rows unchanged,
traded calls kept, exact counts) are proven on the real fixture in
tests/database/original-side-retire-sealed.cjs. Here: the writer retires only
with both variables on, only parts it read back at the pushed commit, names
that commit and the part's file and bytes, checks every answer, keeps to its
per-run budget, and reports what it removed."""
from pathlib import Path

import pytest

import private_original_sides as sides
from test_private_archive_snapshot import repos, git  # noqa: F401  (fixture)
from test_private_original_side_sealing import SealingSource, missing, ready, run, state

RETIRE = 'retire_original_side_sealed_v1'


class RetireSource(SealingSource):
    """The sealing fixture plus the stage D function, one night at a time."""

    def __init__(self):
        super().__init__()
        self.night = 1
        self.registered_night = {}
        self.retired = {}
        self.requests = []
        self.stage_d = True
        self.answer = None

    def __call__(self, name, args=None):
        if name == 'register_original_side_sealed_v1':
            response = super().__call__(name, args)
            if not response['duplicate']:
                self.registered_night[response['part_sha256']] = self.night
            return response
        if name == 'plan_original_side_texts_v1':
            raise missing(name)   # its own tests are below
        if name != RETIRE:
            return super().__call__(name, args)
        self.calls.append(name)
        if not self.stage_d:
            raise missing(name)
        part = args['p_part']
        self.requests.append(part)
        sha = part['part_sha256']
        if sha not in self.parts:
            raise ValueError('sealed_part_not_registered')
        if sha in self.retired:
            return dict(self.retired[sha], state='already_retired')
        if self.registered_night[sha] == self.night:
            return dict(part_sha256=sha, state='registered_too_recently')
        calls = self.parts[sha]['calls']
        answer = dict(part_sha256=sha, state='retired', retired_calls=1, kept_calls=len(calls) - 1,
                      deleted=dict(original_side_calls=1, original_side_quotes=1, original_side_books=0))
        if self.answer:
            answer = self.answer(answer)
        self.retired[sha] = answer
        return answer


def night(repos, monkeypatch, *, retirement='on'):  # noqa: F811
    root, remote, _, calls = ready(repos, monkeypatch)
    source = RetireSource()
    source.data, source.sealable, source.remote = _.data, _.sealable, remote
    monkeypatch.setattr(sides, 'rpc', source)
    if retirement is None:
        monkeypatch.delenv(sides.RETIREMENT_VARIABLE, raising=False)
    else:
        monkeypatch.setenv(sides.RETIREMENT_VARIABLE, retirement)
    return root, remote, source


@pytest.mark.parametrize('variable', [None, 'off', 'ON'])
def test_retirement_is_off_unless_its_variable_is_on(repos, monkeypatch, variable):  # noqa: F811
    root, _, source = night(repos, monkeypatch, retirement=variable)
    first = run(root)
    source.night += 1
    second = run(root)
    assert first['ok'] and second['ok']
    assert first['original_side_retirement'] == second['original_side_retirement'] == dict(ok=True, state='off')
    assert RETIRE not in source.calls and len(state(root)['sealed']) == 2


def test_retirement_needs_sealing_on_too(repos, monkeypatch):  # noqa: F811
    root, _, source = night(repos, monkeypatch)
    monkeypatch.setenv(sides.SEALING_VARIABLE, 'off')
    result = run(root)
    assert result['ok'] and 'original_side_retirement' not in result and RETIRE not in source.calls
    assert sides.retire_sealed(root, result['remote_commit']) == dict(ok=True, state='off')


def test_parts_wait_a_night_then_retire_once_at_the_pushed_commit(repos, monkeypatch):  # noqa: F811
    root, remote, source = night(repos, monkeypatch)
    first = run(root)
    retirement = first['original_side_retirement']
    entries = state(root)['sealed']
    assert first['ok'] and len(entries) == 2
    assert retirement == dict(ok=True, state='nothing_to_retire', parts=[], rows_removed={}, waiting=2,
                              private_commit=first['remote_commit'])
    assert first['remote_commit'] == git(remote, 'rev-parse', 'main')
    assert source.requests == [dict(part_sha256=e['sha256'], private_commit=first['remote_commit'], file=e['file'],
                                    bytes=e['bytes']) for e in entries]

    source.night += 1
    source.requests.clear()
    second = run(root)
    retirement = second['original_side_retirement']
    assert second['ok'] and retirement['state'] == 'retired' and retirement['waiting'] == 0
    assert [(p['period'], p['part'], p['calls'], p['kept'], p['sha256']) for p in retirement['parts']] == [
        (e['period'], e['part'], 1, len(e['calls']) - 1, e['sha256']) for e in entries]
    assert retirement['rows_removed'] == dict(original_side_calls=2, original_side_quotes=2, original_side_books=0)
    assert {r['private_commit'] for r in source.requests} == {second['remote_commit']}

    source.night += 1
    third = run(root)
    assert third['ok'] and third['original_side_retirement']['state'] == 'nothing_to_retire'
    assert third['original_side_retirement']['rows_removed'] == {}


def test_at_most_the_budget_retires_per_run(repos, monkeypatch):  # noqa: F811
    root, _, source = night(repos, monkeypatch)
    monkeypatch.setattr(sides, 'RETIRE_PARTS_PER_RUN', 1)
    run(root)
    source.night += 1
    source.requests.clear()
    first = run(root)['original_side_retirement']
    assert len(first['parts']) == 1 and len(source.requests) == 1
    source.night += 1
    second = run(root)['original_side_retirement']
    assert len(second['parts']) == 1 and second['parts'][0]['sha256'] != first['parts'][0]['sha256']


@pytest.mark.parametrize('fault', ['other_part', 'unknown_state', 'too_many_rows', 'unknown_table', 'count_mismatch'])
def test_an_answer_that_does_not_fit_the_part_stops_retirement(repos, monkeypatch, fault):  # noqa: F811
    root, _, source = night(repos, monkeypatch)
    run(root)
    source.night += 1
    edits = dict(other_part=lambda a: dict(a, part_sha256='0' * 64), unknown_state=lambda a: dict(a, state='done'),
                 too_many_rows=lambda a: dict(a, deleted=dict(original_side_calls=99)),
                 unknown_table=lambda a: dict(a, deleted=dict(original_side_accounts=1)),
                 count_mismatch=lambda a: dict(a, kept_calls=a['kept_calls'] + 1))
    source.answer = edits[fault]
    result = run(root)
    retirement = result['original_side_retirement']
    assert not result['ok'] and not retirement['ok'] and retirement['state'] == 'stopped'
    assert retirement['parts'] == [] and len(source.requests) == 3


def test_a_stop_reports_the_parts_already_retired(repos, monkeypatch):  # noqa: F811
    root, _, source = night(repos, monkeypatch)
    run(root)
    source.night += 1
    answers = iter([lambda a: a, lambda a: dict(a, deleted=dict(original_side_calls=99))])
    source.answer = lambda a: next(answers)(a)
    retirement = run(root)['original_side_retirement']
    assert retirement['state'] == 'stopped' and not retirement['ok']
    assert len(retirement['parts']) == 1 and retirement['rows_removed']['original_side_calls'] == 1


def test_retirement_unavailable_without_the_stage_d_function_removes_nothing(repos, monkeypatch):  # noqa: F811
    root, _, source = night(repos, monkeypatch)
    source.stage_d = False
    run(root)
    source.night += 1
    result = run(root)
    assert result['ok'] and result['original_side_retirement']['state'] == 'retirement_unavailable'
    assert not source.retired


def test_the_migration_is_the_sql_file_and_installs_after_what_it_needs():
    root = Path(__file__).resolve().parents[1]
    mig = root / "supabase" / "migrations" / "20261218120000_original_side_retire_sealed.sql"
    assert mig.read_text() == (root / "sql" / "ad4_original_side_retire_sealed.sql").read_text()
    order = [line.strip() for line in (root / "sql" / "INSTALL_ORDER.txt").read_text().splitlines()
             if line.strip() and not line.strip().startswith("#")]
    for before in ("ad4_70_archive_exemption.sql", "ad4_original_side_source_parts.sql"):
        assert order.index(before) < order.index("ad4_original_side_retire_sealed.sql")


PLAN, LEAVE = 'plan_original_side_texts_v1', 'retire_original_side_texts_v1'


def texts_night(monkeypatch, tmp_path, *, live, held):
    """The live texts no call names, and what the archive holds of each."""
    import json
    left, requests = dict(live), []

    def rpc(name, args=None):
        requests.append((name, args))
        if name == PLAN:
            return dict(schema=1, texts=[dict(entity=t, record_id=k, source_sha256=sides.sha(raw.encode()))
                                         for (t, k), raw in sorted(left.items())[:args['p_limit']]])
        assert name == LEAVE
        for row in args['p_rows']:
            del left[row['entity'], row['record_id']]
        return dict(removed=len(args['p_rows']), kept=0, rows=len(args['p_rows']))

    packets = [dict(table=t, rows=[raw for (name, _), raw in held.items() if name == t]) for t in sides.TEXT_TABLES]
    monkeypatch.setattr(sides, 'rpc', rpc)
    monkeypatch.setattr(sides, 'read', lambda root, commit: dict(payload=json.dumps(dict(packets=packets))))
    monkeypatch.setenv(sides.SEALING_VARIABLE, 'on')
    monkeypatch.setenv(sides.RETIREMENT_VARIABLE, 'on')
    return left, requests, lambda: sides.retire_texts(tmp_path, 'a' * 40)


def _texts(n):
    import json
    return {(t, f'{i:064x}'): json.dumps({sides.ENTITIES[t]: f'{i:064x}', 'text': f'{t} {i}'})
            for t in sides.TEXT_TABLES for i in range(n)}


def test_the_texts_no_live_call_names_leave_once_the_archive_holds_them(monkeypatch, tmp_path):
    texts = _texts(70)
    left, requests, go = texts_night(monkeypatch, tmp_path, live=texts, held=texts)
    assert go() == dict(ok=True, state='retired', removed=140, private_commit='a' * 40)
    assert not left
    assert {a['p_commit'] for n, a in requests if n == LEAVE} == {'a' * 40}
    assert go()['state'] == 'nothing_to_retire'


@pytest.mark.parametrize('fault', ['missing', 'changed'])
def test_a_text_the_archive_lacks_or_holds_differently_stops_it(monkeypatch, tmp_path, fault):
    texts, held = _texts(2), _texts(2)
    key = (sides.TEXT_TABLES[0], f'{1:064x}')
    if fault == 'missing':
        del held[key]
    else:
        held[key] = held[key].replace('text', 'other')
    left, requests, go = texts_night(monkeypatch, tmp_path, live=texts, held=held)
    with pytest.raises(ValueError, match='not in the archive as it is live'):
        go()
    assert left == texts and [n for n, _ in requests] == [PLAN]


def test_texts_stay_while_retirement_is_off(monkeypatch, tmp_path):
    left, requests, go = texts_night(monkeypatch, tmp_path, live=_texts(1), held=_texts(1))
    monkeypatch.setenv(sides.RETIREMENT_VARIABLE, 'off')
    assert go() == dict(ok=True, state='off') and not requests
