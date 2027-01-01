"""The checkpoint reads that reach past the database's week (scripts/checkpoint_history.py).

The property that matters: once a prune has moved rows out of the database,
the database's rows plus the private mirror's copy are exactly the rows the
database alone returned before the prune - none missing at the boundary, none
twice, the same order and the same values.
"""
import csv
import datetime as dt
import fnmatch
import gzip
import hashlib
import io
import json
from pathlib import Path

import pytest

import archive_observations as a
import checkpoint_history as h

ROOT = Path(__file__).resolve().parents[1]
NOW = dt.datetime(2026, 12, 16, 3, 0, tzinfo=dt.timezone.utc)
COLUMNS = ["checkpoint_id", "city_key", "target_date", "checkpoint", "decided_at",
           "top_band_id", "top_prob", "inputs_ok", "probs", "market"]


def _uuid(n):
    return f"{(n * 2654435761) % (16 ** 8):08x}-0000-4000-8000-{n:012x}"


def _rows():
    """Calls for 40 days before NOW, three cities, two checkpoints, decided from
    0.8 days before to 1 day after the target date's UTC midnight (what the
    mirror holds, 15 Dec)."""
    out, n = [], 0
    for back in range(40, -2, -1):
        day = NOW.date() - dt.timedelta(days=back)
        for city in ("london", "seoul", "nyc"):
            for cp, hours in (("d-1", -19), ("h12", 24)):
                n += 1
                decided = dt.datetime.combine(day, dt.time(), dt.timezone.utc) + dt.timedelta(hours=hours)
                out.append({"checkpoint_id": _uuid(n), "city_key": city, "target_date": day.isoformat(),
                            "checkpoint": cp, "decided_at": decided.isoformat(),
                            "top_band_id": f"b{n % 7}", "top_prob": round(0.1 + (n % 9) / 10, 3),
                            "inputs_ok": n % 5 != 0, "probs": {"b1": 0.25, "b2": 0.75, "n": n},
                            "market": None if n % 4 == 0 else {"b1": 0.5}})
    return out


ALL = _rows()


class FakeDb:
    """PostgREST over a list: the filters the readers send, nothing else."""

    def __init__(self, rows):
        self.rows = list(rows)
        self.calls = []

    def _keep(self, row, params):
        for k, v in params:
            if k in ("select", "order", "limit", "offset"):
                continue
            op, _, arg = v.partition(".")
            x = row[k]
            if not {"eq": x == arg, "gte": x >= arg, "gt": x > arg, "lt": x < arg, "lte": x <= arg,
                    "in": x in arg.strip("()").split(","),
                    "like": fnmatch.fnmatchcase(str(x), arg.replace("%", "*"))}[op]:
                return False
        return True

    def _select(self, rows, params):
        cols = dict(params).get("select", "*").split(",")
        return [{c: r[c] for c in cols} for r in rows]

    def rest(self, table, params):
        self.calls.append(("rest", table))
        p = dict(params)
        assert p["order"] == "target_date.asc" and p["limit"] == "1"
        rows = sorted(self.rows, key=lambda r: r["target_date"])[:1]
        return self._select(rows, params)

    def rest_all(self, table, params, *, order, page_size=500):
        self.calls.append(("rest_all", table, page_size))
        key = order.split(".")[0]
        rows = sorted((r for r in self.rows if self._keep(r, params)), key=lambda r: r[key])
        return self._select(rows, params)

    def prune(self, keep_days):
        """What prune_prediction_checkpoints deletes: every row dated before
        current_date - keep_days, refusing one decided since yesterday (UTC)."""
        cutoff = (NOW.date() - dt.timedelta(days=keep_days)).isoformat()
        young = (NOW.replace(hour=0) - dt.timedelta(days=1)).isoformat()
        doomed = [r for r in self.rows if r["target_date"] < cutoff]
        assert all(r["decided_at"] < young for r in doomed), "the prune would refuse"
        self.rows = [r for r in self.rows if r["target_date"] >= cutoff]


