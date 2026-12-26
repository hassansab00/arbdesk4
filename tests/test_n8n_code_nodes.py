"""Execute the n8n workflows' Code nodes and assert what they actually produce.

The JSON in n8n/ is not inert configuration: the Code nodes convert units, map
METAR sky cover to oktas, derive daily maxima from hourly series, and decide
whether a weather alert is new. Importing a workflow into n8n proves it loads;
it does not prove any of that is right.

Runs through tests/n8n/harness.mjs (Node, mocked n8n globals). Skipped where
node is not installed, so the Python suite still runs everywhere.
"""

import json
import re
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS = os.path.join(ROOT, "tests", "n8n", "harness.mjs")
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def test_paper_workflow_confirms_each_stage_not_only_webhook_receipt():
    r=run('P2.2_paper_trades.template.json','plan_P2.2_paper_trades.json')
    assert r['ok'],r
    assert r['outputs']['Summary'][0]['rows']==2


def test_paper_workflow_reports_a_failed_stage_even_if_orders_completed():
    r=run_with('P2.2_paper_trades.template.json','plan_P2.2_paper_trades.json',
        lambda p:p['seed'].update({'Settle positions':{'error':'Source unavailable'}}))
    assert not r['ok'] and r['node']=='Summary'


def test_paper_worker_url_cannot_carry_a_credential():
    r=run_with('P2.2_paper_trades.template.json','plan_P2.2_paper_trades.json',
        lambda p:p['seed']['Config'].update({'worker_url':'https://secret@worker.example.test'}))
    assert not r['ok'] and r['node']=='Validate worker URL'


