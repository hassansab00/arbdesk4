"""Four forecast-history tables' archive datasets (sql/ad4_forecast_history_easy.sql, 19 Dec)."""
import datetime as dt
import gzip
import re
from pathlib import Path

import pytest

import archive_observations as a
import mirror_to_repo as mirror
import private_retirement as p

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "sql" / "ad4_forecast_history_easy.sql"
MIGRATION = ROOT / "supabase" / "migrations" / "20261219100000_forecast_history_easy.sql"
DATASETS = {
    # name: (table, view, prune, keep, cutoff column)
    "band_day_volume": ("derived_band_day_volume", "v_prunable_band_day_volume", "prune_band_day_volume", 16, "trade_date"),
    "resolution_attempts": ("weather_resolution_attempts", "v_prunable_resolution_attempts",
                            "prune_resolution_attempts", 15, "for_date"),
    "forecast_latest": ("derived_forecast_latest", "v_prunable_forecast_latest", "prune_forecast_latest", 31, "for_date"),
    "forecast_skill": ("derived_forecast_skill", "v_prunable_forecast_skill", "prune_forecast_skill", 14, "computed_at"),
}


@pytest.mark.parametrize("name", sorted(DATASETS))
def test_each_dataset_exports_from_the_view_its_prune_deletes_through(name):
    table, view, prune, keep, cut = DATASETS[name]
    spec = a.TABLES[name]
    assert (spec["table"], spec["read_from"], spec["prune_rpc"], spec["cutoff_col"]) == (table, view, prune, cut)
    assert spec["keep_days"] == spec["min_keep_days"] == keep
    assert spec["mirror_first"] and spec["needs_feature_cache"] is False
    assert spec["table"] in mirror.TABLES, "the mirror copies every row first"
    sql = SQL.read_text()
    if name == "forecast_latest":   # its floor is re-stated for the 30-day page (29 Dec)
        sql += (ROOT / "sql" / "ad4_daily_compaction.sql").read_text()
    body = sql[sql.rindex(f"create or replace function public.{prune}("):]
    body = body[:body.index("end $fn$;")]
    assert f"p_keep_days<{keep}" in body
    assert "p_dry_run is null" in body and "p_expected_rows is required" in body
    assert "proprietary_data_manifests" in body and "rows have not reached the mirror" in body
    assert f"lock table public.{table} in share row exclusive mode" in body
    assert "rollback" in body
    assert f"revoke all on public.{view} from public,anon,authenticated" in sql
    assert f"grant execute on function public.{prune}(" in sql


def test_the_floors_are_the_readers_windows():
    """What each floor stands on, read from the code it protects."""
    trades = (ROOT / "scripts" / "ingest_trades.py").read_text()
    assert "BACKFILL_LOOKBACK = dt.timedelta(days=7)" in trades
    outcomes = (ROOT / "scripts" / "weather_outcomes.py").read_text()
    assert "def run(days: int = 14," in outcomes
    daily = (ROOT / ".github" / "workflows" / "pipeline_daily.yml").read_text()
    assert "OUTCOME_DAYS: ${{ inputs.outcome_days || '14' }}" in daily
    view = (ROOT / "supabase" / "migrations"
            / "20260929180000_the_station_days_and_forecast_leads_outlast_the_keep.sql").read_text()
    assert view.count("where for_date >= current_date - 45") >= 2
    signals = (ROOT / "scripts" / "signal_engine.py").read_text()
    assert "dt.timedelta(days=14)).isoformat()" in signals
    assert a.TABLES["forecasts"]["keep_days"] < a.TABLES["forecast_latest"]["keep_days"]
    assert a.TABLES["trades"]["keep_days"] < a.TABLES["band_day_volume"]["keep_days"]