def _mirror(root, rows, table="prediction_checkpoints", through=None):
    """data/mirror as mirror_to_repo writes it: one file per UTC day of
    decided_at, through a midnight, cells written with archive_observations._cell."""
    through = through or NOW.replace(hour=0)
    folder = root / "data" / "mirror" / table
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    day = dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc)
    while day < through:
        nxt = day + dt.timedelta(days=1)
        part = [r for r in rows if day.isoformat() <= r["decided_at"] < nxt.isoformat()]
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        for r in sorted(part, key=lambda r: (r["decided_at"], r[list(rows[0])[0]])):
            w.writerow({k: a._cell(v) for k, v in r.items()})
        blob = gzip.compress(buf.getvalue().encode(), mtime=0)
        name = f"{table}-{day.date()}-to-{nxt.date()}.csv.gz"
        (folder / name).write_bytes(blob)
        files.append({"file": name, "from": day.isoformat(), "to": nxt.isoformat(), "rows": len(part),
                      "sha256": hashlib.sha256(blob).hexdigest()})
        day = nxt
    manifest = root / h.MANIFEST
    state = json.loads(manifest.read_text()) if manifest.exists() else {"tables": {}}
    state["tables"][table] = {"kind": "append", "through": through.isoformat(), "files": files}
    manifest.write_text(json.dumps(state))
    return files


def _no_verify(*_):
    return None


PARAMS = [("select", "checkpoint_id,city_key,target_date,checkpoint,decided_at,top_band_id,probs,top_prob,inputs_ok,market"),
          ("target_date", "gte." + (NOW.date() - dt.timedelta(days=35)).isoformat()),
          ("target_date", "lt." + NOW.date().isoformat())]


@pytest.mark.parametrize("keep_days", [36, 35, 34, 30, 8, 7, 2])
def test_archive_plus_live_is_the_live_read_before_the_prune(tmp_path, keep_days):
    db = FakeDb(ALL)
    before = db.rest_all("prediction_checkpoints", PARAMS, order="checkpoint_id.asc")
    _mirror(tmp_path, ALL)
    db.prune(keep_days)
    got = h.read("prediction_checkpoints", PARAMS, rest_fn=db.rest, rest_all_fn=db.rest_all,
                 order="checkpoint_id.asc", now=NOW, root=tmp_path, commit="c", verify=_no_verify)
    assert got == before
    assert len({r["checkpoint_id"] for r in got}) == len(got)


def test_the_boundary_day_is_read_once(tmp_path):
    """The oldest live date and the day before it: one copy of each call."""
    db = FakeDb(ALL)
    before = db.rest_all("prediction_checkpoints", PARAMS, order="checkpoint_id.asc")
    _mirror(tmp_path, ALL)
    db.prune(7)
    edge = (NOW.date() - dt.timedelta(days=7)).isoformat()
    under = (NOW.date() - dt.timedelta(days=8)).isoformat()
    got = h.read("prediction_checkpoints", PARAMS, rest_fn=db.rest, rest_all_fn=db.rest_all,
                 order="checkpoint_id.asc", now=NOW, root=tmp_path, commit="c", verify=_no_verify)
    for day in (edge, under):
        assert ([r["checkpoint_id"] for r in got if r["target_date"] == day]
                == [r["checkpoint_id"] for r in before if r["target_date"] == day]) and day in {r["target_date"] for r in got}


def test_a_key_the_database_still_holds_is_not_added_twice(tmp_path):
    """A mirrored row whose date the database still has is the database's."""
    db = FakeDb(ALL)
    before = db.rest_all("prediction_checkpoints", PARAMS, order="checkpoint_id.asc")
    _mirror(tmp_path, ALL)
    db.prune(7)
    got = h.read("prediction_checkpoints", PARAMS, rest_fn=db.rest, rest_all_fn=db.rest_all,
                 order="checkpoint_id.asc", now=NOW, root=tmp_path, commit="c", verify=_no_verify)
    assert sorted(r["checkpoint_id"] for r in got) == sorted(r["checkpoint_id"] for r in before)


