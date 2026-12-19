"""The call record's ladders and books to the archive (23 Dec): the readers of
every call's ladder see every call after the archive moves banked calls out
of checkpoint_call_record.

scripts/call_record_history.py answers the read the reader made before, from
the database's rows plus the archive's files; these tests hold it to that.
The database side (the summary, the saved quote, the views, the prune's
guards) is tests/database/call-record-history.cjs."""
import csv
import gzip
import io
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import archive_observations as ao  # noqa: E402
import call_record_history as crh  # noqa: E402
import private_retirement as pr  # noqa: E402
import weather_history as wh  # noqa: E402

COLS = ao.TABLES["call_record"]["columns"]
SELECT = "checkpoint_id,city_key,target_date,checkpoint,probs,market"
ORDER = "checkpoint_id.asc"
B1, B2 = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv("AD4_PRIVATE_ARCHIVE_READ_ROOT", raising=False)
    crh.reset()
    yield
    crh.reset()


def call(n, day, **kw):
    row = {"checkpoint_id": f"0000000{n}-0000-0000-0000-000000000000", "city_key": "nyc", "target_date": day,
           "checkpoint": "noon", "decided_at": f"{day}T16:00:00+00:00", "local_decision_time": f"{day}T12:00:00",
           "engine_version": "rd1", "top_band_id": B2, "top_prob": 0.55, "centre_c": 21.6, "sigma_c": 1.2,
           "running_max_c": None, "probs": {B1: 0.45, B2: 0.55},
           "market": {B1: {"bid": 0.4, "ask": 0.44}, B2: {"bid": 0.5, "ask": 0.58, "last": 0.55}},
           "inputs_ok": True, "priced_from": "city-blend-width:2026-12-01:abc"}
    row.update(kw)
    return row


def write_archive(root, rows, lo, hi):
    """A file as archive_observations writes it: every cell through _cell."""
    path = Path(root) / "data" / "archive" / "call_record" / f"call_record-{lo}-to-{hi}.csv.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS)
    w.writeheader()
    for r in rows:
        w.writerow({c: ao._cell(r.get(c)) for c in COLS})
    path.write_bytes(gzip.compress(buf.getvalue().encode()))
    return str(path.relative_to(root))


class DB:
    """The database's side: the table's rows and the prune log, filtered as
    PostgREST would for the filters the readers use."""

    def __init__(self, rows, cuts):
        self.rows, self.cuts, self.calls = rows, list(cuts), []

    def rest(self, path, params):
        assert path == "ingest_log"
        assert dict(params)["job"] == "eq.archive_call_record"
        cut = self.cuts.pop(0) if len(self.cuts) > 1 else self.cuts[0]
        return [{"finished_at": "x", "detail": cut}] if cut else []

    def rest_all(self, name, params, order=None, page_size=None):
        self.calls.append((name, list(params.items()) if isinstance(params, dict) else list(params),
                           order, page_size))
        select, filters = crh.parse(list(params.items()) if isinstance(params, dict) else params)
        out = [r for r in self.rows if crh.matches(r, filters)]
        return [{c: r.get(c) for c in select} for r in wh.sort_rows(out, order)]


def read(db, root, params=None):
    return crh.read("checkpoint_call_record", params or {"select": SELECT, "target_date": "lt.2026-12-23"},
                    rest_fn=db.rest, rest_all_fn=db.rest_all, order=ORDER, page_size=1000, root=str(root))


def test_never_pruned_is_the_database_call_unchanged(tmp_path):
    rows = [call(1, "2026-12-20")]
    db = DB(rows, [None])
    params = {"select": SELECT, "target_date": "lt.2026-12-23"}
    out = read(db, tmp_path, params)
    assert db.calls == [("checkpoint_call_record", list(params.items()), ORDER, 1000)]
    assert out == [{c: rows[0][c] for c in SELECT.split(",")}]


