"""Void RPC receipts must acknowledge a write without decoding absent JSON."""
import json
import time

import pytest
import requests

import common
import ingest_trades


@pytest.mark.parametrize('job',['P0.4_trade_history',ingest_trades.BACKFILL_JOB])
def test_both_collectors_accept_a_successful_void_progress_receipt(monkeypatch,job):
    calls=[]
    response=requests.Response()
    response.status_code=204
    response._content=b''
    monkeypatch.setattr(common,'_cfg',lambda:{'url':'https://synthetic.test'})
    monkeypatch.setattr(common,'_headers',lambda:{})
    def post(url,**kwargs):
        calls.append((url,json.loads(kwargs['data'])))
        return response
    monkeypatch.setattr(common,'_post',post)
    ingest_trades.preserve_progress(job,{'since':'original'},time.monotonic()+10)
    assert calls==[('https://synthetic.test/rest/v1/rpc/log_ingest',
        {'p_job':job,'p_status':'attention','p_rows':0,
         'p_detail':{'since':'original','phase':'collection_started'}})]


@pytest.mark.parametrize('status,body,expected',[(200,b'{"new":3}',{'new':3}),(200,b'null',None)])
def test_non_void_json_responses_are_unchanged(monkeypatch,status,body,expected):
    response=requests.Response();response.status_code=status;response._content=body
    monkeypatch.setattr(common,'_cfg',lambda:{'url':'https://synthetic.test'})
    monkeypatch.setattr(common,'_headers',lambda:{})
    monkeypatch.setattr(common,'_post',lambda *a,**k:response)
    assert common.rpc('synthetic')==expected


@pytest.mark.parametrize('status',[200,500])
def test_invalid_non_void_body_and_http_failure_still_fail(monkeypatch,status):
    response=requests.Response();response.status_code=status;response._content=b'synthetic failure'
    monkeypatch.setattr(common,'_cfg',lambda:{'url':'https://synthetic.test'})
    monkeypatch.setattr(common,'_headers',lambda:{})
    monkeypatch.setattr(common,'_post',lambda *a,**k:response)
    with pytest.raises(ValueError if status==200 else requests.HTTPError):
        common.rpc('synthetic')


@pytest.mark.parametrize('name', sorted(common.READ_ONLY_RESEARCH_RPCS))
def test_research_input_read_recovers_one_network_timeout_within_its_original_budget(monkeypatch, name):
    clock, calls, waits = [100.], [], []
    response=requests.Response();response.status_code=200;response._content=b'{"state":"not_registered"}'
    monkeypatch.setattr(common.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(common, '_cfg', lambda: {'url':'https://synthetic.test'})
    monkeypatch.setattr(common, '_headers', lambda: {})
    def sleep(seconds):
        waits.append(seconds);clock[0]+=seconds
    monkeypatch.setattr(common.time, 'sleep', sleep)
    def post(*args, **kwargs):
        calls.append(common._request_kwargs(kwargs)['timeout'])
        if len(calls)==1:
            clock[0]+=4
            raise requests.ReadTimeout('input response unavailable')
        return response
    monkeypatch.setattr(common, '_post', post)
    with common.request_deadline(120.):
        assert common.rpc(name, timeout=8)=={'state':'not_registered'}
        assert common._request_end.get()==120.
    assert len(calls)==2 and sum(waits)==.25
    assert calls[0]==4 and calls[1]<(8-4)/2
    assert common._request_end.get() is None


@pytest.mark.parametrize('name', ['shared_weather_freeze','temperature_freeze','temperature_score','temperature_heartbeat','claim_paper_order'])
def test_a_write_or_unreviewed_rpc_is_never_replayed_after_a_timeout(monkeypatch, name):
    calls=[]
    monkeypatch.setattr(common, '_cfg', lambda: {'url':'https://synthetic.test'})
    monkeypatch.setattr(common, '_headers', lambda: {})
    def post(*args, **kwargs):
        calls.append(args);raise requests.ReadTimeout('possibly committed')
    monkeypatch.setattr(common, '_post', post)
    with pytest.raises(requests.ReadTimeout):common.rpc(name, timeout=8)
    assert len(calls)==1


@pytest.mark.parametrize('status', [400,401,402,403,404,409,500])
def test_research_read_does_not_retry_quota_auth_or_sql_errors(monkeypatch, status):
    calls=[]
    response=requests.Response();response.status_code=status;response._content=b'failure'
    monkeypatch.setattr(common, '_cfg', lambda: {'url':'https://synthetic.test'})
    monkeypatch.setattr(common, '_headers', lambda: {})
    monkeypatch.setattr(common, '_post', lambda *a, **k: calls.append(a) or response)
    with pytest.raises(requests.HTTPError):common.rpc('temperature_inputs', timeout=8)
    assert len(calls)==1


def test_research_read_does_not_break_provider_retry_after_or_keep_retrying(monkeypatch):
    calls=[]
    response=requests.Response();response.status_code=429;response._content=b'limited';response.headers['Retry-After']='60'
    monkeypatch.setattr(common, '_cfg', lambda: {'url':'https://synthetic.test'})
    monkeypatch.setattr(common, '_headers', lambda: {})
    monkeypatch.setattr(common, '_post', lambda *a, **k: calls.append(a) or response)
    monkeypatch.setattr(common.time, 'sleep', lambda seconds: pytest.fail('cooldown exceeds budget'))
    with pytest.raises(requests.HTTPError):common.rpc('temperature_inputs', timeout=8)
    assert len(calls)==1
    def failed(*a, **k):calls.append(a);raise requests.ReadTimeout('still unavailable')
    monkeypatch.setattr(common, '_post', failed)
    monkeypatch.setattr(common, '_budget_sleep', lambda seconds: None)
    calls.clear()
    with pytest.raises(requests.ReadTimeout):common.rpc('temperature_inputs', timeout=8)
    assert len(calls)==2


def test_research_read_does_not_reset_an_exhausted_parent_deadline(monkeypatch):
    monkeypatch.setattr(common.time, 'monotonic', lambda: 100.)
    monkeypatch.setattr(common, '_cfg', lambda: {'url':'https://synthetic.test'})
    monkeypatch.setattr(common, '_headers', lambda: {})
    monkeypatch.setattr(common.requests, 'post', lambda *a, **k: pytest.fail('expired request started'))
    with common.request_deadline(99.),pytest.raises(TimeoutError):common.rpc('temperature_inputs', timeout=8)