def run(workflow, plan):
    out = subprocess.run(
        [NODE, HARNESS, os.path.join(ROOT, "n8n", workflow),
         os.path.join(ROOT, "tests", "n8n", plan)],
        capture_output=True, text=True, timeout=60,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.fixture(scope="module")
def p12():
    r = run("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json")
    assert r["ok"], r
    return r["outputs"]


@pytest.fixture(scope="module")
def p13():
    r = run("P1.3_nws_forecast.template.json", "plan_P1.3_nws_forecast.json")
    assert r["ok"], r
    return r["outputs"]


# ------------------------------------------------------------------ P1.2 ---
def test_unchanged_alert_raises_no_event(p12):
    """Phoenix's Excessive Heat Warning is already in live_weather.

    prior_alert arrives from PostgREST as an EMBEDDED resource - a list, not a
    string. Compared unflattened it never equals the current event, so every
    run would re-raise the same alert and P1.1 would email it again.
    """
    events = p12["Build rows"][0]["events"]
    assert [e["city_key"] for e in events] == ["austin"]


def test_new_alert_is_raised_with_mapped_severity(p12):
    ev = p12["Build rows"][0]["events"][0]
    assert ev["kind"] == "nws_alert"
    assert ev["detail"]["event"] == "Heat Advisory"
    assert ev["severity"] == "medium"        # NWS "Moderate" -> AD4 "medium"


def test_standing_alert_still_reaches_live_weather(p12):
    """Not raising an event must not mean forgetting the alert exists."""
    live = {r["city_key"]: r for r in p12["Build rows"][0]["liveRows"]}
    assert live["phoenix"]["nws_alert"] == "Excessive Heat Warning"


def test_fahrenheit_observation_is_converted(p12):
    """unitCode is authoritative: 113F is stored as 45C, not as 113."""
    obs = {o["city_key"]: o for o in p12["Build rows"][0]["observations"]}
    assert obs["phoenix"]["temp_c"] == pytest.approx(45.0, abs=0.05)
    assert obs["phoenix"]["temp_f"] == pytest.approx(113.0, abs=0.05)


def test_cloud_layers_become_oktas(p12):
    """SCT + BKN -> 6, matching scripts/ingest_observations.sky_oktas."""
    obs = {o["city_key"]: o for o in p12["Build rows"][0]["observations"]}
    assert obs["nyc"]["cloud_cover"] == 6
    assert obs["phoenix"]["cloud_cover"] == 0      # CLR


def test_station_column_holds_the_icao(p12):
    """IEM rows store the ICAO; a different form here splits one station."""
    obs = {o["city_key"]: o for o in p12["Build rows"][0]["observations"]}
    assert obs["nyc"]["station"] == "KNYC"
    assert obs["phoenix"]["station"] == "KPHX"


def test_non_us_city_is_recorded_so_it_is_not_asked_again(p12):
    sup = {s["city_key"]: s for s in p12["Build rows"][0]["support"]}
    assert sup["london"]["nws_supported"] is False
    assert sup["nyc"]["nws_grid_wfo"] == "OKX"


def test_city_already_known_non_us_is_never_requested(p12):
    """paris has nws_supported=false, so it costs no HTTP call at all."""
    assert "paris" not in [r["city_key"] for r in p12["Build requests"]]


def test_station_reported_daily_max_is_kept(p12):
    live = {r["city_key"]: r for r in p12["Build rows"][0]["liveRows"]}
    assert live["nyc"]["max_temp_24h_c"] == pytest.approx(31.1)
    assert live["nyc"]["solar_transit_at"] == "2026-09-03T16:57:00+00:00"


# ------------------------------------------------------------------ P1.3 ---
def rows(p13):
    return p13["Build rows"][0]["forecasts"]


def test_partial_days_are_skipped(p13):
    """A day whose hours miss the 12-18 peak window has an understated max.

    Writing it would not just lose a day - it would invent spread against
    Open-Meteo, and v_forecast_divergence turns spread into a wider sigma.
    """
    by_city = {}
    for r in rows(p13):
        by_city.setdefault(r["city_key"], []).append(r["for_date"])
    # miami's series starts at 20:00 local, so "today" is after the peak
    assert "2026-09-03" not in by_city["miami"]
    assert by_city["miami"] == ["2026-09-04", "2026-09-05"]
    assert p13["Build rows"][0]["partial_days"] == 4


def test_temperature_unit_is_honoured_not_assumed(p13):
    """Denver's mock server ignored units=si and answered in Fahrenheit."""
    den = [r for r in rows(p13) if r["city_key"] == "denver"]
    assert den and all(r["forecast_max_c"] == pytest.approx(36.0, abs=0.1) for r in den)


def test_run_at_is_the_nws_issuance_not_now(p13):
    """So re-running between issuances updates rows instead of piling up."""
    assert {r["run_at"] for r in rows(p13) if r["city_key"] == "nyc"} == {
        "2026-09-03T09:12:00+00:00"
    }


def test_lead_days_counts_from_the_local_day_the_series_starts(p13):
    nyc = sorted((r["for_date"], r["lead_days"]) for r in rows(p13) if r["city_key"] == "nyc")
    assert nyc == [("2026-09-03", 0), ("2026-09-04", 1),
                   ("2026-09-05", 2), ("2026-09-06", 3)]


def test_rows_carry_the_model_label_divergence_looks_for(p13):
    assert {r["model"] for r in rows(p13)} == {"nws"}
    assert {r["source"] for r in rows(p13)} == {"api.weather.gov"}


def test_misaligned_responses_refuse_rather_than_mis_attribute():
    """Rows are paired by position. Fewer responses than requests must stop the
    run: silently shifting them would file one city's forecast under another."""
    r = run("P1.3_nws_forecast.template.json", "plan_P1.3_misaligned.json")
    assert r["ok"] is False
    assert r["node"] == "Build rows"
    assert "out of order" in r["error"] or "paired by position" in r["error"]


# ------------------------------------------------- P1.2 units -------------
# weather_observations was filled by IEM METAR, so wind_speed is KNOTS and
# precip is INCHES. api.weather.gov answers in km/h and mm. An unconverted
# value here is wrong without looking wrong, which is the worst kind.
def test_wind_is_converted_to_knots(p12):
    obs = {o["city_key"]: o for o in p12["Build rows"][0]["observations"]}
    assert obs["nyc"]["wind_speed"] == pytest.approx(9.719, abs=0.01)      # 5 m/s
    assert obs["phoenix"]["wind_speed"] == pytest.approx(5.94, abs=0.01)   # 11 km/h


def test_live_weather_wind_is_the_same_knots(p12):
    live = {r["city_key"]: r for r in p12["Build rows"][0]["liveRows"]}
    assert live["phoenix"]["wind_speed_kt"] == pytest.approx(5.94, abs=0.01)


def test_precipitation_is_converted_to_inches(p12):
    obs = {o["city_key"]: o for o in p12["Build rows"][0]["observations"]}
    assert obs["nyc"]["precip"] == pytest.approx(0.1, abs=0.001)           # 2.54 mm


def test_an_unrecognised_unit_is_null_not_the_raw_number(p12):
    """A value whose unit is unknown is not a measurement. Store nothing."""
    obs = {o["city_key"]: o for o in p12["Build rows"][0]["observations"]}
    assert obs["austin"]["wind_speed"] is None


# --------------------------------------------------------------- schedule --
# n8n bills per execution and a Schedule Trigger cannot be told from outside
# n8n not to fire. The gate is what makes activating these workflows safe: it
# asks the database once and, when the answer is no, returns no items - which
# stops every node below it.
#
# The failure mode that matters is not a missed run. It is a gate that fails
# CLOSED: one missing settings row and every workflow silently stops working,
# looking exactly like a broken pipeline.
def gate(plan):
    r = run("P1.2_nws_monitor.template.json", plan)
    assert r["ok"], r
    return r["outputs"]["Stop if skipped"]


def test_a_run_inside_its_interval_is_skipped():
    assert gate("plan_gate_skip.json") == []


def test_a_run_past_its_interval_proceeds():
    assert len(gate("plan_gate_run.json")) == 2


def test_a_missing_rpc_fails_OPEN():
    """sql/ad4_20 may not have been run. That must mean 'run', never 'stop'."""
    assert len(gate("plan_gate_absent.json")) == 2


@pytest.mark.parametrize("body", [
    {},                                   # empty response
    {"run": None},                        # present but unusable
    {"error": "boom"},                    # an error object
])
def test_any_unusable_answer_fails_open(body, tmp_path):
    import copy
    src = json.load(open(os.path.join(ROOT, "tests", "n8n", "plan_gate_run.json")))
    plan = copy.deepcopy(src)
    plan["seed"]["Check schedule"] = body
    name = "plan_gate_generated.json"
    path = os.path.join(ROOT, "tests", "n8n", name)
    try:
        with open(path, "w") as fh:
            json.dump(plan, fh)
        assert len(gate(name)) == 2, f"{body} must not stop the workflow"
    finally:
        if os.path.exists(path):
            os.remove(path)


def test_every_workflow_is_gated():
    """A workflow without the gate runs at full cost on every schedule fire."""
    import glob
    for path in sorted(glob.glob(os.path.join(ROOT, "n8n", "*.json"))):
        f = os.path.basename(path)
        if f.endswith(".snippet.json"):
            continue                      # a fragment, checked separately below
        wf = json.load(open(path))
        names = {n["name"] for n in wf["nodes"]}
        # A workflow with no schedule trigger cannot fire on a schedule, so
        # there is no cost for the gate to prevent - gating it would only put
        # a database round trip in front of a button press. P2.1 is that: you
        # relearn after a run of days has settled, not every six hours.
        if not any(n["type"].endswith("scheduleTrigger") for n in wf["nodes"]):
            assert "Schedule Trigger" not in names, f"{f}: has a schedule and no gate"
            continue
        assert {"Check schedule", "Run now?", "Stop if skipped"} <= names, f"{f} is not gated"
        # and the gate must sit between Config and the work, not beside it
        after_config = [c["node"] for br in wf["connections"]["Config"]["main"] for c in br]
        assert after_config == ["Check schedule"], f"{f}: Config bypasses the gate ({after_config})"


def test_the_gate_snippet_is_the_gate():
    """schedule_gate.snippet.json exists to be pasted into the four P0.x
    workflows that predate should_run(). It is not a workflow - no trigger, no
    Config - but it has to carry the whole gate and be self-contained, because
    it cannot know what the host workflow named its credential node."""
    wf = json.load(open(os.path.join(ROOT, "n8n", "schedule_gate.snippet.json")))
    names = [n["name"] for n in wf["nodes"]]
    assert names == ["Gate config", "Check schedule", "Run now?", "Stop if skipped"]

    blob = json.dumps(wf)
    assert "$('Gate config')" in blob, "the gate must read its own config node"
    assert "$('Config')" not in blob, "it cannot depend on a node the host may not have"

    # chained, so pasting it in gives one path from config to stop
    for a, b in zip(names, names[1:]):
        assert [c["node"] for br in wf["connections"][a]["main"] for c in br] == [b]

    # and it fails OPEN: a missing settings row must not silently disable a job
    decide = next(n for n in wf["nodes"] if n["name"] == "Run now?")
    assert "running anyway" in decide["parameters"]["jsCode"]


# ------------------------------------------------------- P1.4 gridpoint ----
# The raw NWS gridpoint does not speak in the units weather_observations uses,
# and every mismatch here is the dangerous kind: the number stays plausible.
# An overcast day arriving as "100 oktas" or a 25mm forecast stored as 6 inches
# both look like data until something downstream multiplies by them.
@pytest.fixture(scope="module")
def p14():
    r = run("P1.4_nws_gridpoint.template.json", "plan_P1.4_gridpoint.json")
    assert r["ok"], r
    return r["outputs"]["Build rows"][0]["rows"][0]


def test_sky_cover_percent_becomes_oktas(p14):
    """NWS gives 0-100%. weather_observations.cloud_cover is 0-8 oktas, because
    that is what METAR reports. 50% is 4 oktas, not 50."""
    assert p14["cloud_mean"] == pytest.approx(4.0, abs=0.01)


def test_wind_kmh_becomes_knots(p14):
    assert p14["wind_mean"] == pytest.approx(10.0, abs=0.05)


def test_an_accumulating_total_is_not_multiplied_by_its_block_length(p14):
    """The bug this test exists for: 25.4mm forecast over a SIX-HOUR block.

    Expanding the interval to six hourly points and summing gave 6 inches of
    rain where the forecast said one. Temperature over a block means "it is
    22C for each of these hours"; precipitation means "25mm falls across them
    in total", and the two cannot share an expansion rule.
    """
    assert p14["precip_total"] == pytest.approx(1.0, abs=0.001)


def test_instantaneous_series_are_not_divided(p14):
    """The mirror of the above: temperature must NOT be spread across its
    block, or a six-hour 30C forecast would read as 5C."""
    assert p14["forecast_max_c"] == pytest.approx(30.0, abs=0.1)


def test_a_partial_day_is_still_skipped(p14):
    """Same peak-window rule as P1.3: the first local day is missing its
    afternoon, so it is not written - and the run says so, because a day
    silently absent and a day that failed to fetch look identical otherwise."""
    r = run("P1.4_nws_gridpoint.template.json", "plan_P1.4_gridpoint.json")
    out = r["outputs"]["Build rows"][0]
    assert len(out["rows"]) == 1, [x["for_date"] for x in out["rows"]]
    assert out["partial_days"] == 1


def test_columns_match_the_observed_feature_names():
    """The whole design rests on this: a model fitted on observed conditions
    applies to forecast ones only because the names are identical. A rename on
    either side silently decouples them."""
    r = run("P1.4_nws_gridpoint.template.json", "plan_P1.4_gridpoint.json")
    row = r["outputs"]["Build rows"][0]["rows"][0]
    for shared in ("dewpoint_depression_c", "cloud_mean", "wind_mean",
                   "precip_total", "morning_temp_c"):
        assert shared in row, f"{shared} missing — the model could not apply forward"


# --------------------------------------------- P1.2 observation series -----
# P1.2 used to fetch /observations/latest - ONE reading. A daily maximum
# cannot be computed from one reading, which is the number these markets
# settle on, so the NWS feed could never produce the figure it exists for.
def test_the_whole_series_is_archived(p12):
    nyc = [o for o in p12["Build rows"][0]["observations"] if o["city_key"] == "nyc"]
    assert len(nyc) == 4, [o["temp_c"] for o in nyc]
    assert max(o["temp_c"] for o in nyc) == pytest.approx(28.3)


def test_live_weather_takes_the_newest_reading_not_the_first(p12):
    live = {r["city_key"]: r for r in p12["Build rows"][0]["liveRows"]}
    assert live["nyc"]["temp_c"] == pytest.approx(26.9)
    assert live["nyc"]["observed_at"] == "2026-09-04T21:51:00+00:00"


def test_a_single_feature_response_still_works(p12):
    """Not every station answers with a FeatureCollection. The old shape must
    keep working, or switching to the series would break the stations that
    only serve `latest`."""
    phx = [o for o in p12["Build rows"][0]["observations"] if o["city_key"] == "phoenix"]
    assert len(phx) == 1
    assert phx[0]["temp_c"] == pytest.approx(45.0, abs=0.05)


def test_a_series_response_is_not_mistaken_for_a_failed_fetch(p12):
    """The 404 guard predated the series shape: a FeatureCollection has no
    `properties`, so every series response was being counted as a failure and
    dropped. Nothing about that looked wrong from the summary line."""
    assert p12["Build rows"][0]["failed"] == 0
    assert p12["Build rows"][0]["ok"] == 3


def test_every_workflow_file_has_a_row_on_the_workflows_page():
    """A workflow with no row in the UI catalogue has no Run button, no run
    history and no cadence control - it exists only as a file. P1.4 shipped
    that way: registered in settings by sql/ad4_24, invisible in the app.
    """
    import glob
    import re

    page = open(os.path.join(ROOT, "web", "app", "workflows", "page.tsx")).read()
    listed = set(re.findall(r'job: "([^"]+)"', page))

    for path in sorted(glob.glob(os.path.join(ROOT, "n8n", "*.json"))):
        f = os.path.basename(path)
        if f.endswith(".snippet.json"):
            continue
        # P1.2_nws_monitor.template.json -> P1.2_nws_monitor
        job = f.split(".template.")[0].split(".scaffold.")[0]
        assert job in listed, f"{job} has no row on the Workflows page"


def test_every_workflow_file_has_a_cadence_registered():
    """should_run() falls open for an unknown job, so a missing schedule row is
    not fatal - but it does mean the workflow ignores the Workflows page and
    runs on whatever n8n says, which is the thing the gate exists to prevent."""
    import glob

    # Every SQL file, not a hardcoded two: a workflow registered in a new file
    # is registered. Naming the files here made adding one fail a test that was
    # actually satisfied.
    seeded = "".join(open(f).read()
                     for f in sorted(glob.glob(os.path.join(ROOT, "sql", "*.sql"))))
    for path in sorted(glob.glob(os.path.join(ROOT, "n8n", "*.json"))):
        f = os.path.basename(path)
        if f.endswith(".snippet.json"):
            continue
        job = f.split(".template.")[0].split(".scaffold.")[0]
        assert job in seeded, f"{job} has no row in settings.workflow_schedules"


# ------------------------------------------------- failure diagnosis -------
# Both weather workflows failed on a real desk with "37 failed" and nothing
# else. A 403 on the User-Agent, a malformed query and a request that never
# arrived all produced that identical line, and each needs a different fix.
# These hold the workflows to naming which one it was.
import copy
import tempfile


def run_with(workflow, plan_name, mutate):
    plan = json.load(open(os.path.join(ROOT, "tests", "n8n", plan_name)))
    mutate(plan)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(plan, fh)
        path = fh.name
    try:
        out = subprocess.run([NODE, HARNESS, os.path.join(ROOT, "n8n", workflow), path],
                             capture_output=True, text=True, timeout=60)
        return json.loads(out.stdout.strip().splitlines()[-1])
    finally:
        os.unlink(path)


def all_obs(resp):
    def m(plan):
        plan["seed"]["Fetch observation"] = [resp] * len(plan["seed"]["Fetch observation"])
    return m


def test_a_403_says_it_is_the_user_agent():
    """weather.gov refuses a missing or generic User-Agent with 403. That
    response carries a `status` field, so it passes the missing-response test
    AND is not a 404 - it lands in a third branch that the first version of
    this diagnostic did not instrument, and reported 'No detail captured'."""
    r = run_with("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json",
                 all_obs({"status": 403, "title": "Forbidden", "detail": "blocked"}))
    assert r["ok"] is False and r["node"] == "Guard: did anything parse?"
    assert "403" in r["error"] and "User-Agent" in r["error"]
    assert "user_agent" in r["error"], "it must name the Config field to fix"


def test_a_400_says_the_query_was_malformed_not_the_station():
    r = run_with("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json",
                 all_obs({"status": 400, "title": "Bad Request", "detail": 'Parameter "start" is invalid'}))
    assert "400" in r["error"] and "malformed" in r["error"]
    assert "start" in r["error"], "the API's own detail must survive"


def test_a_request_that_never_arrived_is_not_blamed_on_the_data():
    r = run_with("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json",
                 all_obs({"error": "ETIMEDOUT connect to api.weather.gov:443"}))
    assert "never completed" in r["error"] and "ETIMEDOUT" in r["error"]
    assert "network" in r["error"] or "timeout" in r["error"]


def test_an_unrecognised_shape_shows_the_body():
    """When nothing matches, print what actually came back rather than guess."""
    r = run_with("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json",
                 all_obs({"foo": "bar"}))
    assert '{"foo":"bar"}' in r["error"]


def test_the_failure_names_the_city_and_the_url():
    """Without these the operator cannot reproduce it in a browser."""
    r = run_with("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json",
                 all_obs({"status": 403, "title": "Forbidden"}))
    assert "nyc" in r["error"]
    assert "api.weather.gov/stations/KNYC/observations" in r["error"]


def test_the_start_parameter_has_no_fractional_seconds():
    """toISOString() appends milliseconds. api.weather.gov documents ISO8601
    and accepts a plain Z timestamp; the milliseconds are one more thing that
    can be rejected for no benefit."""
    r = run_with("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json",
                 all_obs({"status": 403}))
    import re
    assert re.search(r"start=\d{4}-\d{2}-\d{2}T\d{2}%3A\d{2}%3A\d{2}Z", r["error"]), r["error"]


def test_p13_points_failure_names_the_cause_and_blames_p12_first():
    """P1.3 falls back to the grid ids P1.2 caches. With no cached grid - which
    is what a desk looks like when P1.2 has never succeeded - it must say so,
    because fixing P1.3 alone would achieve nothing."""
    def m(plan):
        for c in plan["seed"]["Load cities"]:
            c["nws_grid_wfo"] = c["nws_grid_x"] = c["nws_grid_y"] = None
        plan["seed"]["Fetch point"] = [{"status": 403, "title": "Forbidden"}] * 4
        plan["seed"]["Fetch hourly forecast"] = []
    r = run_with("P1.3_nws_forecast.template.json", "plan_P1.3_nws_forecast.json", m)
    assert r["ok"] is False and r["node"] == "Build forecast urls"
    assert "403" in r["error"] and "User-Agent" in r["error"]
    assert "P1.2" in r["error"], "it must point at the workflow that is actually broken"


# ------------------------------------------- the geo+json decode bug -------
# THE ACTUAL CAUSE of "37 failed" in both P1.2 and P1.3, found only after the
# diagnostic above was added and still could not be read.
#
# n8n's HTTP node autodetects the response format from Content-Type, testing
# `contentType.includes('application/json')`. api.weather.gov answers
# `application/geo+json`, which does not contain that substring, so every
# response was decoded as TEXT and reached the Code nodes as
# `{ data: "{\"properties\":..." }` - no properties, no status, no title.
# Not a 404, not an error, nothing to report. Every city, every run, forever.

WEATHER_GOV_FETCHES = {
    "P1.2_nws_monitor.template.json": ["Fetch observation", "Fetch alerts", "Fetch point"],
    "P1.3_nws_forecast.template.json": ["Fetch point", "Fetch hourly forecast"],
    "P1.4_nws_gridpoint.template.json": ["Fetch gridpoint"],
}


@pytest.mark.parametrize("workflow,nodes", sorted(WEATHER_GOV_FETCHES.items()))
def test_weather_gov_fetches_ask_for_json_explicitly(workflow, nodes):
    """Autodetect is wrong for every api.weather.gov endpoint. Say json."""
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    by_name = {n["name"]: n for n in d["nodes"]}
    for name in nodes:
        n = by_name[name]
        assert n["type"] == "n8n-nodes-base.httpRequest", name
        resp = n["parameters"].get("options", {}).get("response", {}).get("response", {})
        assert resp.get("responseFormat") == "json", (
            f"{workflow} / {name} leaves the response format to autodetect, which "
            f"decodes application/geo+json as text")


def test_a_text_decoded_body_is_parsed_anyway():
    """Belt and braces: the option above is the fix, but an n8n build that
    ignores it must not put the desk back where it was."""
    def m(plan):
        plan["seed"]["Fetch point"] = [
            {"data": json.dumps(p)} for p in plan["seed"]["Fetch point"]]
    r = run_with("P1.3_nws_forecast.template.json", "plan_P1.3_nws_forecast.json", m)
    assert r["ok"], r
    urls = [i["hourly_url"] for i in r["outputs"]["Build forecast urls"]]
    assert urls and all("api.weather.gov" in u for u in urls), urls


def test_a_text_decoded_observation_series_is_parsed_anyway():
    def m(plan):
        for key in ("Fetch observation", "Fetch alerts", "Fetch point"):
            plan["seed"][key] = [{"data": json.dumps(p)} for p in plan["seed"][key]]
    r = run_with("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json", m)
    assert r["ok"], r
    assert r["outputs"]["Build rows"][0]["n_obs"] > 0


def test_a_text_body_that_is_not_json_names_the_response_format_setting():
    """The one shape asJson() cannot rescue - a body that is not JSON at all -
    and the message must say which node to change, not print the count again.

    The cached grid is cleared too: with it, P1.3 assembles the URL itself and
    never notices, which is the whole point of that fallback existing."""
    def m(plan):
        for c in plan["seed"]["Load cities"]:
            c["nws_grid_wfo"] = c["nws_grid_x"] = c["nws_grid_y"] = None
        n = len(plan["seed"]["Fetch point"])
        plan["seed"]["Fetch point"] = [{"data": "<html>503 Service Unavailable</html>"}] * n
        plan["seed"]["Fetch hourly forecast"] = []
    r = run_with("P1.3_nws_forecast.template.json", "plan_P1.3_nws_forecast.json", m)
    assert r["ok"] is False and r["node"] == "Build forecast urls", r
    first = r["error"].splitlines()[0]
    assert "TEXT" in first and "Response Format" in first, first


@pytest.mark.parametrize("workflow,plan,seed,key", [
    ("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json",
     "Fetch observation", "Fetch observation"),
    ("P1.3_nws_forecast.template.json", "plan_P1.3_nws_forecast.json",
     "Fetch point", "Fetch point"),
])
def test_the_first_line_carries_the_cause_not_the_count(workflow, plan, seed, key):
    """n8n's error banner shows ONE line, and one line is what gets pasted into
    a bug report. Three times the reason sat below a blank line, unread, while
    "37 failed" was reported as if it were the diagnosis."""
    def m(p):
        p["seed"][seed] = [{"status": 403, "title": "Forbidden"}] * len(p["seed"][seed])
        if workflow.startswith("P1.3"):
            for c in p["seed"]["Load cities"]:
                c["nws_grid_wfo"] = c["nws_grid_x"] = c["nws_grid_y"] = None
            p["seed"]["Fetch hourly forecast"] = []
    r = run_with(workflow, plan, m)
    assert r["ok"] is False
    first = r["error"].splitlines()[0]
    assert "403" in first and "User-Agent" in first, first
    assert not first.startswith("Parsed 0"), first
    assert not first.startswith("No forecast URLs"), first


# ------------------------------------------- a refused write is not a run ---
# The workflows ran, reported healthy, and wrote nothing. Every write node
# carries onError=continueRegularOutput, so a 401/42501 was walked straight
# past and only the LAST node in the chain showed an error. Reads worked
# because anon is granted SELECT; every write was refused because it is
# granted nothing else.

WRITE_NODES = {
    "P1.1_live_weather_alerts.template.json": ["Mark Notified"],
    "P1.2_nws_monitor.template.json": ["Write observations", "Write live_weather",
                                       "Save NWS ids", "Raise alerts"],
    "P1.3_nws_forecast.template.json": ["Write forecasts", "Save NWS ids"],
    "P1.4_nws_gridpoint.template.json": ["Write forecast features"],
}


@pytest.mark.parametrize("workflow,nodes", sorted(WRITE_NODES.items()))
def test_write_nodes_return_the_body_instead_of_throwing(workflow, nodes):
    """Without neverError the refusal is an exception that onError swallows,
    leaving nothing to read and nothing to report."""
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    by = {n["name"]: n for n in d["nodes"]}
    for name in nodes:
        resp = by[name]["parameters"].get("options", {}).get("response", {}).get("response", {})
        assert resp.get("neverError") is True, f"{workflow} / {name}"


@pytest.mark.parametrize("workflow,nodes", sorted(WRITE_NODES.items()))
def test_the_summary_refuses_to_report_success_on_a_refused_write(workflow, nodes):
    code = json.load(open(os.path.join(ROOT, "n8n", workflow)))["nodes"]
    code = [n for n in code if n["name"] == "Summary"][0]["parameters"]["jsCode"]
    assert "DID THE DATABASE ACTUALLY TAKE IT?" in code, workflow
    for name in nodes:
        assert json.dumps(name) in code, f"{workflow} does not check {name}"


def test_a_refused_write_sends_you_to_the_grants_not_the_key():
    """A 42501 at a write used to be reported as "this is the anon key". It is
    not - the key's role is now read out of the key itself at "Run now?", so by
    the time a write is refused the key has already been cleared and the cause
    is the DATABASE: service_role has no INSERT. Naming the wrong half of that
    cost a day, so the message points at sql/ad4_38_grants.sql instead."""
    def m(plan):
        plan["seed"]["Write observations"] = [{
            "code": "42501", "details": None, "hint": None,
            "message": "permission denied for table weather_observations"}]
    r = run_with("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json", m)
    assert r["ok"] is False and r["node"] == "Summary", r
    first = r["error"].splitlines()[0]
    assert "ad4_38_grants.sql" in first, first
    assert "service_role has no INSERT" in first, first
    assert "Nothing was written" in first, first


def test_a_missing_table_is_not_reported_as_a_permission_problem():
    def m(plan):
        plan["seed"]["Write observations"] = [{
            "code": "42P01", "details": None, "hint": None,
            "message": 'relation "public.weather_observations" does not exist'}]
    r = run_with("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json", m)
    assert r["ok"] is False and r["node"] == "Summary", r
    assert "no such table" in r["error"], r["error"]
    assert "ad4_98_ui_health.sql" in r["error"], r["error"]


def test_a_clean_run_is_not_flagged():
    r = run("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json")
    assert r["ok"], r
    assert r["outputs"]["Summary"][0]["rows"] > 0


def test_the_gate_stops_on_a_permission_error_rather_than_failing_open():
    """The gate fails OPEN on an unreachable RPC, which is right. 42501 is not
    unreachable - it is proof the key cannot write, on the first node that can
    show it, two nodes before any data is touched. Failing open on THAT answer
    is what let a whole run look healthy while writing nothing."""
    r = run("P1.2_nws_monitor.template.json", "plan_gate_denied.json")
    assert r["ok"] is False and r["node"] == "Run now?", r
    assert "ad4_38_grants.sql" in r["error"], r["error"]
    assert "service_role" in r["error"], r["error"]


@pytest.mark.parametrize("workflow", sorted(
    [f for f in os.listdir(os.path.join(ROOT, "n8n")) if f.endswith(".json")]))
def test_every_gate_carries_the_permission_check(workflow):
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    gate = [n for n in d["nodes"] if n["name"] == "Run now?"]
    if not gate:
        pytest.skip("no schedule gate in this file")
    assert "42501" in gate[0]["parameters"]["jsCode"], workflow


# ------------------------------------------------------------- P2.1 --------


def test_p21_runs_the_whole_learning_chain_by_default():
    r = run("P2.1_relearn.template.json", "plan_P2.1_chain.json")
    assert r["ok"], r
    out = r["outputs"]["Build dispatches"]
    assert [o["stage"] for o in out] == ["evidence", "correction", "prediction"]
    assert [o["file"] for o in out] == [
        "pipeline_daily.yml", "weather_model.yml", "pipeline_intraday.yml"]
    assert out[0]["url"] == (
        "https://api.github.com/repos/hassansab00/arbdesk4/actions/workflows/"
        "pipeline_daily.yml/dispatches")


def test_p21_only_actually_reaches_the_webhook_body():
    """`only` was read off $input, which is "Check config" passing Config
    through - so it was undefined every time and the Workflows page's "run
    this one Action" button silently ran the whole three-stage chain."""
    r = run("P2.1_relearn.template.json", "plan_P2.1_only.json")
    assert r["ok"], r
    out = r["outputs"]["Build dispatches"]
    assert [o["stage"] for o in out] == ["backtest"]
    assert out[0]["file"] == "backtest.yml"


def test_p21_names_what_it_can_start_when_only_is_wrong():
    r = run("P2.1_relearn.template.json", "plan_P2.1_only_bad.json")
    assert r["ok"] is False and r["node"] == "Build dispatches", r
    assert "not_a_stage" in r["error"] and "evidence" in r["error"]


def test_p21_refuses_a_token_left_in_config():
    """Plan v2 P6.4: the token lives in the n8n credential "AD4 GitHub
    Actions", which is encrypted and never leaves in an export. A Config field
    is plain text in both, so one found there is refused rather than used."""
    r = run("P2.1_relearn.template.json", "plan_P2.1_token_in_config.json")
    assert r["ok"] is False and r["node"] == "Check config", r
    assert "AD4 GitHub Actions" in r["error"], r["error"]
    assert "NOWHERE ELSE" in r["error"]
    assert "notarealtoken" not in r["error"], "the error must never echo the token"


def test_p21_dispatches_with_the_credential_and_config_holds_no_token():
    d = json.load(open(os.path.join(ROOT, "n8n", "P2.1_relearn.template.json")))
    by = {n["name"]: n for n in d["nodes"]}
    names = [a["name"] for a in by["Config"]["parameters"]["assignments"]["assignments"]]
    assert "github_token" not in names, names
    disp = by["Dispatch"]
    assert disp["parameters"]["authentication"] == "genericCredentialType"
    assert disp["parameters"]["genericAuthType"] == "httpHeaderAuth"
    assert disp["credentials"]["httpHeaderAuth"]["name"] == "AD4 GitHub Actions"
    headers = [h["name"].lower() for h in disp["parameters"]["headerParameters"]["parameters"]]
    assert "authorization" not in headers, "the credential sends it; an expression must not"


@pytest.mark.parametrize("workflow", sorted(
    [f for f in os.listdir(os.path.join(ROOT, "n8n")) if f.endswith(".template.json")]))
def test_every_webhook_needs_a_header_key(workflow):
    """Plan v2 P6.4. An n8n webhook with no auth can be started by anyone who
    learns its URL, and allowedOrigins "*" let any web page do it from a
    visitor's browser. The platform calls them from its server only
    (web/app/api/operator), sending X-AD4-Key, so every webhook checks it."""
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    hooks = [n for n in d["nodes"] if n["type"] == "n8n-nodes-base.webhook"]
    if not hooks:
        pytest.skip("no webhook in this file")
    for n in hooks:
        assert n["parameters"].get("authentication") == "headerAuth", (workflow, n["name"])
        assert "httpHeaderAuth" in (n.get("credentials") or {}), (workflow, n["name"])
        assert "allowedOrigins" not in (n["parameters"].get("options") or {}), (workflow, n["name"])


def test_p21_waits_as_long_between_stages_as_config_says():
    """The request node held a hardcoded 240000ms while Config said 420s and
    the Summary reported 420s. Two of the three were wrong."""
    d = json.load(open(os.path.join(ROOT, "n8n", "P2.1_relearn.template.json")))
    by = {n["name"]: n for n in d["nodes"]}
    interval = (by["Dispatch"]["parameters"]["options"]["batching"]["batch"]
                ["batchInterval"])
    assert "seconds_between_stages" in str(interval), interval

    r = run("P2.1_relearn.template.json", "plan_P2.1_chain.json")
    assert r["outputs"]["Build dispatches"][0]["wait_seconds"] == 420


# ------------------------------------------------------------- P3.1 --------


def test_p31_routes_on_config_not_on_the_schedule_gate():
    """The Switch's input is "Stop if skipped", whose items are the gate's own
    {run, scope, reason} decision. Reading $json.digest_kind there gave
    undefined, NEITHER branch matched, and the workflow built no digest at
    all - on every scheduled run, silently."""
    d = json.load(open(os.path.join(ROOT, "n8n", "P3.1_email_digests.template.json")))
    sw = [n for n in d["nodes"] if n["name"] == "Which digest?"][0]
    lefts = [c["leftValue"]
             for r in sw["parameters"]["rules"]["values"]
             for c in r["conditions"]["conditions"]]
    assert lefts, sw
    for left in lefts:
        assert "$('Config')" in left, left
        assert left != "={{ $json.digest_kind }}"


def test_p31_morning_brief_renders_every_opportunity_with_its_volume():
    r = run("P3.1_email_digests.template.json", "plan_P3.1_morning.json")
    assert r["ok"], r
    out = r["outputs"]["Render HTML"][0]
    assert out["subject"] == "AD4 Morning Brief"
    assert "New York" in out["html"] and "London" in out["html"]
    assert "$12.4k" in out["html"]          # volume, not just depth
    assert "1 on thin-volume bands" in out["html"]


def test_p31_eod_report_renders_net_pnl_by_strategy():
    r = run("P3.1_email_digests.template.json", "plan_P3.1_eod.json")
    assert r["ok"], r
    out = r["outputs"]["Render HTML"][0]
    assert out["subject"] == "AD4 End of Day Report"
    assert "mean_reversion" in out["html"] and "41.50" in out["html"]


def test_p31_says_sent_only_when_it_really_could_send():
    r = run("P3.1_email_digests.template.json", "plan_P3.1_morning.json")
    s = r["outputs"]["Summary"][0]
    assert s["status"] == "ok" and s["rows"] == 1
    assert "sent to desk@example.invalid" in s["summary"], s["summary"]


def test_p31_does_not_claim_delivery_with_email_disabled():
    r = run("P3.1_email_digests.template.json", "plan_P3.1_email_off.json")
    s = r["outputs"]["Summary"][0]
    assert s["status"] == "attention" and s["rows"] == 0
    assert "NOT sent" in s["summary"] and "email_enabled is off" in s["summary"]


def test_p31_does_not_claim_delivery_with_no_recipient():
    """settings has no email_recipient row on a fresh install, and the old
    Send Email read $json[0].value.address - an index into a row object."""
    r = run("P3.1_email_digests.template.json", "plan_P3.1_no_recipient.json")
    s = r["outputs"]["Summary"][0]
    assert s["status"] == "attention" and s["rows"] == 0
    assert "no recipient" in s["summary"], s["summary"]


# ------------------------------------------------------------- P1.1 --------
# P1.1 used to read `$input.first().json.body` at Format Events. Its input is
# the schedule gate, not the webhook, so `body.events` was undefined on every
# run - and the fallback invented {city_key:'TEST', severity:'high'} and sent
# it. Every single run raised a fake critical alert for a city that does not
# exist, and then PATCHed `event_id=in.()`, which is a 400.


def test_p11_reads_the_unnotified_events_out_of_the_database():
    r = run("P1.1_live_weather_alerts.template.json", "plan_P1.1_database.json")
    assert r["ok"], r
    f = r["outputs"]["Format Events"][0]
    assert f["source"] == "database"
    assert f["considered"] == 3        # all three rows were looked at
    assert f["count"] == 2             # only high and critical are alertable
    assert f["ids"] == [41, 42]        # the low-severity london row is not
    assert f["has_high"] is True


def test_p11_never_invents_an_event_when_there_is_nothing_to_alert_on():
    r = run("P1.1_live_weather_alerts.template.json", "plan_P1.1_quiet.json")
    assert r["ok"], r
    f = r["outputs"]["Format Events"][0]
    assert f["count"] == 0, f
    assert f["has_high"] is False, f
    assert "TEST" not in json.dumps(f), f


def test_p11_logs_the_quiet_run_instead_of_stopping_at_the_if():
    """The IF's false branch went nowhere, so a night with no alerts left the
    same trace as a workflow that had stopped working: nothing at all."""
    d = json.load(open(os.path.join(ROOT, "n8n",
                                    "P1.1_live_weather_alerts.template.json")))
    false_branch = d["connections"]["Any high/critical?"]["main"][1]
    assert [c["node"] for c in false_branch] == ["Summary"]

    r = run("P1.1_live_weather_alerts.template.json", "plan_P1.1_quiet.json")
    assert r["ok"], r
    s = r["outputs"]["Summary"][0]
    assert s["rows"] == 0
    assert s["log"]["p_job"] == "P1.1_live_weather_alerts"
    assert "nothing to alert on" in s["summary"], s["summary"]


def test_p11_never_builds_an_empty_postgrest_in_list():
    """`event_id=in.()` is a 400, so the PATCH has to stay well-formed even
    when there is nothing to mark."""
    r = run("P1.1_live_weather_alerts.template.json", "plan_P1.1_quiet.json")
    assert r["outputs"]["Format Events"][0]["ids"] == [-1]


def test_p11_does_not_mark_events_notified_when_no_email_can_go_out():
    """Send Email is disabled on any install without an SMTP credential, and a
    disabled n8n node passes its input straight through - so Mark Notified ran
    anyway and emptied an alert queue nobody had read. The first live run did
    exactly that to 50 events."""
    r = run("P1.1_live_weather_alerts.template.json", "plan_P1.1_email_off.json")
    assert r["ok"], r
    f = r["outputs"]["Format Events"][0]
    assert f["count"] == 2            # it still SEES the alertable events
    assert f["has_high"] is False     # but does not send them down the PATCH
    s = r["outputs"]["Summary"][0]
    assert s["rows"] == 0
    assert "email_enabled is off" in s["summary"], s["summary"]
    assert "still there when SMTP is configured" in s["summary"]


def test_p11_prefers_the_webhook_body_when_one_arrives():
    r = run("P1.1_live_weather_alerts.template.json", "plan_P1.1_webhook.json")
    assert r["ok"], r
    f = r["outputs"]["Format Events"][0]
    assert f["source"] == "webhook"
    assert f["ids"] == [77], f          # the pushed event, not the stored one
    assert r["outputs"]["Summary"][0]["rows"] == 1


# ------------------------------------------------------------- P1.5 --------
# api.weather.gov covers the United States and its territories. Warsaw,
# Ankara, Moscow and Jinan get a 404 from it, so P1.2-P1.4 skip them - and
# nothing else wrote a live reading or a forward forecast for them at all.
# ingest_forecasts.py looks like it does and does not: its window is
# today-10 -> today, so it backfills what WAS forecast, never what will
# happen. Open-Meteo is global and answers plain application/json.

@pytest.fixture(scope="module")
def p15():
    r = run("P1.5_open_meteo.template.json", "plan_P1.5_open_meteo.json")
    assert r["ok"], r
    return r["outputs"]


def test_all_cities_go_out_in_one_request(p15):
    """Comma-separated coordinate lists: 37 cities cost one HTTP call."""
    url = p15["Build requests"][0]["url"]
    assert url.startswith("https://api.open-meteo.com/v1/forecast?")
    assert "latitude=52.1657%2C41.7868" in url, url
    assert "longitude=20.9671%2C-87.7522" in url, url
    assert p15["Build requests"][0]["n"] == 2


def test_the_request_asks_for_the_units_the_columns_already_use(p15):
    """weather_observations came from IEM METAR, so wind is KNOTS and precip
    is INCHES. Writing km/h into a knots column is wrong and not
    wrong-looking, which is the kind nobody finds."""
    url = p15["Build requests"][0]["url"]
    assert "wind_speed_unit=kn" in url
    assert "precipitation_unit=inch" in url
    assert "temperature_unit=celsius" in url
    assert "timezone=auto" in url, "a daily max only means anything in local time"


def test_cloud_percent_becomes_oktas(p15):
    """The one unit Open-Meteo cannot serve in the stored form: it answers
    percent, the column is eighths."""
    feats = {f["city_key"]: f for f in p15["Build rows"][0]["features"]}
    assert feats["warsaw"]["cloud_max"] == 4, "50% is 4 oktas"
    assert feats["chicago"]["cloud_max"] == 8, "100% is 8 oktas, not 100"


def test_a_live_reading_is_marked_as_a_model_not_a_station(p15):
    """Open-Meteo's current block is model output interpolated to a
    coordinate, not an instrument reading at the ICAO the market settles on.
    A page that cannot tell them apart is making a claim it cannot support."""
    live = p15["Build rows"][0]["live"]
    assert live and all(r["source_kind"] == "model" for r in live)
    assert all(r["source"] == "open-meteo" for r in live)


def test_it_never_writes_observations():
    """weather_observations is the settlement evidence and what the model is
    FITTED on. Model output in it would train the model on its own guess."""
    d = json.load(open(os.path.join(ROOT, "n8n", "P1.5_open_meteo.template.json")))
    for n in d["nodes"]:
        p = n["parameters"]
        for field in ("url", "jsonBody", "jsCode"):
            assert "weather_observations" not in str(p.get(field, "")), \
                f"{n['name']}.{field}"


def test_lead_days_count_from_the_citys_own_first_local_day(p15):
    fc = [f for f in p15["Build rows"][0]["forecasts"] if f["city_key"] == "chicago"]
    assert sorted(f["lead_days"] for f in fc) == [0, 1, 2]


def test_the_daily_max_is_the_peak_of_the_hourly_curve(p15):
    fc = {(f["city_key"], f["lead_days"]): f for f in p15["Build rows"][0]["forecasts"]}
    w = fc[("warsaw", 0)]
    assert w["forecast_max_c"] == 22, w
    assert w["variables"]["max_at_local"].endswith("T15:00"), "the seeded curve peaks at 15:00"
    assert w["variables"]["min_c"] == 14


def test_features_carry_the_same_column_names_as_the_observed_ones(p15):
    """So a model fitted on days that happened reads a forecast day with no
    translation - the thing that makes Model Forecast possible at all."""
    f = p15["Build rows"][0]["features"][0]
    for col in ("morning_temp_c", "morning_dewpoint_c", "dewpoint_depression_c",
                "morning_humidity", "cloud_mean", "cloud_max", "wind_mean",
                "wind_max", "precip_total", "forecast_max_c", "forecast_min_c"):
        assert col in f, col


def test_a_single_city_answer_is_not_an_array(p15):
    """Open-Meteo returns a bare object for one location and an array for
    many. n8n splits an array into items; the parser must take both."""
    code = [n for n in json.load(open(os.path.join(
        ROOT, "n8n", "P1.5_open_meteo.template.json")))["nodes"]
        if n["name"] == "Build rows"][0]["parameters"]["jsCode"]
    assert "if (res.length === 1 && Array.isArray(res[0])) res = res[0];" in code


def test_the_code_node_sandbox_has_no_URLSearchParams():
    """It does not, and a workflow that throws ReferenceError on its first
    node is worse than a longer join."""
    for n in json.load(open(os.path.join(
            ROOT, "n8n", "P1.5_open_meteo.template.json")))["nodes"]:
        if n["type"] == "n8n-nodes-base.code":
            assert "URLSearchParams" not in n["parameters"]["jsCode"], n["name"]


def test_every_workflow_that_writes_a_table_checks_the_write():
    """The rule, not a list: any POST to a table (not an RPC) is a write, and a
    write that was refused must not be reported as a run."""
    import glob

    for path in sorted(glob.glob(os.path.join(ROOT, "n8n", "*.json"))):
        d = json.load(open(path))
        writes = [n["name"] for n in d["nodes"]
                  if n["type"] == "n8n-nodes-base.httpRequest"
                  and n["parameters"].get("method") == "POST"
                  and "/rest/v1/" in str(n["parameters"].get("url", ""))
                  and "/rpc/" not in str(n["parameters"].get("url", ""))]
        if not writes:
            continue
        by = {n["name"]: n for n in d["nodes"]}
        summary = by.get("Summary")
        assert summary, f"{os.path.basename(path)} writes {writes} and has no Summary"
        code = summary["parameters"]["jsCode"]
        assert "DID THE DATABASE ACTUALLY TAKE IT?" in code, os.path.basename(path)
        for name in writes:
            assert json.dumps(name) in code, f"{os.path.basename(path)} does not check {name}"
            resp = by[name]["parameters"].get("options", {}).get("response", {}).get("response", {})
            assert resp.get("neverError") is True, f"{os.path.basename(path)} / {name}"


# ------------------------------------------ the endpoints I cannot verify ---
# P0.2-P0.5 talk to Polymarket, and this sandbox's egress policy refuses
# gamma-api / clob / data-api.polymarket.com. So the Supabase half of each of
# these is grounded in the real schema and the Polymarket half has never been
# called from the machine that wrote it.
#
# THE POLICY CHANGED, DELIBERATELY. These shipped with the endpoint BLANK,
# because a wrong pre-filled value reads as authoritative and the operator had
# working originals to copy from. That reasoning does not survive a from-
# scratch build: there is nothing to copy from, and a blank field is a dead end
# rather than a caution. They now carry Polymarket's DOCUMENTED public endpoint
# and say, on the canvas, that it was never reached from here and exactly what
# to check on the first run.
#
# What these tests hold onto is the part that must not slip: the URL is stated
# as documented rather than verified, the reader is told what to check, and the
# run still stops at node 2 rather than firing a request into a URL nobody has
# confirmed.

P0_TEMPLATES = ["P0.2_market_discovery.template.json",
                "P0.3_book_volume_snapshot.template.json",
                "P0.4_trade_history.template.json",
                "P0.5_refresh_rules_text.template.json"]

# P0.2 no longer has a single "the endpoint" field: it has a URL TEMPLATE it
# fills with a slug it built itself, plus a discovery URL used once. Listing
# and filtering is what took the instance down.
P0_FIELD = {
    "P0.2_market_discovery.template.json": "event_url_template",
    "P0.3_book_volume_snapshot.template.json": "clob_book_url",
    "P0.4_trade_history.template.json": "trades_url",
    "P0.5_refresh_rules_text.template.json": "rules_url",
}


@pytest.mark.parametrize("workflow", P0_TEMPLATES)
def test_the_polymarket_endpoint_is_filled_in(workflow):
    """A blank field is a dead end for someone building from scratch."""
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    cfg = [n for n in d["nodes"] if n["name"] == "Config"][0]
    field = P0_FIELD[workflow]
    val = [a for a in cfg["parameters"]["assignments"]["assignments"]
           if a["name"] == field][0]["value"]
    assert val.startswith("https://"), f"{workflow}: {field} is {val!r}"
    assert "polymarket.com" in val, f"{workflow}: {field} does not point at Polymarket"


@pytest.mark.parametrize("workflow", P0_TEMPLATES)
def test_the_endpoint_is_marked_unverified_on_the_canvas(workflow):
    """The one thing that must never be lost: it has not been called from here.

    An endpoint presented as fact, that then fails, sends the reader looking at
    their schema, their key and their cities table before they think to doubt
    the URL.
    """
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    note = [n for n in d["nodes"] if n["name"] == "Note endpoint"][0]["parameters"]["content"]
    assert "NOT reachable from the build machine" in note, workflow
    assert "first run" in note.lower(), f"{workflow}: the note must say what to check"


@pytest.mark.parametrize("workflow", P0_TEMPLATES)
def test_the_placeholder_endpoints_still_declare_their_placeholder(workflow):
    """P0.3/P0.4/P0.5 make one request per item and substitute into the URL.
    A URL without the placeholder fires the same request N times."""
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    cfg = [n for n in d["nodes"] if n["name"] == "Config"][0]
    field = P0_FIELD[workflow]
    val = [a for a in cfg["parameters"]["assignments"]["assignments"]
           if a["name"] == field][0]["value"]
    needed = {"P0.2_market_discovery.template.json": "{slug}",
              "P0.3_book_volume_snapshot.template.json": "{token}",
              "P0.4_trade_history.template.json": "{market}",
              "P0.5_refresh_rules_text.template.json": "{slug}"}.get(workflow)
    if needed:
        assert needed in val, f"{workflow}: {field} must contain {needed}"


@pytest.mark.parametrize("workflow", P0_TEMPLATES)
def test_a_missing_endpoint_still_stops_before_any_request(workflow):
    """Filling the default in must not remove the stop for an emptied field."""
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    gate = [n for n in d["nodes"] if n["name"] == "Run now?"][0]["parameters"]["jsCode"]
    # P0.2's gate was rewritten after n8n execution 7155: the old version
    # required EVERY config key ending in `_url` to be non-empty, and
    # example_event_url ends in _url while being optional by design - so a
    # correctly configured workflow could not run at all. The replacement asks
    # the question that matters (is there ANY way to build a request?) and
    # carries a marker saying so. Both phrasings are a real endpoint stop.
    assert ("AN ENDPOINT THIS FILE CANNOT KNOW" in gate
            or "THE ENDPOINT THIS FILE CANNOT INVENT" in gate), workflow
    # and the gate really is node 2, before Load/Fetch
    after_cfg = [c["node"] for br in d["connections"]["Config"]["main"] for c in br]
    assert after_cfg == ["Check schedule"], workflow


def n8n_supabase_nodes(d):
    """Every HTTP node that talks to Supabase. The Polymarket and weather.gov
    nodes are unauthenticated and must stay that way."""
    return [n for n in d["nodes"]
            if n["type"].endswith("httpRequest")
            and "supabase_url" in str((n.get("parameters") or {}).get("url", ""))]


def test_no_workflow_carries_a_key_at_all():
    """The gate used to decode the role out of a key pasted into Config. There
    is no key in these files any more: every Supabase node authenticates with
    an n8n Supabase credential, so the secret is set once, encrypted at rest,
    and exporting a workflow cannot leak it. The old shape put the service key
    in plain text inside a JSON file that gets emailed around.

    What catches a wrong key is now downstream and stronger than a format
    check: sql/ad4_38 revokes should_run from anon, so a credential holding
    the publishable key is refused at the schedule gate two nodes in, before a
    single row is fetched."""
    import glob

    for path in sorted(glob.glob(os.path.join(ROOT, "n8n", "*.json"))):
        d = json.load(open(path))
        name = os.path.basename(path)
        for n in d["nodes"]:
            if n["name"] not in ("Config", "Gate config"):
                continue
            fields = {a["name"] for a in
                      n["parameters"].get("assignments", {}).get("assignments", [])}
            assert "service_key" not in fields, (
                f"{name}: Config still carries service_key. It belongs in the n8n "
                "Supabase credential, not in the workflow file.")
        for n in n8n_supabase_nodes(d):
            p = n["parameters"]
            assert p.get("authentication") == "predefinedCredentialType", (
                f"{name} / {n['name']}: a Supabase call that does not use the credential")
            assert p.get("nodeCredentialType") == "supabaseApi", f"{name} / {n['name']}"
            headers = {h["name"] for h in
                       p.get("headerParameters", {}).get("parameters", [])}
            # The credential sends both itself. Setting them by hand as well
            # sends each twice, and the hand-written one would be empty.
            assert not (headers & {"apikey", "Authorization"}), (
                f"{name} / {n['name']}: sets an auth header the credential already sends")


CRED_NAME = "AD4 Supabase"


def test_every_supabase_node_is_bound_to_the_same_named_credential():
    """One credential for the whole desk, pre-bound in the files.

    n8n resolves a credential reference by id first and by NAME when the id is
    unknown - which it always is on a fresh instance. So binding every node to
    a credential called "AD4 Supabase" means a user who creates that credential
    BEFORE importing gets all 57 nodes wired with no dropdowns at all, and a
    user who imports first is no worse off than an unbound file: they pick it
    node by node.

    The name is therefore load-bearing. Change it in one file and that
    workflow's nodes come in unbound while the other eleven are fine - which
    fails as a single 401 on one workflow, days later."""
    import glob

    bound = 0
    for path in sorted(glob.glob(os.path.join(ROOT, "n8n", "*.json"))):
        d = json.load(open(path))
        name = os.path.basename(path)
        for n in n8n_supabase_nodes(d):
            cred = n.get("credentials", {}).get("supabaseApi")
            assert cred, f"{name} / {n['name']}: no credential bound"
            assert cred.get("name") == CRED_NAME, (
                f"{name} / {n['name']}: bound to {cred.get('name')!r}, not {CRED_NAME!r}")
            bound += 1
    # 68: the 64 that were here, plus P1.6's four - Check schedule, Load
    # cities, Write observations and Log run. ("Fetch observations" goes to
    # IEM, so it carries no credential and must not.) The count is here so
    # that a node ADDED without a credential cannot pass by being skipped
    # - n8n_supabase_nodes() recognises a node by its credential type, so
    # an unbound one is invisible to the loop above and only the total
    # notices it.
    # 70: plus P6.1's clock (plan v2 P6.1), Check schedule and Log run.
    assert bound == 70, f"expected 70 Supabase nodes across the files, found {bound}"


def test_the_email_workflows_bind_smtp_and_a_real_sender():
    """The three workflows that send mail had a hardcoded example.com sender.

    No SMTP provider accepts a From it does not own - Gmail, SES and Postmark
    all reject it outright - so every alert and every digest would have failed
    at the last node, after doing all the work. The sender is now a Config
    field, and the SMTP credential is pre-bound by name like the Supabase one."""
    import glob

    senders = 0
    for path in sorted(glob.glob(os.path.join(ROOT, "n8n", "*.json"))):
        d = json.load(open(path))
        name = os.path.basename(path)
        mail = [n for n in d["nodes"] if n.get("type") == "n8n-nodes-base.emailSend"]
        if not mail:
            continue
        cfg = [n for n in d["nodes"] if n["name"] == "Config"][0]
        fields = {a["name"] for a in cfg["parameters"]["assignments"]["assignments"]}
        assert "from_email" in fields, f"{name}: no from_email to configure"
        for n in mail:
            frm = n["parameters"].get("fromEmail", "")
            assert "example.com" not in frm, f"{name} / {n['name']}: sender is example.com"
            assert "from_email" in frm, f"{name} / {n['name']}: sender is not from Config"
            cred = n.get("credentials", {}).get("smtp")
            assert cred and cred.get("name") == "AD4 SMTP", (
                f"{name} / {n['name']}: no SMTP credential bound")
            senders += 1
    assert senders == 3, f"expected 3 email senders, found {senders}"


def test_the_preflight_names_the_credential_it_binds_to():
    """The instruction in the file and the binding in the file must agree. If
    the preflight tells you to name it one thing and the nodes are bound to
    another, following the instructions exactly still leaves you unbound."""
    import glob

    for path in sorted(glob.glob(os.path.join(ROOT, "n8n", "*.json"))):
        d = json.load(open(path))
        gate = [n for n in d["nodes"] if n["name"] == "Run now?"]
        if not gate:
            continue
        assert CRED_NAME in gate[0]["parameters"]["jsCode"], (
            f"{os.path.basename(path)}: preflight never names the credential "
            f"its own nodes are bound to")


def test_the_preflight_says_where_the_key_goes():
    """A node that cannot read the key still has to say where to put it -
    otherwise the first run fails on a credential nobody knew to create."""
    import glob

    for path in sorted(glob.glob(os.path.join(ROOT, "n8n", "*.json"))):
        gate = [n for n in json.load(open(path))["nodes"] if n["name"] == "Run now?"]
        if not gate:
            continue
        code = gate[0]["parameters"]["jsCode"]
        name = os.path.basename(path)
        assert "AD4-KEY-CHECK" in code, name
        assert "Supabase API" in code, f"{name} does not name the credential to create"
        assert "SERVICE ROLE" in code, f"{name} does not say which key goes in it"


def test_a_refused_schedule_gate_stops_the_run():
    """With should_run revoked from anon (sql/ad4_38), a credential holding the
    publishable key is refused HERE - two nodes in, before a single row is
    fetched. That is what replaced decoding the key out of the Config node.

    And because the node can no longer READ the key, the message it throws has
    to name both causes - a wrong key in the credential and a database missing
    the grants - rather than confidently blaming one. A message that says "this
    is the anon key" when the key is fine sends the reader to the wrong place."""
    r = run("P1.2_nws_monitor.template.json", "plan_gate_denied.json")
    assert r["ok"] is False and r["node"] == "Run now?", r
    assert "ad4_38_grants.sql" in r["error"], r["error"]
    assert "nothing was fetched and nothing was written" in r["error"], r["error"]
    assert "THE KEY" in r["error"] and "THE DATABASE" in r["error"], r["error"]
    assert "Credentials" in r["error"], r["error"]


def test_every_gate_throws_the_same_diagnostic():
    """One 42501 branch per gate, and the same one in all of them. The
    credential conversion left a second, unreachable branch behind in six
    workflows that still blamed the anon key outright - dead code that would
    have come back as gospel the next time someone read it."""
    import glob
    import re as _re
    seen = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "n8n", "*.json"))):
        code = "\n".join(
            n.get("parameters", {}).get("jsCode", "")
            for n in json.load(open(path)).get("nodes", []))
        found = _re.findall(r"`Supabase refused should_run:.*?`\);", code, _re.S)
        if not found and not any(n['name']=='Run now?' for n in json.load(open(path))['nodes']):
            continue                      # webhook-driven, has no cadence gate
        assert len(found) == 1, f"{path} has {len(found)} gate diagnostics"
        seen.setdefault(found[0], []).append(os.path.basename(path))
    assert len(seen) == 1, f"gates disagree: {[v for v in seen.values()]}"
    # 14: the 13 that were here, plus P1.6, whose gate is the same code
    # copied rather than a second version of it. 15: plus the P6.1 clock,
    # the same code copied again.
    assert len(next(iter(seen.values()))) == 15, seen