def test_nothing_pruned_is_the_database_call_unchanged(tmp_path):
    """No mirror is opened and the database call keeps its own page size."""
    db = FakeDb(ALL)
    before = db.rest_all("prediction_checkpoints", PARAMS, order="checkpoint_id.asc")
    db.calls.clear()
    got = h.read("prediction_checkpoints", PARAMS, rest_fn=db.rest, rest_all_fn=db.rest_all,
                 order="checkpoint_id.asc", now=NOW, root=tmp_path / "absent", commit="c")
    assert got == before
    assert [c for c in db.calls if c[0] == "rest_all"] == [("rest_all", "prediction_checkpoints", 500)]


def test_a_filter_and_an_unselected_key(tmp_path):
    """forward_audit's variant read: one variant, no shadow_id selected."""
    rows = [{"shadow_id": r["checkpoint_id"], "city_key": r["city_key"], "target_date": r["target_date"],
             "checkpoint": r["checkpoint"], "decided_at": r["decided_at"], "variant": "wxrd3" if i % 3 else "other",
             "variant_version": "v3", "top_band_id": r["top_band_id"], "probs": r["probs"],
             "served_calibrated": r["inputs_ok"]} for i, r in enumerate(ALL)]
    params = [("select", "city_key,target_date,checkpoint,decided_at,variant_version,top_band_id,probs,served_calibrated"),
              ("variant", "eq.wxrd3"), *PARAMS[1:]]
    db = FakeDb(rows)
    before = db.rest_all("variant_shadow_checkpoints", params + [("select", params[0][1] + ",shadow_id")],
                         order="shadow_id.asc")
    before = [{k: v for k, v in r.items() if k != "shadow_id"} for r in before]
    _mirror(tmp_path, rows, table="variant_shadow_checkpoints")
    db.prune(7)
    got = h.read("variant_shadow_checkpoints", params, rest_fn=db.rest, rest_all_fn=db.rest_all,
                 order="shadow_id.asc", now=NOW, root=tmp_path, commit="c", verify=_no_verify)
    assert got == before and all("shadow_id" not in r for r in got)


def test_a_prune_during_the_read_refuses(tmp_path):
    db = FakeDb(ALL)
    _mirror(tmp_path, ALL)
    db.prune(10)
    inner = db.rest_all

    def racing(*args, **kw):
        out = inner(*args, **kw)
        db.prune(7)
        return out
    with pytest.raises(h.HistoryUnavailable, match="pruned during the read"):
        h.read("prediction_checkpoints", PARAMS, rest_fn=db.rest, rest_all_fn=racing,
               order="checkpoint_id.asc", now=NOW, root=tmp_path, commit="c", verify=_no_verify)


def test_a_stale_mirror_refuses(tmp_path):
    db = FakeDb(ALL)
    _mirror(tmp_path, ALL, through=NOW.replace(hour=0) - dt.timedelta(days=2))
    db.prune(7)
    with pytest.raises(h.HistoryUnavailable, match="stops at"):
        h.read("prediction_checkpoints", PARAMS, rest_fn=db.rest, rest_all_fn=db.rest_all,
               order="checkpoint_id.asc", now=NOW, root=tmp_path, commit="c", verify=_no_verify)


def test_no_mount_refuses_rather_than_return_a_hole(tmp_path, monkeypatch):
    monkeypatch.delenv(h.ROOT_ENV, raising=False)
    db = FakeDb(ALL)
    db.prune(7)
    with pytest.raises(h.HistoryUnavailable, match="no private mirror is mounted"):
        h.read("prediction_checkpoints", PARAMS, rest_fn=db.rest, rest_all_fn=db.rest_all,
               order="checkpoint_id.asc", now=NOW)


