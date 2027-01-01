import copy
import paper_settlement as settlement
import paper_worker
import pytest
from paper_settlement import verify

def data():
    band={'condition_id':'condition','token_yes':'yes','token_no':'no'}
    gamma={'conditionId':'condition','closed':True,'umaResolutionStatus':'resolved',
        'clobTokenIds':'["yes","no"]','outcomes':'["Yes","No"]','outcomePrices':'["0","1"]'}
    clob={'condition_id':'condition','closed':True,'accepting_orders':False,
        'tokens':[{'token_id':'yes','winner':False},{'token_id':'no','winner':True}]}
    return band,gamma,clob

def test_final_venue_winner_must_agree_across_both_sources():
    assert verify(*data())=='no'

@pytest.mark.parametrize('legacy', [None, '', 'resolved'])
def test_v2_finality_preserves_raw_receipt_and_requires_clob_agreement(legacy):
    band,gamma,clob=data()
    gamma.pop('umaResolutionStatus')
    if legacy is not None: gamma['umaResolutionStatus']=legacy
    gamma['resolutionStatus']='resolved'
    before=copy.deepcopy(gamma)
    assert verify(band,gamma,clob)=='no'
    assert gamma==before
    clob['tokens'][0]['winner']=True
    with pytest.raises(ValueError,match='disagree'): verify(band,gamma,clob)

@pytest.mark.parametrize('statuses', [
    {}, {'resolutionStatus':'active'}, {'resolutionStatus':'inactive'},
    {'resolutionStatus':'resolved','umaResolutionStatus':'proposed'},
    {'resolutionStatus':'resolved','umaResolutionStatus':'disputed'},
    {'resolutionStatus':'active','umaResolutionStatus':'resolved'},
])
def test_missing_or_conflicting_protocol_finality_blocks_payout(statuses):
    band,gamma,clob=data();gamma.pop('umaResolutionStatus');gamma.update(statuses)
    assert verify(band,gamma,clob) is None

def test_original_side_packet_retains_v2_status_without_inventing_legacy_status(monkeypatch):
    import original_side_paper as worker
    import market_rules
    band,gamma,clob=data();gamma.pop('umaResolutionStatus');gamma['resolutionStatus']='resolved'
    monkeypatch.setattr(worker,'public_json',lambda url,params:
        [gamma] if url.endswith('/markets') else clob if 'clob.' in url else {})
    monkeypatch.setattr(market_rules,'event_rules',lambda event,slug:'original station rules')
    packet=worker.settlement_packet({'identity':{**band,'event_slug':'original-event'}})
    assert packet['gamma']['resolutionStatus']=='resolved'
    assert 'umaResolutionStatus' not in packet['gamma']
    assert verify(band,packet['gamma'],packet['clob'])=='no'

@pytest.mark.parametrize('change',[{'closed':False},{'umaResolutionStatus':'proposed'}, {'outcomePrices':'["0.5","0.5"]'}])
def test_provisional_price_or_void_never_becomes_a_binary_payout(change):
    band,gamma,clob=data();gamma.update(change)
    assert verify(band,gamma,clob) is None

def test_wrong_condition_or_reversed_token_identity_blocks_payment():
    band,gamma,clob=data();gamma['conditionId']='other'
    with pytest.raises(ValueError,match='identity'):verify(band,gamma,clob)
    band,gamma,clob=data();gamma['clobTokenIds']='["no","yes"]'
    with pytest.raises(ValueError,match='identity'):verify(band,gamma,clob)

def test_conflicting_winner_is_not_silently_paid():
    band,gamma,clob=data();clob['tokens'][0]['winner']=True
    with pytest.raises(ValueError,match='disagree'):verify(band,gamma,clob)


