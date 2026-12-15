"""The full prediction checkpoint rows' archive dataset (sql/ad4_checkpoint_archive.sql)."""
import datetime as dt
import gzip
import re
from pathlib import Path

import archive_observations as a
import private_retirement as p

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "sql" / "ad4_checkpoint_archive.sql").read_text()


def test_checkpoints_export_from_the_view_the_prune_deletes_from(monkeypatch):
    spec = a.TABLES["checkpoint_rows"]
    assert spec["table"] == "prediction_checkpoints"
    assert spec["read_from"] == "v_prunable_prediction_checkpoints"
    assert spec["prune_rpc"] == "prune_prediction_checkpoints" and spec["cutoff_is_date"]
    seen = []
    pages = iter([[dict(checkpoint_id="00000000-0000-0000-0000-000000000001", city_key="london",
                        target_date="2026-10-01", probs={"b1": 1},
                        decided_at="2026-10-01T11:36:00Z")], []])

    def rest(source, params):
        seen.append((source, dict(params)))
        return next(pages)

    monkeypatch.setattr(a, "rest", rest)
    blob, count, lo, hi = a.export_cold(spec, dt.date(2026, 11, 5))
    assert count == 1 and a.count_rows(blob) == 1
    assert {source for source, _ in seen} == {"v_prunable_prediction_checkpoints"}
    assert all(params["target_date"] == "lt.2026-11-05" for _, params in seen)
    text = gzip.decompress(blob).decode()
    assert text.splitlines()[0].startswith("checkpoint_id,city_key,target_date,")


def test_the_floor_sits_above_every_windowed_reader():
    """The widest database reader left is v_prediction_lineup, from current_date-7
    (15 Dec): forward_audit (35 days) and predictive_validation (30) read the
    older days from the private mirror through checkpoint_history."""
    assert "HISTORY_DAYS = 35" in (ROOT / "tools" / "wxpredict" / "forward_audit.py").read_text()
    assert "history.read(" in (ROOT / "tools" / "wxpredict" / "forward_audit.py").read_text()
    assert "checkpoint_history.read" in (ROOT / "scripts" / "predictive_validation.py").read_text()
    spec = a.TABLES["checkpoint_rows"]
    assert spec["min_keep_days"] == 7 and spec["keep_days"] >= 7
    week = (ROOT / "sql" / "ad4_checkpoint_tables_keep_a_week.sql").read_text()
    assert "p_keep_days<7" in week and "p_keep_days<36" not in week
    # the floor the function refuses under is the floor the job allows
    assert f"p_keep_days<{spec['min_keep_days']}" in week


def test_the_migration_is_the_sql_file():
    assert ((ROOT / "supabase" / "migrations" / "20261213200000_checkpoint_archive.sql").read_text() == SQL)


def test_every_column_of_the_table_is_exported_and_the_view_has_them():
    migs = sorted((ROOT / "supabase" / "migrations").glob("*.sql"))
    text = "\n".join(m.read_text() for m in migs)
    created = re.search(r"create table if not exists public\.prediction_checkpoints \((.*?)\n\);", text, re.S).group(1)
    base = {line.split()[0] for line in created.splitlines()
            if line.strip() and not line.strip().startswith(("unique", "constraint", "--", "('", "jsonb_typeof"))}
    added = set(re.findall(r"alter table (?:public\.)?prediction_checkpoints\s+((?:\s*add column if not exists \w+[^,;]*,?)+)", text))
    added = {c for block in added for c in re.findall(r"add column if not exists (\w+)", block)}
    added |= set(re.findall(r"prediction_checkpoints add column if not exists (\w+)", text))
    columns = set(a.TABLES["checkpoint_rows"]["columns"])
    assert (base | added) - {"abs"} <= columns, sorted((base | added) - columns)
    for c in columns:
        assert f"p.{c}" in SQL, c


def test_the_prune_holds_for_the_record_the_key_and_the_original_side():
    for guard in ("checkpoint_call_record", "apply 20261213190000 first", "original_side_calls",
                  "rows have not reached the mirror", "arbdesk.archiving"):
        assert guard in SQL, guard


def test_no_job_reads_the_checkpoint_archive():
    assert p.retirable(["checkpoint_rows"]) == {"checkpoint_rows": None}