def test_the_mount_comes_from_the_environment(tmp_path, monkeypatch):
    db = FakeDb(ALL)
    before = db.rest_all("prediction_checkpoints", PARAMS, order="checkpoint_id.asc")
    _mirror(tmp_path, ALL)
    db.prune(7)
    seen = []
    monkeypatch.setenv(h.ROOT_ENV, str(tmp_path))
    monkeypatch.setenv(h.COMMIT_ENV, "abc123")
    monkeypatch.setattr(h, "_verify", lambda path, root, commit: seen.append((Path(path).name, commit)))
    got = h.read("prediction_checkpoints", PARAMS, rest_fn=db.rest, rest_all_fn=db.rest_all,
                 order="checkpoint_id.asc", now=NOW)
    assert got == before
    assert seen[0] == ("manifest.json", "abc123") and all(c == "abc123" for _, c in seen)


def test_a_changed_file_or_count_refuses(tmp_path):
    db = FakeDb(ALL)
    files = _mirror(tmp_path, ALL)
    db.prune(7)
    target = tmp_path / "data" / "mirror" / "prediction_checkpoints" / files[20]["file"]
    target.write_bytes(gzip.compress(b"checkpoint_id\n", mtime=0))
    with pytest.raises(h.HistoryUnavailable, match="differs from its manifest"):
        h.read("prediction_checkpoints", PARAMS, rest_fn=db.rest, rest_all_fn=db.rest_all,
               order="checkpoint_id.asc", now=NOW, root=tmp_path, commit="c", verify=_no_verify)


def test_a_call_decided_far_from_its_date_refuses(tmp_path):
    rows = [dict(r) for r in ALL]
    rows[100]["decided_at"] = (dt.datetime.fromisoformat(rows[100]["decided_at"]) + dt.timedelta(days=3)).isoformat()
    db = FakeDb(rows)
    _mirror(tmp_path, rows)
    db.prune(7)
    with pytest.raises(h.HistoryUnavailable, match="file margin"):
        h.read("prediction_checkpoints", PARAMS, rest_fn=db.rest, rest_all_fn=db.rest_all,
               order="checkpoint_id.asc", now=NOW, root=tmp_path, commit="c", verify=_no_verify)


def test_unsupported_reads_refuse():
    for params in ([("select", "*"), PARAMS[1]],
                   [PARAMS[0]],
                   [PARAMS[0], PARAMS[1], ("limit", "5")],
                   [PARAMS[0], PARAMS[1], ("top_prob", "gt.0.5")]):
        with pytest.raises(ValueError):
            h.read("prediction_checkpoints", params, rest_fn=None, rest_all_fn=None, order="checkpoint_id.asc")
    with pytest.raises(ValueError):
        h.read("prediction_checkpoints", PARAMS, rest_fn=None, rest_all_fn=None, order="city_key.asc")


def test_typed_cells_are_what_rest_returned():
    assert h.typed("inputs_ok", str(a._cell(True))) is True and h.typed("inputs_ok", str(a._cell(False))) is False
    assert h.typed("probs", a._cell({"b": 0.5})) == {"b": 0.5}
    assert h.typed("top_prob", str(0.30000000000000004)) == 0.30000000000000004
    assert h.typed("market", "") is None and h.typed("city_key", "london") == "london"


def test_the_readers_read_through_it():
    audit = (ROOT / "tools" / "wxpredict" / "forward_audit.py").read_text()
    assert 'calls("prediction_checkpoints"' in audit and 'calls("variant_shadow_checkpoints"' in audit
    assert "checkpoint_history.read('prediction_checkpoints'" in (ROOT / "scripts" / "predictive_validation.py").read_text()


def test_the_window_the_mirror_mount_covers():
    """forward_audit's 35 days and the file margin fit the mounted mirror."""
    assert "HISTORY_DAYS = 35" in (ROOT / "tools" / "wxpredict" / "forward_audit.py").read_text()
    assert h.MIRROR_DAYS >= 35 + h.MARGIN_DAYS + 1


