import datetime as dt
from decimal import Decimal
from types import SimpleNamespace

import pytest
import weather_outcomes as w


def test_final_evidence_uses_city_midnight_and_dst():
    utc = dt.timezone.utc
    assert not w.local_day_finished('2026-10-18', 'Asia/Riyadh', dt.datetime(2026,10,18,20,59,tzinfo=utc))
    assert w.local_day_finished('2026-10-18', 'Asia/Riyadh', dt.datetime(2026,10,18,21,tzinfo=utc))
    assert not w.local_day_finished('2026-11-01', 'America/New_York', dt.datetime(2026,11,2,4,59,tzinfo=utc))
    assert w.local_day_finished('2026-11-01', 'America/New_York', dt.datetime(2026,11,2,5,tzinfo=utc))
    with pytest.raises(w.OutcomeError, match='timezone'):
        w.local_day_finished('2026-10-18', None, dt.datetime.now(utc))


def test_long_retry_after_defers_without_retrying_early(monkeypatch):
    calls = []
    session = SimpleNamespace(get=lambda *a, **kw: calls.append(1) or SimpleNamespace(status_code=429, headers={'Retry-After':'120'}))
    monkeypatch.setattr(w.time, 'sleep', lambda _: pytest.fail('must defer instead of sleeping or retrying early'))
    with pytest.raises(w.OutcomeError, match='HTTP 429'):
        w._get(session, 'https://example.test/authority')
    assert len(calls) == 1
    # A different city on the same provider must respect that same wait.
    with pytest.raises(w.OutcomeError, match='cooldown'):
        w._get(session, 'https://example.test/another-city')
    assert len(calls) == 1


def test_auth_failure_is_a_source_failure_with_no_credential_disclosure():
    calls = []
    session = SimpleNamespace(get=lambda *a, **kw: calls.append(kw) or SimpleNamespace(status_code=401))
    with pytest.raises(w.OutcomeError) as exc:
        w._get(session, "https://example.test/authority", params={"token": "secret"})
    assert exc.value.status == "source_unavailable"
    assert "401" in str(exc.value) and "secret" not in str(exc.value)
    assert len(calls) == 1


def test_recovery_request_and_retry_cannot_outlive_budget(monkeypatch):
    import common
    clock = [100.0]
    monkeypatch.setattr(w.time, 'monotonic', lambda: clock[0])
    calls = []
    def get(*args, **kwargs):
        calls.append(kwargs['timeout'])
        return SimpleNamespace(status_code=429, headers={'Retry-After': '20'})
    with common.request_deadline(110):
        with pytest.raises(w.OutcomeError, match='budget') as error:
            w._get(SimpleNamespace(get=get), 'https://example.test')
    assert error.value.status == 'deferred'
    assert calls == [5]
    assert common._request_end.get() is None


@pytest.mark.parametrize('budget', [0, -1, float('nan'), float('inf')])
def test_recovery_rejects_invalid_budget(budget):
    with pytest.raises(ValueError, match='finite and positive'):
        w.run(budget_seconds=budget)