def test_the_service_key_is_let_through():
    """The check must not be so eager that a correct setup cannot run."""
    r = run("P1.2_nws_monitor.template.json", "plan_gate_run.json")
    assert r["ok"], r



# --------------------------------------------------------------- run scope --
# Every workflow used to cover all 37 cities every run. Where a job makes one
# request per item that is the difference between finishing and timing out:
# P0.3 is ~800 requests a run, P1.2 is 111. Where a job batches - P1.5 sends
# ONE request carrying every city - scoping changes the length of a URL and
# nothing else, and ad4_32 says so rather than claiming a saving it does not
# make.
#
# should_run() carries the scope, so this cost no new node in any file.

SCOPED = ["P1.2_nws_monitor.template.json", "P1.3_nws_forecast.template.json",
          "P1.4_nws_gridpoint.template.json", "P1.5_open_meteo.template.json"]


@pytest.mark.parametrize("workflow", SCOPED)
def test_the_scope_costs_no_extra_node_or_request(workflow):
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    code = [n for n in d["nodes"] if n["name"] == "Build requests"][0]["parameters"]["jsCode"]
    assert "$('Check schedule').first().json" in code, "the scope rides on should_run"
    assert "_only.has(c.city_key)" in code
    # and no node was added to fetch it
    assert not any("run_scope" in str(n["parameters"].get("url", "")) for n in d["nodes"])