def test_the_migration_is_the_sql_file_and_installs_after_what_it_needs():
    assert MIGRATION.read_text() == SQL.read_text()
    order = [line.strip() for line in (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().splitlines()
             if line.strip() and not line.strip().startswith("#")]
    assert order.count(SQL.name) == 1
    for before in ("ad4_70_archive_exemption.sql", "ad4_97_evidence_cache.sql", "ad4_42_backtest.sql",
                   "ad4_66_reclaim_archived_tables.sql", "ad4_s10_shadow_archive.sql"):
        assert order.index(before) < order.index(SQL.name)
    names = sorted(m.name for m in (ROOT / "supabase" / "migrations").glob("*.sql"))
    for later in names[names.index(MIGRATION.name) + 1:]:
        text = (ROOT / "supabase" / "migrations" / later).read_text()
        assert "function public.request_reclaim" not in text or "derived_forecast_skill'" in text
        assert "function public.backtest_readiness" not in text or "derived_forecast_latest_days" in text


def test_the_reclaim_allow_list_is_ad4_66s():
    ours = SQL.read_text()
    ours = ours[ours.index("v_allowed constant text[] := array["):]
    ours = ours[:ours.index("];")]
    ad4_66 = (ROOT / "sql" / "ad4_66_reclaim_archived_tables.sql").read_text()
    theirs = ad4_66[ad4_66.index("v_allowed constant text[] := array["):]
    theirs = theirs[:theirs.index("];")]
    ours, theirs = re.findall(r"'(\w+)'", ours), re.findall(r"'(\w+)'", theirs)
    # ad4_66 is the newest list; a later dataset (settlement history, 20 Dec)
    # adds to its end. Every table allowed here is still allowed there.
    assert theirs[:len(ours)] == ours


def test_nothing_with_data_is_dropped():
    sql = SQL.read_text().lower()
    assert "drop table" not in sql and "drop view" not in sql and "truncate" not in sql


def test_backtest_readiness_is_the_live_body_with_the_kept_days():
    """The newest definition before this one, with one more place a day before
    the forecast table's is found: nothing else changes."""
    live = (ROOT / "supabase" / "migrations" / "20260929200000_the_cut_day_is_counted_whole.sql").read_text()
    ours = SQL.read_text()

    def body(text):
        text = text[text.index("returns jsonb\nlanguage plpgsql stable security definer"):]
        text = text[:text.index("$ad4$;")]
        text = re.sub(r"--[^\n]*", "", text)
        return re.sub(r"\s+", " ", text).strip()

    live_body, our_body = body(live), body(ours)
    added = (" or exists (select 1 from derived_forecast_latest_days d where d.city_key = mk.city_key"
             " and d.for_date = mk.resolution_date)")
    assert added in our_body
    rebuilt = our_body.replace(added, "").replace(
        "and (exists (select 1 from derived_forecast_latest l", "and exists (select 1 from derived_forecast_latest l"
    ).replace("l.for_date = mk.resolution_date)))) as has_fc", "l.for_date = mk.resolution_date))) as has_fc")
    assert rebuilt == live_body
    assert "grant execute on function public.backtest_readiness(date, date, text[]) to anon, authenticated, service_role" in ours


def test_the_kept_days_table_is_never_pruned_and_has_a_home():
    assert "derived_forecast_latest_days" in mirror.NOT_MIRRORED
    assert all(s["table"] != "derived_forecast_latest_days" for s in a.TABLES.values())
    sql = SQL.read_text()
    assert "alter table public.derived_forecast_latest_days enable row level security" in sql
    assert "revoke all on public.derived_forecast_latest_days from public, anon, authenticated" in sql


def test_no_job_would_miss_the_pruned_days():
    """band_day_volume, resolution_attempts and forecast_latest have no archive
    reader; forecast_skill's (skill_history, for the backtest) is mounted
    wherever the backtest runs."""
    assert p.retirable(sorted(DATASETS)) == {n: None for n in DATASETS}
    assert p.archive_reads()["skill_history"] == ({"forecast_skill"}, True)


def test_a_closed_mirror_date_is_compared_as_a_midnight(monkeypatch):
    spec = a.TABLES["forecast_latest"]
    cutoff = dt.date(2026, 11, 3)
    assert a.mirror_needs(spec, cutoff) == dt.datetime(2026, 11, 3, tzinfo=dt.timezone.utc)
    monkeypatch.setattr(a, "_root", lambda: "/nonexistent")
    assert a.mirrored_through("derived_forecast_latest") is None


@pytest.mark.parametrize("name", sorted(DATASETS))
def test_the_dataset_can_be_run_on_its_own(name):
    workflow = (ROOT / ".github" / "workflows" / "archive_observations.yml").read_text()
    assert f"'{name}'" in workflow


def test_the_composite_keys_export_their_columns_not_the_key(monkeypatch):
    spec = a.TABLES["forecast_latest"]
    pages = iter([[dict(forecast_latest_key='["london","2026-10-01","gfs",1]', city_key="london",
                        for_date="2026-10-01", model="gfs", lead_days=1, forecast_max_c=21.5,
                        run_at="2026-09-30T06:00:00+00:00", frozen_at="2026-10-02T02:00:00+00:00")], []])
    seen = []

    def rest(source, params):
        seen.append((source, dict(params)))
        return next(pages)

    monkeypatch.setattr(a, "rest", rest)
    blob, count, lo, hi = a.export_cold(spec, dt.date(2026, 11, 3))
    assert count == 1 and {s for s, _ in seen} == {"v_prunable_forecast_latest"}
    assert all(params["for_date"] == "lt.2026-11-03" for _, params in seen)
    header = gzip.decompress(blob).decode().splitlines()[0]
    assert header == "city_key,for_date,model,lead_days,forecast_max_c,run_at,frozen_at"
