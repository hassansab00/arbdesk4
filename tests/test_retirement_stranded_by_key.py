"""A stranded archive file whose prune set moved is settled by primary key.

14 Dec: the books prune deleted book_snapshots rows the ladders file held, and
the edges prune freed band_probabilities rows. Both prunes refused, and every
night after, the stranded check refused again. These pin the prune order that
stops it recurring and the key check that finishes the two stranded files.
"""
import csv
import gzip
import io
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import archive_observations as ao  # noqa: E402
import weather_history as wh  # noqa: E402
import private_retirement as pr  # noqa: E402

SPEC = {"table": "band_probabilities", "read_from": "v_prunable_band_probabilities",
        "pk": "prob_id", "cutoff_col": "resolution_date", "cutoff_is_date": True,
        "prune_rpc": "prune_band_probabilities", "tag": "probabilities-archive",
        "columns": ["prob_id", "raw_prob", "resolution_date"],
        "pk_is_exported_because": "edges.prob_id cites it"}


def _blob(rows):
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=SPEC["columns"])
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return gzip.compress(out.getvalue().encode())


def _rows(ids, day="2026-11-16"):
    return [{"prob_id": str(i), "raw_prob": "0.5", "resolution_date": day} for i in ids]


def _setup(tmp_path, monkeypatch, file_ids, live_ids):
    monkeypatch.setenv("AD4_PRIVATE_ARCHIVE_ROOT", str(tmp_path))
    rel = os.path.join(ao.REPO_ARCHIVE, "probabilities", "probabilities-2026-11-16-to-2026-11-17.csv.gz")
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / rel).write_bytes(_blob(_rows(file_ids)))
    live = _rows(live_ids)
    monkeypatch.setattr(ao, "export_cold", lambda spec, cutoff: (_blob(live), len(live),
                                                                 "2026-11-16", "2026-11-16"))
    last = {"asset": "probabilities-2026-11-16-to-2026-11-17.csv.gz",
            "archived_through": "2026-12-11", "archived_at": "2026-12-14T03:00:00+00:00"}
    return rel, last


def test_prunes_that_move_another_set_run_after_it():
    order = pr.prune_order(sorted(ao.TABLES))
    assert order.index("ladders") < order.index("books")
    assert order.index("books") < order.index("edges")
    assert order.index("probabilities") < order.index("edges")
    assert sorted(order) == sorted(ao.TABLES)


def test_every_live_row_in_the_file_prunes_the_live_rows(tmp_path, monkeypatch):
    rel, last = _setup(tmp_path, monkeypatch, range(10), range(4))
    assert ao.resume_stranded_by_key(SPEC, "probabilities", last, rel, 10, 4, "2026-12-11", 3) == 0
    entry = ao.load_pending()["probabilities"]
    assert (entry["file"], entry["rows"], entry["prune_rows"]) == (rel, 10, 4)
    assert "also" not in entry


def test_every_file_row_still_live_exports_only_the_rest(tmp_path, monkeypatch):
    monkeypatch.setattr(ao, "MANIFEST", "index.json", raising=False)
    rel, last = _setup(tmp_path, monkeypatch, range(3), range(10))
    assert ao.resume_stranded_by_key(SPEC, "probabilities", last, rel, 3, 10, "2026-12-11", 3) == 0
    entry = ao.load_pending()["probabilities"]
    assert entry["prune_rows"] == 10 and entry["rows"] == 7
    assert os.path.basename(entry["file"]).startswith("probabilities-rest-2026-11-16-to-")
    assert entry["also"] == [{"file": rel, "rows": 3}]
    with open(tmp_path / entry["file"], "rb") as fh:
        rest = ao._keys_in(fh.read(), "prob_id")
    assert rest == {str(i) for i in range(3, 10)}


def test_sets_that_overlap_only_in_part_still_refuse(tmp_path, monkeypatch):
    rel, last = _setup(tmp_path, monkeypatch, range(5), range(3, 9))
    assert ao.resume_stranded_by_key(SPEC, "probabilities", last, rel, 5, 6, "2026-12-11", 3) is None
    assert "probabilities" not in ao.load_pending()