def test_the_mirror_is_not_an_archive_dataset_the_gate_counts():
    """Reading data/mirror keeps both datasets retirable without every job
    that reaches forward_audit mounting them."""
    text = (ROOT / "scripts" / "checkpoint_history.py").read_text()
    assert "data/archive/checkpoint_rows" not in text and "data/archive/variant_shadow" not in text
    import private_retirement as p
    assert p.retirable(["checkpoint_rows"]) == {"checkpoint_rows": None}
    assert p.retirable(["variant_shadow"]) == {"variant_shadow": None}


def test_the_prepare_mounts_the_recent_mirror_files(tmp_path, monkeypatch):
    import private_capture_prepare as prep
    _mirror(tmp_path, ALL)
    monkeypatch.setattr(prep.reader, "verify_file", lambda *a, **k: None)
    first = (NOW - dt.timedelta(days=h.MIRROR_DAYS)).timestamp()
    paths = prep.checkpoint_paths(tmp_path, "c", ["prediction_checkpoints"], first)
    assert paths and all(p.startswith("data/mirror/prediction_checkpoints/") for p in paths)
    # the first file that ends after NOW - MIRROR_DAYS (6 Nov 03:00) is 6-7 Nov
    assert min(paths) == "data/mirror/prediction_checkpoints/prediction_checkpoints-2026-11-06-to-2026-11-07.csv.gz"
    with pytest.raises(ValueError):
        prep.checkpoint_paths(tmp_path, "c", ["decisions"], first)
    with pytest.raises(ValueError):
        prep.prepare(tmp_path, "t", history=("forecasts",), history_only=True,
                     checkpoints=("prediction_checkpoints",))


def test_the_jobs_mount_it():
    intraday = (ROOT / ".github" / "workflows" / "pipeline_intraday.yml").read_text()
    assert "--with-checkpoints prediction_checkpoints" in intraday
    nightly = (ROOT / ".github" / "workflows" / "archive_observations.yml").read_text()
    # The nightly job stopped scoring on 1 Jan, so it has no step that reads
    # the checkpoint days; private_training (below) points at its own clone.
    assert "private_model_runner.py scripts/predictive_validation.py" not in nightly
    assert "private_training.py" in nightly
    assert "'CHECKPOINT'" in (ROOT / "scripts" / "private_candidate.py").read_text()
    assert "AD4_PRIVATE_CHECKPOINT_ROOT" in (ROOT / "scripts" / "private_training.py").read_text()


def test_the_floor_matches_the_job_and_the_migration_is_the_sql_file():
    week = (ROOT / "sql" / "ad4_checkpoint_tables_keep_a_week.sql").read_text()
    assert (ROOT / "supabase" / "migrations" / "20261215120000_checkpoint_tables_keep_a_week.sql").read_text() == week
    for name, fn in (("checkpoint_rows", "prune_prediction_checkpoints"), ("variant_shadow", "prune_variant_shadow")):
        spec = a.TABLES[name]
        assert spec["prune_rpc"] == fn and spec["keep_days"] == spec["min_keep_days"] == 7
        body = week[week.index(f"create or replace function public.{fn}("):]
        body = body[:body.index("end $fn$;")]
        assert f"p_keep_days<{spec['min_keep_days']}" in body and "p_keep_days<36" not in body
    order = (ROOT / "sql" / "INSTALL_ORDER.txt").read_text().split()
    assert order.index("ad4_checkpoint_tables_keep_a_week.sql") > order.index("ad4_checkpoint_archive.sql")
    assert order.index("ad4_checkpoint_tables_keep_a_week.sql") > order.index("ad4_variant_shadow_archive.sql")


def test_only_the_floor_changed():
    """Every guard of the two functions is the one 20261213130000 and
    20261213200000 installed: only the floor, its message and the comments."""
    week = (ROOT / "sql" / "ad4_checkpoint_tables_keep_a_week.sql").read_text()
    old = ((ROOT / "sql" / "ad4_variant_shadow_archive.sql").read_text()
           + (ROOT / "sql" / "ad4_checkpoint_archive.sql").read_text())
    for fn in ("prune_variant_shadow", "prune_prediction_checkpoints"):
        def body(text):
            b = text[text.index(f"create or replace function public.{fn}("):]
            return b[:b.index("end $fn$;")]
        assert (body(old).replace("p_keep_days<36", "p_keep_days<7")
                .replace("at least 36: forward_audit reads 35 days", "at least 7: v_prediction_lineup reads 7 days")
                == body(week)), fn