def test_closed_markets_build_evidence_without_an_open_position(monkeypatch):
    band,gamma,clob=data()
    band.update({'band_id':'band-1','market_id':'market-1'})
    writes=[];settles=[];logs=[]

    def all_rows(path,params,**kwargs):
        if path=='paper_positions': return []
        if path=='v_proven_conditions': return []
        if path=='markets': return [{'market_id':'market-1','resolution_date':'2026-09-12'}]
        if path=='bands': return [band]
        raise AssertionError(path)

    def rows(path,params=None):
        raise AssertionError(path)

    def venue(url,params):
        return [gamma] if 'gamma-api' in url else clob

    monkeypatch.setattr(settlement,'rest_all',all_rows)
    monkeypatch.setattr(settlement,'rest',rows)
    monkeypatch.setattr(settlement,'upsert',lambda table,rows,key:writes.extend(rows) or len(rows))
    monkeypatch.setattr(settlement,'rpc',lambda fn,args:settles.append(args) or 0)
    monkeypatch.setattr(settlement,'log_run',lambda *args:logs.append(args))
    monkeypatch.setattr(paper_worker,'public_json',venue)

    result=settlement.cycle(budget_seconds=30)
    assert result['evidence_captured']==1
    assert result['positions_settled']==0
    assert writes[0]['winning_token']=='no'
    assert settles==[{'p_band':'band-1','p_proof':writes[0]['proof_id']}]
    assert logs[0][1]=='ok'


@pytest.mark.parametrize('retained', [True, False])
def test_proven_condition_still_settles_held_inventory_after_archive(monkeypatch, retained):
    band,gamma,clob=data(); band.update(band_id='held',market_id='market')
    paid,asked,writes=[],[],[]
    def rows(table,params=None,**kw):
        if table=='paper_positions': return [] if paid else [dict(band_id='held',account_id='desk',side='NO')]
        if table=='v_proven_conditions': return [dict(condition_id='condition')]
        if table=='paper_resolution_evidence':
            return [dict(proof_id='retained-proof',winning_token='no',gamma=gamma,clob=clob)] if retained else []
        raise AssertionError(table)
    monkeypatch.setattr(settlement,'rest_all',rows)
    monkeypatch.setattr(settlement,'_candidate_bands',lambda *a,**kw:[band])
    monkeypatch.setattr(settlement,'upsert',lambda table,rows,key:writes.extend(rows))
    monkeypatch.setattr(settlement,'rpc',lambda fn,args:paid.append((fn,args)) or 1)
    monkeypatch.setattr(settlement,'log_run',lambda *a:None)
    monkeypatch.setattr(paper_worker,'public_json',lambda url,params:asked.append(url) or ([gamma] if 'gamma-api' in url else clob))
    result=settlement.cycle(budget_seconds=30,holdings_only=True)
    assert result['positions_settled']==1 and result['failed']==0
    assert paid[0][0]=='settle_paper_inventory' and paid[0][1]['p_band']=='held'
    assert len(asked)==(0 if retained else 2)
    assert len(writes)==(0 if retained else 1)
    assert result['evidence_captured']==(0 if retained else 1)
    # The next sweep neither refetches an already-proven condition nor pays twice.
    again=settlement.cycle(budget_seconds=30,holdings_only=True)
    assert again['positions_settled']==0 and len(paid)==1


@pytest.mark.parametrize('retained', [True, False])
def test_disagreeing_proof_never_pays_a_proven_held_position(monkeypatch, retained):
    band,gamma,clob=data(); band.update(band_id='held',market_id='market')
    clob['tokens'][0]['winner']=True
    def rows(table,params=None,**kw):
        if table=='paper_positions': return [dict(band_id='held',account_id='desk',side='NO')]
        if table=='v_proven_conditions': return [dict(condition_id='condition')]
        if table=='paper_resolution_evidence':
            return [dict(proof_id='bad-proof',winning_token='no',gamma=gamma,clob=clob)] if retained else []
        raise AssertionError(table)
    monkeypatch.setattr(settlement,'rest_all',rows)
    monkeypatch.setattr(settlement,'_candidate_bands',lambda *a,**kw:[band])
    monkeypatch.setattr(settlement,'upsert',lambda *a:pytest.fail('unverified evidence written'))
    monkeypatch.setattr(settlement,'rpc',lambda *a:pytest.fail('unverified payout'))
    monkeypatch.setattr(settlement,'log_run',lambda *a:None)
    monkeypatch.setattr(paper_worker,'public_json',lambda url,params:[gamma] if 'gamma-api' in url else clob)
    result=settlement.cycle(budget_seconds=30,holdings_only=True)
    assert result['positions_settled']==0 and result['failed']==1


