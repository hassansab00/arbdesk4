"""Forecast rows the database no longer holds, read from the archive (22 Dec).

Two tables keep a recent window from 22 Dec and move older rows out through
the verified archive (sql/ad4_forecast_history_2.sql; Hassan, 15 Dec:
"Supabase keeps recent data only, full history in the private archive, the
platform reads history from the archive"):

  derived_model_forecast   3 days by for_date   -> data/archive/model_predictions
  derived_hit_forecasts   41 days by for_date   -> data/archive/hit_forecasts

Two jobs read further back than that:

  scripts/model_promotion.py   every derived_model_forecast row
  scripts/hit_tournament.py    120 days of v_hit_forecasts, whose rows for the
                               days the forecast tables no longer hold are
                               derived_hit_forecasts' (sql/ad4_88)

read() answers their read as if nothing had been pruned: the database's
rows, plus the archive's copy of every row the database no longer holds.

  * The cut is the newest prune the archive logged (ingest_log, job
    archive_<dataset>, `archived_through`; weather_history.prune_boundary).
    No record: nothing was ever pruned, and the read IS the database call.
    A read whose lowest for_date is on or after the cut is the database call
    too, unchanged.
  * Otherwise the cut's own file must be in this checkout, or the read
    refuses (weather_history.StaleCheckout): reading on would leave days out
    without saying so.
  * The log is asked again after the database read. If a prune ran in
    between, the read refuses rather than return a hole.
  * Every archive file of the dataset is read (a prune takes whole for_dates,
    and an earlier manual prune may have cut further than the newest one), so
    a row is never missed for want of the right file; a key the database still
    holds is never added twice.
  * Values come back as the REST API returns them: the archive stored each one
    as archive_observations._cell of what rest() returned (dicts as JSON,
    booleans as True/False, NULL as an empty field). Text columns stay text.

For v_hit_forecasts the archived rows are its frozen branch: a day leaves
derived_hit_forecasts only once neither forecast table holds it
(prune_hit_forecasts refuses otherwise), and for such a day the view serves
derived_hit_forecasts' rows as they are.

The private mount (private_capture_prepare --with-history
model_predictions,hit_forecasts) points weather_history.ROOT at the private
archive.
"""
import csv
import datetime as dt
import gzip
import json

import weather_history as wh
from private_archive_read import verify_file as verify_archive_file

ROOT = wh.ROOT
MODEL_PREDICTIONS = "model_predictions"
HIT_FORECASTS = "hit_forecasts"
# Where each dataset's files are, from the archive's root. Spelled out for
# scripts/private_retirement.py, which finds the datasets a module reads by
# the archive paths in its code; wh.archive_files globs the same folders.
FOLDERS = {MODEL_PREDICTIONS: "data/archive/model_predictions",
           HIT_FORECASTS: "data/archive/hit_forecasts"}

SOURCES = {
    "derived_model_forecast": {"dataset": MODEL_PREDICTIONS, "key": ("city_key", "for_date", "run_at")},
    "v_hit_forecasts": {"dataset": HIT_FORECASTS,
                        "key": ("city_key", "for_date", "lane", "model", "known_at")},
}
TEXT = {"city_key", "for_date", "run_at", "prev_source", "predicted_at", "model_version",
        "lane", "model", "known_at", "frozen_at", "source_table"}
BOOLEANS = {"beats_persistence"}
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
        raise ValueError(f"forecast_history: {column} holds {text!r}, not a boolean")
    return json.loads(text)


def parse(params):
    """(select, [(col, op, value)]) from a PostgREST parameter list.

    Only what the readers use: for_date compared to a date, and equality or
    membership on city_key. Anything else refuses, so a reader that grows a
    new filter is not answered with rows the filter would drop."""
    select, filters = None, []
    for key, value in params:
        if key == "select":
            select = [c.strip() for c in value.split(",")]
            continue
        if key in ("order", "limit", "offset"):
            raise ValueError(f"forecast_history: pass {key} to read(), not as a parameter")
        op, _, arg = value.partition(".")
        if key == "for_date" and op in DATE_OPS:
            dt.date.fromisoformat(arg)
            filters.append((key, op, arg))
        elif key == "city_key" and op == "eq":
            filters.append((key, "eq", arg))
        elif key == "city_key" and op == "in":
            filters.append((key, "in", [x.strip().strip('"') for x in arg.strip("()").split(",")]))
        else:
            raise ValueError(f"forecast_history: filter {key}={value} is not supported")
    if not select or "*" in select:
        raise ValueError("forecast_history: name the columns to select")
    return select, filters