# --------------------------------------------------------------------------
# s10_shadow_checkpoints (17 Dec): strategy_learn reads every rd1 row
# --------------------------------------------------------------------------

def _s10_rows():
    """S10 calls beside ALL's: rd1 and the rd3 challenger, with the columns
    the mirror carries (an integer hour, nullable quantiles, an inputs object)."""
    out = []
    for i, r in enumerate(ALL):
        out.append({"checkpoint_id": r["checkpoint_id"], "city_key": r["city_key"],
                    "target_date": r["target_date"], "checkpoint": r["checkpoint"],
                    "decided_at": r["decided_at"], "local_decision_time": r["decided_at"][:19],
                    "model_hour": 9 + i % 9,
                    "model_version": "rd1:2026-09-25:f5372ebb05" if i % 3 else "rd3:2026-09-25:555719d4a1",
                    "contract": "s10-contract-v1", "probs": r["probs"], "top_band_id": r["top_band_id"],
                    "top_prob": r["top_prob"], "median_c": None if i % 4 == 0 else 20.5 + i % 7,
                    "q10_c": 18.25, "q90_c": 23.75, "running_max_c": 17.0 + i % 5,
                    "inputs": None if i % 5 == 0 else {"hour": 9 + i % 9, "src": "rd"},
                    "frozen_at": None})
    return out


S10 = _s10_rows()


def _learn_params(as_of):
    """scripts/strategy_learn.py's read, as it sends it."""
    import strategy_learn as sl
    return [("select", "city_key,target_date,checkpoint,probs"), ("target_date", f"gte.{sl.S10_FIRST_DATE}"),
            ("target_date", f"lt.{as_of}"), ("model_version", sl.S10_INCUMBENT)]


@pytest.mark.parametrize("keep_days", [40, 30, 8, 7])
def test_strategy_learns_s10_read_is_the_same_after_the_prune(tmp_path, keep_days):
    """Every rd1 row before as_of, none of rd3's: the database alone before the
    prune, the database plus the mirror after it."""
    import strategy_learn as sl
    rows = S10
    params = _learn_params(NOW.date().isoformat())
    db = FakeDb(rows)
    before = db.rest_all("s10_shadow_checkpoints", params + [("select", params[0][1] + ",checkpoint_id")],
                         order="checkpoint_id.asc")
    before = [{k: v for k, v in r.items() if k != "checkpoint_id"} for r in before]
    assert before and len(before) < len(rows)              # rd3's rows are left out
    _mirror(tmp_path, rows, table="s10_shadow_checkpoints")
    db.prune(keep_days)
    got = h.read("s10_shadow_checkpoints", params, rest_fn=db.rest, rest_all_fn=db.rest_all,
                 order="checkpoint_id.asc", now=NOW, root=tmp_path, commit="c", verify=_no_verify)
    assert got == before
    assert sl.S10_INCUMBENT == "like.rd1:*"


def test_every_s10_column_comes_back_as_rest_returned_it(tmp_path):
    db = FakeDb(S10)
    cols = list(S10[0])
    params = [("select", ",".join(cols)), ("target_date", "gte." + S10[0]["target_date"])]
    before = db.rest_all("s10_shadow_checkpoints", params, order="checkpoint_id.asc")
    _mirror(tmp_path, S10, table="s10_shadow_checkpoints")
    db.prune(7)
    got = h.read("s10_shadow_checkpoints", params, rest_fn=db.rest, rest_all_fn=db.rest_all,
                 order="checkpoint_id.asc", now=NOW, root=tmp_path, commit="c", verify=_no_verify)
    assert got == before
    assert any(isinstance(r["model_hour"], int) for r in got) and any(r["median_c"] is None for r in got)
    assert any(isinstance(r["inputs"], dict) for r in got)


