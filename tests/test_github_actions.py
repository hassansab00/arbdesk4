"""The GitHub Actions files are the desk's production scheduler, and nothing
tested them.

Every derived number the platform shows - probabilities, edges, signals,
skill, the databank, the calibration feedback - is written by one of these
workflows. If a schedule is wrong, a job has no timeout, or the account runs
out of Actions minutes, the UI does not show an error: it shows yesterday's
numbers, or an empty container, and keeps looking like a working desk.

On 2026-09-07 the account's Actions minutes ran out. Every workflow began
failing in 2-4 seconds with no runner, no steps and no logs - including
scheduled workflows on a commit that had succeeded the evening before. The
ingest stopped, and the platform filled with empty containers that looked
like application bugs. These tests exist so the file that caused it - the
duplicated CI trigger that billed every commit three times - cannot come
back quietly.
"""
import os
import yaml
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF_DIR = os.path.join(ROOT, ".github", "workflows")

# In YAML 1.1 the bare key `on:` parses as the boolean True. Every workflow
# file in the world hits this; safe_load gives you {True: {...}}, not "on".
ON = True


def workflows():
    out = []
    for name in sorted(os.listdir(WF_DIR)):
        if not name.endswith((".yml", ".yaml")):
            continue
        with open(os.path.join(WF_DIR, name)) as fh:
            out.append((name, yaml.safe_load(fh)))
    assert out, "no workflow files found"
    return out


def triggers(doc):
    t = doc.get(ON) or doc.get("on") or {}
    return t if isinstance(t, dict) else {k: None for k in (t if isinstance(t, list) else [t])}


# ------------------------------------------------------------------ minutes --

def _cron_matches(expr, minute, hour, dom, month, dow):
    """dow: 0=Sunday, matching cron. Supports *, */n, a-b, lists, and numbers."""
    fields = expr.split()
    assert len(fields) == 5, f"not a 5-field cron: {expr!r}"
    for field, value, lo, hi in zip(fields,
                                    (minute, hour, dom, month, dow),
                                    (0, 0, 1, 1, 0),
                                    (59, 23, 31, 12, 6)):
        if not _field_matches(field, value, lo, hi):
            return False
    return True


def _field_matches(field, value, lo, hi):
    for part in field.split(","):
        step = 1
        if "/" in part:
            part, step_s = part.split("/", 1)
            step = int(step_s)
        if part in ("*", "?"):
            start, end = lo, hi
        elif "-" in part:
            a, b = part.split("-", 1)
            start, end = int(a), int(b)
        else:
            start = end = int(part)
            if step == 1:
                if value == start:
                    return True
                continue
        if start <= value <= end and (value - start) % step == 0:
            return True
    return False


def runs_per_30_days(expr):
    """Exact count by walking every minute of a 30-day window.

    Approximating this ("*/6 is about four a day") is how a schedule change
    slips past review: the cost of `7 */2 * * *` versus `7 */6 * * *` is 240
    runs a month, and nobody eyeballs that difference correctly."""
    import datetime
    start = datetime.datetime(2026, 1, 1)
    n = 0
    for i in range(30 * 24 * 60):
        t = start + datetime.timedelta(minutes=i)
        # datetime weekday(): Monday=0..Sunday=6. cron: Sunday=0..Saturday=6.
        dow = (t.weekday() + 1) % 7
        if _cron_matches(expr, t.minute, t.hour, t.day, t.month, dow):
            n += 1
    return n


