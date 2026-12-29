"""Freed space is given back every day, and the archive can run twice in one (29 Dec)."""
import gzip
from pathlib import Path

import pytest

import archive_observations as ao
import checkpoint_history as ch
import mirror_to_repo as mirror

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "sql/ad4_daily_compaction.sql").read_text()


def test_the_migration_is_the_file():
    assert (ROOT / "supabase/migrations/20270105090000_daily_compaction.sql").read_text() == SQL


def test_two_runs_in_one_day_never_share_a_file_name():
    """29 Dec: a second run met the first run's ladders, observations, research,
    resolution and scheduler_runs files, which were named by date alone; the
    next run met books, book_evidence, decisions and edges."""
    for name, spec in ao.TABLES.items():
        first, second = (ao.archive_asset_name(name, spec, "2026-12-28", "2026-12-28", gzip.compress(b))
                         for b in (b"a\n1\n", b"a\n2\n"))
        assert first != second
        assert first == ao.archive_asset_name(name, spec, "2026-12-28", "2026-12-28", gzip.compress(b"a\n1\n", 1))


def test_a_receipt_a_program_reads_stays():
    assert ch.PARTS == ao.TABLES["more_payload_receipts"]["table"]
    assert ch.STRIPPED == {"prediction_checkpoints": ("predictive_context", "checkpoint_context_payloads")}
    assert "not exists (select 1 from public.prediction_checkpoints c where c.checkpoint_id::text = f.row_key)" in SQL


def test_the_forecast_page_keeps_thirty_days_and_its_table_one_more():
    assert "'CURRENT_DATE - 30'" in SQL and "p_keep_days<31" in SQL
    spec = ao.TABLES["forecast_latest"]
    assert spec["keep_days"] == spec["min_keep_days"] == 31
    assert mirror.TABLES["derived_forecast_latest"].get("after_days") in (None, mirror.CLOSED_AFTER_DAYS)


def test_the_history_readers_find_the_new_names_and_the_old(tmp_path, monkeypatch):
    """weather_history took only a name ending in its dates and skipped the rest
    without a word: 26 Dec's observations were in the archive and unread."""
    import weather_history as wh
    monkeypatch.setattr(wh, "verify_archive_file", lambda path: None)
    folder = tmp_path / "data" / "archive" / "observations"
    folder.mkdir(parents=True)
    new = ao.archive_asset_name("observations", ao.TABLES["observations"], "2026-12-26", "2026-12-26", gzip.compress(b"a"))
    for name in (new, "observations-2026-12-20-to-2026-12-25.csv.gz", "observations-rest-2026-12-01-to-2026-12-02.csv.gz"):
        (folder / name).write_bytes(gzip.compress(b"a"))
    assert sorted((f, t) for f, t, _ in wh.archive_files("observations", str(tmp_path))) == [
        ("2026-12-01", "2026-12-02"), ("2026-12-20", "2026-12-25"), ("2026-12-26", "2026-12-26")]
    (folder / "observations-nodates.csv.gz").write_bytes(gzip.compress(b"a"))
    with pytest.raises(RuntimeError, match="without its dates"):
        wh.archive_files("observations", str(tmp_path))
    assert "(?:-[0-9a-f]{64})?" in (ROOT / "tools/rebuild_archive_index.py").read_text()


def test_a_day_exported_twice_counts_once(monkeypatch):
    import weather_history as wh
    row = {"city_key": "paris", "model": "m", "source": "s", "run_at": "2026-12-01T00:00:00+00:00",
           "for_date": "2026-12-02", "lead_days": 1, "forecast_max_c": 7.0}
    monkeypatch.setattr(wh, "prune_boundary", lambda *a, **k: {"before": "2026-12-20"})
    monkeypatch.setattr(wh, "check_checkout", lambda *a: None)
    monkeypatch.setattr(wh, "archived", lambda *a, **k: [dict(row), dict(row)])
    rows = wh.read("weather_forecasts", [("select", "city_key,for_date,forecast_max_c"), ("for_date", "gte.2026-12-01")],
                   rest_all_fn=lambda *a, **k: [], order="city_key.asc")
    assert rows == [{"city_key": "paris", "for_date": "2026-12-02", "forecast_max_c": 7.0}]
