"""Call record rows the database no longer holds, read from the archive (23 Dec).

checkpoint_call_record kept every checkpoint call whole, ladder (probs) and
book (market) included. From 23 Dec a banked call whose full row has left
prediction_checkpoints moves out through the verified archive
(sql/ad4_call_record_history.sql; Hassan, 15 Dec: "Supabase keeps recent data
only, full history in the private archive, the platform reads history from
the archive"):

  checkpoint_call_record   7 days by target_date   -> data/archive/call_record

Every column but the ladder and the book stays in checkpoint_call_summary, so
the scoreboard and calibration views need nothing from here. Two readers read
every ladder:

  scripts/strategy_learn.py   every call before tonight, nightly
  tools/belief_report.py      every call before today, by hand

read() answers their read as if nothing had been pruned: the database's
rows, plus the archive's copy of every row the database no longer holds.

  * The cut is the newest prune the archive logged (ingest_log, job
    archive_call_record, `archived_through`; weather_history.prune_boundary).
    No record: nothing was ever pruned, and the read IS the database call.
    A read whose lowest target_date is on or after the cut is the database
    call too, unchanged.
  * Otherwise the cut's own file must be in this checkout, or the read
    refuses (weather_history.StaleCheckout): reading on would leave calls out
    without saying so.
  * The log is asked again after the database read. If a prune ran in
    between, the read refuses rather than return a hole.
  * Every archive file of the dataset is read. A prune does not take whole
    target_dates (a call waits until it is banked and its full row has left
    prediction_checkpoints), so the database still holds some calls dated
    before the cut and the archive holds every one it does not. A call the
    database still holds is never added twice: the key is checkpoint_id.
  * Values come back as the REST API returns them: the archive stored each
    one as archive_observations._cell of what rest() returned (dicts as JSON,
    booleans as True/False, NULL as an empty field). Text columns stay text.

The private mount (private_capture_prepare --with-history call_record) points
weather_history.ROOT at the private archive.
"""
import csv
import datetime as dt
import glob
import gzip
import json
import os

import weather_history as wh
from private_archive_read import verify_file as verify_archive_file

ROOT = wh.ROOT
CALL_RECORD = "call_record"
# Where the dataset's files are, from the archive's root. Spelled out for
# scripts/private_retirement.py, which finds the datasets a module reads by
# the archive paths in its code.
FOLDER = "data/archive/call_record"

SOURCE = "checkpoint_call_record"
KEY = "checkpoint_id"
DATE = "target_date"
TEXT = {"checkpoint_id", "city_key", "target_date", "checkpoint", "decided_at",
        "local_decision_time", "engine_version", "top_band_id", "priced_from"}
BOOLEANS = {"inputs_ok"}
DATE_OPS = ("eq", "gt", "gte", "lt", "lte")

_rows = {}
stats = {"reads": 0, "from_archive": 0, "files_opened": 0}


def typed(column, text):
    """An archive cell back to the value rest() returned before it was written."""
    if text is None or text == "":
        return None
    if column in TEXT:
        return text
    if column in BOOLEANS:
        if text in ("True", "true"):
            return True
        if text in ("False", "false"):
            return False
        raise ValueError(f"call_record_history: {column} holds {text!r}, not a boolean")
    return json.loads(text)


def parse(params):
    """(select, [(col, op, value)]) from a PostgREST parameter list.

    Only what the readers use: target_date compared to a date, and equality
    or membership on city_key or checkpoint. Anything else refuses, so a
    reader that grows a new filter is not answered with rows the filter would
    drop."""
    select, filters = None, []
    for key, value in params:
        if key == "select":
            select = [c.strip() for c in value.split(",")]
            continue
        if key in ("order", "limit", "offset"):
            raise ValueError(f"call_record_history: pass {key} to read(), not as a parameter")
        op, _, arg = value.partition(".")
        if key == DATE and op in DATE_OPS:
            dt.date.fromisoformat(arg)
            filters.append((key, op, arg))
        elif key in ("city_key", "checkpoint") and op == "eq":
            filters.append((key, "eq", arg))
        elif key in ("city_key", "checkpoint") and op == "in":
            filters.append((key, "in", [x.strip().strip('"') for x in arg.strip("()").split(",")]))
        else:
            raise ValueError(f"call_record_history: filter {key}={value} is not supported")
    if not select or "*" in select:
        raise ValueError("call_record_history: name the columns to select")
    return select, filters