# ============================================================================
# THE BUDGET COUNTS MINUTES NOW, BECAUSE IT WAS MEASURING THE WRONG THING.
#
# A private repository meters Actions MINUTES. The repo is private (plan v2
# P0.2, decided 23 Sep) and the account is on GitHub Pro: 3,000 minutes a month
# (Hassan, 4 Oct; the free plan's 2,000 until then). That is a hard limit for
# scheduled work AND CI together, and only plan step P6.1 changes the two
# budgets below.
# This test counted RUNS and asserted "at ~2 billed minutes each". That
# assumption is what made the real cost invisible. Measured from the runs
# themselves on 2026-09-19:
#
#     workflow              runs/mo   min/run   min/mo
#     pipeline_intraday         180      10.2    1,835
#     pipeline_daily             30      29.0      870
#     forecasts                  30      18.5      556
#     observations              120       2.5      305
#     archive + log + model      64       1.5       93
#                                                -----
#                                                3,659
#
# Not ~850. 3,659 against a 2,000-minute allowance - about $13 a month of
# overage at standard Linux rates, which is real but nowhere near the sixty to
# a hundred dollars a month the bill actually shows. The rest is elsewhere:
# Supabase is over its 500 MB tier and Vercel bills separately. Counting runs
# could never have found any of this.
#
# WHAT WAS CUT, AND WHAT IT COST IN QUALITY: nothing.
#
#   -720  the intraday settlement sweep. Measured on a scheduled run: 5,647
#         candidates, 5,322 unreached, 292 proofs captured, ZERO positions
#         settled, 4 minutes 1 second - six times a day. The desk's own
#         holdings are checked in the first seconds; the remaining four
#         minutes walk an outcome archive at about one day of markets per run.
#         The intraday cycle now runs --holdings-only and the daily run keeps
#         the wide 900-second sweep. Positions settle as promptly or sooner,
#         and the archive still fills.
#
# WHAT IS LEFT, MEASURED, FOR THE NEXT DECISION - all three are real work and
# none of them is free:
#
#   ~522  band probabilities, 2.9 min x 180. Recomputing only the bands whose
#         forecast run or book snapshot changed would cut most of it, at the
#         risk of a stale price if the change detection is wrong. It touches
#         the most load-bearing code on the desk.
#   ~556  forecasts.yml, 18.5 min x 30, fetching 54 cities from several models
#         serially.
#   ~450  the daily settlement sweep's own 900 seconds, which is the price of
#         the outcome archive calibration needs.
#
# THE NUMBERS BELOW ARE MEASURED, NOT ASSUMED. A workflow with no measurement
# yet is costed at DEFAULT_MINUTES, which is deliberately generous: an
# unmeasured job should look expensive until somebody measures it.
# ============================================================================
MEASURED_MINUTES = {
    # 6.2 measured 2026-09-19 (mean of six scheduled runs; 10.2 before
    # --holdings-only). Plan v2 P6.1 step 3 (#134, the engine priced on a
    # thread pool): the first run on it, 24 Sep 10:37Z, took 1 min 48 s -
    # "Band probabilities" 34 s for 96 city-days, where 04:43Z took 231 s for
    # 65. Billed per job in whole minutes, so 2.0.
    # RE-MEASURED 30 Sep, NOT APPLIED HERE: 39 runs 23-30 Sep 09:00Z, job
    # median 227 s, 4.31 billed minutes a run (each job rounded up; Actions
    # jobs API). The other scheduled workflows measured the same way are also
    # above their figures here (pipeline_daily 38.9, forecasts 17.0 a run), so
    # the measured scheduled total, about 4,440 a month, is past
    # SCHEDULED_MINUTE_BUDGET. Only P6.1 may move the budget, and the spend is
    # Hassan's decision: docs/PLAN_PROGRESS.md, P6.1 row. The P4.7 queue and
    # bands-only banking (30 Sep) add to this job; measure them on real runs.
    # MEASURED 1-4 Oct, with the queue and the banking in it: 21 runs, 83
    # billed minutes, 3.95 a run (job 156-249 s; Actions jobs API, each job
    # rounded up). Every 6 hours from 4 Oct, at 02/08/14/20 UTC (20261004170000).
    # Measured 4-8 Oct (to 16:00Z), every 6 hours: 21 runs, 86 billed, 4.10 a
    # run (Actions jobs API, each job rounded up; S4, 8 Oct).
    # R46's trade backfill (ingest_trades.py --backfill, #365) is a step of
    # this job from 10 Oct. Its four runs to 11 Oct 14:39Z: jobs of 186-234 s,
    # 4 billed minutes each (Actions jobs API, each job rounded up). 4.1 kept;
    # 234 s is near the 240 s that would bill a fifth minute.
    # 7.6 from 2 Jan, an UPPER BOUND, NOT MEASURED: the daytime_retirement job
    # does its work in two of the four runs (6 minutes each allowed; the
    # nightly one over every dataset took 6-7, 30 Dec - 2 Jan) and ends at its
    # first step in the other two (1 minute each): 3.5 a run on average.
    "pipeline_intraday.yml": 7.6,
    # The hourly checkpoint tick (plan v2 P6.1 / P4.2). Dispatched 24 Sep:
    # 35 s with a cold venv cache, 21 s warm (7 checkpoints, script 11.8 s).
    # Billed at one minute; tick.py stops itself at 45 s.
    # Measured 1-4 Oct: 83 runs, 84 billed minutes (one run took two).
    # Measured 1 Oct 16:00Z - 8 Oct 16:00Z: 167 runs, 173 billed, 1.04 a run
    # (the slowest job 202 s; S4, 8 Oct).
    # 3.0 from 9 Oct, an UPPER BOUND, NOT MEASURED: the repository went public
    # (standard runners free) and tick.py's budget went from 45 s to 100 s
    # inside a 110 s deadline. A run that ends at its deadline is 2-4 s of
    # setup + 110 s, then an NWS step in 16 of 24 hours (readings 6-9 s,
    # 28 Sep) and the post steps (2-6 s, 27 Sep): past 120 s, so 3 billed-
    # equivalent minutes. Re-measure on the first full day (jobs API, each
    # job rounded up).
    # 4.0 from 13 Oct, an UPPER BOUND, NOT MEASURED: WXPredict's shadow step
    # (wxrd_live.py) runs last, rehearsed at 4.1 s on 12 Oct's 20:36Z tick
    # against the live tables, plus its cached virtualenv's restore; a run at
    # its deadline is then still under four minutes. A cold virtualenv
    # (numpy, pandas, scipy, lightgbm) adds about a minute, once per change
    # of requirements.wxpredict.txt. Re-measure on the first full day (jobs
    # API, each job rounded up).
    # 19 Dec: six FreezeLedger / PolyTherm fitted-weather steps join the tick
    # (Hassan approved). Their run time is NOT MEASURED; 4.0 is kept until the
    # first full day is measured (Actions jobs API, each job rounded up). The
    # job's timeout is now 20 minutes, the worst case for one run.
    "tick.yml": 4.0,
    # 29.0 measured 19 Sep. Measured 28 Sep with everything since in it (the
    # hit tournament 2 min 2 s, the width score 3 s, the engine replay 6 s):
    # the job ran 04:36:05-05:05:44, 29 min 39 s, billed 30. The settlement
    # sweep is the largest step, 15 min 0 s; the forecast ingest 3 min 29 s
    # (1,063 s on 27 Sep, before #204).
    # Measured 1-4 Oct: 33, 28, 24 and 31 billed, 29.0 a run. Its forecast
    # ingest took 276 s a run and wrote 0 archive rows on each of the 7 nights
    # 28 Sep - 4 Oct (ingest_log), because forecasts.yml had written them an
    # hour before. From 4 Oct that step IS the night's ingest (forecasts.yml is
    # started by hand), so it does what forecasts.yml's first link did: 597-799
    # s of script on 1-4 Oct (mean 667), against the 276 s it replaces. The
    # chain's second link (210-346 s a job, mostly fetching all 48 current runs
    # again) becomes a pass inside the step that asks only for what is still
    # missing (scripts/forecast_nightly.py): about a minute, not measured yet.
    # From 5 Oct (audit P3) up to two current-runs-only passes follow when a
    # city's current run is still missing; not measured yet. Their bound: the
    # 5 Oct second pass, which also read the archive window, logged 18 s after
    # the first (ingest_log 04:46:36Z and 04:46:54Z).
    # 29.0 + (667 - 276) / 60 + 1 = 36.5 on the means; 38 leaves room for a
    # slower night (1 Oct's daily run billed 33). Re-measure after a week.
    # WXPredict A.3 switches off five steps whose output reaches no price
    # (STOPPED_STEPS below): 366 s a night on the medians of 29 Sep - 5 Oct,
    # 432 s on 5 Oct (jobs API), so about 6-7 billed minutes a night. NOT
    # APPLIED HERE until three nights are measured with them off (A.3's
    # checkpoint); 38 stays the ceiling meanwhile.
    # MEASURED with them off, the three nights after #316 (6-8 Oct): 28, 31
    # and 27 billed (1,667, 1,838 and 1,590 s; jobs API). 7 Oct's 31 includes
    # the honest station model failing at its step timeout (fixed since). 31,
    # the slowest of the three (S4, 8 Oct).
    # Existing 31-minute estimate plus the new candidate job's 35-minute
    # timeout upper bound. Not a measured claim; the waiting gate skips ML.
    "pipeline_daily.yml": 66.0,
    # Measured per night, every chained link included (the clock dispatches
    # one run; an incomplete ingest chains the next). 27 Sep, before the
    # parallel ingest (#204): three links, 67 billed minutes. 28 Sep, the
    # first night with it: two links, 03:36:06-03:46:44 and 03:46:46-03:50:53,
    # billed 11 + 5 = 16, with Open-Meteo timing out on 17 of 48 cities in the
    # first pass. One night; re-measure before leaning on it.
    # Measured 1-4 Oct: 9 runs (two or three links a night), 71 billed, 15-25
    # a night. OFF THE CLOCK from 4 Oct (20261004170000): pipeline_daily runs
    # the same ingest. Kept for a backfill started by hand, which no budget
    # here counts.
    "forecasts.yml": 16.0,
    # Measured 1-4 Oct: 1 billed minute on each of 4 runs.
    "observations.yml": 1.0,
    # 1.5 measured before the nightly mirror (plan v2.1 P1.7) and the honest
    # training record (P2.9) were added to this job. Measured with both:
    # 27 Sep 6 min 45 s (billed 7); 28 Sep 10 min 43 s (billed 11), when the
    # training record ran into its 5-minute step timeout on Open-Meteo read
    # timeouts. That timeout bounds the job, so 11 is its worst case.
    # 13 from 28 Sep: the ensemble record (plan v2.4 P2.10 part 1) adds a step
    # bounded at 2 minutes (a 90 s deadline). Worst case 11 + 2; re-measure
    # after its first nights and lower it if the step runs short.
    # Measured 1-4 Oct: 14, 13, 13 and 14 billed (759-793 s). 29 Sep - 5 Oct,
    # seven nights: 14, 14, 14, 13, 13, 14 and 15, mean 13.86 (checked 5 Oct).
    # 2-8 Oct: 13, 13, 14, 15, 15, 15 and 19 billed, mean 14.86 (jobs API). 8
    # Oct's 19 (1,101 s) includes the price prune timing out (HTTP 504), which
    # #340's index fixes. 15, the nights without it (S4, 8 Oct).
    # 26.0 from 9 Oct, an UPPER BOUND, NOT MEASURED: the honest record's
    # deadline 240 -> 600 s and the ensemble record's 90 -> 360 s (the
    # repository is public, the steps' time is not billed), at most +11 min
    # on 15. Each run ends as soon as its cities answer; re-measure.
    # 15 Oct: at most four additional minutes for the settled venue record,
    # within this existing run (180 s shared deadline, four workers). This
    # Plus three minutes for the paired forward audit. This 33-minute value
    # is an upper bound, not a newly measured job duration.
    # 11 Dec: 1,706 s (28.4 min) measured for the run of 02:36Z (timing API).
    # Plus at most two minutes for the private_retirement job's nightly count,
    # NOT MEASURED; its retire step runs only when Hassan switches it on, and
    # is re-measured on its first run.
    "archive_observations.yml": 35.0,
    # Measured 1-4 Oct: 1 billed minute on each of 4 runs.
    "paper_trade_log.yml": 1.0,
    # 1.5 measured before 2026-09-22; the wind-direction backfill added a
    # step that reads 22k cache rows and scans ~415k archived observations
    # the first time it runs, and writes nothing on every run after that.
    # Held at 4.0 until a run with the step in it has been timed - the
    # budget may round up, it may not guess low.
    # Timed 5 Oct 08:36Z with the step in it: 50 s, billed 1 (jobs API; S4).
    "weather_model.yml": 1.0,
    "live_weather.yml": 1.5,
    "verify_resolution_source.yml": 1.5,
    "backtest.yml": 1.5,
}
DEFAULT_MINUTES = 5.0

