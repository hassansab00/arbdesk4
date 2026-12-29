"""One more rewrite round, 28 Dec from 04:50 UTC (Hassan, 27 Dec: "we need to
finish the migration by tomorrow").

The scheduled rounds are 27 Dec (20261219110000) and 29 and 31 Dec
(20261228090000). The plan counts the files, which shrink only when a table
is rewritten, so without this round what the 28 Dec removal run takes out
stays in the files until 29 Dec.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIG = (ROOT / "supabase/migrations/20270101100000_rewrite_round_on_28_dec.sql").read_text()
FIN = (ROOT / "supabase/migrations/20261228090000_rewrite_rounds_before_the_free_plan.sql").read_text()


def test_one_round_after_the_28_dec_removal_run():
    starts = re.findall(r"timestamptz '(2026-12-\d\d \d\d:\d\d:00\+00)'", MIG)
    assert starts == ["2026-12-28 04:50:00+00"]
    assert "applied too late" in MIG
    assert "continue when now() > v_starts[v_i] - interval '1 hour'" in MIG


def test_its_jobs_are_removed_by_the_existing_31_dec_cleanup():
    assert "format('ad4_rewrite_fin_%s_%s', v_names[v_i], v_n)" in MIG
    assert "v_names constant text[] := array['c'];" in MIG
    # 20261228090000 used d and e and unschedules every ad4_rewrite_fin_ job
    assert "array['d', 'e']" in FIN
    assert ("cron.unschedule(jobid)) from cron.job where jobname like "
            "'ad4\\_rewrite\\_fin\\_%'") in FIN
    assert "ad4_rewrite_fin_cleanup" not in MIG
    assert "ad4\\_rewrite\\_fin\\_c\\_%" in MIG          # its own guard only
    assert "ad4_rewrite_dec_" not in MIG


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
    assert "c.relkind = 'r'" in MIG
    assert "n.nspname in ('public', 'arbdesk_private', 'cron', 'net')" in MIG
    assert "pg_has_role(c.relowner, 'MEMBER')" in MIG
    assert "pg_total_relation_size(c.oid) >= 256 * 1024" in MIG


def test_the_round_logs_the_size():
    assert "ad4_rewrite_fin_%s_size" in MIG
    assert "public.storage_pressure()" in MIG and "'rewrite_rounds'" in MIG