def lowest_date(filters):
    """The earliest for_date the read can return, or None when unbounded."""
    lows = []
    for col, op, value in filters:
        if col != "for_date":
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
        value = str(value)[:10] if col == "for_date" else value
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


# weather_history's archive_files and prune_boundary are called with each
# dataset spelled out, never a variable: scripts/private_retirement.py reads
# the dataset a job's generic reader reads from those calls' first argument,
# and a variable there would make this job a reader of every dataset.
def archive_paths(dataset, root):
    """Every file of the dataset in this checkout, by name, verified."""
    if dataset == MODEL_PREDICTIONS:
        files = wh.archive_files(MODEL_PREDICTIONS, root)
    elif dataset == HIT_FORECASTS:
        files = wh.archive_files(HIT_FORECASTS, root)
    else:
        raise KeyError(dataset)
    return [path for _, _, path in files]


def boundary(dataset, rest_fn, rest_all_fn):
    """The newest logged prune of the dataset, asked again every time (a job
    can run across the nightly prune)."""
    if dataset == MODEL_PREDICTIONS:
        return wh.prune_boundary(MODEL_PREDICTIONS, rest_fn=rest_fn, rest_all_fn=rest_all_fn, fresh=True)
    if dataset == HIT_FORECASTS:
        return wh.prune_boundary(HIT_FORECASTS, rest_fn=rest_fn, rest_all_fn=rest_all_fn, fresh=True)
    raise KeyError(dataset)


def file_rows(path):
    """Every row of one archive file, typed. Once per process."""
    verify_archive_file(path)
    if path not in _rows:
        with gzip.open(path, "rt", newline="") as fh:
            _rows[path] = [{k: typed(k, v) for k, v in r.items()} for r in csv.DictReader(fh)]
        stats["files_opened"] += 1
    return _rows[path]


def _key(row, key):
    return tuple(str(row.get(c)) for c in key)


def read(name, params, *, rest_fn=None, rest_all_fn, order, page_size=1000, root=None):
    """What `rest_all_fn(name, params, order=order, page_size=page_size)`
    returned before the archive moved the table's older rows out."""
    spec = SOURCES[name]
    dataset, key = spec["dataset"], spec["key"]
    params = list(params.items()) if isinstance(params, dict) else list(params)
    select, filters = parse(params)
    lo = lowest_date(filters)
    stats["reads"] += 1

    cut = boundary(dataset, rest_fn, rest_all_fn)
    if cut is None or (lo is not None and lo >= cut["before"]):
        return rest_all_fn(name, params, order=order, page_size=page_size)   # the read it replaces

    root = root or ROOT
    wh.check_checkout(cut, root)
    missing = [c for c in key if c not in select]
    db_params = ([(k, v) for k, v in params if k != "select"] + [("select", ",".join(select + missing))]
                 if missing else params)
    rows = list(rest_all_fn(name, db_params, order=order, page_size=page_size))
    again = boundary(dataset, rest_fn, rest_all_fn)
    if again != cut:
        raise wh.StaleCheckout(
            f"{dataset} was pruned while {name} was read (cut {cut['before']} -> "
            f"{(again or {}).get('before')}); read again")

    have = {_key(r, key) for r in rows}
    for path in archive_paths(dataset, root):
        for r in file_rows(path):
            if lo is not None and str(r.get("for_date"))[:10] < lo:
                continue
            k = _key(r, key)
            if k in have or not matches(r, filters):
                continue
            have.add(k)
            rows.append({c: r.get(c) for c in set(select) | set(key)})
            stats["from_archive"] += 1

    rows = wh.sort_rows(rows, order)
    return [{c: r.get(c) for c in select} for r in rows]


def reset():
    """Forget what this process looked up (tests)."""
    _rows.clear()
    for k in stats:
        stats[k] = 0
    for dataset in FOLDERS:
        wh._boundary.pop(dataset, None)