def test_a_read_from_on_or_after_the_cut_is_the_database_call_unchanged(tmp_path):
    db = DB([], [{"archived_through": "2026-12-16", "file": "nowhere.csv.gz"}])
    params = [("select", SELECT), ("target_date", "gte.2026-12-16")]
    assert read(db, tmp_path, params) == []
    assert db.calls == [("checkpoint_call_record", params, ORDER, 1000)]


def test_the_archived_calls_come_back_as_the_database_returned_them(tmp_path):
    old = [call(1, "2026-11-01"), call(2, "2026-11-02", inputs_ok=False, centre_c=None, market=None,
                                       priced_from=None, running_max_c=19.5)]
    new = [call(3, "2026-12-20")]
    f = write_archive(tmp_path, old, "2026-11-01", "2026-11-02")
    db = DB(new, [{"archived_through": "2026-12-16", "file": f}])
    full = crh.read("checkpoint_call_record", [("select", ",".join(COLS))], rest_fn=db.rest,
                    rest_all_fn=db.rest_all, order=ORDER, root=str(tmp_path))
    assert full == wh.sort_rows([dict(r) for r in old + new], ORDER)
    assert crh.stats["from_archive"] == 2


def test_a_call_dated_before_the_cut_that_the_database_still_holds_is_read_once(tmp_path):
    """A prune does not take whole dates: a call waits until it is banked and
    its full row has left prediction_checkpoints. So the database still holds
    some calls dated before the cut, and the archive holds the others."""
    pruned, waiting = call(1, "2026-11-01"), call(2, "2026-11-01", checkpoint="morning")
    f = write_archive(tmp_path, [pruned], "2026-11-01", "2026-11-01")
    db = DB([waiting], [{"archived_through": "2026-12-16", "file": f}])
    out = read(db, tmp_path)
    assert [r["checkpoint_id"] for r in out] == sorted([pruned["checkpoint_id"], waiting["checkpoint_id"]])
    # And a call in both (the archive's copy and the database's) comes back once,
    # as the database has it.
    crh.reset()
    db = DB([dict(pruned, top_prob=0.99)], [{"archived_through": "2026-12-16", "file": f}])
    out = read(db, tmp_path, [("select", "checkpoint_id"), ("target_date", "lt.2026-12-23")])
    assert out == [{"checkpoint_id": pruned["checkpoint_id"]}]


def test_every_archive_file_is_read_whatever_its_dates(tmp_path):
    """A call banked late is archived on a later night inside a date range an
    earlier file already covers (the archive names such files by content)."""
    a = write_archive(tmp_path, [call(1, "2026-11-01")], "2026-11-01", "2026-11-01")
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS)
    w.writeheader()
    w.writerow({c: ao._cell(call(2, "2026-11-01", city_key="chi").get(c)) for c in COLS})
    blob = gzip.compress(buf.getvalue().encode())
    # The name archive_observations gives it.
    name = ao.archive_asset_name("call_record", ao.TABLES["call_record"], "2026-11-01", "2026-11-03", blob)
    assert re.fullmatch(r"call_record-2026-11-01-to-2026-11-03-[0-9a-f]{64}\.csv\.gz", name)
    (Path(tmp_path) / "data" / "archive" / "call_record" / name).write_bytes(blob)
    db = DB([], [{"archived_through": "2026-12-16", "file": a}])
    assert {r["city_key"] for r in read(db, tmp_path)} == {"nyc", "chi"}
    assert ao.TABLES["call_record"]["content_addressed"] is True


def test_the_database_read_carries_the_key_when_the_select_leaves_it_out(tmp_path):
    f = write_archive(tmp_path, [], "2026-11-01", "2026-11-01")
    db = DB([call(1, "2026-12-20")], [{"archived_through": "2026-12-16", "file": f}])
    out = read(db, tmp_path, [("select", "city_key,probs"), ("target_date", "lt.2026-12-23")])
    assert out == [{"city_key": "nyc", "probs": {B1: 0.45, B2: 0.55}}]
    sent = dict(db.calls[0][1])["select"].split(",")
    assert "checkpoint_id" in sent


