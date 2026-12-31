"""The hourly tick's checkpoint writer (plan v2 P6.1 / P4.2).

A checkpoint is the ladder the engine published at a fixed moment on the
CITY'S clock. These tests hold the clock arithmetic, the due window, the
market read, the row's own constraints and the time budget to what the plan
says, against an in-memory stand-in for the database and the CLOB.
"""
import datetime as dt
import json
import pathlib

import pytest
import yaml

import probability_engine as pe
import tick

ROOT = pathlib.Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc


def at(s):
    return dt.datetime.fromisoformat(s).replace(tzinfo=UTC)


# --------------------------------------------------------------------------
# the city's clock
# --------------------------------------------------------------------------
def test_the_checkpoints_are_on_the_city_s_clock():
    t = tick.decision_times("2026-09-25", "America/New_York", 15.5)
    assert t["d1_eve"][0] == dt.datetime(2026, 9, 24, 18, 0)
    assert t["d1_eve"][1] == at("2026-09-24T22:00")          # EDT is UTC-4
    assert t["morning"][1] == at("2026-09-25T13:00")
    assert t["noon"][1] == at("2026-09-25T16:00")
    assert t["prepeak_2h"][0] == dt.datetime(2026, 9, 25, 13, 30)
    assert t["prepeak_1h"][0] == dt.datetime(2026, 9, 25, 14, 30)
    assert t["postpeak_1h"][0] == dt.datetime(2026, 9, 25, 16, 30)


def test_a_city_east_of_utc_calls_its_eve_on_the_utc_morning_before():
    t = tick.decision_times("2026-09-25", "Asia/Tokyo", 14.0)
    assert t["d1_eve"][1] == at("2026-09-24T09:00")


def test_a_noon_peak_can_put_peak_checkpoints_before_noon():
    j = tick.decision_times("2026-10-17", "Asia/Riyadh", 12)
    assert j["prepeak_2h"][0].hour == 10
    assert j["prepeak_1h"][0].hour == 11
    assert j["postpeak_1h"][0].hour == 13
    assert j["noon"][1] == at("2026-10-17T09:00")
    m = tick.decision_times("2026-10-17", "Europe/Madrid", 17)
    assert m["prepeak_1h"][0].hour == 16


def test_the_clock_follows_daylight_saving():
    before = tick.decision_times("2026-11-01", "America/New_York", None)["morning"][1]
    after = tick.decision_times("2026-11-02", "America/New_York", None)["morning"][1]
    assert (before.hour, after.hour) == (14, 14)            # 09:00 EST both days
    summer = tick.decision_times("2026-10-31", "America/New_York", None)["morning"][1]
    assert summer.hour == 13                                  # 09:00 EDT


MARKETS = [{"market_id": "m1", "city_key": "nyc", "resolution_date": "2026-09-25", "unit": "F"},
           {"market_id": "m1", "city_key": "nyc", "resolution_date": "2026-09-25", "unit": "F"}]
TZ = {"nyc": "America/New_York"}
PEAK = {("nyc", 9): 15.5}


def test_a_checkpoint_is_due_for_75_minutes_after_its_time():
    due, _ = tick.due_checkpoints(at("2026-09-24T22:35"), MARKETS, TZ, PEAK, set())
    assert [(c, t, k) for c, t, k, _ in due] == [("nyc", "2026-09-25", "d1_eve")], (
        "the duplicated market row is one city-day, and one checkpoint")
    assert tick.due_checkpoints(at("2026-09-24T23:14"), MARKETS, TZ, PEAK, set())[0]
    assert not tick.due_checkpoints(at("2026-09-24T23:15"), MARKETS, TZ, PEAK, set())[0], (
        "75 minutes after is the first moment it is no longer due")


@pytest.mark.parametrize('now,target,zone',[
    ('2026-09-24T13:36','2026-09-25','America/New_York'),
    ('2026-11-06T14:36','2026-11-07','America/New_York'),
    ('2026-11-06T20:36','2026-11-08','Pacific/Auckland'),
    ('2026-11-06T04:06','2026-11-07','Asia/Kolkata'),
])
def test_day_ahead_research_gets_rules_on_its_own_local_clock(now,target,zone):
    market = dict(market_id='research',city_key='city',resolution_date=target)
    assert tick.temperature_rule_days(at(now),[market,market],{'city':zone}) == {('city',target)}
    due=tick.due_checkpoints(at(now),[market],{'city':zone},{},set())[0]
    assert len(due)==1 and due[0][2]=='day_ahead'
    assert due[0][3].hour==9 and due[0][3].date()<dt.date.fromisoformat(target)


def test_day_ahead_rule_window_does_not_backdate_or_fetch_unrelated_days():
    markets=[dict(city_key='nyc',resolution_date=d) for d in ('2026-11-06','2026-11-07','2026-11-08')]
    assert tick.temperature_rule_days(at('2026-11-06T13:59'),markets,{'nyc':'America/New_York'}) == set()
    assert tick.temperature_rule_days(at('2026-11-06T14:00'),markets,{'nyc':'America/New_York'}) == {('nyc','2026-11-07')}
    assert tick.temperature_rule_days(at('2026-11-06T15:14'),markets,{'nyc':'America/New_York'}) == {('nyc','2026-11-07')}
    assert tick.temperature_rule_days(at('2026-11-06T15:15'),markets,{'nyc':'America/New_York'}) == set()
    assert tick.temperature_rule_days(at('2026-11-06T14:36'),markets,{}) == set()
    assert not tick.due_checkpoints(at("2026-09-24T21:59"), MARKETS, TZ, PEAK, set())[0], (
        "a checkpoint is never taken before its time")


def test_a_checkpoint_already_written_is_not_due_again():
    due, _ = tick.due_checkpoints(at("2026-09-24T22:35"), MARKETS, TZ, PEAK,
                                  {("nyc", "2026-09-25", "d1_eve")})
    assert due == []


def test_no_measured_peak_skips_the_peak_checkpoints_and_says_so():
    due, notes = tick.due_checkpoints(at("2026-09-25T17:40"), MARKETS, TZ, {}, set())
    assert due == []
    assert any("no measured peak hour" in n for n in notes)
    with_peak, _ = tick.due_checkpoints(at("2026-09-25T17:40"), MARKETS, TZ, PEAK, set())
    assert [k for _, _, k, _ in with_peak] == ["prepeak_2h"], "13:40 EDT, ten minutes after 13:30"