# 2,850, set by plan v2 P6.1 on 4 Oct (the reason, as the repo requires).
#
# The account's allowance is 3,000 minutes a month (GitHub Pro, Hassan 4 Oct),
# and he asked for the TOTAL to stay under it. CI comes out of the same 3,000:
# tests.yml and web.yml billed 2,240 minutes from 4 Sep to 3 Oct (the build of
# plan v2: 749 test runs), and 94 from 1 to 4 Oct 10:53Z. So the scheduled
# budget is the allowance minus what CI needs, not the allowance.
#
# Measured before 4 Oct, scheduled alone: 114, 116 and 101 billed minutes on
# 1-3 Oct, about 3,310 a month - over 3,000 with no CI at all. 20261004170000
# takes forecasts.yml off the clock (pipeline_daily runs that ingest already)
# and runs pipeline_intraday every 6 hours instead of every 4. With the
# figures above, rounded up where a job has not yet run in its new shape, the
# scheduled total is 2,835 (on the measured means, about 2,750). That leaves
# 150 to 250 a month for CI. With its two suites side by side, tests.yml's
# first run (PR #302, 4 Oct) took 170 s, 3 billed minutes against 5 before, so
# roughly 50-80 runs a month. A month of
# development busier than that goes over 3,000, and the next lever (a cadence
# or a step) is chosen and written down here.
#
# (Until 4 Oct this was 3,000, "where the desk actually is" against the free
# plan's 2,000, with the scheduled work measured at about 2,940.)
#
# CI RAN HOT (measured 5 Oct): October to 5 Oct 09:00Z billed 890, CI 379 of
# them, 302 on 4 Oct alone. The lever chosen (Hassan, 5 Oct): CI no longer
# re-runs on main after a merge (10 of 41 test runs 4 Oct 13:21Z - 5 Oct
# 08:41Z); see test_ci_does_not_run_again_on_main_after_a_merge.
#
# PUBLIC FROM 9 OCT (Hassan: "okay i made it public"). GitHub's billing docs
# (read 9 Oct): Actions usage is free for public repositories on standard
# GitHub-hosted runners; the plan's included minutes apply to private ones.
# So the 3,000 no longer binds anything, and this budget stops being the
# allowance less CI. It stays as a guard: a schedule or a job that runs away
# is still a fault. 6,000 is about one and a half times the scheduled total
# once the tick has 100 s (4,096 a month with the tick at its 3.0 upper
# bound, 2,685 before; 4,426 from Wave 2.B, 9 Oct, with the nightly archive
# at its 26.0 upper bound), so doubling the hourly tick's cadence (+2,160)
# still fails here.
# P6.1, 15 Oct: the existing daily dispatch gains one bounded candidate job
# (35 min upper bound, skipped by its planning gate until data is eligible).
# The resulting upper-bound accounting is 6,406 min/30 days, not a measured
# runtime or billed usage. Public standard runners remain free; cadence and
# run budget are unchanged. Keep a finite guard, including the new job.
# P6.1, 2 Jan: 7,000. pipeline_intraday gains the daytime_retirement job, so a
# day's old rows leave the database at 14:36 and 20:36 as well as at night (the
# Supabase free plan, Hassan: "keep going until its under 477"). The upper-bound
# total is 6,886. Runs on a public repository are not billed; no new dispatch,
# and the run budget is unchanged. Doubling the tick (+2,880) still fails.
SCHEDULED_MINUTE_BUDGET = 7000