def test_a_scoped_run_covers_only_the_named_cities():
    def m(plan):
        plan["seed"]["Check schedule"] = {"run": True, "reason": "manual",
                                          "scope": {"mode": "selected", "n": 1, "of": 4,
                                                    "cities": ["nyc"]}}
        plan["run"] = [{"node": "Run now?", "input": "Load cities", "show": 300},
                       {"node": "Stop if skipped", "input": "Run now?", "show": 300},
                       {"node": "Build requests", "input": "Stop if skipped", "show": 4000}]
    r = run_with("P1.3_nws_forecast.template.json", "plan_P1.3_nws_forecast.json", m)
    assert r["ok"], r
    cities = [i["city_key"] for i in r["outputs"]["Build requests"]]
    assert cities == ["nyc"], cities


def test_no_scope_still_covers_everything():
    """A workflow that has never been scoped must not quietly start doing less."""
    def m(plan):
        plan["seed"]["Check schedule"] = {"run": True, "reason": "manual"}
        plan["run"] = [{"node": "Run now?", "input": "Load cities", "show": 300},
                       {"node": "Stop if skipped", "input": "Run now?", "show": 300},
                       {"node": "Build requests", "input": "Stop if skipped", "show": 4000}]
    r = run_with("P1.3_nws_forecast.template.json", "plan_P1.3_nws_forecast.json", m)
    assert r["ok"], r
    assert len(r["outputs"]["Build requests"]) > 1