# --------------------------------------------------------------------------
# the market beside the call
# --------------------------------------------------------------------------
def test_the_best_prices_do_not_depend_on_the_level_order():
    book = {"bids": [{"price": "0.10"}, {"price": "0.30"}, {"price": "0.20"}],
            "asks": [{"price": "0.90"}, {"price": "0.35"}, {"price": "0.50"}],
            "last_trade_price": "0.31"}
    top = tick.book_top(book)
    assert (top["bid"], top["ask"], top["last"]) == (0.30, 0.35, 0.31)
    assert tick.market_price(top) == pytest.approx(0.325)
    assert tick.market_price({"bid": None, "ask": 0.2, "last": 0.15}) == 0.15
    assert tick.market_price({"bid": None, "ask": None, "last": None}) is None


def test_a_one_sided_book_is_held_inside_its_quote():
    """Live 26 Sep: a dead bucket offered at 0.001 with a last trade of 0.999
    was the market's favourite on 970 books. It is worth at most its ask."""
    assert tick.market_price({"bid": None, "ask": 0.001, "last": 0.999}) == 0.001
    assert tick.market_price({"bid": 0.05, "ask": None, "last": 0.01}) == 0.05
    assert tick.market_price({"bid": 0.05, "ask": None, "last": 0.3}) == 0.3
    assert tick.market_price({"bid": None, "ask": 0.3, "last": None}) is None
    assert tick.market_price({"bid": None, "ask": None, "last": 0.4}) == 0.4


def test_books_are_matched_by_asset_id_not_position(monkeypatch):
    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return [{"asset_id": "T2", "bids": [{"price": "0.2"}], "asks": [], "last_trade_price": "0.2"},
                    {"asset_id": "T1", "bids": [{"price": "0.7"}], "asks": [], "last_trade_price": "0.7"}]
    sent = {}

    def fake_post(url, **kw):
        sent["url"], sent["body"] = url, json.loads(kw["data"])
        return R()
    monkeypatch.setattr(tick, "_post", fake_post)
    got = tick.fetch_books({"b1": "T1", "b2": "T2", "b3": None})
    assert sent["url"] == tick.CLOB_BOOKS and len(sent["body"]) == 2, "one request, every token"
    assert got["b1"]["bid"] == 0.7 and got["b2"]["bid"] == 0.2


# --------------------------------------------------------------------------
# the row
# --------------------------------------------------------------------------
def _rows(probs, **extra):
    base = {"centre_c": 21.4, "sigma_c": 1.1, "observed_floor_c": None,
            "input_forecast_run": "2026-09-24T12:00:00+00:00", "pricing_eligible": True}
    base.update(extra)
    return [dict(base, band_id=b, calibrated_prob=p) for b, p in probs.items()]


LOCAL = dt.datetime(2026, 9, 24, 18, 0)


def test_a_row_names_its_full_artifact_version_and_its_raw_forecast():
    """P2.2 (4 Oct): the prediction contract needs the label the call was
    priced from in full - model_path and forecast_model are cut from it - and
    the forecast before correction."""
    label = ("station_correction:station-correction:2026-10-04:da319e41d6+station-mos:"
             "2026-10-04:0656cd4985:open_meteo_forecast:2026-10-04T12:54:43.624+00:00")
    rows = _rows({"b1": 0.4, "b2": 0.6}, forecast_max_c=22.37)
    row, _ = tick.build_row("nyc", "2026-09-25", "d1_eve", LOCAL, rows,
                            ["measurement_layer:q_down0.0200_q_up0.0500:city", "priced_from:" + label],
                            {}, None, "git:abc")
    assert row["priced_from"] == label and row["raw_forecast_c"] == 22.37
    assert row["station"] is None, "no station given, none recorded"
    with_station, _ = tick.build_row("nyc", "2026-09-25", "d1_eve", LOCAL, rows, [], {}, None, "git:abc",
                                     station="KLGA")
    assert with_station["station"] == "KLGA"
    bare, _ = tick.build_row("nyc", "2026-09-25", "d1_eve", LOCAL, _rows({"b1": 0.4, "b2": 0.6}), [],
                             {}, None, "git:abc")
    assert bare["priced_from"] is None and bare["raw_forecast_c"] is None


def test_every_checkpoint_keeps_peak_reference_without_changing_probability_lineage(monkeypatch):
    import copy
    import predictive_primary
    context={'clim_peak_hour':12,'band_ids':['b1','b2']}
    monkeypatch.setattr(predictive_primary,'checkpoint_lineage',lambda *a: {'predictive_context':context})
    reference=dict(city_key='nyc',month=9,peak_hour_local=15.5,n_days=25,
                   timezone='America/New_York',computed_at='2026-09-24T04:00:00Z',source='derived_weather_peak')
    original=copy.deepcopy(context)
    for checkpoint in tick.CHECKPOINTS:
        row,why=tick.build_row('nyc','2026-09-25',checkpoint,LOCAL,_rows({'b1':.4,'b2':.6}),
                              [],{},None,'v',timing_reference=reference)
        assert why is None and row['probs']=={'b1':.4,'b2':.6}
        assert row['predictive_context']['timing_reference']==reference
        assert row['predictive_context']['clim_peak_hour']==12
    assert context==original and 'timing_reference' not in context


def test_a_row_carries_the_ladder_the_top_pick_and_the_market():
    rows = _rows({"b1": 0.2, "b2": 0.5, "b3": 0.3})
    books = {"b1": {"bid": 0.30, "ask": 0.34, "last": 0.3}, "b2": {"bid": 0.2, "ask": 0.24, "last": 0.2}}
    row, why = tick.build_row("nyc", "2026-09-25", "d1_eve", LOCAL, rows,
                              ["priced_from:open_meteo_forecast:2026-09-24T12:00:00+00:00"],
                              books, None, "git:abc")
    assert why is None
    assert row["top_band_id"] == "b2" and row["top_prob"] == 0.5 and row["second_prob"] == 0.3
    assert row["market_top_band_id"] == "b1", "the market favours b1 at 32c against 22c"
    assert row["model_path"] == "forecast" and row["forecast_model"] == "open_meteo_forecast"
    assert row["local_decision_time"] == "2026-09-24T18:00"
    assert row["inputs_ok"] is True and row["block_reason"] is None
    assert row["reading_at"] is None, "no floor, so no reading is claimed"


def test_a_ladder_that_does_not_sum_to_one_is_not_written():
    row, why = tick.build_row("nyc", "2026-09-25", "noon", LOCAL, _rows({"b1": 0.2, "b2": 0.5}),
                              [], {}, None, "v")
    assert row is None and "sums to 0.7" in why


def test_a_blocked_price_is_written_with_its_reason():
    rows = _rows({"b1": 0.5, "b2": 0.5}, pricing_eligible=False, pricing_block_reason="no_skill")
    row, _ = tick.build_row("nyc", "2026-09-25", "noon", LOCAL, rows, [], {}, None, "v")
    assert row["inputs_ok"] is False and row["block_reason"] == "no_skill"


