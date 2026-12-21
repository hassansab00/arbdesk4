"""Two more dated rewrite rounds, 29 and 31 Dec (Hassan, 21 Dec: Supabase on
the free plan after 31 Dec, with history in the archive repositories).

The archive keeps removing rows after the last round of 20261219110000
(27 Dec); the plan counts the files, which shrink only when a table is
rewritten. The same rules as the first three rounds, plus the cron and net
tables the applying role owns, and every table of 256 KiB or more.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIG = (ROOT / "supabase/migrations/20261228090000_rewrite_rounds_before_the_free_plan.sql").read_text()
FIRST = (ROOT / "supabase/migrations/20261219110000_rewrite_rounds_before_28_dec.sql").read_text()


def test_two_rounds_each_after_a_nightly_removal_run_before_the_year_ends():
    starts = re.findall(r"timestamptz '(2026-12-\d\d 04:50:00\+00)'", MIG)
    assert starts == ["2026-12-29 04:50:00+00", "2026-12-31 04:50:00+00"]
    assert "applied too late" in MIG
    assert "continue when now() > v_starts[v_i] - interval '1 hour'" in MIG


def test_only_dated_one_off_jobs_are_scheduled_and_all_are_removed():
    assert MIG.count("format('%s %s %s %s *'") == 3
    assert "'ad4_rewrite_fin_cleanup'" in MIG
    assert "timestamptz '2026-12-31 23:50:00+00'" in MIG
    assert ("cron.unschedule(jobid)) from cron.job where jobname like "
            "'ad4\\_rewrite\\_fin\\_%'") in MIG
    assert "already scheduled; nothing changed" in MIG


def test_its_jobs_never_collide_with_the_first_rounds_jobs():
    # the 27 Dec cleanup removes ad4_rewrite_dec_ jobs only; these are fin_
    assert "ad4_rewrite_dec_" not in MIG
    assert "ad4\\_rewrite\\_dec\\_%" in FIRST


def test_no_rewrite_runs_while_the_hourly_clock_writes():
    assert MIG.count("between 30 and 49 loop") == 2
    assert "too close to the next removal run" in MIG
    assert "pg_cron is not installed; nothing scheduled" in MIG


def test_it_rewrites_owned_tables_only_and_deletes_nothing():
    lowered = MIG.lower()
    for word in ("delete from", "truncate", "drop table", "drop ", "update public.",
                 "request_reclaim("):
        assert word not in lowered
    assert "format('VACUUM (FULL, ANALYZE) %s', t)" in MIG
    assert "c.relkind = 'r'" in MIG          # tables, not materialized views
    assert "n.nspname in ('public', 'arbdesk_private', 'cron', 'net')" in MIG
    assert "pg_has_role(c.relowner, 'MEMBER')" in MIG
    assert "pg_total_relation_size(c.oid) >= 256 * 1024" in MIG


def test_each_round_logs_the_size():
    assert "ad4_rewrite_fin_%s_size" in MIG
    assert "public.storage_pressure()" in MIG and "'rewrite_rounds'" in MIG
