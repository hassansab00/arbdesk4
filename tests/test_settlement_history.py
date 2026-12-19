"""The settlement ledger's archive dataset (sql/ad4_settlement_history.sql, 20 Dec).

The database half is tests/database/settlement-history.cjs: it shows the
three settlement views answer the same with the old rows gone as with every
row kept. These are the file-level contracts around it.
"""
import datetime as dt
import gzip
import re
from pathlib import Path

import archive_observations as a
import mirror_to_repo as mirror
import paper_settlement as ps
import private_retirement as p

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "sql" / "ad4_settlement_history.sql"
MIGRATION = ROOT / "supabase" / "migrations" / "20261220100000_settlement_history.sql"
LEDGER = ROOT / "supabase" / "migrations" / "20260924030000_the_verdicts_are_kept.sql"


def _body(text, fn, end="end $fn$;"):
    b = text[text.index(f"create or replace function public.{fn}("):]
    return b[:b.index(end)]


def test_the_migration_is_the_sql_file_and_installs_last():
    assert MIGRATION.read_text() == SQL.read_text()
    order = [line.strip() for line in (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().splitlines()
             if line.strip() and not line.strip().startswith("#")]
    assert order.count("ad4_settlement_history.sql") == 1
    # it reads the ledger's views and the matview ad4_68 builds
    assert order.index("ad4_68_prediction_ladder_outcomes.sql") < order.index("ad4_settlement_history.sql")
    assert order.index("ad4_66_reclaim_archived_tables.sql") < order.index("ad4_settlement_history.sql")


def test_verdicts_export_from_the_view_the_prune_deletes_from(monkeypatch):
    spec = a.TABLES["verdicts"]
    assert spec["table"] == "resolution_verdicts"
    assert spec["read_from"] == "v_prunable_resolution_verdicts"
    assert spec["prune_rpc"] == "prune_resolution_verdicts" and not spec["cutoff_is_date"]
    assert spec["pk"] == "verdict_key" and spec["mirror_first"] and spec["content_addressed"]
    assert spec["pk_joins"] == ["condition_id", "token_yes", "token_no", "captured_at"]
    seen = []
    pages = iter([[dict(verdict_key='["c1", "y1", "n1", "2026-10-01T11:36:00.000000"]',
                        condition_id="c1", token_yes="y1", token_no="n1", winning_token="y1",
                        captured_at="2026-10-01T11:36:00+00:00", proof_id=None,
                        source="paper_resolution_evidence",
                        recorded_at="2026-10-01T11:36:01+00:00")], []])

    def rest(source, params):
        seen.append((source, dict(params)))
        return next(pages)

    monkeypatch.setattr(a, "rest", rest)
    cutoff = dt.datetime(2026, 11, 5, 2, 36, tzinfo=dt.timezone.utc)
    blob, count, lo, hi = a.export_cold(spec, cutoff)
    assert count == 1 and a.count_rows(blob) == 1
    assert {source for source, _ in seen} == {"v_prunable_resolution_verdicts"}
    header = gzip.decompress(blob).decode().splitlines()[0]
    assert header == ",".join(spec["columns"])


def test_every_ledger_column_is_exported():
    create = LEDGER.read_text()
    block = create[create.index("create table if not exists public.resolution_verdicts ("):]
    block = block[:block.index("\n);")]
    columns = [m.group(1) for m in re.finditer(r"^\s+(\w+)\s+(?:text|timestamptz|uuid|bigint)\b", block, re.M)]
    assert columns == a.TABLES["verdicts"]["columns"]
    view = SQL.read_text()
    view = view[view.index("create or replace view public.v_prunable_resolution_verdicts"):]
    view = view[:view.index("$view$;")]
    for col in columns:
        assert f"f.{col}" in view


def test_the_floor_is_the_settlement_week():
    """The settlement sweep and the confirmation queue revisit a week; the
    archive keeps two."""
    spec = a.TABLES["verdicts"]
    assert spec["min_keep_days"] == 7 and spec["keep_days"] == 14
    body = _body(SQL.read_text(), "prune_resolution_verdicts")
    assert f"p_keep_days<{spec['min_keep_days']}" in body


def test_the_prune_keeps_every_guard():
    body = _body(SQL.read_text(), "prune_resolution_verdicts")
    for guard in ("p_dry_run is null", "not p_dry_run and p_expected_rows is null",
                  "dataset in ('verdicts','resolution_verdicts')",
                  "recorded_at >= v_unmirrored", "v_doomed<>p_expected_rows",
                  "pg_advisory_xact_lock(hashtextextended('arbdesk:prune-resolution-verdicts',0))",
                  "lock table public.resolution_verdicts in share row exclusive mode",
                  "perform set_config('arbdesk.archiving','resolution_verdicts',true)",
                  "least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),"):
        assert guard in body, guard
    # the tally is written in the same transaction as the delete, and both
    # counts are checked against what was counted
    assert body.index("insert into public.resolution_verdict_tallies") < body.index("delete from public.resolution_verdicts")
    assert "revoke all on function public.prune_resolution_verdicts(integer,boolean,timestamptz,bigint) from public,anon,authenticated" in SQL.read_text()


def test_the_settlement_reads_the_ledger_and_the_tallies():
    """paper_settlement._proven (and confirm_queue through it) reads the view
    that adds the tallied conditions, never the ledger alone."""
    src = (ROOT / "scripts" / "paper_settlement.py").read_text()
    proven = src[src.index("def _proven("):]
    proven = proven[:proven.index("\ndef ")]
    assert "'v_proven_conditions'" in proven and "'resolution_verdicts'" not in proven
    sql = SQL.read_text()
    view = sql[sql.index("create or replace view public.v_proven_conditions"):]
    assert "from public.resolution_verdicts" in view[:600] and "from public.resolution_verdict_tallies" in view[:600]


def test_no_script_reads_the_ledger_table_for_history():
    """Every Python reader of past verdicts goes through a view the tallies
    feed. A new direct read of the table would see only the kept weeks."""
    allowed = {"restore_verdicts.py", "mirror_to_repo.py", "archive_observations.py",
               "private_recovery_tables.py", "private_archive_incremental.py"}
    for path in sorted((ROOT / "scripts").glob("*.py")):
        if path.name in allowed:
            continue
        code = "\n".join(l for l in path.read_text().splitlines() if not l.lstrip().startswith("#"))
        assert not re.search(r"""["']resolution_verdicts["']""", code), f"{path.name} reads resolution_verdicts"


def test_the_tallies_are_not_mirrored_and_say_why():
    assert "resolution_verdict_tallies" in mirror.NOT_MIRRORED
    assert "resolution_verdict_tallies" not in mirror.TABLES
    assert mirror.TABLES["resolution_verdicts"]["kind"] == "append"


def test_the_reclaim_allow_list_adds_only_the_ledger():
    ours = SQL.read_text()
    ours = ours[ours.index("v_allowed constant text[] := array["):]
    ours = re.findall(r"'(\w+)'", ours[:ours.index("];")])
    ad4_66 = (ROOT / "sql" / "ad4_66_reclaim_archived_tables.sql").read_text()
    lists = [re.findall(r"'(\w+)'", block[:block.index("];")])
             for block in ad4_66.split("v_allowed constant text[] := array[")[1:]]
    # ad4_66 restates both lists the same; it is the newest list, so a later
    # dataset (forecast history part 2, 22 Dec) adds to its end. Every table
    # allowed here is still allowed there.
    assert lists and all(lst == lists[0] for lst in lists)
    assert lists[0][:len(ours)] == ours
    assert ours[-1] == "resolution_verdicts" and ours.count("resolution_verdicts") == 1


def test_the_bounded_matview_covers_the_ladder_reader():
    """v_prediction_lineup's ladder reads resolution_date >= current_date - 45;
    the stored copy keeps 50 days of markets."""
    ad4_68 = (ROOT / "sql" / "ad4_68_prediction_ladder_outcomes.sql").read_text()
    assert "current_date - 45" in ad4_68
    assert "m.resolution_date >= (current_date - 50)" in SQL.read_text()


def test_no_job_reads_the_verdict_archive():
    assert p.retirable(["verdicts"]) == {"verdicts": None}


def test_the_dataset_can_be_run_on_its_own():
    flow = (ROOT / ".github" / "workflows" / "archive_observations.yml").read_text()
    assert "'verdicts'" in flow


def test_proven_reads_the_view(monkeypatch):
    seen = []

    def rest_all(path, params, order=None):
        seen.append(path)
        return [{"condition_id": "c1"}]

    monkeypatch.setattr(ps, "rest_all", rest_all)
    assert ps._proven(["c1", "c2"]) == {"c1"}
    assert seen == ["v_proven_conditions"]
