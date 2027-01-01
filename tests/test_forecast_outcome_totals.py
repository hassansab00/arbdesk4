"""Forecast outcomes keep 46 days (26 Dec; sql/ad4_forecast_outcome_totals.sql).

fact_forecast_outcome's older rows leave through the verified archive; the
whole-history views read fact_forecast_outcome_compact beside the table (the
PGlite harness tests/database/forecast-outcome-totals.cjs proves each answers
exactly what it answered), and forecast_postprocess, the one job that reads
the rows themselves further back, reads them through
scripts/forecast_outcome_history.py. These tests hold the plumbing, the
reader list and that reader to it."""
import csv
import datetime as dt
import gzip
import io
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import archive_observations as ao  # noqa: E402
import forecast_outcome_history as foh  # noqa: E402
import forecast_postprocess as fp  # noqa: E402
import mirror_to_repo as mirror  # noqa: E402
import private_capture_prepare as prepare  # noqa: E402
import private_retirement as pr  # noqa: E402
import weather_history as wh  # noqa: E402

SQL = (ROOT / "sql" / "ad4_forecast_outcome_totals.sql").read_text()
MIGRATION = ROOT / "supabase" / "migrations" / "20270108170000_forecast_outcomes_packed.sql"
SPEC = ao.TABLES["forecast_outcomes"]


def _code(text):
    return re.sub(r"--[^\n]*", "", text)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv("AD4_PRIVATE_ARCHIVE_READ_ROOT", raising=False)
    foh.reset()
    yield
    foh.reset()


