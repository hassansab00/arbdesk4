"""A dispatched run that never logged is a failure (audit repair 2, 29 Sep).

run_health_watchdog() counted only ingest_log rows with status 'error', and a
job that dies before its own log_run writes none. 27-29 Sep: 19 production runs
failed (Actions run list) and every watchdog run said failed_jobs_24h 0.

  * supabase/migrations/20260930001000_a_dispatched_run_that_never_logged.sql:
    clock_expected_jobs (what each dispatched workflow must log, and how soon),
    v_run_arrivals, and the watchdog counting the missing runs.
    tests/database/run-arrivals.cjs holds its behaviour.
  * scripts/common.py _log_crash: an uncaught exception logs 'crash:<script>'.

These tests hold the expectations to the code: a job listed for a workflow is
one a script of that workflow writes, and its window covers the workflow's own
timeout.
"""
import pathlib
import re
import sys

import common

ROOT = pathlib.Path(__file__).resolve().parents[1]
MIGRATION = (ROOT / "supabase" / "migrations" / "20260930001000_a_dispatched_run_that_never_logged.sql").read_text()
# expectations added after the seed, once the code they expect had run for a day
ADDED = [(ROOT / "supabase" / "migrations" / name).read_text() for name in (
    "20261003170000_the_ladder_queue_is_expected_to_log.sql",   # P4.7: 3 days measured
    "20261004170000_the_minutes_fit_the_pro_plan.sql",          # P6.1: daily runs the forecast ingest
    "20261011160000_the_trade_backfill_joins_the_watchdog.sql", # R46: the backfill, after a day of runs
)]
# expectations removed because their step was switched off on purpose
REMOVED = [(ROOT / "supabase" / "migrations" / name).read_text() for name in (
    "20261005190000_five_fits_that_reach_no_price_stop.sql",    # WXPredict A.3: five fits stop
)]
# expectations put back, after REMOVED, because their step was restarted
RESTORED = [(ROOT / "supabase" / "migrations" / name).read_text() for name in (
    "20261007100000_strategy_learning_is_switched_on.sql",      # Hassan 7 Oct: learning on
)]
# removed after RESTORED: the desk was slimmed (Hassan, 23 Dec)
PAUSED = [(ROOT / "supabase" / "migrations" / name).read_text() for name in (
    "20261230000000_slim_to_freeze_ledger_and_predictive.sql",
)]
# windows changed in place (`on conflict ... do update`), applied last: the newest wins
UPDATED = [(ROOT / "supabase" / "migrations" / name).read_text() for name in (
    "20261013010000_the_tick_has_room_for_wxpredict.sql",       # WXPredict's shadow: tick 5 -> 8 min
    "20261224130000_the_tick_has_room_for_freeze_ledger.sql",   # FreezeLedger and PTW: tick 10 -> 20 min
    "20261226100000_the_tick_has_room_for_all_city_no.sql",     # All-City NO: tick 20 -> 21 min
    "20261231030000_the_tick_has_room_for_the_night_pick.sql", # FreezeLedger night pick: tick 21 -> 22 min
    "20261231060000_the_tick_has_room_for_prices_first.sql",    # prices first: tick 22 -> 23 min
    "20270103100000_the_tick_has_room_for_replacements.sql",    # replacement picks: tick 23 -> 24 min
    "20270108140000_one_daily_method.sql",                      # the one daily method: tick 24 -> 25 min
)]
AD4_91 = (ROOT / "sql" / "ad4_91_database_jobs.sql").read_text()
WORKFLOWS = ROOT / ".github" / "workflows"

# A job name built at run time, or written by a script the workflow's script
# starts, rather than spelled out in the workflow's own scripts.
INDIRECT = {
    ("pipeline_intraday.yml", "probability_engine"): ("private_model_runner.py", "'scripts/probability_engine.py'"),
    ("archive_observations.yml", "archive_observations"): ("private_archive_incremental.py", "'archive_observations'"),
    ("archive_observations.yml", "restore_verdicts"): ("private_archive_incremental.py", "'restore_verdicts.py'"),
    ("archive_observations.yml", "P2.9_honest_record"): ("private_training.py", "import honest_record as mod"),
    ("archive_observations.yml", "P2.10_ensemble_record"): ("private_training.py", "import ensemble_record as mod"),
    ("forecasts.yml", "ingest_forecasts"): ("forecast_backfill_job.py", "scripts/ingest_forecasts.py"),
    ("pipeline_daily.yml", "ingest_forecasts"): ("forecast_nightly.py", "scripts/ingest_forecasts.py"),
}