# --------------------------------------------------------------------------
# ARCHIVE TRAVERSAL
#
# The sweep walked resolution_date DESCENDING under a time budget that reaches
# a few hundred bands. One day of markets is 220-560 bands, so it never got
# past the newest day or two - exactly the days UMA has not resolved yet.
# Nothing resolved, so nothing was captured; nothing captured left `existing`
# empty, so the next run restarted at the identical head and re-asked the
# identical unanswerable questions.
#
# Measured on the live database before the fix: paper_resolution_evidence 0
# rows and v_venue_band_resolution 0 rows against 12,868 bands carrying a full
# condition/token identity, with every run logging "ok, bands_checked 204-333,
# evidence_captured 0, failed 0" - a healthy-looking log for a sweep that was
# never arriving anywhere.
# --------------------------------------------------------------------------
def _band(band_id, market_id, condition=None):
    return {'band_id': band_id, 'market_id': market_id,
            'condition_id': condition or 'c-' + band_id,
            'token_yes': 'y-' + band_id, 'token_no': 'n-' + band_id}


@pytest.fixture
def venue_tables(monkeypatch):
    """Scripted reads that honour `order` and `in.()` the way PostgREST does.

    Modelling the ordering matters here: bands are fetched in chunks of 100
    MARKETS, so which bands a budget-limited run reaches is decided by the
    order of the markets read, not by anything in the bands read.
    """
    calls = []

    def go(markets, bands):
        def all_rows(path, params=None, *, order, **kwargs):
            calls.append((path, params, order))
            if path == 'markets':
                keys = [k.split('.')[0] for k in order.split(',')]
                rows = [m for m in markets if _in_window(m, params)]
                for key in reversed(keys):
                    rows = sorted(rows, key=lambda m: m[key],
                                  reverse=order.endswith('.desc'))
                return rows
            if path == 'bands':
                lookup = dict(params.items() if isinstance(params, dict)
                              else params)
                field = 'market_id' if 'market_id' in lookup else 'band_id'
                wanted = lookup[field][len('in.('):-1].split(',')
                return sorted((b for b in bands if b[field] in wanted),
                              key=lambda b: b['band_id'])
            raise AssertionError(path)

        monkeypatch.setattr(settlement, 'rest_all', all_rows)
        return calls

    def _in_window(market, params):
        bounds = dict((v.split('.', 1)[0], v.split('.', 1)[1])
                      for k, v in (params or []) if k == 'resolution_date')
        return bounds['gte'] <= market['resolution_date'] <= bounds['lte']

    return go


def test_the_walk_starts_at_the_newest_day_the_venue_can_still_answer(monkeypatch):
    """Bands are fetched in chunks of 100 MARKETS, so the order of the markets
    read decides which bands a budget-limited run ever sees - about one day's
    worth per run.

    SETTLE_LAG_DAYS drops the days UMA has not ruled on; the freshest day that
    remains is both answerable and the most useful evidence, being what
    advances fact_band_outcome's frontier.

    (Neither ordering was why nothing was ever captured - the Gamma request
    was filtering closed markets out. See the closed=true tests below.)
    """
    markets = [{'market_id': 'm%03d' % i,
                'resolution_date': '2026-04-01' if i < 150 else '2026-09-13'}
               for i in range(200)]
    asked = []

    def all_rows(path, params=None, *, order, **kwargs):
        if path == 'markets':
            return sorted(markets, key=lambda m: m['resolution_date'],
                          reverse=order.startswith('resolution_date.desc'))
        asked.append(params['market_id'])
        return []

    monkeypatch.setattr(settlement, 'rest_all', all_rows)
    settlement._candidate_bands([], days_back=180)

    # Chunks are 100 markets wide, so a small fixture puts both days in the
    # first chunk; what matters is which comes FIRST, because that is the end
    # the budget is spent from.
    first = asked[0]
    assert first.index('m199') < first.index('m000'), \
        'the freshest answerable day must lead the walk, not April'


