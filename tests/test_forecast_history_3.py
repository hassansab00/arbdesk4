"""Forecast history part 3 (24 Dec): the Data Bank's per-day city presence
(archive_daily_city_presence) keeps 91 days, and the older rows leave through
the verified archive (dataset city_presence).

No Python job reads the table: its readers are two views and prune_trades,
and the database side (the counts the prune keeps, v_archive_by_city answering
as before, the prune's guards) is tests/database/forecast-history-3.cjs. These
tests hold the archive's side, and the reader map, to the SQL."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import archive_observations as ao  # noqa: E402
import mirror_to_repo as mirror  # noqa: E402

SQL = (ROOT / "sql" / "ad4_forecast_history_3.sql").read_text()
SPEC = ao.TABLES["city_presence"]


def test_the_export_carries_every_column_of_the_table():
    found = (ROOT / "supabase" / "migrations" / "20260912213000_phase1_data_foundation.sql").read_text()
    table = found[found.index("create table if not exists public.archive_daily_city_presence"):]
    table = table[:table.index(");")]
    cols = re.findall(r"^\s+(\w+)\s+(?:text|date)\b", table, re.M)
    assert cols == SPEC["columns"] == ["dataset", "day", "city_key"]
    assert SPEC["pk_joins"] == ["dataset", "day", "city_key"]
    body = SQL[SQL.index("create or replace view public.v_prunable_city_presence"):]
    body = body[:body.index("from public.archive_daily_city_presence f")]
    for col in SPEC["columns"]:
        assert f"f.{col}" in body, col
    assert "as presence_key" in body
    assert SPEC["table"] == "archive_daily_city_presence"
    assert SPEC["read_from"] == "v_prunable_city_presence" and SPEC["pk"] == "presence_key"
    assert SPEC["cutoff_col"] == "day" and SPEC["cutoff_is_date"] is True
    assert SPEC["prune_rpc"] == "prune_city_presence" and SPEC["tag"] == "city-presence-archive"
    # A row written again for a day already archived goes out on a later night
    # inside a date range already archived: the file name carries its content.
    assert SPEC["content_addressed"] is True
    assert SPEC["needs_feature_cache"] is False


def test_the_floor_is_the_spec_s_and_one_more_than_the_daily_series_reads():
    assert SPEC["keep_days"] == SPEC["min_keep_days"] == 91
    assert "p_keep_days<91 then" in SQL
    found = (ROOT / "supabase" / "migrations" / "20260912213000_phase1_data_foundation.sql").read_text()
    daily = found[found.index("create or replace view public.v_archive_daily"):]
    assert "r.day >= current_date - 90" in daily[:daily.index(";")]


def test_the_table_is_not_mirrored_and_its_count_table_has_a_home():
    """The archive's file is the presence table's copy: it is not in the
    mirror, so the prune has no mirror to wait for, and the export runs
    without a mirror check."""
    assert "mirror_first" not in SPEC and "mirrored_on" not in SPEC
    assert "archive_daily_city_presence" not in mirror.TABLES
    assert "city_presence" in mirror.NOT_MIRRORED["archive_daily_city_presence"]
    assert "archive_city_presence_pruned" in mirror.NOT_MIRRORED
    assert "v_unmirrored" not in SQL
    # No append-only guard on this table, so the prune claims no exemption.
    assert "arbdesk.archiving" not in SQL


def test_the_prune_waits_for_the_trades_prune_trades_still_needs_presence_for():
    """prune_trades refuses to delete a trade whose city-day has no presence
    row; trades keep a day, so a trade dated before a 91-day cutoff means the
    trades prune has stalled, and its presence rows must stay."""
    trades = (ROOT / "sql" / "ad4_65_prune_trades.sql").read_text()
    assert "from public.archive_daily_city_presence p" in trades
    fn = SQL[SQL.index("create or replace function public.prune_city_presence"):]
    fn = fn[:fn.index("$fn$;")]
    guard = fn.index("if v_trades>0 then")
    assert "from public.trades_observed" in fn[:guard]
    assert guard < fn.index("if p_dry_run then"), "the dry run refuses too"


def test_the_prune_counts_what_it_removes_in_the_same_transaction():
    fn = SQL[SQL.index("create or replace function public.prune_city_presence"):]
    fn = fn[:fn.index("$fn$;")]
    insert = fn.index("insert into public.archive_city_presence_pruned")
    delete = fn.index("delete from public.archive_daily_city_presence p where p.day<v_before")
    assert insert < delete
    # Day-level membership: a day already removed adds nothing; any other day
    # joins pruned_days. A count and a boundary could not tell a day written
    # again from an old day never seen before.
    assert "and (q.pruned_days is null or not (p.day=any(q.pruned_days)))" in fn
    assert "array_agg(distinct p.day order by p.day) as new_days" in fn
    assert "before_day" not in fn
    table = SQL[SQL.index("create table if not exists public.archive_city_presence_pruned"):]
    table = table[:table.index(");")]
    assert "pruned_days  date[]      not null" in table
    assert "check (days = cardinality(pruned_days))" in table
    assert "before_day" not in table
    assert "raise exception 'prune_city_presence: counted %, then %, deleted %; rollback'" in fn
    for guard in ("p_dry_run must be explicit", "p_expected_rows is required", "signed city presence",
                  "archive row count mismatch", "set_config('lock_timeout','2s',true)",
                  "lock table public.archive_daily_city_presence in share row exclusive mode"):
        assert guard in fn, guard


def test_the_by_city_view_is_replaced_only_where_it_reads_the_table_and_proven_equal():
    block = SQL[SQL.index("2. v_archive_by_city counts the removed days"):SQL.index("3. What the archive exports")]
    assert "if position('archive_daily_city_presence' in old_def) = 0 then return; end if;" in block
    assert "except all" in block and block.count("except all") == 2
    assert "raise exception 'v_archive_by_city with the removed presence days differs: %'" in block
    assert "raise exception 'v_archive_by_city options changed'" in block
    assert "from public.archive_city_presence_pruned z" in block
    assert "and (z.pruned_days is null or not (p.day = any(z.pruned_days)))" in block
    assert "select z.city_key, cardinality(z.pruned_days)" in block
    assert "before_day" not in block


def test_no_other_reader_of_the_presence_table_exists():
    """The reader map in sql/ad4_forecast_history_3.sql is the whole list: two
    views (20260912213000, 20260913091000), prune_trades and its writer
    trigger. A new reader must be added there, and here."""
    out = subprocess.run(["git", "grep", "-l", "archive_daily_city_presence", "--", "scripts", "tools",
                          "web", "n8n", "sql", "supabase"],
                         cwd=ROOT, capture_output=True, text=True, check=False).stdout.split()
    allowed = {
        "scripts/archive_observations.py", "scripts/mirror_to_repo.py",
        "sql/INSTALL_ORDER.txt", "sql/ad4_65_prune_trades.sql", "sql/ad4_66_reclaim_archived_tables.sql",
        "sql/ad4_98_ui_health.sql", "sql/ad4_forecast_history_3.sql",
        "supabase/migrations/20261226120000_forecast_history_3.sql",
        "supabase/migrations/20260912213000_phase1_data_foundation.sql",
        "supabase/migrations/20260913091000_phase1d_databank_city_rollup.sql",
        "supabase/migrations/20260928190000_a_days_volume_never_goes_down.sql",
        "supabase/migrations/20260928210000_trades_keep_one_day.sql",
        "supabase/migrations/20260929000000_a_trade_leaves_after_the_mirror_has_it.sql",
        "web/lib/provenance.ts", "web/lib/sqlOwner.ts",
        # a later migration that re-states request_reclaim's full list
        "sql/ad4_bands_markets_history.sql",
        "supabase/migrations/20261226140000_bands_markets_history.sql",
        "sql/ad4_paper_ledger_history.sql",
        "supabase/migrations/20261226150000_paper_ledger_history.sql",
        # prune_trades restated with the mirror's reach: its presence guard unchanged
        "sql/ad4_trades_mirror_reach.sql",
        "supabase/migrations/20261229020000_trades_leave_at_the_mirrors_reach.sql",
    }
    assert set(out) <= allowed, sorted(set(out) - allowed)


def test_the_migration_is_the_sql_file_and_installs_after_what_it_rebuilds():
    a = (ROOT / "sql" / "ad4_forecast_history_3.sql").read_bytes()
    b = (ROOT / "supabase" / "migrations" / "20261226120000_forecast_history_3.sql").read_bytes()
    assert a == b
    order = (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().split()
    for before in ("ad4_35_databank_inventory.sql", "ad4_65_prune_trades.sql", "ad4_66_reclaim_archived_tables.sql",
                   "ad4_91_database_jobs.sql", "ad4_call_record_history.sql"):
        assert order.index("ad4_forecast_history_3.sql") > order.index(before), before


def test_the_reclaim_allow_list_is_the_newest_with_the_presence_table_appended():
    ours = SQL[SQL.index("v_allowed constant text[] := array["):]
    ours = re.findall(r"'(\w+)'", ours[:ours.index("];")])
    prev = (ROOT / "sql" / "ad4_call_record_history.sql").read_text()
    prev = prev[prev.index("v_allowed constant text[] := array["):]
    prev = re.findall(r"'(\w+)'", prev[:prev.index("];")])
    assert ours == prev + ["archive_daily_city_presence"]
    ad4_66 = (ROOT / "sql" / "ad4_66_reclaim_archived_tables.sql").read_text()
    lists = [re.findall(r"'(\w+)'", block[:block.index("];")])
             for block in ad4_66.split("v_allowed constant text[] := array[")[1:]]
    assert lists and all(lst[:len(ours)] == ours for lst in lists)


def test_the_workflow_can_run_the_dataset_alone_and_the_watchdog_knows_it():
    wf = (ROOT / ".github" / "workflows" / "archive_observations.yml").read_text()
    assert "'city_presence'" in wf
    assert "('archive_city_presence', 1440, 'daily at 02 UTC'" in SQL