# ---------------------------------------------------------------------------
# the plumbing
# ---------------------------------------------------------------------------
def test_the_migration_is_the_file_and_is_installed_last():
    assert MIGRATION.read_text() == SQL
    order = [l.strip() for l in (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().splitlines()
             if l.strip() and not l.startswith("#")]
    assert order[-1] == "ad4_forecast_outcome_totals.sql"
    for before in ("ad4_18_databank.sql", "ad4_31_predictive.sql", "ad4_35_databank_inventory.sql",
                   "ad4_40_synthesis.sql", "ad4_62_settled_history_ungated.sql",
                   "ad4_87_market_settlement_gaps.sql", "ad4_outcome_health_shared_resolution.sql",
                   "ad4_70_archive_exemption.sql", "ad4_89_page_cache.sql", "ad4_settlement_history.sql"):
        assert order.index(before) < order.index("ad4_forecast_outcome_totals.sql")


def test_the_dataset_keeps_more_than_every_short_reader_reads():
    assert SPEC["table"] == "fact_forecast_outcome"
    assert SPEC["read_from"] == "v_prunable_forecast_outcomes"
    assert SPEC["keep_days"] == SPEC["min_keep_days"] == 46
    assert "p_keep_days<46" in SQL
    assert SPEC["cutoff_col"] == "for_date" and SPEC["cutoff_is_date"] is True
    assert SPEC["mirror_first"] and SPEC["mirrored_by_date"]
    assert mirror.TABLES["fact_forecast_outcome"]["kind"] == "closed"
    assert mirror.TABLES["fact_forecast_outcome"]["date"] == "for_date"
    assert SPEC["content_addressed"] is True
    assert SPEC["reclaim"] is False and SPEC["reclaim_note"]
    assert SPEC["bytes_per_row"] is None
    assert SPEC["pk_joins"] == ["city_key", "for_date", "model", "lead_days"]
    # The convergence views read 45 days, databank 7, the mirror closes at 9.
    for path, head in (("sql/ad4_62_settled_history_ungated.sql", "create view v_forecast_convergence_all"),
                       ("supabase/migrations/20260929180000_the_station_days_and_forecast_leads_outlast_the_keep.sql",
                        "create or replace view public.v_forecast_convergence_all_live"),
                       ("supabase/migrations/20260929180000_the_station_days_and_forecast_leads_outlast_the_keep.sql",
                        "create or replace view public.v_forecast_convergence\n")):
        text = _code((ROOT / path).read_text())
        body = text[text.index(head):]
        body = body[:body.index(";")]
        windows = {int(w) for w in re.findall(r"current_date - (\d+)", body)}
        assert windows == {45}, (path, windows)
    databank = (ROOT / "scripts" / "databank.py").read_text()
    assert 'ap.add_argument("--days", type=int, default=7' in databank
    assert (mirror.TABLES["fact_forecast_outcome"].get("after_days") or mirror.CLOSED_AFTER_DAYS) < 46


def test_the_export_carries_every_column_as_the_api_sends_it():
    view = SQL[SQL.index("create or replace view public.v_prunable_forecast_outcomes"):]
    view = view[:view.index("$view$")]
    for col in SPEC["columns"]:
        assert re.search(rf"f\.{col}\b", view), col
    for col in ("forecast_max_c", "observed_max_c", "error_c", "abs_error_c"):
        assert f"f.{col}::text as {col}" in view
    table = (ROOT / "sql" / "ad4_18_databank.sql").read_text()
    table = table[table.index("create table if not exists fact_forecast_outcome ("):]
    table = table[:table.index(");")]
    cols = re.findall(r"^\s+(\w+)\s+(?:text|date|int|timestamptz|numeric)", table, re.M)
    assert sorted(cols) == sorted(SPEC["columns"])


def test_the_prune_has_every_guard():
    fn = SQL[SQL.index("create or replace function public.prune_forecast_outcomes"):]
    fn = fn[:fn.index("end $fn$;")]
    for guard in ("p_dry_run is null", "p_expected_rows is required", "proprietary_data_manifests",
                  "dataset in ('forecast_outcomes','fact_forecast_outcome')",
                  "set_config('lock_timeout','2s',true)",
                  "lock table public.fact_forecast_outcome in share row exclusive mode",
                  "captured_at>=v_unmirrored", "archive row count mismatch",
                  "perform set_config('arbdesk.archiving','fact_forecast_outcome',true)",
                  "v_gone<>v_doomed or v_kept<>v_doomed", "raise exception"):
        assert guard in fn, guard
    # the compact copy is written before the delete, from the same rows
    assert fn.index("insert into public.fact_forecast_outcome_packs") < fn.index("delete from public.fact_forecast_outcome")
    assert "revoke all on function public.prune_forecast_outcomes(integer,boolean,date,bigint) from public,anon,authenticated" in SQL
    assert "grant execute on function public.prune_forecast_outcomes(integer,boolean,date,bigint) to service_role" in SQL


def test_the_workflow_the_mirror_and_the_mount_know_the_dataset():
    wf = (ROOT / ".github" / "workflows" / "archive_observations.yml").read_text()
    options = re.search(r"options: \[(.*)\]", wf).group(1)
    assert sorted(o.strip(" '") for o in options.split(",")) == sorted(["all"] + list(ao.TABLES))
    assert "fact_forecast_outcome_packs" in mirror.NOT_MIRRORED
    assert prepare.HISTORY["forecast_outcomes"] == "fact_forecast_outcome"
    assert "forecast_outcomes" in prepare.NOT_YET_ARCHIVED
    daily = (ROOT / ".github" / "workflows" / "pipeline_daily.yml").read_text()
    line = next(l for l in daily.splitlines() if "private_capture_prepare.py" in l)
    assert "forecast_outcomes" in line.split("--with-history", 1)[1].split()[0].split(",")


def test_the_jobs_that_read_it_mount_it():
    assert pr.archive_reads()["forecast_outcome_history"] == ({"forecast_outcomes"}, True)
    assert pr.unmounted_readers(dataset="forecast_outcomes") == []
    assert pr.retirable(["forecast_outcomes"]) == {"forecast_outcomes": None}


# ---------------------------------------------------------------------------
# every reader, named
# ---------------------------------------------------------------------------
# Every file that names the table or its verified view, and why it may.
READERS = {
    # the table, its guard, its research capture, its indexes and inventory
    "sql/ad4_00_preflight.sql", "sql/ad4_18_databank.sql", "sql/ad4_44_indexes.sql",
    "sql/ad4_35_databank_inventory.sql", "sql/ad4_39_freshness.sql",
    "supabase/migrations/20260912083705_paper_accounts_and_research_history.sql",
    "supabase/migrations/20260912200000_proprietary_data_safeguards.sql",
    # the whole-history readers this change rebuilds
    "sql/ad4_31_predictive.sql", "sql/ad4_40_synthesis.sql", "sql/ad4_62_settled_history_ungated.sql",
    "sql/ad4_87_market_settlement_gaps.sql", "sql/ad4_outcome_health_shared_resolution.sql",
    "supabase/migrations/20260913100000_phase2a_verified_outcome_truth.sql",
    "supabase/migrations/20261113103335_outcome_health_shared_resolution.sql",
    # the 45-day convergence readers and grants
    "supabase/migrations/20260929180000_the_station_days_and_forecast_leads_outlast_the_keep.sql",
    "sql/ad4_61_verified_outcome_view_access.sql",
    # this change, and the generated owner list
    "sql/ad4_forecast_outcome_totals.sql", "supabase/migrations/20261227160000_forecast_outcome_totals.sql",
    "supabase/migrations/20270108170000_forecast_outcomes_packed.sql",
    "sql/ad4_98_ui_health.sql",
}
SCRIPTS = {
    "scripts/databank.py": "writes it; _already_banked reads the last 7 days",
    "scripts/forecast_postprocess.py": "365 days through forecast_outcome_history",
    "scripts/forecast_outcome_history.py": "this reader",
    "scripts/data_integrity.py": "signs manifests; the prune refuses a signed dataset",
    "scripts/mirror_to_repo.py": "copies it by for_date once 9 days old",
    "tools/model_audit.py": "reads the mirror's files, which keep every row",
    "tools/gen_sql_owner.py": "the generated owner list",
    "web/lib/proprietaryExport.ts": "a manual export by captured_at of the rows the table holds",
    "scripts/archive_observations.py": "the archive's dataset",
    "scripts/private_capture_prepare.py": "the private mount's dataset",
    "web/app/predictive/page.tsx": "a freshness row: v_data_freshness, the table's own newest row",
    "web/app/synthesis/page.tsx": "a freshness row: v_data_freshness, the table's own newest row",
}


def test_no_other_sql_reads_the_table():
    out = set()
    for path in sorted((ROOT / "sql").glob("*.sql")) + sorted((ROOT / "supabase" / "migrations").glob("*.sql")):
        if re.search(r"(?<![\w.])(public\.)?(v_verified_)?fact_forecast_outcome\b", _code(path.read_text())):
            out.add(str(path.relative_to(ROOT)))
    assert out <= READERS, sorted(out - READERS)


def test_no_other_code_reads_the_table():
    out = set()
    for folder in ("scripts", "tools", "web/app", "web/lib", "web/components", "n8n"):
        for path in (ROOT / folder).rglob("*"):
            if path.suffix not in (".py", ".ts", ".tsx", ".json", ".js") or "node_modules" in path.parts:
                continue
            if path.name in ("provenance.ts", "sqlOwner.ts", "mirrorSpecs.json"):
                continue
            text = path.read_text(errors="ignore")
            if re.search(r"[\"'](v_verified_)?fact_forecast_outcome[\"']", text) or \
               re.search(r"\b(from|join)\s+(v_verified_)?fact_forecast_outcome\b", text, re.I):
                out.add(str(path.relative_to(ROOT)))
    assert out <= set(SCRIPTS), sorted(out - set(SCRIPTS))


def test_the_whole_history_readers_are_the_ones_rebuilt():
    listed = re.search(r"foreach v_name in array array\[(.*?)\] loop", SQL, re.S).group(1)
    assert sorted(re.findall(r"'(\w+)'", listed)) == sorted([
        "v_prediction_scorecard_all", "v_prediction_scorecard", "v_synthesis_findings", "v_learning_state",
        "v_databank_coverage", "v_outcome_evidence_health", "v_market_settlement_gaps", "v_synthesis_inventory"])
    harness = (ROOT / "tests" / "database" / "forecast-outcome-totals.cjs").read_text()
    for v in re.findall(r"'(\w+)'", listed):
        assert f"'{v}'" in harness
    package = json.loads((ROOT / "tests" / "database" / "package.json").read_text())
    assert "node forecast-outcome-totals.cjs" in package["scripts"]["test"]


# ---------------------------------------------------------------------------
# the reader: what the view returned, row for row
# ---------------------------------------------------------------------------
COLS = SPEC["columns"]
SELECT = "city_key,for_date,lead_days,model,run_at,forecast_max_c,observed_max_c,obs_source"
ORDER = "city_key.asc,for_date.asc,lead_days.asc,model.asc"


def fact(city, day, model, lead, forecast, observed, source="station_hourly"):
    """A row as Postgres holds it: numbers as their exact text."""
    e = Decimal(forecast) - Decimal(observed)
    return {"city_key": city, "for_date": day, "model": model, "lead_days": lead,
            "run_at": f"{day}T00:00:00+00:00", "forecast_max_c": forecast, "observed_max_c": observed,
            "error_c": str(e), "abs_error_c": str(abs(e)), "obs_source": source, "n_obs": 24,
            "captured_at": f"{day}T05:00:00+00:00"}


def api(row):
    """The row as PostgREST sends it: numbers as JSON numbers."""
    return {k: (json.loads(v) if k in ("forecast_max_c", "observed_max_c", "error_c", "abs_error_c") else v)
            for k, v in row.items()}


class DB:
    """v_verified_fact_forecast_outcome over `rows` joined to `truth` as the
    view joins (exact decimals), the verified outcomes and the prune log."""

    def __init__(self, rows, truth, cuts):
        self.rows, self.truth, self.cuts, self.calls = rows, truth, list(cuts), []

    def rest_all(self, name, params, order=None, page_size=None):
        self.calls.append((name, list(params), order, page_size))
        if name == "ingest_log":
            cut = self.cuts.pop(0) if len(self.cuts) > 1 else self.cuts[0]
            return [{"finished_at": "x", "detail": cut}] if cut else []
        if name == "v_verified_weather_outcomes":
            p = list(params)
            assert p[0] == ("select", "city_key,for_date,observed_text:observed_max_c::text")
            lo = dict((k + v.split(".")[0], v.split(".", 1)[1]) for k, v in p[1:])
            return [{"city_key": c, "for_date": d, "observed_text": t} for (c, d), t in sorted(self.truth.items())
                    if d < lo["for_datelt"] and ("for_dategte" not in lo or d >= lo["for_dategte"])]
        assert name == "v_verified_fact_forecast_outcome"
        select, filters = foh.parse(params)
        out = []
        for r in self.rows:
            w = self.truth.get((r["city_key"], r["for_date"]))
            if w is None or abs(Decimal(r["observed_max_c"]) - Decimal(w)) > Decimal("0.01"):
                continue
            a = api(r)
            if foh.matches(a, filters):
                out.append(a)
        return [{c: r.get(c) for c in select} for r in wh.sort_rows(out, order)]


def write_archive(root, rows, lo, hi):
    """A file as the archive writes it from v_prunable_forecast_outcomes:
    numbers as Postgres's text, the rest as the API sends them."""
    path = Path(root) / "data" / "archive" / "forecast_outcomes" / f"forecast_outcomes-{lo}-to-{hi}-abc.csv.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS)
    w.writeheader()
    for r in rows:
        w.writerow({c: ao._cell(r.get(c)) for c in COLS})
    path.write_bytes(gzip.compress(buf.getvalue().encode()))
    return str(path.relative_to(root))


def world():
    """Rows either side of a cut on 2026-11-05, with the maxima that decide
    the verification: equal, off by exactly 0.01 (a float says 0.0100000001),
    off by 0.011, a long decimal, no verified outcome, and the fallback source."""
    rows, truth = [], {}
    for city, base in (("nyc", "21.7"), ("chi", "22.2222222222222222")):
        for i, day in enumerate(["2026-10-01", "2026-10-15", "2026-11-01", "2026-11-04", "2026-11-05", "2026-11-20"]):
            for model in ("gfs", "ecmwf"):
                for lead in (0, 1, 8):
                    rows.append(fact(city, day, model, lead, str(Decimal(base) + Decimal(lead) / 10), base,
                                     source="v_city_daily_max" if (i, model) == (1, "gfs") else "station_hourly"))
            off = ["0", "0.01", "0.011", "0", None, "-0.01"][i]
            if off is not None:
                truth[(city, day)] = str(Decimal(base) + Decimal(off))
    return rows, truth


PARAMS = [
    [("select", SELECT), ("observed_max_c", "not.is.null"), ("forecast_max_c", "not.is.null"),
     ("for_date", "gte.2026-09-01"), ("lead_days", "gte.0"), ("lead_days", "lte.7"),
     ("obs_source", "neq.v_city_daily_max"), ("obs_source", "not.is.null")],
    [("select", SELECT), ("observed_max_c", "not.is.null"), ("forecast_max_c", "not.is.null"),
     ("for_date", "gte.2026-10-10"), ("lead_days", "gte.0"), ("lead_days", "lte.7")],
    [("select", "city_key,forecast_max_c"), ("for_date", "gte.2026-01-01")],
]


@pytest.mark.parametrize("params", PARAMS)
def test_the_read_after_the_prune_is_the_read_before_it(tmp_path, params):
    rows, truth = world()
    before = DB(rows, truth, [None]).rest_all("v_verified_fact_forecast_outcome", params, order=ORDER, page_size=1000)
    assert before
    old = [r for r in rows if r["for_date"] < "2026-11-05"]
    f = write_archive(tmp_path, old, "2026-10-01", "2026-11-04")
    db = DB([r for r in rows if r["for_date"] >= "2026-11-05"], truth,
            [{"archived_through": "2026-11-05", "file": f}])
    after = foh.read("v_verified_fact_forecast_outcome", params, rest_all_fn=db.rest_all, order=ORDER,
                     page_size=1000, root=str(tmp_path))
    assert after == before
    assert foh.stats["from_archive"] > 0


def test_the_verification_is_exact_where_a_float_is_not():
    """21.71 - 21.7 is 0.01 as a decimal and 0.010000000000001563 as floats."""
    assert abs(21.71 - 21.7) > 0.01
    assert foh.confirmed({"city_key": "nyc", "for_date": "2026-10-15", "observed_max_c": "21.7"},
                         {("nyc", "2026-10-15"): "21.71"})
    assert not foh.confirmed({"city_key": "nyc", "for_date": "2026-10-15", "observed_max_c": "21.7"},
                             {("nyc", "2026-10-15"): "21.711"})
    assert not foh.confirmed({"city_key": "nyc", "for_date": "2026-10-15", "observed_max_c": "21.7"}, {})


def test_never_pruned_is_the_database_call_unchanged(tmp_path):
    rows, truth = world()
    db = DB(rows, truth, [None])
    out = foh.read("v_verified_fact_forecast_outcome", PARAMS[0], rest_all_fn=db.rest_all, order=ORDER,
                   page_size=1000, root=str(tmp_path))
    assert [c[0] for c in db.calls] == ["ingest_log", "v_verified_fact_forecast_outcome", "ingest_log"]
    assert db.calls[1] == ("v_verified_fact_forecast_outcome", PARAMS[0], ORDER, 1000)
    assert out


def test_a_first_prune_during_a_database_only_read_refuses(tmp_path):
    rows, truth = world()
    db = DB(rows, truth, [None, {"archived_through": "2026-11-05", "file": "nowhere.csv.gz"}])
    with pytest.raises(wh.StaleCheckout):
        foh.read("v_verified_fact_forecast_outcome", PARAMS[0], rest_all_fn=db.rest_all, order=ORDER,
                 root=str(tmp_path))


def test_a_cut_that_overtakes_the_asked_days_during_the_read_refuses(tmp_path):
    db = DB([], {}, [{"archived_through": "2026-11-05", "file": "a.csv.gz"},
                     {"archived_through": "2026-11-07", "file": "b.csv.gz"}])
    with pytest.raises(wh.StaleCheckout):
        foh.read("v_verified_fact_forecast_outcome", [("select", SELECT), ("for_date", "gte.2026-11-06")],
                 rest_all_fn=db.rest_all, order=ORDER, root=str(tmp_path))


def test_a_cut_that_moves_but_stays_below_the_asked_days_is_fine(tmp_path):
    db = DB([], {}, [{"archived_through": "2026-11-05", "file": "a.csv.gz"},
                     {"archived_through": "2026-11-06", "file": "b.csv.gz"}])
    assert foh.read("v_verified_fact_forecast_outcome", [("select", SELECT), ("for_date", "gte.2026-11-08")],
                    rest_all_fn=db.rest_all, order=ORDER, root=str(tmp_path)) == []


def test_a_read_from_on_or_after_the_cut_is_the_database_call_unchanged(tmp_path):
    db = DB([], {}, [{"archived_through": "2026-11-05", "file": "nowhere.csv.gz"}])
    params = [("select", SELECT), ("for_date", "gte.2026-11-05")]
    assert foh.read("v_verified_fact_forecast_outcome", params, rest_all_fn=db.rest_all, order=ORDER,
                    root=str(tmp_path)) == []
    assert db.calls[1] == ("v_verified_fact_forecast_outcome", params, ORDER, 1000)


def test_a_cut_whose_file_is_not_checked_out_refuses(tmp_path):
    db = DB([], {}, [{"archived_through": "2026-11-05",
                      "file": "data/archive/forecast_outcomes/x-2026-10-01-to-2026-11-04.csv.gz"}])
    with pytest.raises(wh.StaleCheckout):
        foh.read("v_verified_fact_forecast_outcome", PARAMS[0], rest_all_fn=db.rest_all, order=ORDER,
                 root=str(tmp_path))


def test_a_prune_during_the_read_refuses(tmp_path):
    f = write_archive(tmp_path, [], "2026-10-01", "2026-10-01")
    g = write_archive(tmp_path, [], "2026-10-02", "2026-10-02")
    db = DB([], {}, [{"archived_through": "2026-11-05", "file": f}, {"archived_through": "2026-11-06", "file": g}])
    with pytest.raises(wh.StaleCheckout):
        foh.read("v_verified_fact_forecast_outcome", PARAMS[0], rest_all_fn=db.rest_all, order=ORDER,
                 root=str(tmp_path))


def test_a_key_the_database_still_holds_is_not_added_twice(tmp_path):
    rows, truth = world()
    old = [r for r in rows if r["for_date"] < "2026-11-05"]
    f = write_archive(tmp_path, old, "2026-10-01", "2026-11-04")
    db = DB(rows, truth, [{"archived_through": "2026-11-05", "file": f}])     # stranded: still live
    before = DB(rows, truth, [None]).rest_all("v_verified_fact_forecast_outcome", PARAMS[1], order=ORDER)
    assert foh.read("v_verified_fact_forecast_outcome", PARAMS[1], rest_all_fn=db.rest_all, order=ORDER,
                    root=str(tmp_path)) == before


@pytest.mark.parametrize("params", [
    [("select", "*")],
    [("select", "city_key"), ("n_obs", "eq.24")],
    [("select", "city_key"), ("order", "for_date.desc")],
    [("select", "city_key"), ("limit", "5")],
    [("select", "city_key"), ("observed_max_c", "gt.20")],
])
def test_a_read_it_cannot_answer_whole_refuses(tmp_path, params):
    db = DB([], {}, [None])
    with pytest.raises(ValueError):
        foh.read("v_verified_fact_forecast_outcome", params, rest_all_fn=db.rest_all, order=ORDER, root=str(tmp_path))


def test_the_fitter_gets_the_same_evidence_after_the_prune(tmp_path, monkeypatch):
    """forecast_postprocess.load_evidence, end to end, before and after."""
    import common
    rows, truth = world()
    today = dt.date(2026, 11, 21)

    class FakeDate(dt.date):
        @classmethod
        def today(cls):
            return today
    monkeypatch.setattr(fp.dt, "date", FakeDate)

    def venue(db):
        def read(name, params, **kw):
            if name == "v_venue_truth":
                return [{"city_key": c, "for_date": d, "label_c": json.loads(t), "source": "venue_reading"}
                        for (c, d), t in sorted(truth.items())]
            return db.rest_all(name, params, **kw)
        return read

    monkeypatch.setattr(common, "rest_all", venue(DB(rows, truth, [None])))
    counts_before = {}
    before = fp.load_evidence(lookback_days=365, eligibility=counts_before)
    old = [r for r in rows if r["for_date"] < "2026-11-05"]
    f = write_archive(tmp_path, old, "2026-10-01", "2026-11-04")
    monkeypatch.setattr(foh, "ROOT", str(tmp_path))
    monkeypatch.setattr(common, "rest_all", venue(DB([r for r in rows if r["for_date"] >= "2026-11-05"], truth,
                                                     [{"archived_through": "2026-11-05", "file": f}])))
    counts_after = {}
    after = fp.load_evidence(lookback_days=365, eligibility=counts_after)
    assert before and after == before and counts_after == counts_before
    assert foh.stats["from_archive"] > 0