def test_an_empty_scope_list_is_not_an_empty_run():
    """Zero cities looks exactly like a broken job, so it must never happen."""
    def m(plan):
        plan["seed"]["Check schedule"] = {"run": True, "reason": "manual",
                                          "scope": {"mode": "selected", "cities": []}}
        plan["run"] = [{"node": "Run now?", "input": "Load cities", "show": 300},
                       {"node": "Stop if skipped", "input": "Run now?", "show": 300},
                       {"node": "Build requests", "input": "Stop if skipped", "show": 4000}]
    r = run_with("P1.3_nws_forecast.template.json", "plan_P1.3_nws_forecast.json", m)
    assert r["ok"], r
    assert len(r["outputs"]["Build requests"]) > 1


def test_the_sql_refuses_to_scope_a_run_to_nothing():
    sql = open(os.path.join(ROOT, "sql", "ad4_32_run_scope.sql")).read()
    assert "matched no active city - running all" in sql
    assert "must never silently reduce a run to zero" in sql


def test_the_sql_is_honest_about_where_scoping_helps():
    """P1.5 batches every city into one request. Claiming a saving there would
    be a lie told by a feature."""
    sql = open(os.path.join(ROOT, "sql", "ad4_32_run_scope.sql")).read()
    assert "one request carries every city" in sql
    assert "changes the length of a URL" in sql