def test_the_markets_read_is_ordered_newest_first(venue_tables):
    calls = venue_tables([], [])
    settlement._candidate_bands([], days_back=180)
    order = next(order for path, _, order in calls if path == 'markets')
    assert order.startswith('resolution_date.desc')


def test_each_candidate_carries_the_day_it_settles_on(venue_tables):
    """Without the day attached, a skipped band cannot say WHICH end of the
    window it failed at - which is the whole diagnosis."""
    venue_tables([{'market_id': 'm', 'resolution_date': '2026-09-11'}],
                 [_band('b', 'm')])
    picked = settlement._candidate_bands([], days_back=180)
    assert picked[0]['resolution_date'] == '2026-09-11'


def test_markets_are_selected_by_age_not_by_the_local_closed_flag(venue_tables):
    """markets.closed is maintained by the ingest side and goes stale: 100
    markets on 2026-09-04/05 still read false long after the venue had settled
    them. verify() re-checks Gamma and the CLOB, so the stale local column must
    not decide what is even asked about."""
    calls = venue_tables([], [])
    settlement._candidate_bands([], days_back=180)
    params = next(p for path, p, _ in calls if path == 'markets')
    assert not any(k == 'closed' for k, _ in params), \
        'the venue is the authority, not our column'
    bounds = sorted(v.split('.', 1)[0] for k, v in params
                    if k == 'resolution_date')
    assert bounds == ['gte', 'lte'], 'the window is bounded at both ends'


def test_today_is_not_asked_about_because_uma_has_not_ruled_yet(venue_tables):
    import datetime
    calls = venue_tables([], [])
    settlement._candidate_bands([], days_back=180)
    params = next(p for path, p, _ in calls if path == 'markets')
    newest = next(v[len('lte.'):] for k, v in params
                  if k == 'resolution_date' and v.startswith('lte.'))
    assert datetime.date.fromisoformat(newest) <= \
        datetime.date.today() - datetime.timedelta(days=1)


def test_a_proved_condition_never_costs_the_budget_again(venue_tables):
    venue_tables([{'market_id': 'm', 'resolution_date': '2026-08-20'}],
                 [_band('done', 'm', 'proved'), _band('todo', 'm', 'open')])
    picked = settlement._candidate_bands([], days_back=180,
                                         settled_conditions={'proved'})
    assert [b['band_id'] for b in picked] == ['todo'], \
        'a settled day must not consume the run it no longer needs'


def test_open_positions_still_outrank_the_archive(venue_tables):
    venue_tables([{'market_id': 'm', 'resolution_date': '2026-08-20'}],
                 [_band('archive', 'm'), _band('held', 'other')])
    picked = settlement._candidate_bands(['held'], days_back=180)
    assert picked[0]['band_id'] == 'held'


def test_a_budget_limited_run_says_what_it_did_not_reach(monkeypatch):
    """"0 captured" read as "nothing to collect" for days while it actually
    meant "the budget ran out first". The log must tell those apart."""
    monkeypatch.setattr(settlement, 'rest_all',
                        lambda path, params=None, **kw: [])
    monkeypatch.setattr(settlement, '_candidate_bands',
                        lambda *args, **kw: [_band('b%d' % i, 'm')
                                             for i in range(50)])
    logged = []
    monkeypatch.setattr(settlement, 'log_run',
                        lambda *args: logged.append(args))
    monkeypatch.setattr(paper_worker, 'public_json',
                        lambda url, params: [])

    detail = settlement.cycle(budget_seconds=-1)
    assert detail['candidates'] == 50
    assert detail['unreached'] == 50
    assert detail['evidence_captured'] == 0


