"""Forecast history part 2 (22 Dec): the readers of derived_model_forecast and
v_hit_forecasts see every row after the archive moves the older ones out.

scripts/forecast_history.py answers the read the reader made before, from the
database's rows plus the archive's files; these tests hold it to that."""
import csv
import gzip
import io
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import archive_observations as ao  # noqa: E402
import forecast_history as fh  # noqa: E402
import private_retirement as pr  # noqa: E402
import weather_history as wh  # noqa: E402

PRED_COLS = ao.TABLES["model_predictions"]["columns"]
HIT_COLS = ao.TABLES["hit_forecasts"]["columns"]
PRED_SELECT = ("city_key,for_date,run_at,lead_days,predicted_max_c,nws_max_c,"
               "prev_source,model_version,predicted_at")
PRED_ORDER = "city_key.asc,for_date.asc,run_at.asc"
HIT_ORDER = "city_key.asc,for_date.asc,lane.asc,model.asc"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv("AD4_PRIVATE_ARCHIVE_READ_ROOT", raising=False)
    fh.reset()
    yield
    fh.reset()


def pred(city, day, run, **kw):
    row = {"city_key": city, "for_date": day, "run_at": f"{run}T06:00:00+00:00", "lead_days": 1,
           "predicted_max_c": 21.5, "nws_max_c": 22.0, "prev_max_c": 20.0, "prev_source": "obs",
           "contributions": {"nws": 0.5, "bias": None}, "inputs": {"lags": [1, 2]},
           "model_mae_c": 1.25, "persistence_mae_c": 1.5, "beats_persistence": True,
           "predicted_at": f"{run}T06:01:00+00:00", "model_version": "v7"}
    row.update(kw)
    return row


def hit(city, day, lane, model, known, value=18.5):
    return {"city_key": city, "for_date": day, "lane": lane, "model": model, "forecast_max_c": value,
            "known_at": f"{known}T22:00:00+00:00", "frozen_at": "2026-12-01T02:00:00+00:00",
            "source_table": "weather_forecasts"}


def write_archive(root, dataset, columns, rows, lo, hi):
    """A file as archive_observations writes it: every cell through _cell."""
    path = Path(root) / "data" / "archive" / dataset / f"{dataset}-{lo}-to-{hi}.csv.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns)
    w.writeheader()
    for r in rows:
        w.writerow({c: ao._cell(r.get(c)) for c in columns})
    path.write_bytes(gzip.compress(buf.getvalue().encode()))
    return str(path.relative_to(root))


class DB:
    """The database's side: the table's rows and the prune log, filtered as
    PostgREST would for the filters the readers use."""

    def __init__(self, rows, cuts):
        self.rows, self.cuts, self.calls = rows, list(cuts), []

    def rest(self, path, params):
        assert path == "ingest_log"
        job = dict(params)["job"][len("eq.archive_"):]
        cut = self.cuts.pop(0) if len(self.cuts) > 1 else self.cuts[0]
        return [{"finished_at": "x", "detail": cut[job]}] if cut.get(job) else []

    def rest_all(self, name, params, order=None, page_size=None):
        self.calls.append((name, list(params), order, page_size))
        select, filters = fh.parse(params)
        out = [r for r in self.rows if fh.matches(r, filters)]
        return [{c: r.get(c) for c in select} for r in wh.sort_rows(out, order)]


def read_preds(db, root, params=None):
    return fh.read("derived_model_forecast", params or [("select", PRED_SELECT)], rest_fn=db.rest,
                   rest_all_fn=db.rest_all, order=PRED_ORDER, page_size=1000, root=str(root))


def test_never_pruned_is_the_database_call_unchanged(tmp_path):
    rows = [pred("nyc", "2026-12-20", "2026-12-19")]
    db = DB(rows, [{}])
    out = read_preds(db, tmp_path)
    assert db.calls == [("derived_model_forecast", [("select", PRED_SELECT)], PRED_ORDER, 1000)]
    assert out == [{c: rows[0][c] for c in PRED_SELECT.split(",")}]


def test_a_read_from_on_or_after_the_cut_is_the_database_call_unchanged(tmp_path):
    db = DB([], [{"model_predictions": {"archived_through": "2026-12-19", "file": "nowhere.csv.gz"}}])
    params = [("select", PRED_SELECT), ("for_date", "gte.2026-12-19")]
    assert read_preds(db, tmp_path, params) == []
    assert db.calls == [("derived_model_forecast", params, PRED_ORDER, 1000)]