# The account's monthly allowance for PRIVATE repositories (GitHub Pro), for
# the messages below. It does not apply while the repository is public.
MONTHLY_ALLOWANCE = 3000

# Kept so a schedule change that doubles the RUNS is still visible even if the
# per-run time falls. Both ceilings apply.
#
# 1,060, raised from 430 by plan v2 P6.1 (the reason, as the repo requires):
# the hourly checkpoint tick adds 720 runs a month, one billed minute each.
# It is paid for by the engine speed-up it follows - intraday fell from 6.2
# to 2.0 billed minutes a run, 756 minutes a month - so the MINUTE budget
# above is unchanged and still binds (2,956 of 3,000 when this was set).
# Plan v2 targets 800 once intraday, forecasts, observations and paper_fill
# are folded into the tick and daily.yml; lower this then.
#
# 1,000 from 4 Oct (P6.1, 20261004170000): forecasts.yml off the clock (-30)
# and intraday every 6 hours (-60) take the scheduled runs from 1,054 to 964 a
# month; 1,000 leaves room for one more daily job and no more.
SCHEDULED_RUN_BUDGET = 1000


class _StrictLoader(yaml.SafeLoader):
    """A loader that REFUSES a duplicate key instead of quietly picking one."""


def _no_duplicate_keys(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                None, None, f"duplicate key {key!r}", key_node.start_mark)
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_duplicate_keys)


def test_no_workflow_file_declares_the_same_key_twice():
    """THE FAILURE MODE IS SILENT LOCALLY AND TOTAL ON GITHUB.

    A step may carry one `env:` block. Give it two and yaml.safe_load - which
    is what every other test in this file uses, and what a local check uses -
    keeps the LAST and discards the first without a word. GitHub's parser is
    stricter: it rejects the whole file, so the workflow never starts. The run
    that appears has zero jobs, zero seconds, a conclusion of failure, and a
    name that has fallen back to the file path because GitHub could not read
    the `name:` key either.

    Measured: eighteen consecutive Backtest runs failed that way, from the
    commit that added a second `env:` to backtest.yml's last step onward, and
    every local check passed throughout - including the test that asserts the
    budget is declared, because it reads the raw text with a regex and the
    string was there. The string being present and the file being valid are
    different claims, and only one of them was being tested.
    """
    for name, _doc in workflows():
        path = os.path.join(WF_DIR, name)
        try:
            yaml.load(open(path), Loader=_StrictLoader)
        except yaml.YAMLError as e:
            raise AssertionError(
                f"{name} declares the same key twice, so GitHub will refuse "
                f"the whole file and the workflow will never start: {e}"
            ) from None


# The n8n clock's schedule trigger fires once an hour at this minute; a CLOCK
# entry names only hours (and optionally weekdays). Read from the template, so
# moving the trigger moves every test that reasons about start times.
def _clock_template():
    import json as _json
    return _json.load(open(os.path.join(ROOT, "n8n", "P6.1_clock.template.json")))


CLOCK_MINUTE = next(n["parameters"]["rule"]["interval"][0]["triggerAtMinute"]
                    for n in _clock_template()["nodes"] if n["type"].endswith("scheduleTrigger"))


def clock_entry(file):
    """The CLOCK table entry that dispatches `file`, or None."""
    import json as _json
    import re as _re
    for node in _clock_template()["nodes"]:
        m = _re.search(r"const CLOCK = (\[.*?\]);\n", node.get("parameters", {}).get("jsCode", ""))
        if m:
            return next((e for e in _json.loads(m.group(1)) if e["file"] == file), None)
    return None


CLOCK_MIGRATION = "20260926130000_the_clock_moves_into_supabase.sql"
# Later migrations that change the schedule, in order. Each carries a
# jsonb_to_recordset literal of the entries it changes; an entry replaces the
# seed's hours (and weekdays, if it names them) for that file.
CLOCK_CHANGES = [
    "20261004170000_the_minutes_fit_the_pro_plan.sql",   # P6.1, 4 Oct
]


def clock():
    """{workflow file: runs per 30 days} dispatched on the desk's clock.

    GitHub's cron dropped 6 of the tick's first 7 hourly runs on 24 Sep, so
    every scheduled workflow is started by a clock instead: n8n's P6.1_clock
    until 26 Sep, then public.clock_tick() in Supabase (pg_cron + pg_net, plan
    v2 P6.2). Those runs bill Actions minutes exactly as scheduled ones do, so
    they count here. The schedule is one JSON literal in the migration that
    seeds public.clock_schedule, parsed.
    """
    import datetime as _dt
    import json as _json
    import re as _re

    def literal(name):
        sql = open(os.path.join(ROOT, "supabase", "migrations", name)).read()
        m = _re.search(r"jsonb_to_recordset\(\s*'(\[.*?\])'::jsonb", sql, _re.S)
        assert m, f"the clock's schedule literal is missing from {name}"
        return _json.loads(m.group(1))

    entries = {e["file"]: dict(e) for e in literal(CLOCK_MIGRATION)}
    for name in CLOCK_CHANGES:
        for change in literal(name):
            assert change["file"] in entries, f"{name} changes {change['file']}, which the clock never had"
            entries[change["file"]].update(change)
    out = {}
    for entry in entries.values():
        hours = entry["hours_utc"]
        per_day = 24 if hours == "*" else len(set(hours))
        # weekdays_utc (0 = Sunday) limits an entry to some days of the week,
        # counted over the same 30 days from 1 Jan 2026 that runs_per_30_days
        # walks for a GitHub cron's day-of-week field.
        days = entry.get("weekdays_utc")
        n_days = sum(1 for i in range(30)
                     if not days or ((_dt.date(2026, 1, 1) + _dt.timedelta(days=i)).weekday() + 1) % 7 in days)
        out[entry["file"]] = out.get(entry["file"], 0) + per_day * n_days
    return out


