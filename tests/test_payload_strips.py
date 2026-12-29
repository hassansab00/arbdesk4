"""Five tables' bulky columns of old rows to the archive (26 Dec).

Every ingest_log, signals, model_versions, derived_mos_forecast and
derived_day_review row stays; ingest_log.detail, every signals payload key but
band_ids and basket_group, model_versions.config, derived_mos_forecast
calibration and inputs, and derived_day_review calls, afternoon, models and
surprises leave through the verified archive once no reader reads them.
tests/database/payload-strips.cjs runs the views and the prunes against real
Postgres (which rows are offered, every guard, the strip, every column put
back exactly from the archive's text, the readers' rows unchanged). These
hold the wiring, the floors, and the readers the views were written against."""
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import archive_observations as ao  # noqa: E402
import mirror_to_repo as mirror  # noqa: E402
import private_retirement as pr  # noqa: E402

SQL = (ROOT / "sql" / "ad4_payload_strips.sql").read_text()
MIGRATION = ROOT / "supabase" / "migrations" / "20261227120000_payload_strips.sql"
# dataset: (table, view, prune, cutoff column, floor, mirror_first, by date)
DATASETS = {
    "job_log_details": ("ingest_log", "v_prunable_job_log_details", "prune_job_log_details", "logged_at", 3, True, False),
    "signal_payloads": ("signals", "v_prunable_signal_payloads", "prune_signal_payloads", "fired_at", 7, True, False),
    "model_configs": ("model_versions", "v_prunable_model_configs", "prune_model_configs", "created_at", 2, True, False),
    "mos_payloads": ("derived_mos_forecast", "v_prunable_mos_payloads", "prune_mos_payloads", "computed_at", 2, False, False),
    "day_review_payloads": ("derived_day_review", "v_prunable_day_review_payloads", "prune_day_review_payloads",
                            "target_date", 31, True, True),
}


# The job log's view and prune as they stand since 26 Dec (3 days, not 7).
SOONER = (ROOT / "sql" / "ad4_old_details_leave_sooner.sql").read_text()


def _latest(head):
    return SOONER if head in SOONER else SQL


def _view(name):
    head = f"create or replace view public.{name}\n"
    sql = _latest(head)
    start = sql.index(head)
    return sql[start:sql.index("$view$;", start)]


def _fn(name):
    head = f"create or replace function public.{name}("
    sql = _latest(head)
    start = sql.index(head)
    return sql[start:sql.index("$fn$;", start)]


def test_the_clock_keeps_its_week_of_detail():
    """v_run_arrivals reads 7 days of P6.1_clock detail; the keep is 3."""
    assert "p.job = 'P6.1_clock' and p.logged_at >= b.midnight - interval '8 days'" in _view("v_prunable_job_log_details")


