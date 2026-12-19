"""Three dated rewrite rounds before 28 Dec (Hassan, 18 Dec: all history to
the private archive and the database under 425 MiB before 28 Dec).

Removal frees space only for reuse; the free plan counts the files, which
shrink only when a table is rewritten. This migration schedules dated one-off
VACUUM FULL jobs after three nightly removal runs, logs the size after each
round and unschedules itself.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIG = (ROOT / "supabase/migrations/20261219110000_rewrite_rounds_before_28_dec.sql").read_text()


def test_three_rounds_each_after_a_nightly_removal_run():
    starts = re.findall(r"timestamptz '(2026-12-\d\d 04:50:00\+00)'", MIG)
    assert starts == ["2026-12-20 04:50:00+00", "2026-12-24 04:50:00+00",
                      "2026-12-27 04:50:00+00"]
    # the removal run starts at 02:36 UTC and ended by 03:17 on 18 Dec
    assert "applied too late" in MIG
    assert "continue when now() > v_starts[v_i] - interval '1 hour'" in MIG


def test_only_dated_one_off_jobs_are_scheduled_and_all_are_removed():
    assert MIG.count("format('%s %s %s %s *'") == 3
    assert "'ad4_rewrite_dec_cleanup'" in MIG
    assert "timestamptz '2026-12-27 23:50:00+00'" in MIG
    assert ("cron.unschedule(jobid)) from cron.job where jobname like "
            "'ad4\\_rewrite\\_dec\\_%'") in MIG
    assert "already scheduled; nothing changed" in MIG


def test_no_rewrite_runs_while_the_hourly_clock_writes():
    assert MIG.count("between 30 and 49 loop") == 2
    assert "too close to the next removal run" in MIG
    assert "pg_cron is not installed; nothing scheduled" in MIG


def test_it_rewrites_tables_only_and_deletes_nothing():
    lowered = MIG.lower()
    for word in ("delete from", "truncate", "drop table", "drop ", "update public.",
                 "request_reclaim("):
        assert word not in lowered
    assert "format('VACUUM (FULL, ANALYZE) %s', t)" in MIG
    assert "c.relkind = 'r'" in MIG          # tables, not materialized views
    assert "n.nspname in ('public', 'arbdesk_private')" in MIG


def test_each_round_logs_the_size():
    assert "ad4_rewrite_dec_%s_size" in MIG
    assert "public.storage_pressure()" in MIG and "'rewrite_rounds'" in MIG