# ---------------------------------------------------------------------------
# P0.2 market discovery.
#
# Three versions of this workflow listed events and filtered client-side, and
# all three were wrong for the same reason: Gamma IGNORES query parameters it
# does not recognise rather than rejecting them. `?limit=40&tag_slug=weather`
# returned 2160 events and 26 MB of elections and sports, and n8n went offline
# holding it - which reached the operator as a 503.
#
# The dependency is now gone. A temperature market has a known slug, one per
# city per day, so each event is asked for BY NAME: one event per response,
# nothing to paginate, no tag taxonomy to be wrong about. The slug format
# itself is discovered from the operator's own account rather than guessed at
# here, because this repo cannot reach polymarket.com to check it.
# ---------------------------------------------------------------------------

def test_p02_both_modes():
    import subprocess
    script = os.path.join(ROOT, "tests", "n8n", "check_p02.mjs")
    r = subprocess.run([NODE, "--expose-gc", script], capture_output=True, text=True, timeout=180, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    lines = [l for l in r.stdout.strip().splitlines() if l.startswith("{")]
    assert lines, r.stdout + r.stderr
    result = json.loads(lines[-1])
    detail = "\n".join(l for l in r.stdout.splitlines() if "FAIL" in l)
    assert result["ok"], f"{result['failed']} assertion(s) failed:\n{detail}"
    assert result["passed"] >= 7



def test_p02_does_not_ask_gamma_for_a_parameter_it_ignores():
    """`tag_slug` is not a Gamma parameter. An ignored filter is worse than no
    filter: the URL reads as narrow and the response is the whole site."""
    d = json.load(open(os.path.join(ROOT, "n8n", "P0.2_market_discovery.template.json")))
    cfg = [n for n in d["nodes"] if n["name"] == "Config"][0]
    vals = " ".join(str(a["value"]) for a in cfg["parameters"]["assignments"]["assignments"])
    assert "tag_slug" not in vals, "tag_slug is silently ignored by Gamma"
    assert not re.search(r"[?&]limit=", vals), (
        "limit was ignored too - limit=40 returned 2160 events and 26 MB"
    )


@pytest.mark.parametrize("workflow,field,low,high", [
    # P0.3 must see EVERY open band. 54 cities carry 1,100-1,200 bands a day,
    # and a cap under that truncated every hourly snapshot to the first 1,000
    # for three days before anyone noticed (audit, 15 Sep 2026). Its Fetch
    # node batches 20 requests per 250 ms, so 5,000 is still a bounded run,
    # and 0 (unlimited) is still refused.
    ("P0.3_book_volume_snapshot.template.json", "max_bands_per_run", 1200, 5000),
    ("P0.4_trade_history.template.json", "max_bands_per_run", 1, 200),
    ("P0.5_refresh_rules_text.template.json", "max_markets_per_run", 1, 200),
])
def test_the_per_item_jobs_ship_with_a_cap(workflow, field, low, high):
    """0 means unlimited. P0.4 and P0.5 make one request per item and ship
    small, so a first Execute cannot fire hundreds of sequential requests at
    Polymarket and sit there for an hour. P0.3 ships sized for the live desk
    instead - see the parameter note - but still finite."""
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    cfg = [n for n in d["nodes"] if n["name"] == "Config"][0]
    val = int([a for a in cfg["parameters"]["assignments"]["assignments"]
               if a["name"] == field][0]["value"])
    assert low <= val <= high, f"{workflow}: {field}={val} - must be within [{low}, {high}]"


@pytest.mark.parametrize("workflow", P0_TEMPLATES + [
    "P1.2_nws_monitor.template.json", "P1.5_open_meteo.template.json"])
def test_a_successful_run_does_not_persist_the_whole_payload(workflow):
    """n8n keeps the input and output of EVERY node. For a workflow whose job
    is to move a large third-party payload into Supabase, that is the payload
    held twice and then written to the executions database on every run.
    Failures are still kept in full - that is when it is worth having."""
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    s = d.get("settings", {})
    assert s.get("saveDataSuccessExecution") == "none", workflow
    assert s.get("saveDataErrorExecution") == "all", f"{workflow}: keep failures"


# ---------------------------------------------------------------------------
# ON CONFLICT TARGETS
#
# P1.5 upserted weather_forecast_features on (city_key, for_date, source,
# lead_days). The table's only unique index is its primary key,
# (city_key, for_date, run_at). Every write from that node failed with 42P10,
# so no forecast feature was ever stored for a non-US city - and P1.5 is the
# only workflow that covers cities outside the United States.
#
# It is invisible until the first write, and the first write is minutes into a
# run. This reads the keys out of the SQL instead.
# ---------------------------------------------------------------------------

def _unique_keys_by_table():
    """Every unique key the SQL declares, as {table: {frozenset(cols), ...}}."""
    import glob

    out = {}
    src = " ".join(re.sub(r"--[^\n]*", " ", open(f).read())
                   for f in sorted(glob.glob(os.path.join(ROOT, "sql", "*.sql"))))
    # An index a later file drops is no key: ad4_trade_dedupe_hash drops
    # ad4_53's five-column trade index, and an upsert naming those columns
    # then fails with 42P10. Later means in install order.
    order = [ln.strip() for ln in open(os.path.join(ROOT, "sql", "INSTALL_ORDER.txt"))
             if ln.strip() and not ln.lstrip().startswith("#")]
    ordered = " ".join(re.sub(r"--[^\n]*", " ", open(os.path.join(ROOT, "sql", f)).read()) for f in order)
    events = sorted([(m.start(), "create", m.group(1).lower()) for m in re.finditer(
        r"create\s+unique\s+index\s+(?:concurrently\s+)?(?:if\s+not\s+exists\s+)?([a-z0-9_]+)\s+on\b",
        ordered, re.I)] + [(m.start(), "drop", m.group(1).lower()) for m in re.finditer(
        r"drop\s+index\s+(?:concurrently\s+)?(?:if\s+exists\s+)?(?:public\.)?([a-z0-9_]+)", ordered, re.I)])
    last = {}
    for _pos, what, name in events:
        last[name] = what
    dropped = {name for name, what in last.items() if what == "drop"}

    def add(table, cols):
        cols = frozenset(c.strip().strip('"') for c in cols.split(",") if c.strip())
        if cols and not any("(" in c for c in cols):   # an expression is no on_conflict target
            out.setdefault(table.lower(), set()).add(cols)

    # create table x ( ... primary key (a,b) ... )   /  ... unique (a,b)
    for m in re.finditer(r"create\s+table\s+(?:if\s+not\s+exists\s+)?([a-z0-9_]+)\s*\((.*?)\n\s*\);",
                         src, re.S | re.I):
        table, body = m.group(1), m.group(2)
        for k in re.finditer(r"(?:primary\s+key|unique)\s*\(([^)]*)\)", body, re.I):
            add(table, k.group(1))
        # a single-column `col type primary key`
        for k in re.finditer(r"^\s*([a-z0-9_]+)\s+[a-z][^,]*\bprimary\s+key\b", body, re.I | re.M):
            add(table, k.group(1))
    # create unique index ... on t (a,b)
    for m in re.finditer(r"create\s+unique\s+index\s+(?:concurrently\s+)?(?:if\s+not\s+exists\s+)?"
                         r"([a-z0-9_]*)\s*on\s+(?:public\.)?([a-z0-9_]+)\s*\(([^)]*)\)", src, re.I):
        if m.group(1).lower() not in dropped:
            add(m.group(2), m.group(3))
    # alter table t add constraint c unique (a,b) / primary key (a,b)
    for m in re.finditer(r"alter\s+table\s+(?:public\.)?([a-z0-9_]+)[^;]*?"
                         r"(?:unique|primary\s+key)\s*\(([^)]*)\)", src, re.I | re.S):
        add(m.group(1), m.group(2))
    # ad4_ensure_natural_key('t', array['a','b'])
    for m in re.finditer(r"ad4_ensure_natural_key\(\s*'([a-z0-9_]+)'\s*,\s*array\[([^\]]*)\]", src, re.I):
        add(m.group(1), m.group(2).replace("'", ""))
    return out


@pytest.mark.parametrize("workflow", sorted(
    [f for f in os.listdir(os.path.join(ROOT, "n8n")) if f.endswith(".json")]))
def test_every_on_conflict_target_has_a_unique_key(workflow):
    keys = _unique_keys_by_table()
    blob = json.dumps(json.load(open(os.path.join(ROOT, "n8n", workflow))))
    targets = re.findall(r"/rest/v1/([a-z0-9_]+)\?on_conflict=([a-z0-9_,]+)", blob)
    for table, cols in targets:
        want = frozenset(c for c in cols.split(",") if c)
        have = keys.get(table, set())
        assert have, f"{workflow}: {table} has no unique key declared in sql/ at all"
        assert want in have, (
            f"{workflow}: upserts {table} on ({cols}) but the only unique key(s) are "
            f"{[sorted(h) for h in have]} - PostgREST answers this with 42P10 and writes nothing")


# ---------------------------------------------------------------------------
# THE BROWSER'S RPC SURFACE
#
# ad4_38 revokes EXECUTE on everything in public from anon and grants back a
# named list, because the list had drifted: refresh_feature_cache (a full
# archive scan), calc_recommendation (whose page was deleted), log_paper_trade
# and close_position (which write the money tables and are called by nothing)
# were all callable by anyone holding the public key.
#
# A blanket revoke is only safe if the grant-back list is complete. This is
# what makes it complete.
# ---------------------------------------------------------------------------

def test_every_rpc_the_ui_calls_is_granted_back():
    import glob

    called = set()
    for path in glob.glob(os.path.join(ROOT, "web", "**", "*.ts*"), recursive=True):
        if "node_modules" in path:
            continue
        # API routes execute server-side with the service role. Granting
        # their write RPCs to anon would undo the operator boundary. This
        # contract covers the browser's RPCs, not the server's handlers.
        if path.startswith(os.path.join(ROOT, "web", "app", "api") + os.sep):
            continue
        called |= set(re.findall(r'\.rpc\(\s*"([a-z0-9_]+)"', open(path).read()))
    assert called, "no RPC calls found - the scan is broken, not the grants"

    sql = open(os.path.join(ROOT, "sql", "ad4_38_grants.sql")).read()
    block = sql[sql.index("-- 5b."):]
    granted = set(re.findall(r"'([a-z0-9_]+)'", block[block.index("foreach f in array array[", block.index("grant back")) :]))

    missing = sorted(called - granted)
    assert not missing, (
        f"the UI calls {missing} and ad4_38 does not grant them back to anon - "
        "those buttons would fail with 42501 after running it")


# ---------------------------------------------------------------------------
# UPSERT IS NOT AN UPDATE
#
# Two workflows failed on a real desk within a minute of each other, and both
# were the same mistake wearing different error codes:
#
#   23502  null value in column "display_name" of relation "cities"
#          Postgres evaluates NOT NULL on the PROPOSED ROW of an
#          INSERT ... ON CONFLICT DO UPDATE *before* it detects the conflict.
#          A partial payload therefore fails even when the row already exists -
#          and it always did exist; the workflow had loaded it two nodes
#          earlier. Reproduced exactly: the upsert fails, the equivalent
#          UPDATE succeeds.
#
#   PGRST102  All object keys must match
#          A bulk POST array needs identical keys in every object. A supported
#          city carried a station id and an unsupported one did not, so any run
#          containing both was refused outright.
#
# A workflow that only ever ANNOTATES a row somebody else created must PATCH.
# It cannot create the row it is annotating and should not be able to try.
# ---------------------------------------------------------------------------

# table -> the workflow that OWNS it (creates its rows). Everything else that
# touches these tables is annotating and must use PATCH.
OWNED_BY = {
    "cities": None,                                    # hand-maintained, no workflow owns it
    "markets": "P0.2_market_discovery.template.json",
    "bands": "P0.2_market_discovery.template.json",
}


@pytest.mark.parametrize("workflow", sorted(
    [f for f in os.listdir(os.path.join(ROOT, "n8n")) if f.endswith(".json")]))
def test_a_workflow_only_upserts_a_table_it_owns(workflow):
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    for n in d["nodes"]:
        p = n.get("parameters", {}) or {}
        if str(p.get("method", "")).upper() != "POST":
            continue
        m = re.search(r"/rest/v1/([a-z0-9_]+)\?on_conflict=", str(p.get("url", "")))
        if not m:
            continue
        table = m.group(1)
        if table not in OWNED_BY:
            continue
        owner = OWNED_BY[table]
        assert owner == workflow, (
            f"{workflow} / '{n['name']}' upserts {table}, which it does not own. "
            f"An upsert with a partial payload fails with 23502 on any schema where {table} "
            f"has a NOT NULL column the payload lacks - even when the row is already there. "
            f"Annotating an existing row is a PATCH.")


def test_nothing_upserts_cities():
    """`cities` is the roster you maintain by hand. A weather workflow that can
    create one creates a row with a key and nothing else."""
    import glob

    for path in sorted(glob.glob(os.path.join(ROOT, "n8n", "*.json"))):
        blob = json.dumps(json.load(open(path)))
        assert "/rest/v1/cities?on_conflict=" not in blob, os.path.basename(path)


# Fixtures that can drive a workflow's Code nodes end to end.
SHAPE_CASES = [
    ("P0.2_market_discovery.template.json", "plan_P0.2_market_discovery.json"),
    ("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json"),
    ("P1.3_nws_forecast.template.json", "plan_P1.3_nws_forecast.json"),
    ("P1.4_nws_gridpoint.template.json", "plan_P1.4_gridpoint.json"),
    ("P1.5_open_meteo.template.json", "plan_P1.5_open_meteo.json"),
]


@pytest.mark.parametrize("workflow,plan", SHAPE_CASES)
def test_every_row_array_has_one_key_shape(workflow, plan):
    """PGRST102. Reading the source cannot answer this - the two shapes come
    from two branches of one loop - so the Code nodes are run and the rows
    they actually produce are compared."""
    import subprocess
    import tempfile

    script = os.path.join(ROOT, "tests", "n8n", "row_shapes.mjs")
    r = subprocess.run([NODE, script, os.path.join(ROOT, "n8n", workflow),
                        os.path.join(ROOT, "tests", "n8n", plan)],
                       capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    produced = json.loads(r.stdout)
    for name, shapes in produced.items():
        assert len(shapes) == 1, (
            f"{workflow}: {name} produces {len(shapes)} different key sets, so a bulk POST of it "
            f"is refused with PGRST102 the moment a run contains both:\n  "
            + "\n  ".join(str(sorted(s)) for s in shapes))


# ---------------------------------------------------------------------------
# THE WRITE GUARD HAS TO RUN AFTER THE WRITE
#
# The Summary node checks each write node's result BY NAME to decide whether
# the database refused it. Reading a node that has not executed yet returns
# nothing, which the guard cannot tell from "no error" - so the run reports
# success on a refused write, which is the exact failure the guard exists to
# prevent.
#
# Putting a write on a parallel branch looked tidier and broke this: n8n
# chooses the order of parallel branches itself, so Summary could go first.
# Every guarded write must be UPSTREAM of Summary, on the one path.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("workflow", sorted(
    [f for f in os.listdir(os.path.join(ROOT, "n8n")) if f.endswith(".template.json")]))