# The n8n clock's CLOCK table is no longer counted: that workflow is switched
# off once the Supabase clock runs, and counting both would double the budget.
n8n_clock = clock


# THE FALLBACK WHILE n8n COULD NOT DISPATCH (24-25 Sep). GitHub's crons were
# restored on tick.yml and pipeline_intraday.yml while every n8n dispatch was
# refused ("Resource not accessible by personal access token"). Empty now:
# every scheduled workflow is on the n8n clock and none keeps a GitHub cron.
# A file listed here may keep a cron at exactly the clock's cadence, counted once.
GITHUB_CRON_FALLBACK = {}


def _scheduled():
    """[(runs_per_month, minutes_per_run, name)] for every workflow on a clock:
    GitHub's own cron, or n8n's clock dispatching it."""
    runs = dict(n8n_clock())
    for name, doc in workflows():
        sched = triggers(doc).get("schedule") or []
        n = sum(runs_per_30_days(entry["cron"]) for entry in sched)
        if n and name in GITHUB_CRON_FALLBACK:
            runs[name] = max(runs.get(name, 0), n)
        elif n:
            runs[name] = runs.get(name, 0) + n
    out = [(n, MEASURED_MINUTES.get(name, DEFAULT_MINUTES), name) for name, n in runs.items() if n]
    return sorted(out, key=lambda r: -r[0] * r[1])


def test_the_n8n_clock_is_the_only_clock_for_what_it_starts():
    """A workflow on the n8n clock that ALSO keeps a GitHub cron runs twice
    whenever GitHub's cron does fire - double the minutes for the same work.
    And the clock can only start a workflow that exists and takes
    workflow_dispatch; GitHub answers anything else with a 404 or a 422."""
    clock = n8n_clock()
    assert clock, "the n8n clock template (n8n/P6.1_clock.template.json) has no CLOCK table"
    docs = dict(workflows())
    for name in clock:
        assert name in docs, f"the n8n clock dispatches {name}, which does not exist"
        t = triggers(docs[name])
        assert "workflow_dispatch" in t, f"{name} is on the n8n clock but cannot be dispatched"
        if name in GITHUB_CRON_FALLBACK:
            # The fallback keeps the clock's cadence exactly, so switching back
            # is deleting the cron and nothing else.
            n = sum(runs_per_30_days(e["cron"]) for e in t.get("schedule") or [])
            assert n == clock[name], (
                f"{name}'s fallback cron runs {n} times a month, the n8n clock {clock[name]}")
            continue
        assert not t.get("schedule"), (
            f"{name} is on the n8n clock AND has a GitHub cron, so it runs twice "
            f"whenever GitHub's cron fires")


def test_the_scheduled_workflows_fit_in_the_minute_allowance():
    """MINUTES, not runs. Counting runs and assuming two billed minutes each
    put the real bill at ~850 when it was 3,659, which is the whole reason the
    cost was invisible."""
    rows = _scheduled()
    total = sum(n * m for n, m, _ in rows)
    detail = "\n".join(f"    {n:>4} runs x {m:>5.1f} min = {n * m:>7.0f} min/mo  {name}"
                        for n, m, name in rows)
    assert total <= SCHEDULED_MINUTE_BUDGET, (
        f"scheduled workflows cost {total:.0f} minutes a month, over the "
        f"{SCHEDULED_MINUTE_BUDGET} budget.\n"
        f"The repository is public (9 Oct), so standard runners are free; the "
        f"budget guards against a runaway schedule. (Private, the allowance would "
        f"be {MONTHLY_ALLOWANCE:,} a month for scheduled work and CI together.)\n"
        f"Cut a cadence, make a job faster, or raise the budget WITH THE REASON "
        f"written into the constant.\n{detail}")


def test_every_schedule_change_is_counted():
    """The budget counts the clock from the seed's literal plus CLOCK_CHANGES.
    A migration that changes public.clock_schedule without being listed there
    would run on the live clock and never reach the budget."""
    import re
    mig_dir = os.path.join(ROOT, "supabase", "migrations")
    writers = []
    for name in sorted(os.listdir(mig_dir)):
        if name <= CLOCK_MIGRATION or not name.endswith(".sql"):
            continue
        sql = open(os.path.join(mig_dir, name)).read()
        if re.search(r"(update|insert\s+into|delete\s+from)\s+public\.clock_schedule\b", sql, re.I):
            writers.append(name)
    assert writers == CLOCK_CHANGES, (
        f"these migrations change the clock: {writers}; CLOCK_CHANGES lists {CLOCK_CHANGES}")


def test_forecasts_run_inside_the_daily_pipeline_now():
    """4 Oct (P6.1): forecasts.yml is started by hand only, and pipeline_daily's
    first step is the night's forecast ingest - so it must still be there, and
    first, or the skill and outcome steps after it read yesterday's archive."""
    runs = n8n_clock()
    assert runs.get("forecasts.yml", 0) == 0
    assert runs.get("pipeline_daily.yml") == 30
    doc = dict(workflows())["pipeline_daily.yml"]
    steps = [st for st in next(iter(doc["jobs"].values()))["steps"] if "run" in st]
    # Read-only private preparation is setup; forecasts remain the first
    # producer and must still precede every outcome/skill/learning stage.
    first = next(st for st in steps if "pip install" not in st["run"]
                 and "private_capture_prepare.py" not in st["run"])
    preparation = next(st for st in steps if "private_capture_prepare.py" in st["run"])
    assert steps.index(preparation) < steps.index(first)
    assert first["run"].strip() == "python scripts/forecast_nightly.py", first