def test_the_migration_is_the_reinstall_and_is_installed_once():
    assert MIGRATION.read_text() == SQL
    order = (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().split()
    assert order.count("ad4_payload_strips.sql") == 1
    # after the files it reads: the job log view, the append-only guard and
    # signal_inputs, which takes decision_inputs first
    for before in ("ad4_job_log_stable_cutoff.sql", "ad4_70_archive_exemption.sql", "ad4_94_prune_signal_inputs.sql"):
        assert order.index(before) < order.index("ad4_payload_strips.sql"), before
    versions = [p.name[:14] for p in (ROOT / "supabase" / "migrations").glob("*.sql")]
    assert versions.count("20261227120000") == 1


@pytest.mark.parametrize("name", sorted(DATASETS))
def test_each_dataset_reads_its_view_and_prunes_through_its_function(name):
    table, view, rpc, cut, floor, mirror_first, by_date = DATASETS[name]
    spec = ao.TABLES[name]
    assert (spec["table"], spec["read_from"], spec["prune_rpc"], spec["cutoff_col"]) == (table, view, rpc, cut)
    assert spec["cutoff_is_date"] is (cut == "target_date")
    assert spec["content_addressed"] is True and spec["needs_feature_cache"] is False
    assert bool(spec.get("mirror_first")) is mirror_first and bool(spec.get("mirrored_by_date")) is by_date
    # Nothing is deleted, so no reclaim receipt is asked; the note says why.
    assert spec["reclaim"] is False and "every row stays" in spec["reclaim_note"]
    body = _view(view)
    for col in [spec["pk"]] + spec["columns"]:
        assert col in body, f"{view} does not select {col}"
    # The floor the function refuses under is the floor the dataset declares,
    # and the deadline (28 Dec) asks for the floor.
    found = int(re.search(r"p_keep_days<(\d+)", _fn(rpc)).group(1))
    assert spec["min_keep_days"] == found == floor == spec["keep_days"]
    wf = (ROOT / ".github" / "workflows" / "archive_observations.yml").read_text()
    assert f"'{name}'" in wf
    assert f"('archive_{name}', 1440, 'daily at 02 UTC'" in SQL


@pytest.mark.parametrize("name", sorted(DATASETS))
def test_every_prune_keeps_the_guards_and_deletes_nothing(name):
    body = _fn(DATASETS[name][2])
    assert not re.search(r"\bdelete\s+from\b", body, re.I)
    assert "arbdesk.archiving" not in body
    for guard in ("lock_timeout", "lock table public.", "p_dry_run must be explicit",
                  "p_expected_rows is required", "proprietary_data_manifests",
                  "rows have not reached the mirror", "archive row count mismatch",
                  "raise exception", "is distinct from", "into public.archived_payload_parts",
                  f"'{DATASETS[name][0]}'"):
        assert guard in body, f"{name} lost its guard: {guard}"
    # Restored as column || part, checked by sha256 before the commit.
    assert "|| v." in body or "|| p.moved::jsonb" in body
    # Research capture is switched off only on the two tables the trigger copies.
    assert ("arbdesk.skip_capture" in body) is (DATASETS[name][0] in ("signals", "model_versions"))


def test_the_file_deletes_and_drops_nothing_and_asks_no_reclaim():
    assert not re.search(r"\bdelete\s+from\b", SQL, re.I)
    assert not re.search(r"\bdrop\s+(table|view|function)\b", SQL, re.I)
    assert "request_reclaim" not in SQL.split("-- 5. Routine autovacuum")[0].split("-- 1. What left")[1]
    assert "create or replace function public.request_reclaim" not in SQL


def test_the_trigger_and_its_switch_are_the_ones_the_prunes_rely_on():
    capture = (ROOT / "supabase" / "migrations" / "20260923110000_a_backfill_is_not_research.sql").read_text()
    assert "if current_setting('arbdesk.skip_capture', true) = 'on' then" in capture
    first = (ROOT / "supabase" / "migrations" / "20260912083705_paper_accounts_and_research_history.sql").read_text()
    assert "'fact_signal_outcome','model_versions'] loop" in first and "'signals'" in first


def test_the_job_log_never_offers_what_its_readers_look_for():
    """Every reader that reads an old job log row picks it by since,
    archived_through or asset, or reads the newest row of a job and status;
    the view takes neither."""
    view = _view("v_prunable_job_log_details")
    assert "from public.v_prunable_ingest_log p" in view
    assert "p.prunable_after < b.midnight" in view
    assert "not (p.detail ? 'since' or p.detail ? 'archived_through' or p.detail ? 'asset')" in view
    # the job_log dataset deletes whole every row its cutoff (9 days at least)
    # reaches; the view as restated for that keep (29 Dec) stops a day short
    now = (ROOT / "sql" / "ad4_shorter_log_smaller_indexes.sql").read_text()
    assert "p.prunable_after >= b.midnight - interval '8 days'" in now and "interval '15 days'" not in now
    assert "not (p.detail ? 'since' or p.detail ? 'archived_through' or p.detail ? 'asset')" in now
    assert ao.TABLES["job_log"]["min_keep_days"] == 9
    readers = {
        "scripts/weather_history.py": '("detail->>archived_through", "not.is.null")',
        "scripts/city_correlation.py": '("detail->>archived_through", "not.is.null")',
        "scripts/private_raw_books.py": "('detail->>archived_through', 'not.is.null')",
        "scripts/archive_observations.py": '("detail->>asset", f"eq.{asset}")',
    }
    for path, text in readers.items():
        assert text in (ROOT / path).read_text(), path
    # v_run_arrivals reads the clock's last 7 days of detail: the floor.
    arrivals = (ROOT / "supabase" / "migrations" / "20260930001000_a_dispatched_run_that_never_logged.sql").read_text()
    assert "l.logged_at > now() - interval '7 days'" in arrivals
    # detail becomes '{}', never null: v_prunable_ingest_log's not (... ? ...) is null on null
    assert "set detail = '{}'::jsonb" in _fn("prune_job_log_details")


def test_the_pipeline_panels_newest_400_are_never_offered():
    tsx = (ROOT / "web" / "components" / "PipelineStatus.tsx").read_text()
    assert '.order("logged_at", { ascending: false }).limit(400)' in tsx
    chain = tsx[tsx.index("}> = ["):tsx.index("];", tsx.index("}> = ["))]
    jobs = sorted({j for m in re.findall(r"jobs: \[([^\]]*)\]", chain) for j in re.findall(r'"([^"]+)"', m)})
    view = _view("v_prunable_job_log_details")
    lists = re.findall(r"array\[([^\]]*)\]", view)
    assert len(lists) == 2
    for listed in lists:
        assert sorted(re.findall(r"'([^']+)'", listed)) == jobs
    assert ">= 400" in view


def test_the_signal_keys_the_board_reads_stay():
    view = _view("v_prunable_signal_payloads")
    assert "where e.key not in ('band_ids','basket_group','decision_inputs_in_repo')" in view
    mark = (ROOT / "supabase" / "migrations" / "20260930010000_the_mark_says_when_it_fired.sql").read_text()
    for read in ("s.payload ? 'band_ids'", "s.payload ? 'basket_group'", "s.payload -> 'band_ids'"):
        assert read in mark
    # only once signal_inputs has taken decision_inputs, and only once banked
    assert "not (s.payload ? 'decision_inputs')" in view
    assert "public.fact_signal_outcome f" in view and "s.band_id is null" in view
    bank = (ROOT / "scripts" / "databank.py").read_text()
    assert 'snap = ((s.get("payload") or {}).get("decision_snapshot") or {})' in bank
    assert 'sigs = [s for s in sigs if s.get("signal_id") not in done]' in bank


def test_signal_inputs_prunes_after_signal_payloads():
    """signal_inputs' strip puts a signal into signal_payloads' set; run the
    other way round the count would move between the export and the prune."""
    order = pr.prune_order(sorted(ao.TABLES))
    assert order.index("signal_payloads") < order.index("signal_inputs")
    assert sorted(order) == sorted(ao.TABLES)


def test_nothing_reads_a_model_versions_config():
    pattern = re.compile(r"model_versions\b[^;]*\bconfig\b|\bmv\.config\b|\bm\.config\b", re.S)
    for top in ("sql", "supabase/migrations"):
        for path in (ROOT / top).glob("*.sql"):
            # the label archive (26 Dec) only asks whether config is empty already
            if path.name in ("ad4_payload_strips.sql", MIGRATION.name, "ad4_00_preflight.sql",
                             "ad4_labels_and_polls_leave.sql", "20261231090000_labels_and_polls_leave.sql"):
                continue
            text = path.read_text()
            if "model_versions" in text:
                assert not pattern.search(re.sub(r"--[^\n]*", "", text)), path.name
    common = (ROOT / "scripts" / "common.py").read_text()
    assert '"select": "version_id", "limit": "1"' in common


def test_the_mos_prune_follows_the_engines_window():
    engine = (ROOT / "scripts" / "probability_engine.py").read_text()
    assert "STATION_MAX_AGE_HOURS = 36.0" in engine
    assert 'max_age = float(cfg.get("max_age_hours", STATION_MAX_AGE_HOURS))' in engine
    assert '("computed_at", f"gte.{since}")' in engine
    assert 'cal = m.get("calibration") or {}' in engine
    body = _fn("prune_mos_payloads")
    assert "v_age := coalesce(v_cfg->>'max_age_hours','36');" in body
    assert "v_age::numeric > 48" in body
    assert mirror.TABLES["derived_mos_forecast"]["kind"] == "snapshot"


def test_the_day_review_keeps_what_the_popup_and_the_validation_read():
    review = (ROOT / "web" / "lib" / "dayReview.ts").read_text()
    assert "export const DAY_REVIEW_DAYS = 7;" in review
    popup = (ROOT / "web" / "components" / "CityPopup.tsx").read_text()
    assert '.eq("city_key", c.city_key).order("target_date", { ascending: false }).limit(DAY_REVIEW_DAYS)' in popup
    view = _view("v_prunable_day_review_payloads")
    assert "where f.newer >= 7" in view and "f.computed_at < b.midnight" in view
    validation = (ROOT / "scripts" / "predictive_validation.py").read_text()
    assert "first=(now.date()-dt.timedelta(days=30)).isoformat()" in validation
    assert "for s in r.get('surprises') or []:" in validation
    assert "f.target_date < b.today - 31 and jsonb_typeof(f.surprises)='array'" in view
    for col in ("calls", "afternoon", "models"):
        assert f"f.target_date < b.today - 31 and jsonb_typeof(f.{col})" in view
    # the writer sends no computed_at, so a rewrite keeps the first one
    writer = (ROOT / "tools" / "wxpredict" / "day_review.py").read_text()
    assert '"computed_at"' not in writer and "upsert_replace(TABLE, rows" in writer
    m = mirror.TABLES["derived_day_review"]
    assert m["kind"] == "closed" and m["date"] == "target_date"


def test_the_record_is_append_only_service_only_and_named_for_the_mirror():
    assert "create trigger archived_payload_parts_immutable before update or delete" in SQL
    assert "for each row execute function arbdesk_private.immutable_record()" in SQL
    assert "revoke all on public.archived_payload_parts from public, anon, authenticated, service_role" in SQL
    assert "archived_payload_parts" in mirror.NOT_MIRRORED
    assert "primary key (dataset, row_key, column_name, archived_at)" in SQL


def test_the_archive_file_keeps_each_part_byte_for_byte(monkeypatch):
    """PostgREST hands the part over as text (the view casts it); the file
    must hold that text unchanged, so its sha256 is the database's. The
    composite key pages the export and is not exported."""
    moved = '[{"checkpoint": "d1_eve", "engine": {"hit": true, "p": 0.12345678901234567890123, "x": null}}]'
    row = {"day_review_key": '["A", "2026-11-01"]', "city_key": "A", "target_date": "2026-11-01",
           "version": "day_review:v1", "computed_at": "2026-11-02T03:00:00+00:00",
           "calls_sha256": "f" * 64, "calls_moved": moved,
           "calls_moved_sha256": hashlib.sha256(moved.encode()).hexdigest(),
           "afternoon_sha256": "e" * 64, "afternoon_moved": None, "afternoon_moved_sha256": None,
           "models_sha256": "d" * 64, "models_moved": None, "models_moved_sha256": None,
           "surprises_sha256": "c" * 64, "surprises_moved": None, "surprises_moved_sha256": None}
    pages = [[row], []]
    seen = []

    def fake_rest(source, params):
        seen.append((source, params))
        return pages.pop(0)
    monkeypatch.setattr(ao, "rest", fake_rest)
    spec = ao.TABLES["day_review_payloads"]
    blob, n, lo, hi = ao.export_cold(spec, dt.date(2026, 12, 1))
    assert n == 1 and seen[0][0] == "v_prunable_day_review_payloads"
    assert ("order", "day_review_key.asc") in seen[0][1]
    got = list(csv.DictReader(io.StringIO(gzip.decompress(blob).decode())))
    assert "day_review_key" not in got[0]
    assert got[0]["calls_moved"] == moved
    assert hashlib.sha256(got[0]["calls_moved"].encode()).hexdigest() == row["calls_moved_sha256"]
    assert got[0]["afternoon_moved"] == ""
    assert ao.archive_asset_name("day_review_payloads", spec, lo, hi, blob).endswith(
        hashlib.sha256(gzip.decompress(blob)).hexdigest() + ".csv.gz")


def test_the_harness_runs_right_after_the_paper_ledger_one():
    pkg = json.loads((ROOT / "tests" / "database" / "package.json").read_text())["scripts"]["test"]
    chain = pkg.split(" && ")
    assert chain.index("node payload-strips.cjs") > chain.index("node paper-ledger-history.cjs")