@pytest.mark.parametrize("label,path,model", [
    ("nws:2026-09-24T12:00", "forecast", "nws"),
    ("model:v3:2026-09-24T12:00", "model", "arbdesk_weather_model"),
    ("trajectory:14h:nws:2026-09-24T12:00", "trajectory", "nws"),
    ("trajectory:nws:2026-09-24T12:00", "trajectory", "nws"),
    ("trajectory:09h:model:v3:2026-09-24T12:00", "trajectory+model", "arbdesk_weather_model"),
])
def test_the_path_is_read_from_what_the_engine_did(label, path, model):
    assert tick._path_and_model([f"priced_from:{label}"]) == (path, model)


def test_the_engine_names_the_forecast_it_priced_from():
    src = (ROOT / "scripts" / "probability_engine.py").read_text()
    assert 'reasons.append(f"priced_from:{forecast_label}")' in src


# --------------------------------------------------------------------------
# a whole tick against a stand-in database
# --------------------------------------------------------------------------
@pytest.fixture
def world(monkeypatch):
    w = {"written": [], "logged": [], "held": [], "asked": [], "delay": 0.0, "picks": [], "running": [],
         "published": [], "publish": None, "priced": [],
         "stations": {"rows": 12, "cities": 1, "silent": [], "error": None, "seconds": 0.1}}
    monkeypatch.setattr(tick, "read_stations", lambda now, dry_run=False: dict(w["stations"]))
    monkeypatch.setattr(tick, "get_cities", lambda **kw: [
        {"city_key": "nyc", "timezone": "America/New_York", "unit": "F"}])
    monkeypatch.setattr(pe, "_upcoming_markets", lambda: MARKETS[:1])
    import market_rules
    w['rule_recovery']={'requested':0,'stored':0,'errors':[],'deferred':0}
    monkeypatch.setattr(market_rules,'recover',lambda markets,needed:(markets,dict(w['rule_recovery'])))
    monkeypatch.setattr(pe, "_bands_for_markets", lambda ids: [
        {"band_id": "b1", "market_id": "m1"}, {"band_id": "b2", "market_id": "m1"}])
    monkeypatch.setattr(pe, "_promoted_models", lambda: {})
    monkeypatch.setattr(pe, "_model_forecasts", lambda p: {})
    monkeypatch.setattr(pe, "_warm_caches", lambda: None)

    def price(city, target, unit, bands, *a):
        import time as _t
        w["priced"].append((city, str(target)))
        _t.sleep(w["delay"].get((city, str(target)), 0) if isinstance(w["delay"], dict) else w["delay"])
        probs = {str(b["band_id"]): 1 / len(bands) for b in bands} if bands else {"b1": 0.4, "b2": 0.6}
        if [b["band_id"] for b in bands] == ["b1", "b2"]:
            probs = {"b1": 0.4, "b2": 0.6}
        return (_rows(probs, computed_at="2026-09-24T22:35:05+00:00"), None,
                ["priced_from:nws:2026-09-24T12:00"])
    monkeypatch.setattr(pe, "process_city_day", price)

    def rest(path, params=None):
        if path == "derived_weather_peak":
            return [{"city_key": "nyc", "month": 9, "peak_hour_local": 15.5}]
        if path == "v_city_running_max":
            return list(w["running"])
        if path == "v_current_prediction":
            if isinstance(w["picks"], Exception):
                raise w["picks"]
            return list(w["picks"])
        if path == "bands":
            return [{"band_id": "b1", "token_yes": "T1"}, {"band_id": "b2", "token_yes": "T2"}]
        raise AssertionError(path)
    monkeypatch.setattr(tick, "rest", rest)
    def rest_all(path, params, **kw):
        w["asked"].append((path, params))
        return w["held"]
    monkeypatch.setattr(tick, "rest_all", rest_all)
    monkeypatch.setattr(tick, "fetch_books", lambda tokens: {
        "b1": {"bid": 0.5, "ask": 0.52, "last": 0.5}})

    def upsert(table, rows, on_conflict):
        w["written"].append((table, rows, on_conflict))
        return len(rows)
    monkeypatch.setattr(tick, "upsert", upsert)

    def rpc(fn, params=None, **kw):
        assert fn == "publish_current_ladders"
        w["published"].append(params["p_rows"])
        if isinstance(w["publish"], Exception):
            raise w["publish"]
        return w["publish"] or {"rows": len(params["p_rows"]), "written": len(params["p_rows"]),
                                "not_newer": 0, "refused": []}
    monkeypatch.setattr(tick, "rpc", rpc)
    monkeypatch.setattr(tick, "log_run", lambda *a: w["logged"].append(a))
    # The engine's step (P5.12 part 3a) has its own tests (test_engine_shadow);
    # here it only reports, and w["engine"] says what.
    import engine_shadow
    w["engine"] = {"strategies": 6, "written": 0, "city_days": 0}
    w["engine_kw"] = []

    def record(*a, **k):
        w["engine_kw"].append(k)
        return dict(w["engine"])
    monkeypatch.setattr(engine_shadow, "record", record)
    # The Candidate gate's status read (F.7) starts with the tick; here a token.
    w["status_read"] = object()
    monkeypatch.setattr(engine_shadow, "start_status_read", lambda: w["status_read"])
    # P1.1's candidate in shadow has its own tests (test_variant_shadow); here
    # it only records what the tick handed it.
    import variant_shadow
    w["variants"] = []

    w["variant_counts"] = {"version": variant_shadow.VERSION, "due": 0, "written": 0, "skipped": {}}

    def variants(out, results, *a, **k):
        w["variants"].append((list(out), dict(results), k))
        return dict(w["variant_counts"])
    monkeypatch.setattr(variant_shadow, "record", variants)
    return w


def test_a_tick_writes_one_row_per_due_checkpoint(world):
    out = tick.run(now=at("2026-09-24T22:35"))
    (table, rows, conflict), = world["written"]
    assert table == "prediction_checkpoints" and conflict == tick.ON_CONFLICT
    assert [(r["city_key"], r["checkpoint"], r["top_band_id"], r["market_top_band_id"]) for r in rows] == [
        ("nyc", "d1_eve", "b2", "b1")]
    assert out["written"] == 1 and world["logged"][0][1] == "ok"


