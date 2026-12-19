"""S10's shadow calls' archive dataset (sql/ad4_s10_shadow_archive.sql, 17 Dec)."""
import datetime as dt
import gzip
import re
from pathlib import Path

import archive_observations as a
import private_retirement as p

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "sql" / "ad4_s10_shadow_archive.sql"
MIGRATION = ROOT / "supabase" / "migrations" / "20261217110000_s10_shadow_archive.sql"


def test_s10_shadow_exports_from_the_view_the_prune_deletes_from(monkeypatch):
    spec = a.TABLES["s10_shadow"]
    assert spec["table"] == "s10_shadow_checkpoints"
    assert spec["read_from"] == "v_prunable_s10_shadow"
    assert spec["prune_rpc"] == "prune_s10_shadow" and spec["cutoff_is_date"]
    assert spec["pk"] == "checkpoint_id" and spec["tag"] == "s10-shadow-archive"
    seen = []
    pages = iter([[dict(checkpoint_id="00000000-0000-0000-0000-000000000001", city_key="london",
                        target_date="2026-10-01", checkpoint="noon", model_hour=12,
                        model_version="rd1:2026-09-25:f5372ebb05", probs={"b1": 1},
                        decided_at="2026-10-01T11:36:00Z")], []])

    def rest(source, params):
        seen.append((source, dict(params)))
        return next(pages)

    monkeypatch.setattr(a, "rest", rest)
    blob, count, lo, hi = a.export_cold(spec, dt.date(2026, 11, 5))
    assert count == 1 and a.count_rows(blob) == 1
    assert {source for source, _ in seen} == {"v_prunable_s10_shadow"}
    assert all(params["target_date"] == "lt.2026-11-05" for _, params in seen)
    text = gzip.decompress(blob).decode()
    assert text.splitlines()[0].startswith("checkpoint_id,city_key,target_date,")


def test_the_floor_is_the_lineups_week():
    """strategy_learn reads every rd1 row, the older days from the private
    mirror; the widest database reader left is v_prediction_lineup, 7 days."""
    spec = a.TABLES["s10_shadow"]
    assert spec["min_keep_days"] == 7 and spec["keep_days"] == 7
    sql = SQL.read_text()
    body = sql[sql.index("create or replace function public.prune_s10_shadow("):]
    body = body[:body.index("end $fn$;")]
    assert f"p_keep_days<{spec['min_keep_days']}" in body
    lineup = (ROOT / "supabase" / "migrations" / "20261004200000_the_page_reads_the_contract.sql").read_text()
    assert "where c.target_date >= (current_date - 7)" in lineup
    assert "checkpoint_history.read(" in (ROOT / "scripts" / "strategy_learn.py").read_text()


