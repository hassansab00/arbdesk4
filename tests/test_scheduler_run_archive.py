"""The scheduler's run history archive dataset (sql/ad4_scheduler_run_archive.sql)."""
import datetime as dt
import gzip

import archive_observations as a
import private_retirement as p


def test_runs_export_from_the_view_the_prune_deletes_from(monkeypatch):
    spec = a.TABLES["scheduler_runs"]
    assert spec["table"] == "cron.job_run_details"
    assert spec["read_from"] == "v_prunable_scheduler_runs"
    assert spec["prune_rpc"] == "prune_scheduler_runs"
    assert spec["pk"] == "runid" and "runid" not in spec["columns"]
    seen = []
    pages = iter([[dict(runid=9, jobid=3, jobname="ad4_tick", status="succeeded",
                        start_time="2026-12-01T00:00:00Z", end_time="2026-12-01T00:00:02Z",
                        return_message="1 row", command="select public.tick()")], []])

    def rest(source, params):
        seen.append((source, dict(params)))
        return next(pages)

    monkeypatch.setattr(a, "rest", rest)
    blob, count, lo, hi = a.export_cold(spec, dt.datetime(2026, 12, 9, tzinfo=dt.timezone.utc))
    assert count == 1 and a.count_rows(blob) == 1
    assert {source for source, _ in seen} == {"v_prunable_scheduler_runs"}
    assert seen[0][1]["start_time"].startswith("lt.2026-12-09")
    text = gzip.decompress(blob).decode()
    assert text.splitlines()[0] == "jobid,jobname,status,start_time,end_time,return_message,command"
    assert "ad4_tick" in text and ",9," not in text


def test_a_week_stays_whatever_the_pressure():
    spec = a.TABLES["scheduler_runs"]
    assert spec["keep_days"] == spec["min_keep_days"] == 7
    sql = open(a._root() + "/sql/ad4_scheduler_run_archive.sql").read()
    assert "p_keep_days<7" in sql
    assert open(a._root() + "/supabase/migrations/20261216090000_scheduler_run_archive.sql").read() == sql


def test_no_reclaim_is_asked_for_pg_crons_own_table():
    """request_reclaim takes only the public tables the archive prunes."""
    spec = a.TABLES["scheduler_runs"]
    assert spec["reclaim"] is False and spec["reclaim_note"]


def test_no_job_reads_the_scheduler_run_archive():
    assert p.retirable(["scheduler_runs"]) == {"scheduler_runs": None}
