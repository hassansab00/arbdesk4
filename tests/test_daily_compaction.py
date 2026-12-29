"""Freed space is given back every day, and the archive can run twice in one (29 Dec)."""
import gzip
from pathlib import Path

import archive_observations as ao
import checkpoint_history as ch
import mirror_to_repo as mirror

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "sql/ad4_daily_compaction.sql").read_text()


def test_the_migration_is_the_file():
    assert (ROOT / "supabase/migrations/20270105090000_daily_compaction.sql").read_text() == SQL


def test_two_runs_in_one_day_never_share_a_file_name():
    """29 Dec: a second run met the first run's ladders, observations, research,
    resolution and scheduler_runs files, which were named by date alone."""
    for name in ("ladders", "observations", "research", "resolution", "scheduler_runs"):
        spec = ao.TABLES[name]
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