def test_overlapping_checkpoints_choose_each_model_and_publish_the_latest(world,monkeypatch):
    import predictive_primary as pp
    due=[('nyc','2026-09-25','noon',dt.datetime(2026,9,25,12)),
         ('nyc','2026-09-25','prepeak_2h',dt.datetime(2026,9,25,12,30))]
    monkeypatch.setattr(tick,'due_checkpoints',lambda *a,**k:(due,[]))
    seen=[]
    def choose(city,target,result,checkpoint=None):
        seen.append((checkpoint,[r['calibrated_prob'] for r in result[0]]))
        q={'b1':.8,'b2':.2} if checkpoint=='noon' else {'b1':.1,'b2':.9}
        return _rows(q,computed_at='2026-09-25T16:35:00Z'),None,['priced_from:matched:'+str(checkpoint)]
    monkeypatch.setattr(pp,'apply',choose)
    tick.run(now=at('2026-09-25T16:35'))
    rows=world['written'][0][1]
    assert [(r['checkpoint'],r['top_band_id']) for r in rows]==[('noon','b1'),('prepeak_2h','b2')]
    assert seen==[('noon',[.4,.6]),('prepeak_2h',[.4,.6])], 'both choices start from the same original baseline'
    assert world['published'][0][0]['checkpoint']=='prepeak_2h'
    assert set(world['variants'][0][2]['checkpoint_results'])=={('nyc','2026-09-25','noon'),('nyc','2026-09-25','prepeak_2h')}


def test_the_variant_shadow_gets_the_rows_written_and_the_engine_s_reasons(world):
    """P1.1's candidate (docs/P11_DA_FLOOR_PREREG.md) is built beside each
    call from the row the tick writes and the pricing behind it, inside the
    tick's budget, and its counts go into the tick's log."""
    out = tick.run(now=at("2026-09-24T22:35"))
    (rows, results, kw), = world["variants"]
    assert [(r["city_key"], r["checkpoint"]) for r in rows] == [("nyc", "d1_eve")]
    assert set(results) == {("nyc", "2026-09-25")}
    assert results[("nyc", "2026-09-25")][2] == ["priced_from:nws:2026-09-24T12:00"]
    assert kw["dry_run"] is False and kw["deadline"] is not None
    assert out["variants"]["version"] == "da_floor:v1"
    assert world["logged"][0][3]["variants"]["version"] == "da_floor:v1"


@pytest.mark.parametrize("counts, status", [
    ({"error": "HTTPError: 503"}, "attention"),
    ({"skipped": {"out_of_time": 2}}, "attention"),
    ({"skipped": {"error": 1}}, "attention"),
    ({"skipped": {"no_day_ahead_call": 3}}, "ok"),     # a pre-registered exclusion
])
def test_a_lost_capture_turns_the_tick_to_attention(world, counts, status):
    """Codex on #303: the checkpoint is written, so no later tick retries
    its shadow row; a row lost to a failure or the clock must show."""
    world["variant_counts"] = dict(world["variant_counts"], **counts)
    tick.run(now=at("2026-09-24T22:35"))
    assert world["logged"][0][1] == status


@pytest.mark.parametrize('key', ['out_of_time', 'model_only_out_of_time'])
def test_missing_engine_coverage_is_attention_without_losing_frozen_calls(world, key):
    world['engine'][key] = 2
    detail = tick.run(now=at('2026-09-24T22:35'))
    assert detail['written'] > 0
    assert detail['coverage_incomplete'] == {key: 2}
    assert world['logged'][0][1] == 'attention'


def test_engine_cannot_spend_the_paired_capture_reserve(world, monkeypatch):
    import common, engine_shadow, variant_shadow
    order = []
    original_engine, original_variants = engine_shadow.record, variant_shadow.record
    def engine(*args, **kwargs):
        order.append('engine')
        assert common._request_end.get() == kwargs['deadline']
        return original_engine(*args, **kwargs)
    def variants(*args, **kwargs):
        order.append('paired')
        assert common._request_end.get() is None
        return original_variants(*args, **kwargs)
    monkeypatch.setattr(engine_shadow, 'record', engine)
    monkeypatch.setattr(variant_shadow, 'record', variants)
    detail = tick.run(now=at('2026-09-24T22:35'), budget_s=140.)
    engine_deadline = world['engine_kw'][0]['deadline']
    paired_deadline = world['variants'][0][2]['deadline']
    assert order == ['engine', 'paired']
    assert paired_deadline - engine_deadline == pytest.approx(tick.PAIRED_CAPTURE_RESERVE_S - 2.)
    assert 'coverage_incomplete' not in detail


def test_pool_wait_keeps_finalization_time_and_does_not_invent_time_after_expiry():
    wait,reserve=tick.pricing_time_left(tick.BUDGET_S,60.)
    assert wait+reserve+60==pytest.approx(tick.BUDGET_S)
    assert reserve==tick.FINALIZE_RESERVE_S
    wait,small=tick.pricing_time_left(45.,5.)
    assert 8<=small<tick.FINALIZE_RESERVE_S and wait+small+5==45
    assert tick.pricing_time_left(45.,50.)[0]==0


def test_slow_freeze_still_leaves_engine_and_paired_capture_time(world,monkeypatch):
    original=tick.freeze_rows
    real=tick.time.monotonic
    offset=[0.]
    def slow(rows,failed):
        result=original(rows,failed)
        offset[0]+=140.  # simulated elapsed time, no sleep or real database write
        return result
    monkeypatch.setattr(tick.time,'monotonic',lambda:real()+offset[0])
    monkeypatch.setattr(tick,'freeze_rows',slow)
    detail=tick.run(now=at('2026-09-24T22:35'))
    assert detail['written']==1 and detail['freeze_s']>=140
    assert world['engine_kw'][0]['deadline']>tick.time.monotonic()
    assert world['variants'][0][2]['deadline']>tick.time.monotonic()
    assert world['logged'][0][1]=='ok'


def test_a_checkpoint_already_held_is_not_priced(world):
    world["held"] = [{"city_key": "nyc", "target_date": "2026-09-25", "checkpoint": "d1_eve"}]
    out = tick.run(now=at("2026-09-24T22:35"))
    assert world["written"] == [] and out["due"] == 0 and out["already_written"] == 1


def test_a_checkpoint_another_version_holds_is_not_written_again(world):
    """4 Oct: the version is the commit, and a commit between two ticks that
    share a checkpoint's window let the second write it again an hour late.
    The question asked of the table names no version."""
    world["held"] = [{"city_key": "nyc", "target_date": "2026-09-25", "checkpoint": "d1_eve"}]
    tick.run(now=at("2026-09-24T22:35"))
    (path, params), = [a for a in world["asked"] if a[0] == "prediction_checkpoints"]
    assert not any(k == "engine_version" for k, _ in params), params
    assert world["written"] == []


def test_work_past_the_budget_is_deferred_and_logged_not_dropped(world, monkeypatch):
    world["delay"] = 2.5
    monkeypatch.setattr(tick.os, "_exit", lambda code: (_ for _ in ()).throw(SystemExit(code)))
    with pytest.raises(SystemExit):
        tick.run(now=at("2026-09-24T22:35"), budget_s=9.0)
    assert world["written"] == []
    status, detail = world["logged"][0][1], world["logged"][0][3]
    assert status == "attention" and detail["deferred"] == ["nyc 2026-09-25"]