def test_a_run_that_captures_nothing_names_the_reason(monkeypatch):
    """Zero has now been misread twice: once as "nothing to collect" when the
    budget had run out, and once as "the venue disagrees" when the venue had
    simply forgotten the market. The log must distinguish them."""
    bands = [dict(_band('b%d' % i, 'm'), resolution_date='2026-04-0%d' % (i + 1))
             for i in range(3)]
    monkeypatch.setattr(settlement, 'rest_all',
                        lambda path, params=None, **kw: [])
    monkeypatch.setattr(settlement, '_candidate_bands',
                        lambda *args, **kw: bands)
    monkeypatch.setattr(settlement, 'log_run', lambda *args: None)
    # Gamma returns an empty list: the market is past the venue's retention.
    monkeypatch.setattr(paper_worker, 'public_json', lambda url, params: [])

    detail = settlement.cycle(budget_seconds=30)
    assert detail['evidence_captured'] == 0
    assert detail['skips'] == {'venue_has_no_record': 3}
    assert detail['skip_day_spans']['venue_has_no_record'] == \
        ['2026-04-01', '2026-04-03']
    assert detail['checked_span'] == ['2026-04-01', '2026-04-03']


def test_a_market_awaiting_uma_is_not_confused_with_a_forgotten_one(monkeypatch):
    """Both produce no proof, and they mean opposite things: one is worth
    asking again tomorrow, the other never is."""
    band = dict(_band('b', 'm'), resolution_date='2026-09-14')
    monkeypatch.setattr(settlement, 'rest_all',
                        lambda path, params=None, **kw: [])
    monkeypatch.setattr(settlement, '_candidate_bands',
                        lambda *args, **kw: [band])
    monkeypatch.setattr(settlement, 'log_run', lambda *args: None)
    monkeypatch.setattr(paper_worker, 'public_json', lambda url, params: [
        {'conditionId': band['condition_id'], 'closed': False,
         'umaResolutionStatus': 'proposed'}])

    detail = settlement.cycle(budget_seconds=30)
    assert detail['skips'] == {'not_resolved_yet': 1}


# --------------------------------------------------------------------------
# WHY NO ORDERING COULD EVER HAVE WORKED.
#
# Gamma's /markets EXCLUDES CLOSED MARKETS BY DEFAULT. Asking for a settled
# condition without closed=true returns [] - not an error, not a 404, an empty
# list - so every band looked like one the venue had no record of. The single
# thing this job exists to find was the thing the request filtered out.
#
# Measured against the live API on a real settled band (tokyo 24C, 09-13):
#
#   ?condition_ids=X               -> []
#   ?condition_ids=X&closed=true   -> the market, closed true, uma resolved
#   ?condition_ids=X&active=false  -> []
# --------------------------------------------------------------------------
def test_the_gamma_lookup_asks_for_closed_markets(monkeypatch):
    band, gamma, clob = data()
    band.update({'band_id': 'b', 'market_id': 'm', 'resolution_date': '2026-09-13'})
    gamma['conditionId'] = band['condition_id']
    asked = []

    def venue(url, params):
        asked.append((url, params))
        return [gamma] if 'gamma-api' in url else clob

    monkeypatch.setattr(settlement, 'rest_all', lambda path, params=None, **kw: [])
    monkeypatch.setattr(settlement, '_candidate_bands', lambda *a, **k: [band])
    monkeypatch.setattr(settlement, 'upsert', lambda t, rows, key: len(rows))
    monkeypatch.setattr(settlement, 'rpc', lambda fn, args: 0)
    monkeypatch.setattr(settlement, 'log_run', lambda *a: None)
    monkeypatch.setattr(paper_worker, 'public_json', venue)

    detail = settlement.cycle(budget_seconds=30)
    assert detail['evidence_captured'] == 1

    gamma_call = next(p for url, p in asked if 'gamma-api' in url)
    assert gamma_call.get('closed') == 'true', \
        'without this the venue never returns a settled market at all'


def test_the_stored_source_url_reproduces_the_request_that_was_made(monkeypatch):
    """The proof cites its sources. A citation that returns [] when replayed
    is not a citation."""
    band, gamma, clob = data()
    band.update({'band_id': 'b', 'market_id': 'm'})
    gamma['conditionId'] = band['condition_id']
    writes = []

    monkeypatch.setattr(settlement, 'rest_all', lambda path, params=None, **kw: [])
    monkeypatch.setattr(settlement, '_candidate_bands', lambda *a, **k: [band])
    monkeypatch.setattr(settlement, 'upsert',
                        lambda t, rows, key: writes.extend(rows) or len(rows))
    monkeypatch.setattr(settlement, 'rpc', lambda fn, args: 0)
    monkeypatch.setattr(settlement, 'log_run', lambda *a: None)
    monkeypatch.setattr(paper_worker, 'public_json',
                        lambda url, params: [gamma] if 'gamma-api' in url else clob)

    settlement.cycle(budget_seconds=30)
    gamma_source = next(u for u in writes[0]['source_urls'] if 'gamma-api' in u)
    assert 'closed=true' in gamma_source