def _rows(text):
    block = text[text.index("insert into public.clock_expected_jobs"):]
    block = block[:block.index("on conflict")]
    return re.findall(r"\('([a-z_]+\.yml)',\s*'([A-Za-z0-9_.]+)',\s*(\d+),", block)


def _expected():
    """The seed only (what was measured 21-29 Sep)."""
    return _rows(MIGRATION)


def _removed(text):
    """The (file, job) pairs a migration deletes from clock_expected_jobs."""
    block = text[text.index("delete from public.clock_expected_jobs"):]
    block = block[:block.index(";")]
    file = re.search(r"file = '([a-z_]+\.yml)'", block).group(1)
    jobs = re.findall(r"'([A-Za-z0-9_.]+)'", block[block.index("job in"):])
    return {(file, j) for j in jobs}


def _all_expected():
    gone = set().union(*(_removed(text) for text in REMOVED))
    rows = _expected() + [r for text in ADDED for r in _rows(text)]
    kept = [r for r in rows if (r[0], r[1]) not in gone]
    out = kept + [r for text in RESTORED for r in _rows(text) if (r[0], r[1]) not in {(k[0], k[1]) for k in kept}]
    for text in PAUSED:
        for piece in text.split("delete from public.clock_expected_jobs")[1:]:
            off = _removed("delete from public.clock_expected_jobs" + piece)
            out = [k for k in out if (k[0], k[1]) not in off]
    for text in UPDATED:
        for r in _rows(text):
            assert (r[0], r[1]) in {(k[0], k[1]) for k in out}, f"{r[:2]} updates a window nobody expects"
            out = [r if (k[0], k[1]) == (r[0], r[1]) else k for k in out]
    return out


def _scripts(workflow_text):
    return sorted(set(re.findall(r"python3? (?:scripts/)?([a-z_/]+\.py)", workflow_text)))


def _running_scripts(workflow_text):
    """The scripts of the steps that run: a step switched off (`if: false`)
    writes nothing, so a job it writes cannot be expected of the workflow."""
    import yaml
    doc = yaml.safe_load(workflow_text)
    runs = []
    for job in (doc.get("jobs") or {}).values():
        cond = job.get('if')
        if cond is False or str(cond).replace(' ', '') == '${{false}}':
            continue
        for step in job.get("steps", []):
            cond = step.get("if")
            if cond is False or str(cond).replace(" ", "") == "${{false}}":
                continue
            runs.append(str(step.get("run", "")))
    return _scripts("\n".join(runs))


def test_the_seed_is_what_was_measured():
    rows = _expected()
    assert len(rows) == 37
    assert len({(f, j) for f, j, _ in rows}) == 37
    assert {f for f, _, _ in rows} == {
        "tick.yml", "pipeline_intraday.yml", "pipeline_daily.yml", "archive_observations.yml",
        "forecasts.yml", "observations.yml", "paper_trade_log.yml", "weather_model.yml"}
    # the jobs that failed silently 27-29 Sep are all expected now
    for pair in [("pipeline_intraday.yml", "paper_exits"), ("tick.yml", "P0.4_trade_history"),
                 ("tick.yml", "tick"), ("weather_model.yml", "weather_model"),
                 ("archive_observations.yml", "P2.9_honest_record")]:
        assert pair in {(f, j) for f, j, _ in rows}, pair