def test_the_tick_never_asks_to_overwrite():
    """prediction_checkpoints refuses an UPDATE; merge-duplicates would turn a
    second tick in the same window into a failed batch."""
    src = (ROOT / "scripts" / "tick.py").read_text()
    assert "upsert_replace" not in src and "merge-duplicates" not in src


# --------------------------------------------------------------------------
# the workflow
# --------------------------------------------------------------------------
def _tick_yml():
    return yaml.safe_load((ROOT / ".github" / "workflows" / "tick.yml").read_text())


def test_the_tick_is_one_job_with_no_matrix():
    doc = _tick_yml()
    jobs = doc["jobs"]
    assert len(jobs) == 1, "each job bills its own whole minutes"
    job = next(iter(jobs.values()))
    assert "strategy" not in job and "matrix" not in json.dumps(job)
    assert job["timeout-minutes"] == 25, ("includes bounded finalization, collector backstops, WXPredict shadow, "
                                          "the FreezeLedger / PolyTherm fitted weather steps (19 Dec) and "
                                          "All-City NO (20 Dec) the night pick (24 Dec) prices first (25 Dec) replacement picks (28 Dec) and the one daily method (31 Dec)")
    assert doc["concurrency"] == {"group": "tick", "cancel-in-progress": False}


def test_the_tick_runs_hourly_at_36_on_the_n8n_clock_and_can_be_started_by_hand():
    """Scheduled only after it was timed (35 s cold, 21 s warm, 24 Sep), at
    one fixed minute an hour: :36, so a checkpoint on the hour is 36 minutes
    old when priced and a delayed run still falls inside the 75-minute grace.

    The clock is n8n's, not GitHub's: GitHub's cron started this job once in
    its first seven hourly slots (24 Sep). So tick.yml has no schedule of its
    own, and n8n/P6.1_clock.template.json dispatches it every hour."""
    import re
    triggers = _tick_yml().get(True) or _tick_yml().get("on")
    import test_github_actions as gha
    if "tick.yml" in gha.GITHUB_CRON_FALLBACK:
        # Until n8n's dispatches stop being refused (24 Sep), GitHub's cron is
        # the fallback, at the clock's own minute.
        assert set(triggers) == {"workflow_dispatch", "schedule"}
        assert triggers["schedule"] == [{"cron": "36 * * * *"}]
    else:
        assert set(triggers) == {"workflow_dispatch"}, "a GitHub cron as well would run it twice"
    clock = json.loads((pathlib.Path(__file__).resolve().parents[1] / "n8n" / "P6.1_clock.template.json").read_text())
    sched = next(n for n in clock["nodes"] if n["type"].endswith("scheduleTrigger"))
    assert sched["parameters"]["rule"]["interval"] == [
        {"field": "hours", "hoursInterval": 1, "triggerAtMinute": 36}]
    code = next(n for n in clock["nodes"] if n["name"] == "Due this hour")["parameters"]["jsCode"]
    table = json.loads(re.search(r"const CLOCK = (\[.*?\]);", code).group(1))
    assert {"file": "tick.yml", "hours_utc": "*"} in table


def test_the_deadline_covers_the_budget_inside_the_job_timeout():
    """Until 9 Oct the deadline was 48 s, to keep the job inside one billed
    minute (27 Sep 12:36Z: at 52 s the job ran 62 s; this step began 4 s in,
    the post steps and completion took 6 s). The repository is public from
    9 Oct and the minute is not billed, so what must hold is the job's own
    timeout (Codex on #353): the deadline step starts up to 4 s in, tick.py
    and the steps beside it stop at the deadline, the trade prints' collector
    can wait out its backstop on a hung request, and the post steps take up
    to 6 s. That has to leave a minute of the timeout for the NWS steps,
    which carry no deadline of their own."""
    import re
    import tick
    job = next(iter(_tick_yml()["jobs"].values()))
    step = next(s for s in job["steps"] if s.get("name") == "Deadline")
    deadline_s = int(re.search(r"\+ (\d+) \)\)", step["run"]).group(1))
    assert deadline_s >= tick.BUDGET_S
    collect = next(s for s in job["steps"] if s.get("name") == "Trade prints, collected")
    polls, every = re.search(r"seq 1 (\d+)\); .*?sleep ([\d.]+)", collect["run"]).groups()
    backstop_s = int(polls) * float(every)
    # WXPredict's shadow (13 Oct) runs last with a timeout of its own
    wx = next(s for s in job["steps"] if s.get("name") == "WXPredict on the day, in shadow (wxrd-v2)")
    # FreezeLedger and PolyTherm fitted weather (19 Dec) run in sequence, each with a timeout of its own
    # All-City NO (20 Dec) runs after them with a timeout of its own
    fl = [s for s in job["steps"] if s.get("id") in ("ptw_fit", "ptw_infer", "fl_decide", "ptw_score",
                                                     "fl_settle", "fl_report", "fl_night", "acn_run", "fl_replace", "fl_one", "side_capture")]
    assert len(fl) == 11
    assert (4 + deadline_s + backstop_s + 6 + 60 + int(wx["timeout-minutes"]) * 60
            + sum(int(s["timeout-minutes"]) * 60 for s in fl)) <= int(job["timeout-minutes"]) * 60


def test_the_tick_takes_its_budget_from_the_jobs_deadline():
    """tick.py starts after the checkout and the virtualenv, so 100 s counted
    from its own start could run past TICK_DEADLINE on a slow setup (Codex on
    #353). It takes the nearer of the two, never under the 45 s the anchored
    strategies reached every city-day on (8-9 Oct)."""
    import tick
    assert tick.MIN_BUDGET_S <= tick.BUDGET_S
    assert tick.budget(None) == tick.BUDGET_S
    assert tick.budget("") == tick.BUDGET_S
    assert tick.budget(1_000_500, now_epoch=1_000_000) == tick.BUDGET_S
    assert tick.budget(1_000_070, now_epoch=1_000_000) == 70
    assert tick.budget(1_000_010, now_epoch=1_000_000) == tick.MIN_BUDGET_S
    assert tick.budget(999_000, now_epoch=1_000_000) == tick.MIN_BUDGET_S
    # ...and the script's entry point is what reads it from the job.
    src = (ROOT / "scripts" / "tick.py").read_text()
    main = src[src.index('if __name__ == "__main__":'):]
    assert 'budget_s=budget(os.environ.get("TICK_DEADLINE"))' in main