def test_the_run_count_is_still_capped_too():
    """A cheap job scheduled every minute is still a problem, and a minute
    budget alone would not see it until the per-run time was measured."""
    rows = _scheduled()
    total = sum(n for n, _, _ in rows)
    assert total <= SCHEDULED_RUN_BUDGET, (
        f"scheduled runs are {total}/month, over the {SCHEDULED_RUN_BUDGET} budget")


def test_every_scheduled_workflow_has_a_measured_cost():
    """An unmeasured job is costed at DEFAULT_MINUTES, which is generous on
    purpose - but a job that stays unmeasured is a hole in the budget."""
    missing = [name for _, _, name in _scheduled() if name not in MEASURED_MINUTES]
    assert not missing, (
        "these scheduled workflows have never had their runtime measured, so the "
        f"budget is guessing at {DEFAULT_MINUTES} minutes each: {missing}")


def test_the_intraday_cycle_does_not_walk_the_whole_outcome_archive():
    """Four minutes a cycle, six cycles a day, settling zero positions. The
    holdings check takes seconds; the archive sweep belongs in the daily run."""
    import re
    src = open(os.path.join(WF_DIR, "pipeline_intraday.yml")).read()
    m = re.search(r"python scripts/paper_settlement\.py[^\n]*", src)
    assert m, "the intraday pipeline no longer runs the settlement sweep at all"
    assert "--holdings-only" in m.group(0), m.group(0)

    daily = open(os.path.join(WF_DIR, "pipeline_daily.yml")).read()
    d = re.search(r"python scripts/paper_settlement\.py[^\n]*", daily)
    assert d and "--holdings-only" not in d.group(0), (
        "the wide sweep has to happen somewhere or the outcome archive stops "
        "filling and calibration starves")


def test_no_workflow_bills_the_same_commit_twice():
    """`on: push` with no branch filter alongside `on: pull_request` runs the
    same sha on the branch, again for the PR, and again when it lands on main.

    Three identical runs for one piece of information. At ~100 commits a month
    that was ~600 of the 2,000 free minutes spent on duplicates."""
    for name, doc in workflows():
        t = triggers(doc)
        if "push" not in t or "pull_request" not in t:
            continue
        push = t["push"] or {}
        assert push.get("branches"), (
            f"{name} runs on every push AND on pull_request, so every commit on a "
            f"branch with a PR open is billed at least twice. Restrict the push "
            f"trigger to the branches that matter (branches: [main]).")


def test_ci_does_not_run_again_on_main_after_a_merge():
    """Hassan, 5 Oct: the pull request's run is the check; the squash lands
    the same tree on main, so running the suite and the web build again there
    paid twice for one answer (10 of 41 test runs, 4 Oct 13:21Z - 5 Oct
    08:41Z), with October already past the allowance's pace. A manual run
    stays available."""
    docs = dict(workflows())
    for name in ("tests.yml", "web.yml"):
        t = triggers(docs[name])
        assert "push" not in t, f"{name} runs again on push - a merged PR is billed twice"
        assert "pull_request" in t and "workflow_dispatch" in t, name


def test_ci_workflows_cancel_a_superseded_run():
    """A second push while the first run is still going makes the first answer
    worthless - it is testing a commit nobody will ship. Paying for it anyway
    is the easiest minutes to give back."""
    for name, doc in workflows():
        t = triggers(doc)
        if not ({"push", "pull_request"} & set(t)):
            continue
        conc = doc.get("concurrency")
        assert conc, f"{name} has no concurrency group - superseded runs bill in full"
        assert conc.get("cancel-in-progress") is True, (
            f"{name} has a concurrency group but does not cancel in progress")


def test_every_job_has_a_timeout():
    """GitHub's default job timeout is SIX HOURS. One hung job - a weather API
    that accepts the connection and never answers - is 360 minutes, 18% of the
    monthly allowance, spent on a job that was never going to finish."""
    for name, doc in workflows():
        for job_name, job in (doc.get("jobs") or {}).items():
            assert job.get("timeout-minutes"), (
                f"{name} / job {job_name} has no timeout-minutes: it can burn "
                f"the default 6 hours of the monthly allowance on one hang")


# A JOB TIMEOUT CEILING, because "has a timeout" turned out to mean nothing.
#
# Measured over this repository's entire run history (694 runs, 2026-08-23 to
# 2026-09-14, 2,445 billed minutes): FIVE runs account for 1,241 of those
# minutes - 51% of everything the desk has ever spent on Actions. All five are
# `forecasts.yml` started by hand, on 26, 27 and 28 August, at 341, 341, 332,
# 121 and 106 minutes each.
#
# Every one of them had a timeout. The timeout was 350 minutes, which is not a
# bound - it is 17% of the monthly allowance handed to ONE run of ONE job, and
# three of them in a row is the account. `test_every_job_has_a_timeout` passed
# throughout.
#
# The cadence was never the cause and cutting it would have saved almost
# nothing; docs/compute_budget.md has the measurement. This is the guard that
# was actually missing.
MAX_JOB_MINUTES = 120


def test_no_single_job_can_burn_a_fifth_of_the_month():
    """120 minutes is the longest anything here legitimately needs - the
    backtest, which replays months of book history and only runs on demand.
    The daily pipeline sits at 90, the intraday at 30, and the backfill that
    caused this is 25 per link with a bounded continuation chain.

    Raising this ceiling is allowed. Raising it by accident is not."""
    for name, doc in workflows():
        for job_name, job in (doc.get("jobs") or {}).items():
            declared = job.get("timeout-minutes")
            if declared is None:
                continue          # test_every_job_has_a_timeout owns that case
            assert int(declared) <= MAX_JOB_MINUTES, (
                f"{name} / job {job_name} may run for {declared} minutes - "
                f"{int(declared) * 100 // MONTHLY_ALLOWANCE}% of the {MONTHLY_ALLOWANCE:,}-minute monthly "
                f"allowance on a single run. The ceiling is "
                f"{MAX_JOB_MINUTES}. Split the work into resumable links, as "
                f"forecasts.yml does, or raise MAX_JOB_MINUTES deliberately "
                f"and say why.")