def test_every_expected_job_is_written_by_a_script_its_workflow_runs():
    for file, job, _ in _all_expected():
        wf = (WORKFLOWS / file).read_text()
        scripts = _running_scripts(wf)
        assert scripts, file
        if (file, job) in INDIRECT:
            script, marker = INDIRECT[(file, job)]
            assert script in scripts, (file, script)
            assert marker in (ROOT / "scripts" / script).read_text(), (file, job, marker)
            continue
        # a script outside scripts/ is named by its path (tools/wxpredict/fetch_obs.py)
        sources = "".join(((ROOT / "scripts" / s) if (ROOT / "scripts" / s).exists() else (ROOT / s)).read_text()
                          for s in scripts)
        assert re.search(rf"""["']{re.escape(job)}["']""", sources), (
            f"{file} is expected to log {job}, and none of its scripts ({scripts}) names it")


def test_every_window_covers_the_workflow_s_own_timeout():
    for file, job, within in _all_expected():
        wf = (WORKFLOWS / file).read_text()
        job_timeout = int(re.search(r"^    timeout-minutes: (\d+)", wf, re.M).group(1))
        assert int(within) >= job_timeout + 10, (file, job, within, job_timeout)
        assert int(within) <= 180


def _watchdog(text):
    i = text.index("create or replace function public.run_health_watchdog()")
    return text[i:text.index("end $$;", i)]


def _latest_watchdog_migration():
    """The newest migration that defines the watchdog: what production runs."""
    paths = [p for p in sorted((ROOT / "supabase" / "migrations").glob("*.sql"))
             if "create or replace function public.run_health_watchdog()" in p.read_text()]
    return paths[-1].read_text()


def test_the_sql_file_and_the_migration_define_the_same_watchdog():
    latest = _latest_watchdog_migration()
    assert _watchdog(AD4_91) == _watchdog(latest)
    body = _watchdog(latest)
    assert "to_regclass('public.v_run_arrivals') is not null" in body, "a fresh install without the view still runs"
    assert "missed_runs_24h" in body and "not_ok_24h" in body
    assert "v_status := case when cardinality(v_failures) > 0 then 'attention' else 'ok' end;" in body


# --- the crash hook -----------------------------------------------------------

def _raise(exc):
    try:
        raise exc
    except BaseException as e:           # noqa: BLE001 - the hook receives any of them
        return type(e), e, e.__traceback__


def test_importing_common_installs_the_crash_hook():
    # by name: other tests reload common, which installs the new copy
    assert (sys.excepthook.__module__, sys.excepthook.__name__) == ("common", "_log_crash")


def test_an_uncaught_exception_logs_a_crash_row_then_the_usual_traceback(monkeypatch):
    logged, previous = [], []
    monkeypatch.setattr(common, "log_run", lambda *a: logged.append(a))
    monkeypatch.setattr(sys, "argv", ["scripts/paper_exits.py"])
    monkeypatch.setenv("GITHUB_RUN_ID", "36627478517")
    exc_type, exc, tb = _raise(TypeError("unsupported operand type(s) for *: 'decimal.Decimal' and 'float'"))
    common._log_crash(exc_type, exc, tb, _previous=lambda *a: previous.append(a))
    assert len(logged) == 1
    job, status, rows, detail = logged[0]
    assert (job, status, rows) == ("crash:paper_exits.py", "error", 0)
    assert detail["error"] == "TypeError: unsupported operand type(s) for *: 'decimal.Decimal' and 'float'"
    assert detail["github_run_id"] == "36627478517"
    assert detail["where"] and all(re.fullmatch(r"[\w.]+:\d+ in \S+", w) for w in detail["where"]), (
        "file, line and function only - ingest_log is readable by anon, source lines stay out")
    assert previous == [(exc_type, exc, tb)], "the traceback is still printed and the exit code is still 1"


def test_a_crash_that_cannot_log_still_prints_its_traceback(monkeypatch):
    previous = []

    def refused(*a):
        raise RuntimeError("401 Unauthorized")

    monkeypatch.setattr(common, "log_run", refused)
    common._log_crash(*_raise(ValueError("x")), _previous=lambda *a: previous.append(a))
    assert len(previous) == 1