def test_every_repo_file_the_tick_reads_is_checked_out():
    """The checkout is sparse. From 27 Sep 09:36Z every tick wrote no S10
    shadow row with "no fitted parameters at data/models/remaining_day/
    current.json": the file is committed, but the checkout held only scripts/.

    AND EVERY ONE OF THEM (7 Oct). rd1's late hours (late_hours.json, #325,
    6 Oct) were committed but never checked out: load_late found no file and
    the 16:36Z ticks of 6 and 7 Oct skipped Madrid's post-peak checkpoint with
    "no fit for local hour 18". Every *_PATH s10_shadow defines is read here,
    not a list that has to remember a new one."""
    import s10_shadow
    step = next(s for s in next(iter(_tick_yml()["jobs"].values()))["steps"]
                if str(s.get("uses", "")).startswith("actions/checkout"))
    paths = step["with"]["sparse-checkout"].split()
    root = pathlib.Path(__file__).resolve().parents[1]
    files = {name: value for name, value in vars(s10_shadow).items()
             if name.endswith("_PATH") and isinstance(value, str)}
    assert {"PARAMS_PATH", "CHALLENGER_PATH", "LATE_PATH"} <= set(files), sorted(files)
    for name, path in files.items():
        needed = pathlib.Path(path).resolve().relative_to(root).as_posix()
        assert (root / needed).exists(), (name, needed)
        assert any(needed == p or needed.startswith(p.rstrip("/") + "/") for p in paths), (name, needed)


def test_the_forecast_archive_regime_reads_is_mounted_privately_before_tick():
    """Regime needs complete history below the live database boundary.

    The private mount must provide that dataset before tick starts, retain
    its commit gate, and refuse failed preparation. Actual private-file and
    prune-boundary reads are covered by the historical reader contracts.
    """
    import shlex
    import weather_history
    job = next(iter(_tick_yml()["jobs"].values()))
    steps = job["steps"]
    prep = next(s for s in steps if "scripts/private_capture_prepare.py" in s.get("run", ""))
    args = shlex.split(prep["run"])
    dataset = weather_history.SOURCES["weather_forecasts"]["dataset"]
    assert dataset in args[args.index("--with-history") + 1].split(",")
    assert "--github-env" in args
    assert not prep.get("continue-on-error")
    assert job["env"]["AD4_PRIVATE_ARCHIVE_READ_ROOT"] == job["env"]["AD4_PRIVATE_CAPTURE_ROOT"]
    assert job["env"]["AD4_PRIVATE_ARCHIVE_READ_COMMIT"] == "unavailable"
    tick_step = next(s for s in steps if "private_model_runner.py scripts/tick.py" in s.get("run", ""))
    assert steps.index(prep) < steps.index(tick_step)


def test_dispatch_inputs_never_reach_the_shell_line():
    for step in next(iter(_tick_yml()["jobs"].values()))["steps"]:
        assert "inputs." not in (step.get("run") or ""), step


# --------------------------------------------------------------------------
# the stations, every hour (plan v2 P6.2: n8n's P1.6 retired into the tick)
# --------------------------------------------------------------------------
def test_a_tick_logs_its_station_read_and_a_failed_read_is_attention(world):
    out = tick.run(now=at("2026-09-24T22:35"))
    assert out["observations"]["rows"] == 12 and world["logged"][0][1] == "ok"
    world["logged"].clear(); world["written"].clear()
    world["stations"]["error"] = "ReadTimeout: IEM"
    tick.run(now=at("2026-09-24T22:35"))
    assert world["logged"][0][1] == "attention", "a missed station read must not look healthy"


def test_a_failed_engine_step_is_attention_not_ok(world):
    """27 Sep 15:36Z: the engine decided 78 rows, the insert into decisions was
    refused, and the tick logged "ok" - the failure sat only inside detail.
    A step that fails inside the tick is attention."""
    tick.run(now=at("2026-09-24T22:35"))
    assert world["logged"][0][1] == "ok"
    world["logged"].clear(); world["written"].clear()
    world["engine"] = {"strategies": 6, "written": 0, "error": "HTTPError: 400 Client Error: Bad Request"}
    tick.run(now=at("2026-09-24T22:35"))
    status, detail = world["logged"][0][1], world["logged"][0][3]
    assert status == "attention" and detail["engine"]["error"].startswith("HTTPError")


def test_the_stations_are_read_even_when_no_checkpoint_is_due(world):
    world["held"] = [{"city_key": "nyc", "target_date": "2026-09-25", "checkpoint": "d1_eve"}]
    out = tick.run(now=at("2026-09-24T22:35"))
    assert out["due"] == 0 and out["observations"]["rows"] == 12


def _iem_csv(rows):
    head = "station,valid,tmpf,dwpf,relh,drct,sknt,p01i,skyc1,mslp"
    return "\n".join([head] + rows) + "\n"


def test_read_stations_is_one_request_for_the_board_over_six_hours(monkeypatch):
    import ingest_observations as io
    calls, written = [], []
    monkeypatch.setattr(tick, "get_cities", lambda **kw: [
        {"city_key": "nyc", "icao": "KLGA"}, {"city_key": "london", "icao": "EGLC"}])

    def fetch(station, start, end, since=None, until=None, timeout=300, data=io.DATA):
        calls.append((list(station), start, end, since, until, timeout, data))
        return _iem_csv(["LGA,2026-09-24 20:51,70.0,60.0,70,180,5,0,FEW,1015.0",
                         "EGLC,2026-09-24 21:50,60.0,,,,,,,"])
    monkeypatch.setattr(io, "fetch_station", fetch)
    monkeypatch.setattr(tick, "upsert", lambda t, rows, k: written.append((t, rows, k)) or len(rows))
    monkeypatch.delenv("LIVE_CAPTURE_IEM", raising=False)
    now = at("2026-09-24T22:36")
    out = tick.read_stations(now)
    (stations, start, end, since, until, timeout, data), = calls
    assert stations == ["EGLC", "KLGA"], "one request carries every station"
    assert data == io.FULL_DATA, "every field the training reads, for the live record (WP3)"
    assert since == now - dt.timedelta(hours=6) and until == now
    assert end == dt.date(2026, 9, 25), "day2 is exclusive, so it must be tomorrow"
    assert timeout == tick.STATION_TIMEOUT_S
    (table, rows, key), = written
    assert table == "weather_observations" and key == "city_key,valid_at,source"
    assert rows[0]["city_key"] == "nyc", "a US station answers under its three-letter id"
    assert out["rows"] == 2 and out["cities"] == 2 and out["silent"] == [] and out["error"] is None
    assert out["iem_stale"] == [] and "awc" not in out


def test_read_stations_never_raises(monkeypatch):
    import ingest_observations as io
    import station_fallback
    monkeypatch.setattr(station_fallback, "fetch", lambda *a: ([], {"errors": ["offline"]}))
    monkeypatch.setattr(tick, "get_cities", lambda **kw: [{"city_key": "nyc", "icao": "KLGA"}])

    def boom(*a, **k):
        raise TimeoutError("IEM slow")
    monkeypatch.setattr(io, "fetch_station", boom)
    out = tick.read_stations(at("2026-09-24T22:36"))
    assert out["rows"] == 0 and "TimeoutError" in out["error"]
    monkeypatch.setattr(io, "fetch_station", lambda *a, **k: "Too many requests from your IP address")
    out = tick.read_stations(at("2026-09-24T22:36"))
    assert "rate limited" in out["error"]