def lowest_date(filters):
    """The earliest target_date the read can return, or None when unbounded."""
    lows = []
    for col, op, value in filters:
        if col != DATE:
            continue
        if op in ("eq", "gte"):
            lows.append(value)
        elif op == "gt":
            lows.append((dt.date.fromisoformat(value) + dt.timedelta(days=1)).isoformat())
    return max(lows) if lows else None


def matches(row, filters):
    for col, op, want in filters:
        value = row.get(col)
        if value is None:
            return False
        value = str(value)[:10] if col == DATE else value
        if op == "in":
            ok = value in want
        elif op == "eq":
            ok = value == want
        elif op == "gt":
            ok = value > want
        elif op == "gte":
            ok = value >= want
        elif op == "lt":
            ok = value < want
        else:
            ok = value <= want
        if not ok:
            return False
    return True


def archive_paths(root):
    """Every file of the dataset in this checkout, verified. Globbed, not
    weather_history.archive_files: the archive names this dataset's files by
    content (a call banked late lands in a date range already archived), and
    archive_files keeps only names that end in the date range."""
    paths = sorted(glob.glob(os.path.join(root, FOLDER, "*.csv.gz")))
    for path in paths:
        verify_archive_file(path)
    return paths


# weather_history's prune_boundary is called with the dataset spelled out,
# never a variable: scripts/private_retirement.py reads the dataset a job's
# generic reader reads from that call's first argument.

def boundary(rest_fn, rest_all_fn):
    """The newest logged prune, asked again every time (a job can run across
    the nightly prune)."""
    return wh.prune_boundary("call_record", rest_fn=rest_fn, rest_all_fn=rest_all_fn, fresh=True)


def file_rows(path):
    """Every row of one archive file, typed. Once per process."""
    verify_archive_file(path)
    if path not in _rows:
        with gzip.open(path, "rt", newline="") as fh:
            _rows[path] = [{k: typed(k, v) for k, v in r.items()} for r in csv.DictReader(fh)]
        stats["files_opened"] += 1
    return _rows[path]


def read(name, params, *, rest_fn=None, rest_all_fn, order, page_size=1000, root=None):
    """What `rest_all_fn(name, params, order=order, page_size=page_size)`
    returned before the archive moved the table's older rows out."""
    if name != SOURCE:
        raise KeyError(name)
    params = list(params.items()) if isinstance(params, dict) else list(params)
    select, filters = parse(params)
    lo = lowest_date(filters)
    stats["reads"] += 1

    cut = boundary(rest_fn, rest_all_fn)
    if cut is None or (lo is not None and lo >= cut["before"]):
        return rest_all_fn(name, params, order=order, page_size=page_size)   # the read it replaces

    root = root or ROOT
    wh.check_checkout(cut, root)
    db_params = (params if KEY in select else
                 [(k, v) for k, v in params if k != "select"] + [("select", ",".join(select + [KEY]))])
    rows = list(rest_all_fn(name, db_params, order=order, page_size=page_size))
    again = boundary(rest_fn, rest_all_fn)
    if again != cut:
        raise wh.StaleCheckout(
            f"{CALL_RECORD} was pruned while {name} was read (cut {cut['before']} -> "
            f"{(again or {}).get('before')}); read again")

    have = {str(r.get(KEY)) for r in rows}
    for path in archive_paths(root):
        for r in file_rows(path):
            if lo is not None and str(r.get(DATE))[:10] < lo:
                continue
            k = str(r.get(KEY))
            if k in have or not matches(r, filters):
                continue
            have.add(k)
            rows.append({c: r.get(c) for c in set(select) | {KEY}})
            stats["from_archive"] += 1

    rows = wh.sort_rows(rows, order)
    return [{c: r.get(c) for c in select} for r in rows]


def reset():
    """Forget what this process looked up (tests)."""
    _rows.clear()
    for k in stats:
        stats[k] = 0
    wh._boundary.pop(CALL_RECORD, None)