def test_a_set_that_moves_while_read_refuses(tmp_path, monkeypatch):
    rel, last = _setup(tmp_path, monkeypatch, range(10), range(4))
    assert ao.resume_stranded_by_key(SPEC, "probabilities", last, rel, 10, 5, "2026-12-11", 3) is None


def test_the_prune_takes_both_files_rows_and_no_other_count(tmp_path, monkeypatch):
    monkeypatch.setattr(ao, "MANIFEST", "index.json", raising=False)
    rel, last = _setup(tmp_path, monkeypatch, range(3), range(10))
    ao.resume_stranded_by_key(SPEC, "probabilities", last, rel, 3, 10, "2026-12-11", 3)
    calls, logged = [], []
    monkeypatch.setattr(ao, "is_committed", lambda path: (True, ""))
    monkeypatch.setattr(ao, "log_run", lambda job, status, rows, detail: logged.append((status, rows)))
    monkeypatch.setattr(ao, "request_reclaim", lambda table: {"ok": True})

    def rpc(fn, params=None):
        calls.append(params)
        return {"ok": True, "deleted": params["p_expected_rows"]}
    monkeypatch.setattr(ao, "_rpc", rpc)
    assert ao.prune_one(SPEC, "probabilities", None) == 0
    assert calls[0]["p_expected_rows"] == 10 and calls[0]["p_before"] == "2026-12-11"
    assert logged == [("ok", 10)]


def test_a_missing_earlier_file_prunes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(ao, "MANIFEST", "index.json", raising=False)
    rel, last = _setup(tmp_path, monkeypatch, range(3), range(10))
    ao.resume_stranded_by_key(SPEC, "probabilities", last, rel, 3, 10, "2026-12-11", 3)
    (tmp_path / rel).unlink()
    monkeypatch.setattr(ao, "is_committed", lambda path: (True, ""))
    monkeypatch.setattr(ao, "log_run", lambda *a: None)
    monkeypatch.setattr(ao, "_rpc", lambda fn, params=None: (_ for _ in ()).throw(AssertionError("pruned")))
    assert ao.prune_one(SPEC, "probabilities", None) == 1


def test_the_price_reader_finds_the_remainder(tmp_path, monkeypatch):
    """station_width_score and book_history find archives by the
    -<from>-to-<to>.csv.gz ending; a remainder they miss would be rows lost."""
    monkeypatch.setattr(ao, "MANIFEST", "index.json", raising=False)
    rel, last = _setup(tmp_path, monkeypatch, range(3), range(10))
    ao.resume_stranded_by_key(SPEC, "probabilities", last, rel, 3, 10, "2026-12-11", 3)
    rest = ao.load_pending()["probabilities"]["file"]
    found = [os.path.basename(p) for _f, _t, p in wh.archive_files("probabilities", root=str(tmp_path))]
    assert os.path.basename(rest) in found and os.path.basename(rel) in found


def test_a_retry_after_an_interrupted_prune_publishes_the_same_remainder(tmp_path, monkeypatch):
    monkeypatch.setattr(ao, "MANIFEST", "index.json", raising=False)
    rel, last = _setup(tmp_path, monkeypatch, range(3), range(10))
    assert ao.resume_stranded_by_key(SPEC, "probabilities", last, rel, 3, 10, "2026-12-11", 3) == 0
    first = ao.load_pending()["probabilities"]["file"]
    first_bytes = (tmp_path / first).read_bytes()
    ao.save_pending({})
    assert ao.resume_stranded_by_key(SPEC, "probabilities", last, rel, 3, 10, "2026-12-11", 3) == 0
    assert ao.load_pending()["probabilities"]["file"] == first
    assert (tmp_path / first).read_bytes() == first_bytes