def test_a_dry_run_reads_but_writes_no_stations(monkeypatch):
    import ingest_observations as io
    monkeypatch.setattr(tick, "get_cities", lambda **kw: [{"city_key": "nyc", "icao": "KLGA"}])
    monkeypatch.setattr(io, "fetch_station", lambda *a, **k: _iem_csv(["LGA,2026-09-24 20:51,70.0,,,,,,,"]))
    monkeypatch.setattr(tick, "upsert", lambda *a: (_ for _ in ()).throw(AssertionError("wrote in a dry run")))
    assert tick.read_stations(at("2026-09-24T22:36"), dry_run=True)["rows"] == 1


# --------------------------------------------------------------------------
# the current prediction between pricing runs (plan v2.3 P4.9)
# --------------------------------------------------------------------------
F_BANDS = [
    {"band_id": "c-lo", "market_id": "m0", "band_lo": None, "band_hi": 70, "open_low": True, "open_high": False},
    {"band_id": "c70", "market_id": "m0", "band_lo": 70, "band_hi": 72, "open_low": False, "open_high": False},
    {"band_id": "c72", "market_id": "m0", "band_lo": 72, "band_hi": 74, "open_low": False, "open_high": False},
    {"band_id": "c-hi", "market_id": "m0", "band_lo": 74, "band_hi": None, "open_low": False, "open_high": True},
]
TODAY = {"market_id": "m0", "city_key": "nyc", "resolution_date": "2026-09-24", "unit": "F"}
C_725F = (72.5 - 32) * 5 / 9


@pytest.fixture
def same_day(world, monkeypatch):
    """nyc at 22:35Z on 24 Sep: 18:35 local. The d1_eve checkpoint for 25 Sep
    is due; today's market is not, and its pick (70-71 F, priced before any
    reading) has been passed by a 72.5 F reading."""
    monkeypatch.setattr(pe, "_upcoming_markets", lambda: [MARKETS[0], TODAY])
    monkeypatch.setattr(pe, "_bands_for_markets", lambda ids: (
        [b for b in F_BANDS if "m0" in ids]
        + ([{"band_id": "b1", "market_id": "m1"}, {"band_id": "b2", "market_id": "m1"}] if "m1" in ids else [])))
    world["running"] = [{"city_key": "nyc", "local_date": "2026-09-24", "running_max_c": C_725F,
                         "observed_max_today_c": C_725F, "live_source_kind": "station",
                         "running_max_basis": "series", "latest_reading_at": "2026-09-24T22:10:00+00:00"}]
    world["picks"] = [{"city_key": "nyc", "target_date": "2026-09-24", "market_id": "m0", "band_id": "c70",
                       "observed_floor_c": None, "source": "pricing", "priced_at": "2026-09-24T20:37:00+00:00"}]
    return world


def test_a_pick_the_station_passed_is_priced_again_and_published_beside_the_checkpoint(same_day):
    out = tick.run(now=at("2026-09-24T22:35"))
    assert same_day["priced"] == [("nyc", "2026-09-25"), ("nyc", "2026-09-24")], "the checkpoint first"
    (table, rows, _), = same_day["written"]
    assert table == "prediction_checkpoints" and [r["target_date"] for r in rows] == ["2026-09-25"], (
        "a re-price is not a checkpoint")
    (ladders,) = same_day["published"]
    assert [(r["target_date"], r["reason"], r["checkpoint"], r["market_id"]) for r in ladders] == [
        ("2026-09-24", "station_max", None, "m0"), ("2026-09-25", "checkpoint", "d1_eve", "m1")]
    assert ladders[0]["ladder"] == {"c-lo": 0.25, "c70": 0.25, "c72": 0.25, "c-hi": 0.25}
    assert ladders[0]["priced_at"] == "2026-09-24T22:35:05+00:00"
    assert ladders[0]["priced_from"] == "nws:2026-09-24T12:00"
    assert out["current"]["reprice"] == ["nyc 2026-09-24"] and out["current"]["ladders"] == 2
    assert same_day["logged"][0][1] == "ok"
    # the step's own cost is in the detail, apart from the tick's seconds
    assert isinstance(out["current"]["select_s"], float) and isinstance(out["current"]["publish_s"], float)


def test_a_pick_priced_with_that_reading_already_is_left_alone(same_day):
    same_day["picks"][0]["observed_floor_c"] = C_725F
    tick.run(now=at("2026-09-24T22:35"))
    assert same_day["priced"] == [("nyc", "2026-09-25")]
    assert [r["reason"] for r in same_day["published"][0]] == ["checkpoint"]


def test_no_current_picks_readable_is_attention_and_the_checkpoints_still_written(same_day):
    same_day["picks"] = RuntimeError("relation v_current_prediction does not exist")
    out = tick.run(now=at("2026-09-24T22:35"))
    assert [r["checkpoint"] for r in same_day["written"][0][1]] == ["d1_eve"]
    assert same_day["logged"][0][1] == "attention" and "v_current_prediction" in out["current"]["error"]


def test_a_publish_that_fails_or_is_refused_is_attention(same_day):
    same_day["publish"] = RuntimeError("HTTPError: 500")
    out = tick.run(now=at("2026-09-24T22:35"))
    assert same_day["logged"][0][1] == "attention" and out["current"]["error"].startswith("publish_current_ladders")
    same_day["logged"].clear(); same_day["written"].clear()
    same_day["publish"] = {"rows": 2, "written": 1, "not_newer": 0,
                           "refused": [{"city_key": "nyc", "target_date": "2026-09-24", "why": "x"}]}
    tick.run(now=at("2026-09-24T22:35"))
    assert same_day["logged"][0][1] == "attention"


def test_a_dry_run_publishes_nothing(same_day):
    out = tick.run(now=at("2026-09-24T22:35"), dry_run=True)
    assert same_day["published"] == [] and out["current"]["ladders"] == 2


def test_a_re_price_out_of_time_is_not_a_deferred_checkpoint(same_day, monkeypatch):
    same_day["delay"] = {("nyc", "2026-09-24"): 3.0}
    monkeypatch.setattr(tick.os, "_exit", lambda code: (_ for _ in ()).throw(SystemExit(code)))
    with pytest.raises(SystemExit):
        tick.run(now=at("2026-09-24T22:35"), budget_s=10.0)
    status, detail = same_day["logged"][0][1], same_day["logged"][0][3]
    assert detail["deferred"] == [] and detail["current"]["deferred"] == ["nyc 2026-09-24"]
    assert status == "ok", "the checkpoint was written; the re-price waits for the next hour"
    assert [r["reason"] for r in same_day["published"][0]] == ["checkpoint"]