def test_every_scheduled_workflow_can_be_started_by_hand():
    """When a schedule is missed - the account was out of minutes, GitHub had an
    incident, the runner queue was full - the data does not backfill itself.
    Someone has to start the run, and a workflow with no workflow_dispatch
    cannot be started at all without editing the file."""
    for name, doc in workflows():
        t = triggers(doc)
        if "schedule" not in t:
            continue
        assert "workflow_dispatch" in t, (
            f"{name} is scheduled but has no workflow_dispatch - a missed run "
            f"cannot be started by hand")


def test_no_workflow_exposes_the_service_key_to_the_browser():
    """The service key bypasses every row-level policy. A NEXT_PUBLIC_ name is
    compiled into the JavaScript bundle and served to anyone who opens the
    site, so the two must never meet - not in a workflow env, not in a build
    arg, not anywhere."""
    for name in sorted(os.listdir(WF_DIR)):
        if not name.endswith((".yml", ".yaml")):
            continue
        text = open(os.path.join(WF_DIR, name)).read()
        for line in text.splitlines():
            if "NEXT_PUBLIC" in line and ("SERVICE" in line.upper() or "SECRET" in line.upper()):
                pytest.fail(f"{name}: {line.strip()} - a service key under a "
                            f"NEXT_PUBLIC_ name ships to the browser")


def test_a_workflow_that_retriggers_itself_is_bounded():
    """forecasts.yml re-runs itself while the backfill reports INCOMPLETE.

    Nothing bounded that. A range that can never finish - no data for those
    dates, an API answering with nothing, a bug that always prints INCOMPLETE -
    re-triggers forever at up to 330 billed minutes a link. Six links is the
    entire monthly allowance, and the symptom is not a loud failure: it is
    every OTHER workflow starting to fail for no visible reason, which is
    exactly what happened on 2026-09-07.

    A self-triggering workflow must carry a depth input and refuse to continue
    past a limit."""
    import glob

    for path in sorted(glob.glob(os.path.join(WF_DIR, "*.yml"))):
        text = open(path).read()
        name = os.path.basename(path)
        if "gh workflow run" not in text:
            continue
        doc = yaml.safe_load(text)
        inputs = ((triggers(doc).get("workflow_dispatch") or {}).get("inputs") or {})
        assert "depth" in inputs, (
            f"{name} re-triggers itself but has no depth input - the chain is "
            f"unbounded and one stuck backfill drains the month's minutes")
        jobs = doc.get("jobs") or {}
        retrigger = [j for j in jobs.values() if "gh workflow run" in yaml.dump(j)]
        assert retrigger, name
        for job in retrigger:
            cond = str(job.get("if", ""))
            assert "depth" in cond, (
                f"{name}: the re-trigger job does not check depth, so nothing "
                f"stops the chain")


def test_nothing_polls_on_a_cron():
    """A cron that fires more often than hourly is a poll, and a poll bills a
    full minute each time to discover there is nothing to do.

    backtest.yml used to run every 10 minutes: 4,320 runs a month, ~6,500
    billed minutes against a 2,000-minute allowance, almost all of it spent
    finding an empty queue. Work that has to start promptly belongs on
    repository_dispatch, which costs nothing until something asks."""
    for name, doc in workflows():
        for entry in (triggers(doc).get("schedule") or []):
            expr = entry["cron"]
            minute = expr.split()[0]
            assert minute != "*" and "/" not in minute, (
                f"{name} has cron {expr!r} - that fires within the hour, which "
                f"is a poll. Use repository_dispatch for prompt work.")


def test_the_pipelines_do_not_skip_a_step_after_a_failure():
    """Merging six workflows into one job traded six independent runs for one
    chain, and a chain stops at the first failure by default.

    That would mean a broken settlement run silently costing a day of skill,
    databank, calibration and every derived table - six things going stale
    because one thing broke, which is worse than the bill the merge saved.
    Every step carries `if: !cancelled()`, so a failure is reported and the
    rest still runs."""
    import glob

    checked = 0
    for path in sorted(glob.glob(os.path.join(WF_DIR, "pipeline_*.yml"))):
        doc = yaml.safe_load(open(path))
        name = os.path.basename(path)
        for job_name, job in (doc.get("jobs") or {}).items():
            for step in job["steps"]:
                if "uses" in step or step.get("run", "").startswith("pip install"):
                    continue          # setup: a failure here IS fatal
                cond = str(step.get("if", ""))
                if (name, step.get("name")) in STOPPED_STEPS:
                    continue          # held by test_the_stopped_steps_are_exactly_these
                assert "cancelled()" in cond, (
                    f"{name} / {step.get('name', step.get('run'))!r} has no "
                    f"`if: !cancelled()` - one failure upstream silently skips it")
                assert step.get("timeout-minutes"), (
                    f"{name} / {step.get('name')!r} has no step timeout, so one "
                    f"hang burns the whole job's budget")
                checked += 1
    assert checked >= 10, f"expected the pipeline steps to be checked, saw {checked}"


# STEPS SWITCHED OFF ON PURPOSE (WXPredict build, wave A.3; docs/WXPREDICT_BUILD.md
# section 3.6). Each refit something no price reads: measured 5 Oct, 366 s a
# night on the medians of 7 nights. Named here one by one, so a step cannot
# drift into `if: false` unnoticed, and a restart is a deliberate edit here too.
# "Learn strategy parameters" was restarted 7 Oct (Hassan: "turn learning on";
# migration 20261007100000 switched settings.strategy_learning on).
STOPPED_STEPS = {
    ("pipeline_daily.yml", "Promote or shadow the fitted models"),
    ("pipeline_daily.yml", "Re-fit calibration map"),
    ("pipeline_daily.yml", "Fit the intraday trajectory"),
    ("pipeline_daily.yml", "The hit tournament"),
}


def test_the_stopped_steps_are_exactly_these():
    """A stopped step stays in the file, reversible: `if: false`, its timeout,
    and a comment right above it naming the build document and how to restart."""
    import glob

    found = set()
    for path in sorted(glob.glob(os.path.join(WF_DIR, "pipeline_*.yml"))):
        name = os.path.basename(path)
        text = open(path).read()
        doc = yaml.safe_load(text)
        for job in (doc.get("jobs") or {}).values():
            for step in job["steps"]:
                cond = step.get("if")
                if cond is False or str(cond).replace(" ", "") == "${{false}}":
                    found.add((name, step.get("name")))
                    assert step.get("timeout-minutes"), step.get("name")
                    head = text[:text.index(f"- name: {step['name']}\n")]
                    comment = head[head.rstrip().rfind("\n\n"):]
                    assert "STOPPED by the WXPredict build, wave A.3" in comment, step["name"]
                    assert "docs/WXPREDICT_BUILD.md" in comment and "To restart it" in comment, step["name"]
    assert found == STOPPED_STEPS, (
        f"switched off: {sorted(found)}; expected exactly {sorted(STOPPED_STEPS)}")