def test_every_guarded_write_runs_before_the_summary(workflow):
    d = json.load(open(os.path.join(ROOT, "n8n", workflow)))
    summary = [n for n in d["nodes"] if n["name"] == "Summary"]
    if not summary:
        pytest.skip("no Summary node")
    code = summary[0]["parameters"]["jsCode"]
    m = re.search(r"const AD4_WRITE_NODES = (\[[^\]]*\]);", code)
    if not m:
        pytest.skip("no write guard in this workflow")
    guarded = json.loads(m.group(1))

    # everything that can reach Summary, walking connections backwards
    rev = {}
    for src, outs in (d.get("connections") or {}).items():
        for _, branches in outs.items():
            for br in branches or []:
                for c in br or []:
                    rev.setdefault(c["node"], set()).add(src)
    upstream, stack = set(), ["Summary"]
    while stack:
        for parent in rev.get(stack.pop(), ()):
            if parent not in upstream:
                upstream.add(parent)
                stack.append(parent)

    for name in guarded:
        assert name in upstream, (
            f"{workflow}: Summary guards '{name}' but '{name}' is not upstream of it. "
            "n8n decides the order of parallel branches, so the guard can run first, find a "
            "node that has not executed, and report success on a refused write.")


def test_a_busy_database_is_reported_as_a_timeout_not_as_the_one_odd_row():
    """THE BUG THIS TEST EXISTS FOR.

    On 2026-09-12 a P0.2 run sent 102 writes. Ninety of them came back
    {"data":"upstream request timeout"} - the Supabase gateway giving up on an
    overloaded database - and one came back PGRST102 "All object keys must
    match". The guard scanned for the first item carrying a `code` or
    `message`; a timeout body has neither, so it skipped all ninety and
    reported the PGRST102. The run was declared a malformed-payload bug and
    the real cause - the database was saturated - went unnamed for hours.

    The dominant failure is the one that gets reported, and a timeout is
    recognised as a timeout.
    """
    def m(plan):
        plan["seed"]["Write observations"] = (
            [{"data": "upstream request timeout"}] * 9 +
            [{"code": "PGRST102", "message": "All object keys must match",
              "details": None, "hint": None}]
        )
    r = run_with("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json", m)
    assert r["ok"] is False and r["node"] == "Summary", r
    first = r["error"].splitlines()[0]
    assert "did not answer" in first, first
    assert "9 of 10" in first, first
    assert "too busy to reply" in first, first
    assert "All object keys must match" not in first, first


def test_a_single_odd_row_is_still_reported_when_it_is_the_only_failure():
    """The counting must not bury a real one-off refusal: with no timeouts to
    outvote it, the PGRST102 is still the thing that gets named."""
    def m(plan):
        plan["seed"]["Write observations"] = [
            {"code": "PGRST102", "message": "All object keys must match",
             "details": None, "hint": None}]
    r = run_with("P1.2_nws_monitor.template.json", "plan_P1.2_nws_monitor.json", m)
    assert r["ok"] is False and r["node"] == "Summary", r
    assert "All object keys must match" in r["error"], r["error"]


def test_p04_maps_the_flattened_trade_tape():
    """THE BUG THIS TEST EXISTS FOR.

    n8n's HTTP node splits a JSON ARRAY response into one item per element.
    Polymarket's tape endpoint returns an array, so 120 requests arrive as a
    flat run of trade objects - never as 120 arrays. `Map trades to bands`
    read responses[i] as "the tape for request i", so responses[0] was a
    single TRADE and `res.data || res.trades || res.history || []` fell
    through to [] on every one. [] IS an array, so nothing counted as failed
    and nothing counted as unmatched: the run reported "0 trades out of 120
    requests (0 failed, 0 unmatched)", which is indistinguishable from a dead
    market. Every band read $0 of traded volume.

    Compounding it, the token field Polymarket sends is `asset`; the lookup
    asked for asset_id / token_id / tokenId, so even with arrays handled
    every trade would have missed byToken and been dropped as unmatched.
    """
    r = run_with("P0.4_trade_history.template.json",
                 "plan_P0.4_trade_history.json", lambda p: None)
    assert r["ok"] is True, r
    m = r["outputs"]["Map trades to bands"][0]
    assert m["n"] == 3, m
    assert m["unmatched"] == 0 and m["failed"] == 0, m
    # both legs attribute home: the YES and NO token of one band, plus another
    assert {row["band_id"] for row in m["rows"]} == {
        "11111111-1111-4111-8111-111111111111",
        "22222222-2222-4222-8222-222222222222"}, m["rows"]


def test_p04_writes_the_city_on_every_trade():
    """city_key is on `markets`, not `bands`. When it came back undefined every
    trade landed with a null city and v_city_volume - `where city_key is not
    null` - returned zero rows, so the Board, the Globe and City Clusters all
    read $0 and could not tell that apart from a quiet market."""
    r = run_with("P0.4_trade_history.template.json",
                 "plan_P0.4_trade_history.json", lambda p: None)
    rows = r["outputs"]["Map trades to bands"][0]["rows"]
    assert rows, r
    assert all(row["city_key"] for row in rows), rows
    assert {row["city_key"] for row in rows} == {"helsinki", "san_francisco"}


def test_p04_counts_an_unknown_token_as_unmatched_rather_than_guessing():
    """Crediting a trade to an arbitrary band of the same market would inflate
    that band's volume with another's. An unrecognised token is dropped and
    COUNTED, so the Summary can say so."""
    def m(plan):
        plan["seed"]["Fetch trades"][0]["asset"] = "999999999999999999999"
    r = run_with("P0.4_trade_history.template.json",
                 "plan_P0.4_trade_history.json", m)
    out = r["outputs"]["Map trades to bands"][0]
    assert out["n"] == 2 and out["unmatched"] == 1, out


