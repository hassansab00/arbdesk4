"""Four more rewrite rounds, 22, 23, 25 and 26 Dec (Hassan, 18 Dec: the
database under 425 MiB before 28 Dec; 21 Dec: "we only ve 7 days left").

The dated rounds of 20261219110000 run on 20, 24 and 27 Dec over the list of
tables read when it applied. These run on the days between, each reading its
list when it starts, so each night's removals leave the files the same day.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIG = (ROOT / "supabase/migrations/20261227115000_daily_rewrite_rounds.sql").read_text()
DATED = (ROOT / "supabase/migrations/20261219110000_rewrite_rounds_before_28_dec.sql").read_text()


def test_four_rounds_on_the_days_between_the_dated_ones():
    starts = re.findall(r"timestamptz '(2026-12-\d\d 04:50:00\+00)'", MIG)
    assert starts == ["2026-12-22 04:50:00+00", "2026-12-23 04:50:00+00",
                      "2026-12-25 04:50:00+00", "2026-12-26 04:50:00+00"]
    dated = re.findall(r"timestamptz '(2026-12-\d\d) 04:50:00\+00'", DATED)
    assert not set(s[:10] for s in starts) & set(dated)
    assert "array['d22', 'd23', 'd25', 'd26']" in MIG
    # a day already past or starting within the hour is skipped
    assert "continue when now() > v_planner - interval '1 hour'" in MIG


def test_each_round_reads_its_table_list_when_it_starts():
    body = MIG.split("create or replace function arbdesk_private.schedule_rewrite_round", 1)[1]
    body = body.split("$fn$;", 1)[0]
    assert "pg_total_relation_size(c.oid) >= 1024 * 1024" in body
    assert "n.nspname in ('public', 'arbdesk_private')" in body
    assert "c.relkind = 'r'" in body               # tables, not materialized views
    # the scheduler's run history only when the job's role owns it
    assert "n.nspname = 'cron' and c.relname = 'job_run_details'" in body
    assert "pg_has_role(current_user, c.relowner, 'USAGE')" in body
    # planned ten minutes before the round, by a one-off job
    assert "v_planner := v_starts[v_i] - interval '10 minutes'" in MIG
    assert "select arbdesk_private.schedule_rewrite_round(%L, %L::timestamptz)" in MIG


def test_no_rewrite_runs_while_the_hourly_clock_writes():
    assert MIG.count("between 30 and 49 loop") == 2
    assert "too close to the next removal run" in MIG


def test_every_job_is_unscheduled_by_the_dated_cleanup():
    for name in re.findall(r"format\('(ad4_rewrite_dec_[^']*)'", MIG):
        assert name.startswith("ad4_rewrite_dec_")
    assert ("cron.unschedule(jobid)) from cron.job where jobname like "
            "'ad4\\_rewrite\\_dec\\_%'") in DATED
    assert "'ad4_rewrite_dec_cleanup'" in DATED
    assert "the 27 Dec cleanup job (20261219110000) is missing" in MIG


def test_it_rewrites_tables_only_and_deletes_nothing():
    lowered = MIG.lower()
    for word in ("delete from", "truncate", "drop table", "drop ", "update public.",
                 "request_reclaim("):
        assert word not in lowered
    assert "format('VACUUM (FULL, ANALYZE) %s', t)" in MIG
    assert "revoke all on function arbdesk_private.schedule_rewrite_round(text, timestamptz) from public" in MIG


def test_each_round_logs_the_size_and_a_test_install_schedules_nothing():
    assert "ad4_rewrite_dec_%s_size" in MIG
    assert "public.storage_pressure()" in MIG and "'rewrite_rounds'" in MIG
    assert MIG.count("pg_cron is not installed; nothing scheduled") == 2
    assert "already scheduled; nothing changed" in MIG