def test_like_is_postgres_like():
    assert h.like("rd1:*").fullmatch("rd1:2026-09-25:f5372ebb05")
    assert not h.like("rd1:*").fullmatch("rd3:2026-09-25:555719d4a1")
    assert not h.like("rd1:*").fullmatch("xrd1:a")
    assert h.like("rd_:%").fullmatch("rd3:x") and not h.like("rd_:%").fullmatch("rd33:x")
    assert not h.like("a.b").fullmatch("axb")                     # a dot is literal
    assert not h.like("RD1:*").fullmatch("rd1:x")                 # case-sensitive, as LIKE
    assert h.parse([("select", "probs"), ("target_date", "gte.2026-10-01"),
                    ("model_version", "like.rd1:*")])[1][1][:2] == ("model_version", "like")
    with pytest.raises(ValueError):
        h.parse([("select", "probs"), ("target_date", "gte.2026-10-01"), ("top_prob", "like.0*")])


def test_strategy_learn_reads_s10_through_it_from_the_first_s10_date():
    """The lower bound is S10's first date: no row in the repository's mirror is
    dated before it, so the read is every row before as_of."""
    import strategy_learn as sl
    src = (ROOT / "scripts" / "strategy_learn.py").read_text()
    assert 'checkpoint_history.read(\n        "s10_shadow_checkpoints"' in src
    assert 'rest_all("s10_shadow_checkpoints"' not in src
    folder = ROOT / "data" / "mirror" / "s10_shadow_checkpoints"
    start = sorted(folder.glob("s10_shadow_checkpoints-start-to-*.csv.gz"))
    assert start, "the mirror's first file of s10_shadow_checkpoints"
    with gzip.open(start[0], "rt", newline="") as fh:
        first = min(r["target_date"] for r in csv.DictReader(fh))
    assert first == sl.S10_FIRST_DATE


def test_the_daily_job_mounts_every_s10_mirror_file(tmp_path, monkeypatch):
    import private_capture_prepare as prep
    assert "s10_shadow_checkpoints" in h.WHOLE_HISTORY and "s10_shadow_checkpoints" in h.SOURCES
    files = _mirror(tmp_path, S10, table="s10_shadow_checkpoints")
    _mirror(tmp_path, ALL)
    monkeypatch.setattr(prep.reader, "verify_file", lambda *a, **k: None)
    first = (NOW - dt.timedelta(days=h.MIRROR_DAYS)).timestamp()
    paths = prep.checkpoint_paths(tmp_path, "c", ["s10_shadow_checkpoints", "prediction_checkpoints"], first)
    s10 = [p for p in paths if p.startswith("data/mirror/s10_shadow_checkpoints/")]
    assert s10 == ["data/mirror/s10_shadow_checkpoints/" + f["file"] for f in files]
    # the recent tables keep their 40 days
    assert min(p for p in paths if "/prediction_checkpoints/" in p).endswith("2026-11-06-to-2026-11-07.csv.gz")
    daily = (ROOT / ".github" / "workflows" / "pipeline_daily.yml").read_text()
    step = daily[daily.index("- name: Prepare verified private station-learning inputs"):]
    step = step[:step.index("- name:", 10)]
    assert "--with-checkpoints s10_shadow_checkpoints" in step and "--github-env" in step
    assert daily.index("Prepare verified private station-learning inputs") < daily.index("scripts/strategy_learn.py")


def test_the_s10_dataset_stays_retirable():
    """strategy_learn reads data/mirror, not data/archive/s10_shadow, so no job
    has to mount the archive dataset before it may retire."""
    import private_retirement as p
    text = (ROOT / "scripts" / "checkpoint_history.py").read_text()
    assert "data/archive/s10_shadow" not in text
    assert p.retirable(["s10_shadow"]) == {"s10_shadow": None}
