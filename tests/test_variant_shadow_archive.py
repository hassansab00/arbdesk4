"""The engine variants' shadow calls' archive dataset (sql/ad4_variant_shadow_archive.sql)."""
import datetime as dt
import gzip
from pathlib import Path

import archive_observations as a
import private_retirement as p

ROOT = Path(__file__).resolve().parents[1]


def test_variant_shadow_exports_from_the_view_the_prune_deletes_from(monkeypatch):
    spec = a.TABLES["variant_shadow"]
    assert spec["table"] == "variant_shadow_checkpoints"
    assert spec["read_from"] == "v_prunable_variant_shadow"
    assert spec["prune_rpc"] == "prune_variant_shadow" and spec["cutoff_is_date"]
    seen = []
    pages = iter([[dict(shadow_id="00000000-0000-0000-0000-000000000001", city_key="london",
                        target_date="2026-10-01", probs={"b1": 1},
                        decided_at="2026-10-01T11:36:00Z")], []])

    def rest(source, params):
        seen.append((source, dict(params)))
        return next(pages)

    monkeypatch.setattr(a, "rest", rest)
    blob, count, lo, hi = a.export_cold(spec, dt.date(2026, 11, 5))
    assert count == 1 and a.count_rows(blob) == 1
    assert {source for source, _ in seen} == {"v_prunable_variant_shadow"}
    assert all(params["target_date"] == "lt.2026-11-05" for _, params in seen)
    text = gzip.decompress(blob).decode()
    assert text.splitlines()[0].startswith("shadow_id,city_key,target_date,")


def test_the_floor_is_the_lineups_week():
    """forward_audit still reads 35 days, the older days from the private mirror
    (15 Dec); the widest database reader left is v_prediction_lineup, 7 days."""
    audit = (ROOT / "tools" / "wxpredict" / "forward_audit.py").read_text()
    assert "HISTORY_DAYS = 35" in audit and "history.read(" in audit
    spec = a.TABLES["variant_shadow"]
    assert spec["min_keep_days"] == 7 and spec["keep_days"] >= 7
    sql = (ROOT / "sql" / "ad4_checkpoint_tables_keep_a_week.sql").read_text()
    assert f"p_keep_days<{spec['min_keep_days']}" in sql


def test_the_migration_is_the_sql_file():
    assert ((ROOT / "supabase" / "migrations" / "20261213130000_variant_shadow_archive.sql").read_text()
            == (ROOT / "sql" / "ad4_variant_shadow_archive.sql").read_text())


def test_every_column_of_the_table_is_exported():
    migs = sorted((ROOT / "supabase" / "migrations").glob("*.sql"))
    text = "\n".join(m.read_text() for m in migs)
    added = {line.split("add column if not exists ")[1].split()[0]
             for line in text.splitlines()
             if "variant_shadow_checkpoints add column if not exists" in line}
    assert added <= set(a.TABLES["variant_shadow"]["columns"])


def test_no_job_reads_the_variant_shadow_archive():
    assert p.retirable(["variant_shadow"]) == {"variant_shadow": None}