# WXPredict build, wave A.6 (Hassan, 6 Oct: "do what's necessary as long as
# nothing's broken"): the manual workflows that neither the clock, the web app
# nor n8n starts, and whose job something else now does. Two of the four that
# nothing starts stay on, because nothing else can do their job:
# retire_desks is the only way to retire a desk (the service key lives only in
# this repo's secrets), and verify_resolution_source is the only test of the
# weather.gov parser that settings.settlement_verified depends on
# (docs/settlement_verification.md; Codex on #322).
TURNED_OFF_WORKFLOWS = {
    "live_weather.yml",
    "restore_edge_marks.yml",
}


def test_the_turned_off_workflows_are_exactly_these():
    """A turned-off workflow stays in the file, reversible: every job is
    `if: false`, it can still only be started by hand, and a comment above the
    job names the build document, why, and how to turn it back on."""
    import glob

    found = set()
    for path in sorted(glob.glob(os.path.join(WF_DIR, "*.yml"))):
        name = os.path.basename(path)
        text = open(path).read()
        doc = yaml.safe_load(text)
        jobs = doc.get("jobs") or {}
        off = [j for j in jobs.values() if j.get("if") is False]
        if not off:
            continue
        found.add(name)
        assert len(off) == len(jobs), f"{name}: every job is off, or none is"
        assert list(triggers(doc)) == ["workflow_dispatch"], f"{name}: by hand only"
        head = text[text.index("jobs:\n"):]
        assert "TURNED OFF by the WXPredict build, wave A.6" in head, name
        assert "docs/WXPREDICT_BUILD.md" in head and "To turn it back on" in head, name
    assert found == TURNED_OFF_WORKFLOWS, (
        f"turned off: {sorted(found)}; expected exactly {sorted(TURNED_OFF_WORKFLOWS)}")
    assert "retire_desks.yml" not in found, "the only way to retire a desk stays on"
    assert "verify_resolution_source.yml" not in found, "the only test of the settlement parser stays on"


def test_n8n_only_dispatches_workflows_that_exist():
    """P2.1 fires GitHub Actions by FILENAME, and nothing connected the two.

    Merging nine workflows into two pipelines left P2.1 dispatching
    databank.yml, skill.yml and model_forecast.yml - three files that no longer
    exist. GitHub answers a dispatch to a missing workflow with a 404, so the
    relearn chain would have reported failures for stages that were simply
    pointed at the wrong name, days after the rename, with nothing tying the
    cause to the effect.

    A workflow file may be renamed. It may not be renamed without the thing
    that fires it following."""
    import glob
    import json as _json
    import re as _re

    have = {os.path.basename(p) for p in glob.glob(os.path.join(WF_DIR, "*.yml"))}
    n8n_dir = os.path.join(ROOT, "n8n")
    seen = 0
    for path in sorted(glob.glob(os.path.join(n8n_dir, "*.json"))):
        doc = _json.load(open(path))
        for node in doc.get("nodes", []):
            code = node.get("parameters", {}).get("jsCode", "")
            # only the stage table, not the prose around it: a comment may
            # name an old file precisely to explain what it was renamed from
            for line in code.splitlines():
                if line.lstrip().startswith("//"):
                    continue
                for ref in _re.findall(r"'([A-Za-z0-9_]+\.yml)'", line):
                    seen += 1
                    assert ref in have, (
                        f"{os.path.basename(path)} / {node['name']} dispatches "
                        f"{ref}, which is not in .github/workflows/. Every "
                        f"dispatch to it 404s.")
    assert seen >= 3, f"expected to find the dispatch table, saw {seen} references"


def test_research_failures_are_reported_after_independent_tick_work():
    doc = yaml.safe_load(open(os.path.join(WF_DIR, 'tick.yml')).read())
    steps = doc['jobs']['tick']['steps']
    report = next(s for s in steps if s.get('name') == 'Report research stage failures')
    assert 'exit 1' in report['run']
    assert report.get('continue-on-error') is not True
    assert '!cancelled()' in report['if']
    for name in ('shared_weather', 'temperature_research'):
        stage = next(s for s in steps if s.get('id') == name)
        assert stage['continue-on-error'] is True
        assert f"steps.{name}.outcome == 'failure'" in report['if']
    assert ' || ' in report['if']
    settlement = next(s for s in steps if s.get('name') == 'Bank newly confirmed settlement ladders')
    assert steps.index(settlement) < steps.index(report)
    assert steps[-1]['name'] == 'Trade prints, collected'
    assert '!cancelled()' in settlement['if']


def test_the_tick_asks_again_when_the_private_download_hangs(tmp_path):
    """28 Dec 02:36Z: one hung download cost the hour's calls. Run the step's own text with a stand-in python."""
    import os
    import subprocess
    tick = yaml.safe_load(open(os.path.join(ROOT, ".github/workflows/tick.yml")).read())
    step = next(s for j in tick["jobs"].values() for s in j["steps"]
                if s.get("name") == "Prepare verified private weather captures")
    assert "timeout -k 2 36 " in step["run"] and 3 * (36 + 2) < step["timeout-minutes"] * 60
    python = tmp_path / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text('#!/bin/bash\n[ -e mount ] && exit 9\nmkdir mount; echo x >> tries\n'
                      '[ "$(wc -l < tries)" -ge "$GOOD" ] && exit 0\nsleep 30\n')
    python.chmod(0o755)

    def run(good):
        (tmp_path / "tries").unlink(missing_ok=True)
        done = subprocess.run(["bash", "-e", "-c", step["run"].replace("-k 2 36", "-k 1 0.5")], cwd=tmp_path,
                              env=dict(os.environ, AD4_PRIVATE_CAPTURE_ROOT="mount", GOOD=str(good)))
        return done.returncode, len((tmp_path / "tries").read_text().split())
    assert run(1) == (0, 1)
    assert run(2) == (0, 2)
    assert run(9) == (1, 3)