def test_the_original_wins_a_tie_with_its_remainder(tmp_path, monkeypatch):
    monkeypatch.setattr(ao, "MANIFEST", "index.json", raising=False)
    monkeypatch.setenv("AD4_PRIVATE_ARCHIVE_ROOT", str(tmp_path))
    for asset, lo in (("probabilities-rest-2026-11-01-to-2026-11-17.csv.gz", "2026-11-01"),
                      ("probabilities-2026-11-16-to-2026-11-17.csv.gz", "2026-11-16")):
        ao.record_manifest("probabilities", SPEC, asset, 1, 10, lo, "2026-11-17",
                           __import__("datetime").date(2026, 12, 11))
    assert ao.newest_archive("probabilities")["asset"] == "probabilities-2026-11-16-to-2026-11-17.csv.gz"


def test_a_remainder_alone_is_not_settled_by_key(tmp_path, monkeypatch):
    rel, last = _setup(tmp_path, monkeypatch, range(3), range(10))
    last = {**last, "asset": "probabilities-rest-2026-11-16-to-2026-11-17.csv.gz"}
    assert ao.resume_stranded_by_key(SPEC, "probabilities", last, rel, 3, 10, "2026-12-11", 3) is None


# A dataset whose key joins several columns (pk_joins) exports the columns, not
# the joined key. Its stranded file settles by the tuple of those columns, read
# from both sides by the same exporter (Codex on #618: a capacity export whose
# set a later recomputation widened refused every night after).
JOINED = {"table": "derived_capacity", "read_from": "v_prunable_capacity",
          "pk": "capacity_key", "pk_joins": ["city_key", "computed_at", "hour_utc"],
          "cutoff_col": "computed_at", "cutoff_is_date": False,
          "prune_rpc": "prune_capacity", "tag": "capacity-archive",
          "columns": ["city_key", "computed_at", "hour_utc", "usd_full"]}


def _joined_blob(rows):
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=JOINED["columns"])
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return gzip.compress(out.getvalue().encode())


def _joined_rows(hours):
    return [{"city_key": "paris", "computed_at": "2026-12-20 04:36:00+00", "hour_utc": str(h),
             "usd_full": "10"} for h in hours]


def _joined_setup(tmp_path, monkeypatch, file_hours, live_hours):
    monkeypatch.setenv("AD4_PRIVATE_ARCHIVE_ROOT", str(tmp_path))
    rel = os.path.join(ao.REPO_ARCHIVE, "capacity", "capacity-2026-12-20-to-2026-12-20.csv.gz")
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / rel).write_bytes(_joined_blob(_joined_rows(file_hours)))
    live = _joined_rows(live_hours)
    monkeypatch.setattr(ao, "export_cold", lambda spec, cutoff: (_joined_blob(live), len(live),
                                                                 "2026-12-20", "2026-12-20"))
    last = {"asset": "capacity-2026-12-20-to-2026-12-20.csv.gz",
            "archived_through": "2026-12-21T02:36:00+00:00", "archived_at": "2026-12-21T03:00:00+00:00"}
    return rel, last


def test_a_joined_key_settles_when_the_live_set_grew(tmp_path, monkeypatch):
    rel, last = _joined_setup(tmp_path, monkeypatch, [0, 1, 2], [0, 1, 2, 3, 4])
    monkeypatch.setattr(ao, "load_pending", lambda: {})
    saved = {}
    monkeypatch.setattr(ao, "save_pending", lambda p: saved.update(p))
    assert ao.resume_stranded_by_key(JOINED, "capacity", last, rel, 3, 5,
                                     "2026-12-21T02:36:00+00:00", 2) == 0
    assert saved["capacity"]["prune_rows"] == 5


def test_a_joined_key_that_overlaps_only_in_part_still_refuses(tmp_path, monkeypatch):
    rel, last = _joined_setup(tmp_path, monkeypatch, [0, 1, 9], [0, 1, 2])
    assert ao.resume_stranded_by_key(JOINED, "capacity", last, rel, 3, 3,
                                     "2026-12-21T02:36:00+00:00", 2) is None