def test_the_archived_rows_come_back_as_the_database_returned_them(tmp_path):
    old = [pred("nyc", "2026-12-01", "2026-11-30"), pred("chi", "2026-12-02", "2026-12-01", beats_persistence=False,
                                                         nws_max_c=None, contributions=None)]
    new = [pred("nyc", "2026-12-20", "2026-12-19")]
    f = write_archive(tmp_path, "model_predictions", PRED_COLS, old, "2026-12-01", "2026-12-02")
    db = DB(new, [{"model_predictions": {"archived_through": "2026-12-19", "file": f}}])
    full = fh.read("derived_model_forecast", [("select", ",".join(PRED_COLS))], rest_fn=db.rest,
                   rest_all_fn=db.rest_all, order=PRED_ORDER, root=str(tmp_path))
    want = wh.sort_rows([dict(r) for r in old + new], PRED_ORDER)
    assert full == want
    assert fh.stats["from_archive"] == 2


def test_a_key_the_database_still_holds_is_not_added_twice(tmp_path):
    both = pred("nyc", "2026-12-01", "2026-11-30")
    f = write_archive(tmp_path, "model_predictions", PRED_COLS, [both], "2026-12-01", "2026-12-01")
    db = DB([dict(both, predicted_max_c=30.0)], [{"model_predictions": {"archived_through": "2026-12-02", "file": f}}])
    out = read_preds(db, tmp_path)
    assert len(out) == 1 and out[0]["predicted_max_c"] == 30.0


def test_the_database_read_carries_the_key_when_the_select_leaves_it_out(tmp_path):
    f = write_archive(tmp_path, "model_predictions", PRED_COLS, [], "2026-12-01", "2026-12-01")
    db = DB([pred("nyc", "2026-12-20", "2026-12-19")],
            [{"model_predictions": {"archived_through": "2026-12-02", "file": f}}])
    out = read_preds(db, tmp_path, [("select", "city_key,predicted_max_c")])
    assert out == [{"city_key": "nyc", "predicted_max_c": 21.5}]
    sent = dict(db.calls[0][1])["select"].split(",")
    assert {"city_key", "for_date", "run_at"} <= set(sent)


def test_a_cut_whose_file_is_not_checked_out_refuses(tmp_path):
    db = DB([], [{"model_predictions": {"archived_through": "2026-12-02",
                                         "file": "data/archive/model_predictions/x-2026-12-01-to-2026-12-01.csv.gz"}}])
    with pytest.raises(wh.StaleCheckout):
        read_preds(db, tmp_path)
    assert db.calls == []


def test_a_prune_during_the_read_refuses(tmp_path):
    f = write_archive(tmp_path, "model_predictions", PRED_COLS, [], "2026-12-01", "2026-12-01")
    g = write_archive(tmp_path, "model_predictions", PRED_COLS, [], "2026-12-02", "2026-12-02")
    db = DB([], [{"model_predictions": {"archived_through": "2026-12-02", "file": f}},
                 {"model_predictions": {"archived_through": "2026-12-03", "file": g}}])
    with pytest.raises(wh.StaleCheckout):
        read_preds(db, tmp_path)


def test_the_filters_hold_for_the_archived_rows(tmp_path):
    old = [pred("nyc", d, "2026-11-01") for d in ("2026-11-10", "2026-11-20", "2026-11-30")]
    old.append(pred("chi", "2026-11-20", "2026-11-01"))
    f = write_archive(tmp_path, "model_predictions", PRED_COLS, old, "2026-11-10", "2026-11-30")
    db = DB([], [{"model_predictions": {"archived_through": "2026-12-01", "file": f}}])
    out = read_preds(db, tmp_path, [("select", "city_key,for_date"), ("for_date", "gte.2026-11-20"),
                                    ("for_date", "lt.2026-11-30"), ("city_key", "in.(nyc,la)")])
    assert out == [{"city_key": "nyc", "for_date": "2026-11-20"}]


@pytest.mark.parametrize("params", [
    [("select", "*")],
    [("select", "city_key"), ("model_version", "eq.v7")],
    [("select", "city_key"), ("order", "for_date.desc")],
    [("select", "city_key"), ("limit", "5")],
])
def test_a_read_it_cannot_answer_whole_refuses(tmp_path, params):
    db = DB([], [{}])
    with pytest.raises(ValueError):
        read_preds(db, tmp_path, params)