def test_a_cut_whose_file_is_not_checked_out_refuses(tmp_path):
    db = DB([], [{"archived_through": "2026-12-16",
                  "file": "data/archive/call_record/call_record-2026-11-01-to-2026-11-01.csv.gz"}])
    with pytest.raises(wh.StaleCheckout):
        read(db, tmp_path)
    assert db.calls == []


def test_a_prune_during_the_read_refuses(tmp_path):
    f = write_archive(tmp_path, [], "2026-11-01", "2026-11-01")
    g = write_archive(tmp_path, [], "2026-11-02", "2026-11-02")
    db = DB([], [{"archived_through": "2026-12-16", "file": f}, {"archived_through": "2026-12-17", "file": g}])
    with pytest.raises(wh.StaleCheckout):
        read(db, tmp_path)


def test_the_filters_hold_for_the_archived_calls(tmp_path):
    old = [call(1, "2026-11-10"), call(2, "2026-11-20"), call(3, "2026-11-30"),
           call(4, "2026-11-20", city_key="chi")]
    f = write_archive(tmp_path, old, "2026-11-10", "2026-11-30")
    db = DB([], [{"archived_through": "2026-12-16", "file": f}])
    out = read(db, tmp_path, [("select", "city_key,target_date"), ("target_date", "gte.2026-11-20"),
                              ("target_date", "lt.2026-11-30"), ("city_key", "in.(nyc,la)")])
    assert out == [{"city_key": "nyc", "target_date": "2026-11-20"}]


@pytest.mark.parametrize("params", [
    [("select", "*")],
    [("select", "city_key"), ("engine_version", "eq.rd1")],
    [("select", "city_key"), ("order", "target_date.desc")],
    [("select", "city_key"), ("limit", "5")],
])
def test_a_read_it_cannot_answer_whole_refuses(tmp_path, params):
    db = DB([], [None])
    with pytest.raises(ValueError):
        read(db, tmp_path, params)


def test_only_the_call_record_is_answered(tmp_path):
    with pytest.raises(KeyError):
        crh.read("prediction_checkpoints", [("select", "checkpoint_id")], rest_all_fn=lambda *a, **k: [],
                 order=ORDER)


def test_strategy_learn_reads_every_ladder_through_it(monkeypatch):
    """strategy_learn makes the read it made before, through call_record_history."""
    import types
    import strategy_learn as sl
    seen = []

    def fake_read(name, params, **kw):
        seen.append((name, dict(params), kw["order"], kw.get("rest_fn"), kw["rest_all_fn"]))
        return []
    m = types.ModuleType("common")
    m.rest = lambda *a, **k: []
    m.rest_all = lambda *a, **k: []
    m.upsert = lambda *a, **k: 0
    m.log_run = lambda *a, **k: None
    monkeypatch.setitem(sys.modules, "common", m)
    monkeypatch.setattr(crh, "read", fake_read)
    monkeypatch.setattr(sl, "cluster_inputs", lambda rest_all: ([], {}, []))
    try:
        sl.main(["--as-of", "2026-12-23", "--dry-run"])
    except Exception:
        pass  # what it does with no rows is not this test's
    assert seen and seen[0][0] == "checkpoint_call_record"
    assert seen[0][1] == {"select": SELECT, "target_date": "lt.2026-12-23"} and seen[0][2] == ORDER
    assert seen[0][3] is m.rest and seen[0][4] is m.rest_all


def test_the_jobs_that_read_it_mount_it_and_the_tick_does_not_reach_it():
    """A prune waits until every job that reads the dataset mounts it
    (private_retirement). The tick imports belief, so belief must not reach
    this reader: its report moved to tools/belief_report.py."""
    assert pr.archive_reads()["call_record_history"] == ({"call_record"}, True)
    reach = pr.archive_readers()
    for module in ("belief", "decision_engine", "tick", "market_anchor"):
        assert "call_record_history" not in reach.get(module, set()), module
    assert "call_record_history" in reach["strategy_learn"]
    assert "call_record_history" in reach["belief_report"]
    assert pr.retirable(["call_record"]) == {"call_record": None}
    daily = (ROOT / ".github" / "workflows" / "pipeline_daily.yml").read_text()
    line = next(l for l in daily.splitlines() if "private_capture_prepare.py" in l)
    mounted = line.split("--with-history", 1)[1].split()[0].split(",")
    assert "call_record" in mounted
    import private_capture_prepare as prep
    assert prep.HISTORY["call_record"] == "checkpoint_call_record" and "call_record" in prep.NOT_YET_ARCHIVED


