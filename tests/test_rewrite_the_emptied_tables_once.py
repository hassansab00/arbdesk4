"""The one-off rewrite of the tables the archive emptied (Hassan, 15 Dec).

Routine maintenance stays autovacuum only; this migration schedules dated
one-off jobs, logs the size after each round and unschedules itself.
"""
import re
from pathlib import Path

import archive_observations as ao

ROOT = Path(__file__).resolve().parents[1]
MIG = (ROOT / "supabase/migrations/20261215090000_rewrite_the_emptied_tables_once.sql").read_text()


def _array(name):
    body = MIG.split(f"{name} constant text[] :=", 1)[1].split(";", 1)[0]
    return re.findall(r"'([a-z_]+)'", body)


def test_every_rewritten_table_is_one_the_archive_prunes():
    archived = {s["table"] for s in ao.TABLES.values()}
    round1 = _array("v_round1")
    round2 = round1 + _array("v_round2")
    assert round1 and set(round2) <= archived
    assert len(set(round2)) == len(round2)


def test_the_second_round_adds_the_tables_first_pruned_tonight():
    assert set(_array("v_round2")) == {"ingest_log", "variant_shadow_checkpoints",
                                        "prediction_checkpoints"}


def test_only_dated_one_off_jobs_are_scheduled_and_all_are_removed():
    # every schedule is minute hour day month, never a repeating pattern
    assert MIG.count("format('%s %s %s %s *'") == 3
    assert "'ad4_rewrite_once_cleanup'" in MIG
    assert "cron.unschedule(jobid)) from cron.job where jobname like 'ad4\\_rewrite\\_once\\_%'" in MIG
    assert "already scheduled; nothing changed" in MIG


def test_no_rewrite_runs_while_the_hourly_clock_writes():
    assert MIG.count("between 30 and 49 loop") == 2
    assert "timestamptz '2026-12-16 04:50:00+00'" in MIG   # after the 02:36 removal run
    assert "applied too late" in MIG
    assert "pg_cron is not installed; nothing scheduled" in MIG


def test_it_deletes_nothing_and_leaves_routine_maintenance_alone():
    lowered = MIG.lower()
    for word in ("delete from", "truncate", "drop table", "request_reclaim("):
        assert word not in lowered
    assert "VACUUM (FULL, ANALYZE) public.%I" in MIG


def test_each_round_logs_the_size():
    assert "ad4_rewrite_once_r%s_size" in MIG
    assert "public.storage_pressure()" in MIG and "'rewrite_once'" in MIG