def test_a_same_day_re_price_runs_even_when_no_checkpoint_is_due(same_day):
    same_day["held"] = [{"city_key": "nyc", "target_date": "2026-09-25", "checkpoint": "d1_eve"}]
    out = tick.run(now=at("2026-09-24T22:35"))
    assert out["due"] == 0 and same_day["priced"] == [("nyc", "2026-09-24")]
    assert same_day["written"] == [] and [r["reason"] for r in same_day["published"][0]] == ["station_max"]


def test_a_re_price_selection_that_breaks_never_costs_the_checkpoints(same_day, monkeypatch):
    import current_ladder
    monkeypatch.setattr(current_ladder, "reprice_targets", lambda *a, **k: 1 / 0)
    out = tick.run(now=at("2026-09-24T22:35"))
    assert [r["checkpoint"] for r in same_day["written"][0][1]] == ["d1_eve"]
    assert out["current"]["error"].startswith("re-price selection: ZeroDivisionError")
    assert same_day["logged"][0][1] == "attention"
    assert [r["reason"] for r in same_day["published"][0]] == ["checkpoint"]


def test_an_s10_decision_that_cannot_name_its_call_is_attention(world, monkeypatch):
    """P2.2 part 3: S10 acts on the stored row and names it. A row it cannot
    read back leaves its decisions naming no call, and that must show."""
    import s10_shadow
    monkeypatch.setattr(s10_shadow, "record", lambda *a, **k: {"due": 1, "written": 1, "unrecorded": 0})
    tick.run(now=at("2026-09-24T22:35"))
    assert world["logged"][0][1] == "ok"
    world["logged"].clear(); world["written"].clear()
    monkeypatch.setattr(s10_shadow, "record", lambda *a, **k: {"due": 1, "written": 1, "unrecorded": 1,
                                                               "read_back_error": "HTTPError"})
    tick.run(now=at("2026-09-24T22:35"))
    assert world["logged"][0][1] == "attention"


def test_the_tick_starts_the_status_read_early_and_hands_it_to_the_engine(world):
    """F.7's Candidate gate reads v_city_status_live (about 3 s); the tick starts
    it right after writing this hour's station reports (so a fresh report
    counts; Codex on #330) and before the rest of its work, so it adds no wall
    time, and gives it to the engine, which waits at most GATE_WAIT_S."""
    import inspect
    tick.run(now=at("2026-09-24T22:35"))
    (kw,) = world["engine_kw"]
    assert kw["status_read"] is world["status_read"]
    src = inspect.getsource(tick.run)
    assert src.index("read_stations(") < src.index("start_status_read()") < src.index("_upcoming_markets()")


def test_historical_rehearsal_prepares_primary_at_the_requested_instant(world, monkeypatch):
    import predictive_primary
    seen = []
    def prepare(markets, bands, cities, now, *a, **kw):
        seen.append((now, kw["dry_run"]))
        return {}
    monkeypatch.setattr(predictive_primary, "prepare", prepare)
    instant = at("2026-09-24T22:35")
    tick.run(now=instant, dry_run=True)
    assert seen == [(instant, True)], "a replay must not know captures from the wall-clock future"


def test_freeze_refusal_isolated_to_city(monkeypatch):
    import tick
    rows=[dict(city_key=c,target_date='2026-10-17',checkpoint='noon') for c in ['expired','valid']]
    def write(table,batch,conflict):
        if any(r['city_key']=='expired' for r in batch):
            raise RuntimeError('Freeze refused: completed local day')
        return len(batch)
    monkeypatch.setattr(tick,'upsert',write)
    failed=[]
    assert tick.freeze_rows(rows,failed)==1 and len(failed)==1 and 'expired' in failed[0]


@pytest.mark.parametrize('budget_s',[45.,100.])
def test_primary_receives_actual_remaining_deadline_with_downstream_reserve(world,monkeypatch,budget_s):
    import predictive_primary
    import time
    deadlines=[]
    def prepare(*a,**kw):
        deadlines.append(kw['deadline'])
        return {}
    monkeypatch.setattr(predictive_primary,'prepare',prepare)
    before=time.monotonic()
    tick.run(now=at('2026-09-24T22:35'),dry_run=True,budget_s=budget_s)
    after=time.monotonic()
    assert len(deadlines)==1
    assert before+budget_s-tick.PRIMARY_DOWNSTREAM_RESERVE_S <= deadlines[0]
    assert deadlines[0] <= after+budget_s-tick.PRIMARY_DOWNSTREAM_RESERVE_S


def test_rule_recovery_precedes_authority_capture_and_failures_stay_visible(world,monkeypatch):
    import market_rules,contract_inputs
    steps=[]
    def recover(markets,needed):
        steps.append('rules')
        assert ('nyc','2026-09-25') in needed
        return [dict(m,rules_text='received original rules') for m in markets],dict(world['rule_recovery'])
    def authority(markets,cities,dry_run=False):
        steps.append('authority')
        assert all(m.get('rules_text')=='received original rules' for m in markets)
        return {}
    monkeypatch.setattr(market_rules,'recover',recover)
    monkeypatch.setattr(contract_inputs,'capture',authority)
    world['rule_recovery']['errors']=[{'city':'nyc','error':'source unavailable'}]
    tick.run(now=at('2026-09-24T22:35'))
    assert steps==['rules','authority'] and world['logged'][0][1]=='attention'
    assert world['written'], 'a recovery failure must not suppress independent valid calls'


def test_tick_recovers_day_ahead_rules_and_freezes_the_real_pre_day_call(world,monkeypatch):
    import market_rules
    needed=[]
    def recover(markets,keys):
        needed.append(keys)
        return markets,dict(world['rule_recovery'])
    monkeypatch.setattr(market_rules,'recover',recover)
    tick.run(now=at('2026-09-24T13:36'))
    assert needed == [{('nyc','2026-09-25')}]
    rows=[r for table,batch,*_ in world['written'] if table=='prediction_checkpoints' for r in batch]
    assert len(rows)==1 and rows[0]['checkpoint']=='day_ahead'
    assert rows[0]['local_decision_time']=='2026-09-24T09:00'


def test_all_city_no_settlement_writes_are_on_unless_the_variable_turns_them_off():
    """Hassan, 21 Dec: "turn on all city no writes". The step defaults to `on`; the repository
    variable ACN_SETTLEMENT_WRITES set to anything else turns them off."""
    job = yaml.safe_load((ROOT / ".github" / "workflows" / "tick.yml").read_text())["jobs"]["tick"]
    step = next(s for s in job["steps"] if s.get("id") == "acn_run")
    assert step["env"]["ACN_SETTLEMENT_WRITES"] == "${{ vars.ACN_SETTLEMENT_WRITES || 'on' }}"