def test_budget_preserves_success_and_defers_unrequested_cities(monkeypatch):
    import common
    clock = [100.0]
    monkeypatch.setattr(w.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(w, 'rest_all', lambda *a, **kw:
                        [{'city_key': c, 'timezone': 'UTC'} for c in ['a', 'b']])
    monkeypatch.setattr(w, '_existing_evidence', lambda _: {})
    monkeypatch.setattr(w, '_unparseable', lambda _: {})
    monkeypatch.setattr(w, '_load_targets', lambda *a:
        [dict(city_key=c, resolution_date='2026-10-20', market_id=c, unit='C', rules_text='rules') for c in ['a', 'b']])
    monkeypatch.setattr(w, 'parse_rule_spec', lambda *a:
                        w.RuleSpec('weather_gov_wrh', 'authority', 'STA', 'https://example.test', 'C', True))
    def collect(*args):
        clock[0] = 178.0
        return w.Outcome(Decimal('25'), None, 'hash', {}, {})
    monkeypatch.setattr(w, 'collect_one', collect)
    writes, logs = [], []
    monkeypatch.setattr(w, 'upsert', lambda table, rows, key: writes.extend((table, r) for r in rows))
    monkeypatch.setattr(w, 'log_run', lambda *a: logs.append(a))
    result = w.run(now=dt.datetime(2026,10,21,8,tzinfo=dt.timezone.utc), budget_seconds=90)
    assert result['captured'] == result['deferred'] == 1 and not result['failures']
    assert {r['city_key'] for _,r in writes} == {'a'}
    assert logs[0][1] == 'partial' and common._request_end.get() is None


def test_intraday_recovery_uses_existing_cadence_without_fitting():
    import yaml
    workflow = yaml.safe_load(open('.github/workflows/pipeline_intraday.yml'))
    steps = workflow['jobs']['intraday']['steps']
    step = next(s for s in steps if s.get('name') == 'Recover recent final weather evidence')
    assert '--budget-seconds 90' in step['run'] and '--days 3' in step['run']
    assert step['timeout-minutes'] == 3 and "dry_run != 'true'" in step['if']
    assert steps.index(step) > next(i for i,s in enumerate(steps) if s.get('name') == 'Bank the ladders just confirmed (P4.7, bands only)')


def test_overnight_scoring_has_one_owner_and_other_slots_still_score():
    import yaml
    intraday=yaml.safe_load(open('.github/workflows/pipeline_intraday.yml'))
    archive=yaml.safe_load(open('.github/workflows/archive_observations.yml'))
    score=next(s for s in intraday['jobs']['intraday']['steps'] if s.get('id')=='scoring')
    assert 'date -u +%H' in score['run']
    # The step itself, run at each slot's hour: only 14:36 scores here.
    import subprocess
    for hour, scores in (('02', False), ('08', False), ('14', True), ('20', False)):
        out=subprocess.run(['bash','-e','-c',f'date() {{ echo {hour}; }}; python() {{ echo SCORED "$@"; }}; '+score['run']],
                           capture_output=True,text=True,check=True).stdout
        assert ('SCORED scripts/run_stage.py' in out) is scores, hour
    assert 'run_stage.py --stage scoring --seconds 200' in score['run']
    assert any(s.get('name')=='Score the original frozen city calls' and
               'predictive_validation.py --score-only' in s.get('run','')
               for job in archive['jobs'].values() for s in job['steps'])


def test_budget_exhausted_during_a_city_is_deferred_without_a_false_source_verdict(monkeypatch):
    monkeypatch.setattr(w,'rest_all',lambda *a,**kw:[{'city_key':c,'timezone':'UTC'} for c in ('a','b')])
    monkeypatch.setattr(w,'_existing_evidence',lambda _: {})
    monkeypatch.setattr(w,'_unparseable',lambda _: {})
    monkeypatch.setattr(w,'_load_targets',lambda *a:[dict(city_key=c,resolution_date='2026-10-20',
        market_id=c,unit='C',rules_text='rules') for c in ('a','b')])
    monkeypatch.setattr(w,'parse_rule_spec',lambda *a:w.RuleSpec('weather_gov_wrh','authority','STA','https://example.test','C',True))
    calls=[]
    def collect(*a):
        calls.append(1)
        if len(calls)>1:
            raise w.OutcomeError('deferred','retry would exceed request budget')
        return w.Outcome(Decimal('25'),None,'hash',{}, {})
    monkeypatch.setattr(w,'collect_with_fallback',collect)
    writes,logs=[],[]
    monkeypatch.setattr(w,'upsert',lambda table,rows,key:writes.extend((table,r) for r in rows))
    monkeypatch.setattr(w,'log_run',lambda *a:logs.append(a))
    result=w.run(now=dt.datetime(2026,10,21,8,tzinfo=dt.timezone.utc),budget_seconds=90)
    assert result['captured']==result['deferred']==1 and result['failures']==0
    assert {r['city_key'] for _,r in writes}=={'a'}
    assert logs[-1][1]=='partial'


def test_provider_wait_is_honoured_and_http_date_is_supported(monkeypatch):
    responses=iter([SimpleNamespace(status_code=429,headers={'Retry-After':'5'}),SimpleNamespace(status_code=200)])
    waits=[]
    monkeypatch.setattr(w.time,'sleep',waits.append)
    assert w._get(SimpleNamespace(get=lambda *a,**kw:next(responses)),'https://example.test').status_code == 200
    assert waits == [5]
    now=dt.datetime(2026,10,18,10,tzinfo=dt.timezone.utc)
    assert w.retry_wait(SimpleNamespace(headers={'Retry-After':'Sun, 18 Oct 2026 10:00:20 GMT'}),0,now)==20


def test_run_records_ongoing_day_without_requesting_final_weather(monkeypatch):
    targets=[{'city_key':'jeddah','resolution_date':'2026-10-18','market_id':'j','rules_text':'rules','unit':'C'},
             {'city_key':'los_angeles','resolution_date':'2026-10-17','market_id':'l','rules_text':'rules','unit':'F'}]
    monkeypatch.setattr(w,'rest_all',lambda *a,**kw:[{'city_key':'jeddah','timezone':'Asia/Riyadh'},
        {'city_key':'los_angeles','timezone':'America/Los_Angeles'}])
    monkeypatch.setattr(w,'_existing_evidence',lambda _: {})
    monkeypatch.setattr(w,'_unparseable',lambda _: {})
    monkeypatch.setattr(w,'_load_targets',lambda *a: targets)
    spec=w.RuleSpec('weather_gov_wrh','named authority','STATION','https://example.test','C',True)
    monkeypatch.setattr(w,'parse_rule_spec',lambda *a:spec)
    called=[]
    def collect(session,spec,day):
        called.append(day)
        return w.Outcome(Decimal('25'),'2026-10-17T12:00:00Z','digest',{}, {})
    monkeypatch.setattr(w,'collect_one',collect)
    writes=[]
    monkeypatch.setattr(w,'upsert',lambda table,rows,key:writes.extend((table,r) for r in rows))
    monkeypatch.setattr(w,'log_run',lambda *a:None)
    result=w.run(now=dt.datetime(2026,10,18,10,tzinfo=dt.timezone.utc))
    assert called == [dt.date(2026,10,17)]
    assert result['captured']==1 and result['not_final']==1 and result['failures']==0
    assert [r['city_key'] for t,r in writes if t=='weather_resolution_evidence']==['los_angeles']


def test_publisher_scope_gap_stays_visible_and_retryable_without_final_evidence(monkeypatch):
    target=dict(city_key='jeddah',resolution_date='2026-10-20',market_id='j',rules_text='saved rules',unit='C')
    monkeypatch.setattr(w,'rest_all',lambda *a,**kw:[{'city_key':'jeddah','timezone':'Asia/Riyadh'}])
    monkeypatch.setattr(w,'_existing_evidence',lambda _: {})
    monkeypatch.setattr(w,'_unparseable',lambda _: {})
    monkeypatch.setattr(w,'_load_targets',lambda *a:[target])
    monkeypatch.setattr(w,'parse_rule_spec',lambda *a:w.RuleSpec('weather_gov_wrh','authority','OEJN','source','C',True))
    def collect(*args):
        raise w.OutcomeError('unsupported_source','Named interface does not publish this station')
    monkeypatch.setattr(w,'collect_one',collect)
    writes,logs=[],[]
    monkeypatch.setattr(w,'upsert',lambda table,rows,key:writes.extend((table,r) for r in rows))
    monkeypatch.setattr(w,'log_run',lambda *a:logs.append(a))
    result=w.run(now=dt.datetime(2026,10,22,tzinfo=dt.timezone.utc))
    assert result['unsupported']==result['needs_attention']==1 and not result['failures']
    assert [table for table,_ in writes]==['weather_resolution_attempts']
    detail=writes[0][1]['detail']
    assert detail['source_scope_unavailable'] and 'rules_sha256' not in detail
    assert logs[0][1]=='attention'


def test_a_verified_first_publication_is_never_repolled_or_replaced(monkeypatch):
    target=dict(city_key='jeddah',resolution_date='2026-10-20',market_id='j',rules_text='saved rules',unit='C')
    monkeypatch.setattr(w,'rest_all',lambda *a,**kw:[{'city_key':'jeddah','timezone':'Asia/Riyadh'}])
    monkeypatch.setattr(w,'_existing_evidence',lambda _:{('jeddah','2026-10-20'):{'record_status':'verified','payload_sha256':'original'}})
    monkeypatch.setattr(w,'_unparseable',lambda _: {})
    monkeypatch.setattr(w,'_load_targets',lambda *a:[target])
    monkeypatch.setattr(w,'collect_one',lambda *a:pytest.fail('the first final publication is frozen'))
    monkeypatch.setattr(w,'upsert',lambda *a:pytest.fail('no historical evidence is rewritten'))
    monkeypatch.setattr(w,'log_run',lambda *a:None)
    assert w.run(now=dt.datetime(2026,10,22,tzinfo=dt.timezone.utc))['already_final']==1


@pytest.mark.parametrize('review,source,day,expected_reviewed', [
    ('awc-clock-evidence-review-v1', 'saved', '2026-10-27', 1),
    ('weather-outcomes-v6', 'saved', '2026-10-27', 0),
    ('awc-clock-evidence-review-v1', 'changed', '2026-10-27', 0),
    ('awc-clock-evidence-review-v1', 'saved', '2026-11-08', 0),
])
def test_reviewed_historical_parse_failure_stays_visible_without_repeated_daily_exit(
        monkeypatch, review, source, day, expected_reviewed):
    target=dict(city_key='buenos_aires',resolution_date=day,market_id='m',rules_text='rules',unit='C')
    monkeypatch.setattr(w,'rest_all',lambda *a,**kw:[{'city_key':'buenos_aires','timezone':'America/Argentina/Buenos_Aires'}])
    monkeypatch.setattr(w,'_existing_evidence',lambda _: {('buenos_aires',day):dict(
        evidence_id='retained-review',record_status='disputed',parser_version=review,
        station_id='SAEZ',source_url='saved')})
    monkeypatch.setattr(w,'_unparseable',lambda _: {})
    monkeypatch.setattr(w,'_load_targets',lambda *a:[target])
    monkeypatch.setattr(w,'parse_rule_spec',lambda *a:w.RuleSpec('aviation_weather_metar','AWC','SAEZ','saved','C',True))
    def collect(*args):
        exc=w.OutcomeError('parse_error','AWC supplementary window contains unreadable or conflicting reports')
        exc.source_url=source
        raise exc
    monkeypatch.setattr(w,'collect_with_fallback',collect)
    writes,logs=[],[]
    monkeypatch.setattr(w,'upsert',lambda table,rows,key:writes.extend((table,r) for r in rows))
    monkeypatch.setattr(w,'log_run',lambda *a:logs.append(a))
    result=w.run(now=dt.datetime(2026,11,10,8,tzinfo=dt.timezone.utc))
    assert result['reviewed_unresolved']==expected_reviewed
    assert result['failures']==1-expected_reviewed and result['needs_attention']==1
    assert logs[-1][1]=='attention'
    assert [table for table,_ in writes]==['weather_resolution_attempts']
    assert writes[0][1]['outcome_status']=='parse_error'
    assert writes[0][1]['detail'].get('review_evidence_id')==('retained-review' if expected_reviewed else None)


def test_evidence_only_workflow_never_fits_or_runs_heavy_steps():
    import yaml
    workflow=yaml.safe_load(open('.github/workflows/pipeline_daily.yml'))
    for step in workflow['jobs']['daily']['steps']:
        if 'uses' in step or step.get('run','').startswith('pip install'):
            continue
        if step.get('name')=='Authoritative weather outcome evidence':
            assert 'OUTCOME_CITIES' in step['env']
            continue
        assert step.get('if')=='${{ false }}' or 'inputs.evidence_only != true' in step['if']
    assert 'inputs.evidence_only != true' in workflow['jobs']['candidate']['if']