def test_the_migration_is_the_sql_file_and_installs_after_what_it_needs():
    assert MIGRATION.read_text() == SQL.read_text()
    order = [line.strip() for line in (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().splitlines()
             if line.strip() and not line.strip().startswith("#")]
    assert order.count("ad4_s10_shadow_archive.sql") == 1
    for before in ("ad4_70_archive_exemption.sql", "ad4_checkpoint_archive.sql", "ad4_66_reclaim_archived_tables.sql"):
        assert order.index(before) < order.index("ad4_s10_shadow_archive.sql")
    names = sorted(m.name for m in (ROOT / "supabase" / "migrations").glob("*.sql"))
    assert MIGRATION.name in names
    # Later migrations may follow; none may re-state request_reclaim without
    # keeping s10_shadow_checkpoints allowed.
    for later in names[names.index(MIGRATION.name) + 1:]:
        text = (ROOT / "supabase" / "migrations" / later).read_text()
        assert "function public.request_reclaim" not in text or "s10_shadow_checkpoints" in text


def test_every_column_of_the_table_is_exported():
    """The columns 20260927090000 created, and frozen_at, which
    20261017170738 added to all three checkpoint tables."""
    create = (ROOT / "supabase" / "migrations" / "20260927090000_s10_shadow_observe.sql").read_text()
    block = create[create.index("create table if not exists public.s10_shadow_checkpoints ("):]
    block = block[:block.index("\n);")]
    columns = [m.group(1) for m in re.finditer(r"^  (\w+)\s+(?:uuid|text|date|timestamptz|timestamp|integer|jsonb|numeric)\b",
                                                block, re.M)]
    assert columns[:3] == ["checkpoint_id", "city_key", "target_date"] and len(columns) == 17
    frozen = (ROOT / "supabase" / "migrations" / "20261017170738_frozen_city_learning.sql").read_text()
    assert "'s10_shadow_checkpoints'] loop" in frozen and "add column if not exists frozen_at" in frozen
    migs = "\n".join(m.read_text() for m in sorted((ROOT / "supabase" / "migrations").glob("*.sql")))
    added = {line.split("add column if not exists ")[1].split()[0]
             for line in migs.splitlines() if "s10_shadow_checkpoints add column if not exists" in line}
    assert a.TABLES["s10_shadow"]["columns"] == columns + ["frozen_at"]
    assert added <= set(a.TABLES["s10_shadow"]["columns"])
    view = SQL.read_text()
    view = view[view.index("create or replace view public.v_prunable_s10_shadow"):view.index("$view$;")]
    for col in a.TABLES["s10_shadow"]["columns"]:
        assert f"s.{col}" in view


def test_the_prune_keeps_the_guards_of_the_variant_calls():
    """prune_variant_shadow's guards (ad4_checkpoint_tables_keep_a_week.sql),
    on this table and its key: nothing loosened."""
    week = (ROOT / "sql" / "ad4_checkpoint_tables_keep_a_week.sql").read_text()

    def body(text, fn):
        b = text[text.index(f"create or replace function public.{fn}("):]
        return b[:b.index("end $fn$;")]
    variant = body(week, "prune_variant_shadow")
    s10 = body(SQL.read_text(), "prune_s10_shadow")
    for guard in ("p_keep_days<7", "p_dry_run is null", "not p_dry_run and p_expected_rows is null",
                  "decided_at >= v_unmirrored", "v_doomed<>p_expected_rows", "if v_named>0 then",
                  "lock table public.", "least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days)"):
        assert guard in variant and guard in s10, guard
    assert "d.prediction_source='s10_shadow_checkpoints'" in s10 and "d.prediction_id=p.checkpoint_id" in s10
    assert "perform set_config('arbdesk.archiving','s10_shadow_checkpoints',true)" in s10
    assert "dataset in ('s10_shadow','s10_shadow_checkpoints')" in s10
    assert "revoke all on function public.prune_s10_shadow(integer,boolean,date,bigint) from public,anon,authenticated" in SQL.read_text()


def test_the_reclaim_allow_list_is_ad4_66s():
    ours = SQL.read_text()
    ours = ours[ours.index("v_allowed constant text[] := array["):]
    ours = ours[:ours.index("];")]
    ad4_66 = (ROOT / "sql" / "ad4_66_reclaim_archived_tables.sql").read_text()
    theirs = ad4_66[ad4_66.index("v_allowed constant text[] := array["):]
    theirs = theirs[:theirs.index("];")]
    # A later archive dataset appends its table to both (19 Dec: four
    # forecast-history tables; 20 Dec: the settlement ledger; 22 Dec: the hit
    # tournament's frozen forecasts); this file's list stays their start.
    ours, theirs = re.findall(r"'(\w+)'", ours), re.findall(r"'(\w+)'", theirs)
    assert theirs[:len(ours)] == ours
    assert "s10_shadow_checkpoints" in ours


def test_no_job_reads_the_s10_shadow_archive():
    assert p.retirable(["s10_shadow"]) == {"s10_shadow": None}


def test_the_dataset_can_be_run_on_its_own():
    flow = (ROOT / ".github" / "workflows" / "archive_observations.yml").read_text()
    assert "'s10_shadow'" in flow
