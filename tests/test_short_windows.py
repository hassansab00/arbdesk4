"""Shorter windows where no reader needs more (26 Dec).

Books keep two days instead of three; superseded capacity computations leave
through the verified archive (dataset capacity); live_capture and the
convergence views are examined and left as they are (sql/ad4_short_windows.sql
says why). tests/database/short-windows.cjs runs both prunes against real
Postgres: the floors, every guard, an instant cutoff, and the 48-hour readers'
and the capacity readers' rows unchanged after the prune, EXCEPT ALL both ways.
These hold the wiring and the readers to it."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import archive_observations as ao  # noqa: E402
import mirror_to_repo as mirror  # noqa: E402

SQL_FILE = ROOT / "sql" / "ad4_short_windows.sql"
SQL = SQL_FILE.read_text()
MIGRATION = ROOT / "supabase" / "migrations" / "20261227140000_short_windows.sql"
BOOKS_MIGRATION = ROOT / "supabase" / "migrations" / "20261221100000_books_prices_edges_history.sql"


def _order():
    return [line.strip() for line in (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().splitlines()
            if line.strip() and not line.strip().startswith("#")]


def _function(text, name):
    start = text.index(f"create or replace function public.{name}(")
    return text[start:text.index("end $fn$;", start)]


def test_the_migration_is_the_sql_file_and_installs_after_what_it_restates():
    assert MIGRATION.read_bytes() == SQL_FILE.read_bytes()
    order = _order()
    assert order.count(SQL_FILE.name) == 1
    for before in ("ad4_phase2.sql", "ad4_64_capacity_per_city.sql", "ad4_66_reclaim_archived_tables.sql",
                   "ad4_91_database_jobs.sql", "ad4_books_prices_edges_history.sql"):
        assert order.index(before) < order.index(SQL_FILE.name), before
    names = sorted(m.name for m in MIGRATION.parent.glob("*.sql"))
    for later in names[names.index(MIGRATION.name) + 1:]:
        text = (MIGRATION.parent / later).read_text()
        assert "function public.prune_books(" not in text, later


def test_nothing_with_data_is_dropped_or_rewritten():
    low = SQL.lower()
    assert "drop table" not in low and "drop view" not in low and "truncate" not in low
    assert not re.search(r"\bvacuum\b", low)
    # The only deletes are the two prunes', each through its view.
    assert low.count("delete from") == 2


# --- 1. books: two days ----------------------------------------------------

def test_prune_books_is_the_21_dec_body_but_for_its_floor():
    old = _function(BOOKS_MIGRATION.read_text(), "prune_books")
    new = _function(SQL, "prune_books")
    old_floor = ("  if p_keep_days is null or p_keep_days<3 then\n"
                 "    return jsonb_build_object('ok',false,'error','keep_days must be at least 3: "
                 "v_band_price_history reads 48 hours');\n")
    new_floor = ("  if p_keep_days is null or p_keep_days<2 then\n"
                 "    return jsonb_build_object('ok',false,'error','keep_days must be at least 2: "
                 "v_band_price_history and v_opportunity_context read 48 hours, and the cutoff is now() "
                 "minus the keep');\n")
    assert old_floor in old and new_floor in new
    assert old.replace(old_floor, new_floor) == new
    # The cutoff is an instant: now() minus the keep, never a date or a midnight.
    assert "v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),\n" \
           "                    now()-make_interval(days=>p_keep_days));" in new
    assert "observed_at >= v_unmirrored" in new


def test_the_books_dataset_keeps_two_days_cut_at_an_instant():
    spec = ao.TABLES["books"]
    assert spec["keep_days"] == 2 and spec["min_keep_days"] == 2
    assert spec["cutoff_is_date"] is False and not spec.get("whole_utc_days")
    import datetime as dt
    for hour in range(24):
        now = dt.datetime(2026, 12, 27, hour, 36, tzinfo=dt.timezone.utc)
        assert ao.cutoff_for(spec, spec["keep_days"], now) == now - dt.timedelta(hours=48)


def test_every_book_reader_older_than_a_day_reads_48_hours_at_most():
    """The two readers the keep was set by. A wider window here needs a
    longer keep first."""
    trend = (ROOT / "sql" / "ad4_26_temp_trend.sql").read_text()
    view = trend[trend.index("create or replace view v_band_price_history as"):]
    view = view[:view.index(";")]
    assert re.findall(r"observed_at\s*>\s*now\(\)\s*-\s*interval '([^']+)'", view) == ["48 hours"]
    context = (ROOT / "sql" / "ad4_22_opportunity_context.sql").read_text()
    assert re.findall(r"s\.observed_at\s*>\s*now\(\)\s*-\s*interval '([^']+)'", context) == ["48 hours"] * 4
    # Nothing else in sql/ or the migrations bounds book_snapshots by an age
    # between a day and the keep: every observed_at window found is listed.
    windows = set()
    for path in list((ROOT / "sql").glob("*.sql")) + list((ROOT / "supabase" / "migrations").glob("*.sql")):
        if path.name in (SQL_FILE.name, MIGRATION.name):
            continue                               # this file quotes the two readers
        for m in re.finditer(r"observed_at\s*>=?\s*now\(\)\s*-\s*interval '(\d+) (day|days|hour|hours)'",
                             path.read_text()):
            hours = int(m.group(1)) * (24 if m.group(2).startswith("day") else 1)
            if hours > 24:
                windows.add((path.name, hours))
    assert windows == {("ad4_26_temp_trend.sql", 48), ("ad4_22_opportunity_context.sql", 48),
                       # book_ladder_cache's install-time backfill (a cache of
                       # each band's newest book), not a reader
                       ("ad4_13_reconcile.sql", 72)}, windows


# --- 2. live_capture: unchanged ---------------------------------------------

def test_live_capture_is_left_as_it_is():
    assert "prune_live_capture" not in SQL.replace("prune_live_capture already", "")
    assert ao.TABLES["live_capture"]["keep_days"] == 1 and ao.TABLES["live_capture"]["whole_utc_days"]
    asof = (ROOT / "sql" / "ad4_live_capture_asof.sql").read_text()
    kinds = re.search(r"c\.kind in \(([^)]*)\)", asof).group(1)
    assert "'books'" not in kinds and "'focus_book'" not in kinds


# --- 3. capacity ------------------------------------------------------------

def test_the_capacity_dataset_is_wired_like_the_others():
    spec = ao.TABLES["capacity"]
    assert spec["table"] == "derived_capacity" and spec["read_from"] == "v_prunable_capacity"
    assert spec["pk"] == "capacity_key" and spec["pk_joins"] == ["city_key", "computed_at", "hour_utc"]
    assert spec["cutoff_col"] == "computed_at" and spec["cutoff_is_date"] is False
    assert spec["keep_days"] == 2 and spec["min_keep_days"] == 2
    assert spec["mirror_first"] and spec["content_addressed"] and not spec["needs_feature_cache"]
    assert spec["reclaim"] is False and spec["reclaim_note"]
    assert spec["bytes_per_row"] is None
    # The mirror copies it by the column the prune bounds, a day at a time.
    m = mirror.TABLES["derived_capacity"]
    assert m["kind"] == "append" and m["time"] == "computed_at"
    assert "computed_at >= v_unmirrored" in _function(SQL, "prune_capacity")
    wf = (ROOT / ".github" / "workflows" / "archive_observations.yml").read_text()
    assert "'capacity'" in wf


def test_the_view_keeps_signal_engines_500_newest():
    """signal_engine._context reads the 500 newest rows; the view never offers
    one of them, and the prune rolls back if they move."""
    src = (ROOT / "scripts" / "signal_engine.py").read_text()
    read = src[src.index('rest("derived_capacity"'):]
    read = read[:read.index("]):")]
    assert '("order", "computed_at.desc")' in read and '("limit", "500")' in read
    view = SQL[SQL.index("create or replace view public.v_prunable_capacity"):]
    view = view[:view.index("$view$")]
    assert "order by k.computed_at desc offset 499 limit 1" in view
    assert "n.city_key=f.city_key and n.computed_at>f.computed_at" in view
    prune = _function(SQL, "prune_capacity")
    assert "v_latest is distinct from v_latest_after or v_top is distinct from v_top_after" in prune
    assert "raise exception 'prune_capacity: counted %, deleted %; rollback'" in prune


def test_every_reader_of_derived_capacity_is_one_the_file_names():
    """The reader map in sql/ad4_short_windows.sql is the whole list. A new
    reader must be read, added there, and here."""
    out = subprocess.run(["git", "grep", "-l", "derived_capacity", "--", "scripts", "tools", "web", "n8n",
                          "sql", "supabase"],
                         cwd=ROOT, capture_output=True, text=True, check=False).stdout.split()
    allowed = {
        # readers: newest computation per city, the 500 newest, max(computed_at)
        "supabase/migrations/20261018171559_monitoring_city_clocks_and_daily_maximum.sql",
        "sql/ad4_17_city_stats.sql", "sql/ad4_19_stats_cache.sql", "scripts/signal_engine.py",
        "sql/ad4_39_freshness.sql", "web/app/analytics/page.tsx",
        # writers, the schema, grants, checks and comments
        "scripts/capacity.py", "sql/ad4_phase2.sql", "sql/ad4_64_capacity_per_city.sql",
        "sql/ad4_capacity_correlation.sql", "sql/ad4_13_reconcile.sql", "sql/ad4_00_preflight.sql",
        "sql/ad4_rls.sql", "sql/ad4_99_verify.sql", "sql/ad4_rpc.sql", "scripts/strategies/base.py",
        "supabase/migrations/20260922220000_the_advisors_that_are_real_and_the_one_that_is_not.sql",
        # the archive, the mirror and the generated maps
        "scripts/archive_observations.py", "scripts/mirror_to_repo.py", "web/lib/mirrorSpecs.json",
        "web/lib/provenance.ts", "web/lib/sqlOwner.ts", "sql/ad4_98_ui_health.sql",
        "sql/ad4_66_reclaim_archived_tables.sql", "sql/INSTALL_ORDER.txt",
        "sql/ad4_short_windows.sql", "supabase/migrations/20261227140000_short_windows.sql",
    }
    assert out, "git grep found nothing"
    assert set(out) <= allowed, sorted(set(out) - allowed)


def test_request_reclaim_is_not_restated_and_the_job_has_an_sla():
    assert "function public.request_reclaim" not in SQL
    block = SQL[SQL.index("insert into public.job_sla"):SQL.index("on conflict", SQL.index("insert into public.job_sla"))]
    assert "('archive_capacity', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')" in block


# --- 4. the convergence views: unchanged ----------------------------------

def test_this_file_leaves_the_convergence_window_alone():
    assert "create or replace view public.v_forecast_convergence" not in SQL
    assert "mv_forecast_convergence_all" in SQL   # named only in the reason it is left
    assert ao.TABLES["forecast_latest"]["keep_days"] == 31   # sql/ad4_daily_compaction.sql
    mig = (ROOT / "supabase" / "migrations" /
           "20260929180000_the_station_days_and_forecast_leads_outlast_the_keep.sql").read_text()
    assert mig.count("current_date - 45") == 4   # both views, their forecasts and outcomes