def test_the_export_carries_every_column_of_the_record():
    sql = (ROOT / "sql" / "ad4_call_record_history.sql").read_text()
    spec = ao.TABLES["call_record"]
    body = sql[sql.index("create or replace view public.v_prunable_call_record"):]
    body = body[:body.index("from public.checkpoint_call_record r")]
    record = (ROOT / "sql" / "ad4_checkpoint_call_record.sql").read_text()
    table = record[record.index("create table if not exists public.checkpoint_call_record"):]
    table = table[:table.index(");")]
    cols = re.findall(r"^\s+(\w+)\s+(?:uuid|text|date|timestamptz|timestamp|numeric|jsonb|boolean)", table, re.M)
    assert cols == spec["columns"]
    for col in spec["columns"]:
        assert f"r.{col}" in body, col
    assert spec["read_from"] == "v_prunable_call_record" and spec["mirror_first"]
    assert spec["table"] == "checkpoint_call_record" and spec["prune_rpc"] == "prune_call_record"
    import mirror_to_repo as mirror
    assert mirror.TABLES["checkpoint_call_record"] == {"kind": "append", "time": "decided_at",
                                                       "pk": ["checkpoint_id"]}
    assert "checkpoint_call_record" not in mirror.NOT_MIRRORED
    assert {"checkpoint_call_summary", "checkpoint_call_market_top"} <= set(mirror.NOT_MIRRORED)


def test_the_floor_and_the_mirror_guard_are_the_spec_s():
    sql = (ROOT / "sql" / "ad4_call_record_history.sql").read_text()
    spec = ao.TABLES["call_record"]
    assert spec["keep_days"] == spec["min_keep_days"] == 7
    assert "p_keep_days<7 then" in sql
    assert "decided_at >= v_unmirrored" in sql
    assert "set_config('arbdesk.archiving','checkpoint_call_record',true)" in sql
    assert sql.count("set_config('arbdesk.archiving',") == 2, "claimed around the delete and given back"


def test_the_migration_is_the_sql_file_and_installs_after_what_it_rebuilds():
    a = (ROOT / "sql" / "ad4_call_record_history.sql").read_bytes()
    b = (ROOT / "supabase" / "migrations" / "20261223100000_call_record_history.sql").read_bytes()
    assert a == b
    order = (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().split()
    for before in ("ad4_checkpoint_call_record.sql", "ad4_city_calibration_forward.sql",
                   "ad4_70_archive_exemption.sql", "ad4_forecast_history_2.sql", "ad4_91_database_jobs.sql"):
        assert order.index("ad4_call_record_history.sql") > order.index(before), before


def test_the_reclaim_allow_list_is_the_newest_with_the_record_appended():
    sql = (ROOT / "sql" / "ad4_call_record_history.sql").read_text()
    ours = sql[sql.index("v_allowed constant text[] := array["):]
    ours = re.findall(r"'(\w+)'", ours[:ours.index("];")])
    ad4_66 = (ROOT / "sql" / "ad4_66_reclaim_archived_tables.sql").read_text()
    lists = [re.findall(r"'(\w+)'", block[:block.index("];")])
             for block in ad4_66.split("v_allowed constant text[] := array[")[1:]]
    prev = (ROOT / "sql" / "ad4_forecast_history_2.sql").read_text()
    prev = prev[prev.index("v_allowed constant text[] := array["):]
    prev = re.findall(r"'(\w+)'", prev[:prev.index("];")])
    assert ours == prev + ["checkpoint_call_record"]
    assert lists and all(lst[:len(ours)] == ours for lst in lists)