# ---------------------------------------------------------------------------
# A HALF-PROVED MARKET IS WORTH NOTHING
#
# v_venue_market_resolution calls a market 'confirmed' only when EVERY one of
# its bands is confirmed and exactly one settled yes, which is the right rule:
# a market missing a band cannot say which band won. fact_band_outcome and
# every scorecard downstream hang off that.
#
# Bands were fetched 100 market ids at a time ordered by band_id, so a run's
# budget landed on ~50 bands across ~50 different markets. Measured on 16 Sep:
# 45 to 64 proofs a day against 561 bands, and confirmed_markets stuck at 0 on
# every day in the window - 156 proofs captured, nothing completed.

def _grouping_fixture(monkeypatch):
    days = ['2026-09-15', '2026-09-14', '2026-09-13']
    markets = [{'market_id': f'm{d}-{i}', 'resolution_date': day}
               for d, day in enumerate(days) for i in range(3)]
    bands = []
    for n, m in enumerate(markets):
        for k in range(3):
            # band_ids deliberately interleaved across markets, which is what
            # made a band_id ordering scatter the budget in the first place.
            bands.append({'band_id': f'b{(k * 100 + n):04d}', 'market_id': m['market_id'],
                          'condition_id': f'c{m["market_id"]}-{k}',
                          'token_yes': 'y', 'token_no': 'n'})

    def fake(path, params, order=None, **kw):
        if path == 'markets':
            return markets
        if path == 'bands':
            if 'band_id' in params:
                return []
            want = params.get('market_id', '').replace('in.(', '').rstrip(')').split(',')
            return [b for b in bands if b['market_id'] in want]
        return []

    monkeypatch.setattr(settlement, "rest_all", fake)
    return markets, bands


def test_the_budget_finishes_markets_instead_of_scattering_across_them(monkeypatch):
    _grouping_fixture(monkeypatch)
    out = settlement._candidate_bands([], 180)
    seq = [(b['resolution_date'], b['market_id']) for b in out]
    switches = sum(1 for a, b in zip(seq, seq[1:]) if a != b)
    assert switches == 8, 'nine markets grouped means eight switches, not one per band'


def test_the_newest_answerable_day_is_still_walked_first(monkeypatch):
    _grouping_fixture(monkeypatch)
    out = settlement._candidate_bands([], 180)
    days = list(dict.fromkeys(b['resolution_date'] for b in out))
    assert days == ['2026-09-15', '2026-09-14', '2026-09-13']


def test_a_held_position_is_settled_before_the_archive(monkeypatch):
    _, bands = _grouping_fixture(monkeypatch)
    held = bands[-1]['band_id']          # last band of the oldest market
    out = settlement._candidate_bands([held], 180)
    assert out[0]['band_id'] == held, 'money at risk outranks the archive sweep'


def test_the_daily_sweep_reads_two_weeks_and_the_whole_window_on_mondays():
    """1 Jan: the 180-day window cost 12.6 MB a run while nothing older than
    nine days was waiting. Shortening it for good would leave a late verdict
    uncollected, so one run a week still walks all of it."""
    import yaml
    from pathlib import Path
    flow = yaml.safe_load(Path('.github/workflows/pipeline_daily.yml').read_text())
    run = next(s['run'] for j in flow['jobs'].values() for s in j['steps']
               if 'paper_settlement.py' in s.get('run', ''))
    assert 'DAYS_BACK=14' in run and '"$(date -u +%u)" = 1' in run and 'DAYS_BACK=180' in run
    assert '--days-back "$DAYS_BACK"' in run