def test_an_interrupt_is_not_a_crash(monkeypatch):
    logged, previous = [], []
    monkeypatch.setattr(common, "log_run", lambda *a: logged.append(a))
    common._log_crash(*_raise(KeyboardInterrupt()), _previous=lambda *a: previous.append(a))
    assert logged == [] and len(previous) == 1


def test_every_step_the_paper_switch_skips_is_marked_in_its_expectation():
    """vars.PAPER_TRADES_ENABLED = 'false' skips steps; their rows must then be
    removed, and the note says which rows those are."""
    wf = (WORKFLOWS / "pipeline_intraday.yml").read_text()
    gated = set()
    for step in re.split(r"\n      - name: ", wf)[1:]:
        if "vars.PAPER_TRADES_ENABLED != 'false'" in step:
            gated.update(re.findall(r"python3? (?:scripts/)?([a-z_/]+\.py)", step))
    gated.discard("run_stage.py")  # deadline wrapper emits no ingest job of its own
    assert len(gated) == 6, gated
    notes = dict(((f, j), n) for f, j, n in re.findall(
        r"\('(pipeline_intraday\.yml)',\s*'([A-Za-z0-9_.]+)',\s*\d+,\s*('[^']*'|null)\)", MIGRATION))
    marked = {j for (f, j), n in notes.items() if "PAPER_TRADES_ENABLED" in n}
    for script in gated:
        src = (ROOT / "scripts" / script).read_text()
        jobs = [j for (_, j) in notes if re.search(rf"""["']{re.escape(j)}["']""", src)]
        assert jobs, script
        for job in jobs:
            assert job in marked, f"{job} ({script}) is skipped by the paper switch; its note must say so"


def test_the_edge_engine_logs_a_run_with_nothing_to_price(monkeypatch):
    import edge_engine
    logged = []
    monkeypatch.setattr(edge_engine, "get_cities", lambda **k: [])
    monkeypatch.setattr(edge_engine, "_upcoming_markets", lambda: [])
    monkeypatch.setattr(edge_engine, "_bands_for_markets", lambda ids: [])
    monkeypatch.setattr(edge_engine, "log_run", lambda *a: logged.append(a))
    edge_engine.main()
    assert [(j, s, n) for j, s, n, _ in logged] == [("edge_engine", "ok", 0)], (
        "a dispatched intraday run with no edge_engine row reads as missing")


def test_the_ladder_queue_jobs_are_expected_once_and_idempotently():
    """P4.7 (3 Oct): added after three days of runs, never in the seed's own
    migration (tests/database/confirm-queue.cjs holds that one adds none)."""
    added = _rows(ADDED[0])
    assert {(f, j) for f, j, _ in added} == {("tick.yml", "P4.7_confirm_recent"),
                                              ("pipeline_intraday.yml", "venue_confirm_queue"),
                                              ("pipeline_intraday.yml", "databank_bands")}
    assert not {(f, j) for f, j, _ in added} & {(f, j) for f, j, _ in _expected()}
    assert "on conflict (file, job) do nothing" in ADDED[0]


def test_the_intraday_run_owes_the_trade_backfill_now():
    """R46 (11 Oct): the backfill step of pipeline_intraday.yml logged
    P0.4_trade_backfill on each of its first four runs (20:36Z 10 Oct - 14:36Z
    11 Oct, all 'ok'), so expecting it reports none of the 24 h the watchdog
    counts missing; the row is added once, never rewritten."""
    added = _rows(ADDED[2])
    assert added == [("pipeline_intraday.yml", "P0.4_trade_backfill", "45")]
    assert "on conflict (file, job) do nothing" in ADDED[2]


def test_the_daily_run_owes_the_forecast_ingest_now():
    """4 Oct (P6.1): forecasts.yml left the clock and pipeline_daily's first
    step is the night's ingest. It logged ingest_forecasts within 105 minutes
    of each of its 7 dispatches 28 Sep - 4 Oct, so expecting it reports no past
    run missing; and the row is added once, never rewritten."""
    added = _rows(ADDED[1])
    assert added == [("pipeline_daily.yml", "ingest_forecasts", "105")]
    assert "on conflict (file, job) do nothing" in ADDED[1]
