"""Every archive-pruned table uses routine maintenance without full rewrites."""
import re
from pathlib import Path
import pytest
import archive_observations as ao

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "sql/ad4_66_reclaim_archived_tables.sql").read_text()
# pg_cron's run history (16 Dec) is the one archived table outside public: an
# extension's own table, kept by routine autovacuum, with no receipt asked for.
# fact_forecast_outcome (26 Dec) asks for no receipt either: its file sets its
# routine autovacuum instead of re-stating request_reclaim's list.
NO_RECEIPT = {"fact_forecast_outcome": "sql/ad4_forecast_outcome_totals.sql"}
PUBLIC = [s for s in ao.TABLES.values() if "." not in s["table"] and s["table"] not in NO_RECEIPT]


def test_the_one_table_outside_public_asks_for_no_receipt():
    outside = [s for s in ao.TABLES.values() if "." in s["table"]]
    assert [s["table"] for s in outside] == ["cron.job_run_details"]
    assert all(s["reclaim"] is False and s["reclaim_note"] for s in outside)

def test_every_archived_table_has_autovacuum_and_an_allowed_receipt():
    tune, receipt = SQL.split("create or replace function public.request_reclaim", 1)
    for spec in PUBLIC:
        assert "'"+spec["table"]+"'" in tune
        assert "'"+spec["table"]+"'" in receipt
    assert "autovacuum_enabled=true" in tune
    assert "autovacuum_vacuum_scale_factor=0.05" in tune
    assert "autovacuum_analyze_scale_factor=0.05" in tune

def test_routine_maintenance_never_schedules_full_rewrites():
    assert "cron.schedule(" not in SQL
    assert "cron.unschedule(j.jobid)" in SQL
    assert "vacuum[[:space:](]+.*full" in SQL
    body = SQL.split("create or replace function public.request_reclaim", 1)[1]
    assert "execute format" not in body
    assert "'mode','autovacuum','completed',false" in body
    assert "raise exception" in body and "not a table the archive prunes" in body

def test_receipt_allowlist_has_no_unarchived_table():
    body = SQL.split("v_allowed constant text[] := array[",1)[1].split("];",1)[0]
    # digits too: s10_shadow_checkpoints (17 Dec)
    assert set(re.findall(r"'([a-z0-9_]+)'",body)) == {s["table"] for s in PUBLIC}

def test_only_service_role_can_request_maintenance():
    assert "revoke all on function public.request_reclaim(text) from public, anon, authenticated" in SQL
    assert "grant execute on function public.request_reclaim(text) to service_role" in SQL

def test_a_failed_reclaim_request_does_not_fail_the_archive(monkeypatch):
    def boom(fn, params=None):
        raise RuntimeError("maintenance unavailable")
    monkeypatch.setattr(ao, "_rpc", boom)
    result = ao.request_reclaim("research_captures")
    assert result["ok"] is False and "maintenance unavailable" in result["error"]

def test_the_archive_records_the_maintenance_receipt():
    code = (ROOT / "scripts/archive_observations.py").read_text()
    prune = code[code.index("def prune_one("):code.index("def request_reclaim(")]
    assert 'reclaim = request_reclaim(spec["table"])' in prune
    assert '"reclaim": reclaim' in prune


def test_a_public_table_that_asks_no_receipt_sets_its_own_autovacuum():
    """The one public table the archive prunes without a receipt is kept by the
    same routine autovacuum, set in its own file, and never asks for one."""
    for table, path in NO_RECEIPT.items():
        specs = [s for s in ao.TABLES.values() if s["table"] == table]
        assert specs and all(s["reclaim"] is False and s["reclaim_note"] for s in specs)
        sql = (ROOT / path).read_text()
        assert (f"alter table public.{table} set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, "
                "autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, "
                "autovacuum_analyze_threshold=500)") in sql
        assert "create or replace function public.request_reclaim" not in sql
        assert "'" + table + "'" not in SQL