def test_the_tournament_reads_every_day_of_its_window(tmp_path):
    archived = [hit("nyc", "2026-09-01", "asof", "gfs", "2026-08-31"),
                hit("nyc", "2026-09-01", "research", "gfs", "2026-08-31"),
                hit("chi", "2026-10-15", "asof", "ecmwf", "2026-10-14", value=None)]
    live = [hit("nyc", "2026-12-10", "asof", "gfs", "2026-12-09")]
    f = write_archive(tmp_path, "hit_forecasts", HIT_COLS, archived, "2026-09-01", "2026-10-15")
    db = DB(live, [{"hit_forecasts": {"archived_through": "2026-11-07", "file": f}}])
    params = [("select", "city_key,for_date,lane,model,forecast_max_c"), ("for_date", "gte.2026-08-20")]
    out = fh.read("v_hit_forecasts", params, rest_fn=db.rest, rest_all_fn=db.rest_all,
                  order=HIT_ORDER, page_size=1000, root=str(tmp_path))
    sel = params[0][1].split(",")
    assert out == [{c: r[c] for c in sel} for r in wh.sort_rows(archived + live, HIT_ORDER)]


def test_the_two_jobs_read_through_it(monkeypatch):
    """model_promotion.load and hit_tournament.load make the read they made
    before, through forecast_history, with nothing else changed."""
    import common
    import hit_tournament
    import model_promotion
    seen = []

    def fake_read(name, params, **kw):
        seen.append((name, list(params), kw["order"], kw["page_size"], kw.get("rest_fn"), kw["rest_all_fn"]))
        return []
    monkeypatch.setattr(fh, "read", fake_read)
    monkeypatch.setattr(common, "rest_all", lambda *a, **k: [])
    monkeypatch.setattr(model_promotion, "rest_all", lambda *a, **k: [])
    try:
        model_promotion.load()
    except Exception:
        pass  # what it does with no rows is not this test's
    try:
        hit_tournament.load()
    except Exception:
        pass
    names = [s[0] for s in seen]
    assert names == ["derived_model_forecast", "v_hit_forecasts"]
    assert seen[0][1] == [("select", PRED_SELECT)] and seen[0][2] == PRED_ORDER
    assert seen[1][1][0] == ("select", "city_key,for_date,lane,model,forecast_max_c")
    assert seen[1][1][1][0] == "for_date" and seen[1][2] == HIT_ORDER
    assert all(s[3] == 1000 for s in seen)
    # The promotion gate reads the prune log through its own rest_all too, so
    # a test that stands in for its database stands in for that read as well.
    assert seen[0][4] is None and seen[0][5] is model_promotion.rest_all
    assert (seen[1][4].__module__, seen[1][4].__name__) == ("common", "rest")


def test_the_jobs_that_read_it_mount_it():
    """A prune of either dataset waits until every job that reads it mounts it
    (private_retirement); and this reader names its datasets, so the jobs it
    runs in do not become readers of every other dataset."""
    assert pr.archive_reads()["forecast_history"] == ({"model_predictions", "hit_forecasts"}, True)
    assert pr.retirable(["model_predictions", "hit_forecasts", "s10_shadow", "forecasts"]) == {
        "model_predictions": None, "hit_forecasts": None, "s10_shadow": None, "forecasts": None}
    daily = (ROOT / ".github" / "workflows" / "pipeline_daily.yml").read_text()
    line = next(l for l in daily.splitlines() if "private_capture_prepare.py" in l)
    mounted = line.split("--with-history", 1)[1].split()[0].split(",")
    assert {"model_predictions", "hit_forecasts"} <= set(mounted)


def test_the_export_carries_every_column_the_view_has():
    sql = (ROOT / "sql" / "ad4_forecast_history_2.sql").read_text()
    for name, view in (("model_predictions", "v_prunable_model_predictions"),
                       ("hit_forecasts", "v_prunable_hit_forecasts")):
        spec = ao.TABLES[name]
        body = sql[sql.index(f"create or replace view public.{view}"):]
        body = body[:body.index("$view$")]
        for col in spec["columns"] + [spec["pk"]]:
            assert col in body, (view, col)
        assert spec["read_from"] == view and spec["mirror_first"]


def test_the_migration_is_the_sql_file():
    a = (ROOT / "sql" / "ad4_forecast_history_2.sql").read_bytes()
    b = (ROOT / "supabase" / "migrations" / "20261222100000_forecast_history_2.sql").read_bytes()
    assert a == b
    order = (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().split()
    assert "ad4_forecast_history_2.sql" in order
    assert order.index("ad4_forecast_history_2.sql") > order.index("ad4_s10_shadow_archive.sql")
    assert order.index("ad4_forecast_history_2.sql") > order.index("ad4_89_page_cache.sql")
