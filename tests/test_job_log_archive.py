"""The job log's archive dataset (sql/ad4_ingest_log_archive.sql)."""
import datetime as dt
import gzip

import archive_observations as a
import private_retirement as p


def test_job_log_exports_from_the_view_the_prune_deletes_from(monkeypatch):
    spec = a.TABLES["job_log"]
    assert spec["table"] == "ingest_log" and spec["read_from"] == "v_prunable_ingest_log"
    assert spec["prune_rpc"] == "prune_ingest_log" and spec["content_addressed"]
    seen = []
    pages = iter([[dict(log_id=7, job="tick", status="ok", detail={"a": 1},
                        logged_at="2026-11-01T00:00:00Z")], []])

    def rest(source, params):
        seen.append((source, dict(params)))
        return next(pages)

    monkeypatch.setattr(a, "rest", rest)
    blob, count, lo, hi = a.export_cold(spec, dt.datetime(2026, 11, 20, tzinfo=dt.timezone.utc))
    assert count == 1 and a.count_rows(blob) == 1
    assert {source for source, _ in seen} == {"v_prunable_ingest_log"}
    text = gzip.decompress(blob).decode()
    assert text.splitlines()[0].startswith("log_id,job,")
    assert '{""a"":1}' in text


def test_nine_days_stay_whatever_the_pressure():
    spec = a.TABLES["job_log"]
    assert spec["keep_days"] == spec["min_keep_days"] == 9
    sql = open(a._root() + "/sql/ad4_shorter_log_smaller_indexes.sql").read()
    assert "p_keep_days<9" in sql
    # v_outcome_pipeline reads 15 days of this one job: 9 and 7 more
    assert "case when m.job='refresh_page_cache' then m.logged_at+interval '7 days' end" in sql
    assert (sql == open(a._root() + "/supabase/migrations/20270106090000_shorter_log_smaller_indexes.sql").read())


def test_no_job_reads_the_job_log_archive():
    """weather_history reads the ingest_log TABLE by that name; the dataset is
    called job_log so the retirement gate does not take that for an archive read."""
    assert "ingest_log" not in a.TABLES
    assert p.retirable(["job_log"]) == {"job_log": None}