def test_p04_still_reads_a_tape_that_arrives_wrapped_in_an_array():
    """Not every deployment splits the same way, and the endpoint may start
    wrapping. One response holding the whole array must still map."""
    def m(plan):
        trades = plan["seed"]["Fetch trades"]
        plan["seed"]["Fetch trades"] = [{"data": trades}]
    r = run_with("P0.4_trade_history.template.json",
                 "plan_P0.4_trade_history.json", m)
    out = r["outputs"]["Map trades to bands"][0]
    assert out["n"] == 3 and out["unmatched"] == 0, out


# ---------------------------------------------------------------------------
# P0.2 COULD NOT REACH A DAY IT MISSED.
#
# Build requests counted FORWARD from today only, so a day the workflow was
# down for stayed missing forever: nothing ever asked Polymarket for it again.
# Measured on the live database, `markets` has no rows AT ALL for 2026-09-06
# through 09-11, and P0.2's own n8n history says why - it errored on 09-08 and
# did not run again until 09-12 16:17. Every table keyed on a market inherits
# that hole, including the verified outcomes that bound the backtest window.
# ---------------------------------------------------------------------------
def _p02_requests(**config):
    """Drive Build requests with a Config that can actually reach Polymarket.

    The shipped template leaves slug_template empty on purpose (the operator
    fills it in), and an empty one makes Run now? refuse the whole run - so a
    test of day selection has to supply it, exactly as the live workflow does.
    """
    def m(plan):
        plan["seed"]["Check schedule"] = {"run": True, "reason": "manual"}
        plan["seed"]["Config"] = {
            **plan["seed"]["Config"],
            "slug_template": "highest-temperature-in-{city}-on-{month}-{day}-{year}",
            "event_url_template": "https://gamma-api.polymarket.com/events?slug={slug}",
            "city_slug_overrides": "{}",
            **config,
        }
        plan["run"] = [{"node": "Run now?", "input": "Load cities", "show": 300},
                       {"node": "Stop if skipped", "input": "Run now?", "show": 300},
                       {"node": "Build requests", "input": "Stop if skipped",
                        "show": 4000}]
    return run_with("P0.2_market_discovery.template.json",
                    "plan_P0.2_market_discovery.json", m)


def test_days_back_is_off_by_default_so_a_scheduled_run_is_unchanged():
    d = json.load(open(os.path.join(ROOT, "n8n",
                                    "P0.2_market_discovery.template.json")))
    cfg = [n for n in d["nodes"] if n["name"] == "Config"][0]
    rows = {r["name"]: r["value"]
            for r in cfg["parameters"]["assignments"]["assignments"]}
    assert rows["days_back"] == "0", \
        "a backfill switch that is on by default is a cost nobody asked for"


def test_the_forward_days_are_emitted_before_any_backfill():
    """max_requests truncates the list, so whatever is emitted last is what
    gets dropped. Today's market is what the desk trades; history is only what
    it learns from. A backfill must never cost the board its live day."""
    code = [n for n in json.load(open(os.path.join(
        ROOT, "n8n", "P0.2_market_discovery.template.json")))["nodes"]
        if n["name"] == "Build requests"][0]["parameters"]["jsCode"]
    forward = code.index("for (let d = 0; d < days; d++) offsets.push(d);")
    backward = code.index("for (let d = 1; d <= back; d++) offsets.push(-d);")
    assert forward < backward, "the live day must be requested first"


def test_a_backfill_run_asks_for_days_that_have_already_passed():
    import datetime
    r = _p02_requests(days_back="3", days_ahead="1", max_requests="500")
    assert r["ok"], r
    dates = sorted({i["for_date"] for i in r["outputs"]["Build requests"]})
    today = datetime.datetime.now(datetime.timezone.utc).date()
    past = [d for d in dates
            if datetime.date.fromisoformat(d) < today]
    assert len(past) == 3, f"expected three past days, got {dates}"


def test_without_days_back_nothing_before_today_is_ever_requested():
    import datetime
    r = _p02_requests(days_ahead="2", max_requests="500")
    assert r["ok"], r
    today = datetime.datetime.now(datetime.timezone.utc).date()
    assert all(datetime.date.fromisoformat(i["for_date"]) >= today
               for i in r["outputs"]["Build requests"]), \
        "the old behaviour is the default and must stay the default"


def test_a_truncating_cap_drops_backfill_and_keeps_today():
    """The ordering claim, enforced through the cap that actually does the
    dropping: with room for only one day, that day must be TODAY."""
    import datetime
    r = _p02_requests(days_ahead="1", days_back="5", max_requests="3")
    assert r["ok"], r
    dates = {i["for_date"] for i in r["outputs"]["Build requests"]}
    assert dates == {datetime.datetime.now(datetime.timezone.utc).date().isoformat()}, \
        f"the cap ate the live day: {sorted(dates)}"


EAST_AND_WEST = [
    {"city_key": "tokyo", "unit": "C", "icao": "RJTT", "timezone": "Asia/Tokyo"},
    {"city_key": "wellington", "unit": "C", "icao": "NZWN", "timezone": "Pacific/Auckland"},
    {"city_key": "karachi", "unit": "C", "icao": "OPKC", "timezone": "Asia/Karachi"},
    {"city_key": "london", "unit": "C", "icao": "EGLC", "timezone": "Europe/London"},
    {"city_key": "seattle", "unit": "F", "icao": "KSEA", "timezone": "America/Los_Angeles"},
    {"city_key": "nowhere", "unit": "C", "icao": "XXXX"},
]


def _p02_days(**config):
    import datetime

    def m(plan):
        plan["seed"]["Check schedule"] = {"run": True, "reason": "manual"}
        plan["seed"]["Load cities"] = EAST_AND_WEST
        plan["seed"]["Config"] = {
            **plan["seed"]["Config"],
            "slug_template": "highest-temperature-in-{city}-on-{month}-{day}-{year}",
            "event_url_template": "https://gamma-api.polymarket.com/events?slug={slug}",
            "city_slug_overrides": "{}", "days_ahead": "2", "days_back": "0", **config}
        plan["run"] = [{"node": "Build requests", "input": "Load cities", "show": 4000}]
    r = run_with("P0.2_market_discovery.template.json", "plan_P0.2_market_discovery.json", m)
    assert r["ok"], r
    today = datetime.datetime.now(datetime.timezone.utc).date()
    return [((datetime.date.fromisoformat(i["for_date"]) - today).days, i["city_key"])
            for i in r["outputs"]["Build requests"]]


def test_the_late_runs_also_ask_for_the_day_after_tomorrow_where_nine_comes_first():
    """Tokyo's 09:00 day-ahead call is 00:00 UTC and discovery first stored the
    market at 04:20 UTC, so 15 of 47 cities never had one."""
    got = _p02_days(early_from_hour_utc="0")
    assert [c for d, c in got if d == 2] == ["tokyo", "wellington", "karachi"]
    assert [c for d, c in got if d == 0] == [c for d, c in got if d == 1] \
        == [c["city_key"] for c in EAST_AND_WEST]


def test_the_morning_runs_ask_for_today_and_tomorrow_only():
    assert {d for d, _ in _p02_days(early_from_hour_utc="24")} == {0, 1}


def test_the_early_days_come_before_a_backfill_and_after_the_live_ones():
    days = [d for d, _ in _p02_days(early_from_hour_utc="0", days_back="1")]
    assert list(dict.fromkeys(days)) == [0, 1, 2, -1]


def test_discovery_reads_the_city_clock_and_starts_early_at_fifteen():
    nodes = {n["name"]: n["parameters"] for n in json.load(open(os.path.join(
        ROOT, "n8n", "P0.2_market_discovery.template.json")))["nodes"]}
    assert "timezone" in nodes["Load cities"]["url"]
    rows = {r["name"]: r["value"] for r in nodes["Config"]["assignments"]["assignments"]}
    assert rows["early_from_hour_utc"] == "15"


# ------------------------------------------------------------------ P0.3 ---
# P0.3 logged 'ok' unless more bands failed than were written. On 9 Oct
# 03:27Z (execution 9899) 63 of 1,188 bands got no row - all 129 failed
# fetches of 2,376 were "timeout of 20000ms exceeded" - and
# the run logged ok, so neither the Workflows page nor the watchdog's
# not_ok_24h saw it. Any lost book now makes the run partial, by kind.
P03 = "P0.3_book_volume_snapshot.template.json"
P03_PLAN = "plan_P0.3_book_snapshot.json"
_TIMEOUT = {"error": {"message": "timeout of 20000ms exceeded", "name": "AxiosError"}}


def _p03_book(token, bid="0.40", ask="0.45"):
    return {"market": "0xm", "asset_id": token,
            "bids": [{"price": bid, "size": "100"}], "asks": [{"price": ask, "size": "50"}]}


def _p03_fetch(*responses):
    def m(plan):
        plan["seed"]["Fetch book"] = list(responses)
    return m


def test_p03_a_lost_book_makes_the_run_partial():
    """b1 both books; b2 loses its YES book (no row); b3 loses its NO book."""
    r = run(P03, P03_PLAN)
    assert r["ok"], r
    s = r["outputs"]["Summary"][0]
    assert s["rows"] == 2
    assert s["status"] == "partial" and s["log"]["p_status"] == "partial"
    d = s["log"]["p_detail"]
    assert (d["requested"], d["failed"], d["no_failed"]) == (3, 1, 1)
    assert (d["requests_made"], d["fetch_failed"], d["fetch_failures"]) == (6, 2, {"timeout": 2})
    assert "2 of 6 fetches brought back no book: timeout 2" in s["summary"], s["summary"]
    rows = {row["band_id"]: row for row in r["outputs"]["Build snapshots"][0]["rows"]}
    assert set(rows) == {"b1", "b3"}
    assert rows["b1"]["no_book"] is not None and rows["b3"]["no_book"] is None


def test_p03_a_run_that_lost_nothing_is_ok():
    r = run_with(P03, P03_PLAN, _p03_fetch(*[_p03_book(f"t{i}") for i in range(6)]))
    assert r["ok"], r
    s = r["outputs"]["Summary"][0]
    assert s["status"] == "ok" and s["rows"] == 3
    d = s["log"]["p_detail"]
    assert d["fetch_failed"] == 0 and d["fetch_failures"] == {} and d["failed"] == 0
    assert "brought back no book" not in s["summary"]


def test_p03_more_bands_lost_than_written_is_still_attention():
    r = run_with(P03, P03_PLAN, _p03_fetch(_TIMEOUT, _p03_book("b1_no"), _TIMEOUT,
                                           _p03_book("b2_no"), _p03_book("b3_yes"), _p03_book("b3_no")))
    assert r["ok"], r
    s = r["outputs"]["Summary"][0]
    assert s["rows"] == 1 and s["log"]["p_detail"]["failed"] == 2
    assert s["status"] == "attention"


def test_p03_names_each_kind_of_loss():
    """A refusal by status, an empty book and a timeout are three different
    things to fix; the detail keeps them apart."""
    r = run_with(P03, P03_PLAN, _p03_fetch(
        {"error": {"message": "404 - No orderbook exists", "name": "NodeApiError", "httpCode": "404"}},
        _p03_book("b1_no"),
        {"market": "0xm", "asset_id": "b2_yes", "bids": [], "asks": []},
        _p03_book("b2_no"), _p03_book("b3_yes"), _TIMEOUT))
    assert r["ok"], r
    d = r["outputs"]["Summary"][0]["log"]["p_detail"]
    assert d["fetch_failures"] == {"http_404": 1, "no_levels": 1, "timeout": 1}
    assert d["fetch_failed"] == 3


def test_p03_fetch_carries_no_node_retry_that_cannot_retry_a_book():
    """A failed book is an {error} item (onError continueRegularOutput), and an
    HTTP error is one too (neverError false), so Build snapshots can count it.

    No retryOnFail beside it: n8n retries such a node only when its FIRST
    output item is an error, and then re-runs every request
    (packages/core/src/execution-engine/workflow-execute.ts, checkFailure reads
    data[0][0].json.error). From 8 Oct 15:46Z it was on and claimed three
    tries a book; a lost book anywhere but first got one (Codex, #352)."""
    wf = json.load(open(os.path.join(ROOT, "n8n", P03)))
    fetch = next(n for n in wf["nodes"] if n["name"] == "Fetch book")
    assert fetch.get("onError") == "continueRegularOutput"
    assert fetch["parameters"]["options"]["response"]["response"]["neverError"] is False
    assert not fetch.get("retryOnFail"), (
        "retryOnFail with continueRegularOutput retries only when the first book fails, "
        "and then fetches every book again")
