"""Verified forecast outcomes the database no longer holds, read from the
archive (26 Dec).

fact_forecast_outcome keeps 46 days by for_date from 26 Dec and moves older
rows out through the verified archive (sql/ad4_forecast_outcome_totals.sql;
Hassan, 15 Dec: "Supabase keeps recent data only, full history in the private
archive, the platform reads history from the archive"):

  fact_forecast_outcome   46 days by for_date   -> data/archive/forecast_outcomes

The whole-history views read the compact copy the prune writes. One job reads
the rows themselves further back than the keep:

  scripts/forecast_postprocess.py   365 days of v_verified_fact_forecast_outcome,
                                    row by row (run_at and obs_source too,
                                    which the compact copy does not hold)

read() answers its read as if nothing had been pruned: the view's rows, plus
every archived row the view would have returned.

  * The cut is the newest prune the archive logged (ingest_log, job
    archive_forecast_outcomes, `archived_through`;
    weather_history.prune_boundary). No record: nothing was ever pruned, and
    the read IS the database call. A read whose lowest for_date is on or after
    the cut is the database call too, unchanged.
  * Otherwise the cut's own file must be in this checkout, or the read refuses
    (weather_history.StaleCheckout). The log is asked again after the database
    read; if a prune ran in between, the read refuses rather than return a hole.
  * v_verified_fact_forecast_outcome is the table joined to
    v_verified_weather_outcomes (one row per city and day) where the two
    observed maxima are within 0.01. An archived row is kept on the same
    test, against the verified outcome as it stands now, compared as exact
    decimals: the archive holds the numbers as Postgres's own text, and the
    verified outcome is read as text.
  * Every archive file of the dataset is read; a key the database read
    returned is never added twice.
  * Values come back as the REST API returns them: text columns stay text,
    numbers are parsed from the same digits the API sends.

The private mount (private_capture_prepare --with-history forecast_outcomes)
points weather_history.ROOT at the private archive.
"""
import csv
import datetime as dt
import glob
import gzip
import json
import os
from decimal import Decimal

import weather_history as wh
from private_archive_read import verify_file as verify_archive_file

ROOT = wh.ROOT
FORECAST_OUTCOMES = "forecast_outcomes"
# Where the dataset's files are, from the archive's root. Spelled out for
# scripts/private_retirement.py, which finds the datasets a module reads by
# the archive paths in its code.
FOLDER = "data/archive/forecast_outcomes"

SOURCE = "v_verified_fact_forecast_outcome"
KEY = ("city_key", "for_date", "model", "lead_days")
TEXT = {"city_key", "for_date", "model", "run_at", "obs_source", "captured_at"}
TOLERANCE = Decimal("0.01")
DATE_OPS = ("eq", "gt", "gte", "lt", "lte")

_rows = {}
stats = {"reads": 0, "from_archive": 0, "files_opened": 0}


def typed(column, text):
    """An archive cell back to the value rest() returned before it was written."""
    if text is None or text == "":
        return None
    if column in TEXT:
        return text
    return json.loads(text)


def parse(params):
    """(select, [(col, op, value)]) from a PostgREST parameter list.

    Only what the reader uses. Anything else refuses, so a reader that grows a
    new filter is not answered with rows the filter would drop."""
    select, filters = None, []
    for key, value in params:
        if key == "select":
            select = [c.strip() for c in value.split(",")]
            continue
        if key in ("order", "limit", "offset"):
            raise ValueError(f"forecast_outcome_history: pass {key} to read(), not as a parameter")
        if value in ("not.is.null", "is.null") and key in ("forecast_max_c", "observed_max_c", "obs_source"):
            filters.append((key, value, None))
            continue
        op, _, arg = value.partition(".")
        if key == "for_date" and op in DATE_OPS:
            dt.date.fromisoformat(arg)
            filters.append((key, op, arg))
        elif key == "lead_days" and op in DATE_OPS:
            filters.append((key, op, int(arg)))
        elif key in ("obs_source", "city_key", "model") and op in ("eq", "neq"):
            filters.append((key, op, arg))
        else:
            raise ValueError(f"forecast_outcome_history: filter {key}={value} is not supported")
    if not select or "*" in select:
        raise ValueError("forecast_outcome_history: name the columns to select")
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
    """The filters as Postgres applies them: a comparison with NULL is false."""
    for col, op, want in filters:
        value = row.get(col)
        if op == "not.is.null":
            ok = value is not None
        elif op == "is.null":
            ok = value is None
        elif value is None:
            ok = False
        else:
            value = str(value)[:10] if col == "for_date" else value
            if op == "eq":
                ok = value == want
            elif op == "neq":
                ok = value != want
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
    content (a key banked late lands in a date range already archived), and
    archive_files keeps only names that end in the date range."""
    paths = sorted(glob.glob(os.path.join(root, FOLDER, "*.csv.gz")))
    for path in paths:
        verify_archive_file(path)
    return paths


def boundary(rest_fn, rest_all_fn):
    """The newest logged prune, asked again every time."""
    return wh.prune_boundary(FORECAST_OUTCOMES, rest_fn=rest_fn, rest_all_fn=rest_all_fn, fresh=True)


def file_rows(path):
    """Every row of one archive file as written: [{column: text}]. Once per process."""
    verify_archive_file(path)
    if path not in _rows:
        with gzip.open(path, "rt", newline="") as fh:
            _rows[path] = list(csv.DictReader(fh))
        stats["files_opened"] += 1
    return _rows[path]


def verified_outcomes(lo, before, rest_all_fn, page_size):
    """{(city_key, for_date): observed_max_c as Postgres's text} for the days
    the archive can answer: v_verified_weather_outcomes as it stands now."""
    params = [("select", "city_key,for_date,observed_text:observed_max_c::text"),
              ("for_date", f"lt.{before}")]
    if lo is not None:
        params.append(("for_date", f"gte.{lo}"))
    rows = rest_all_fn("v_verified_weather_outcomes", params,
                       order="city_key.asc,for_date.asc", page_size=page_size)
    return {(r["city_key"], str(r["for_date"])[:10]): r.get("observed_text") for r in rows}


def confirmed(raw, truth):
    """v_verified_fact_forecast_outcome's join, on one archived row."""
    w = truth.get((raw.get("city_key"), str(raw.get("for_date"))[:10]))
    observed = raw.get("observed_max_c")
    if w is None or observed in (None, ""):
        return False
    return abs(Decimal(observed) - Decimal(w)) <= TOLERANCE


def _key(row):
    return tuple(str(row.get(c)) for c in KEY)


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
        rows = rest_all_fn(name, params, order=order, page_size=page_size)   # the read it replaces
        # A prune that committed during the read may have taken days asked for:
        # refuse unless the boundary still leaves every requested day in the table.
        again = boundary(rest_fn, rest_all_fn)
        if again != cut and again is not None and (lo is None or lo < again["before"]):
            raise wh.StaleCheckout(
                f"{FORECAST_OUTCOMES} was pruned while {name} was read (cut "
                f"{(cut or {}).get('before')} -> {again.get('before')}); read again")
        return rows

    root = root or ROOT
    wh.check_checkout(cut, root)
    missing = [c for c in KEY if c not in select]
    db_params = ([(k, v) for k, v in params if k != "select"] + [("select", ",".join(select + missing))]
                 if missing else params)
    rows = list(rest_all_fn(name, db_params, order=order, page_size=page_size))
    truth = verified_outcomes(lo, cut["before"], rest_all_fn, page_size)
    again = boundary(rest_fn, rest_all_fn)
    if again != cut:
        raise wh.StaleCheckout(
            f"{FORECAST_OUTCOMES} was pruned while {name} was read (cut {cut['before']} -> "
            f"{(again or {}).get('before')}); read again")

    have = {_key(r) for r in rows}
    for path in archive_paths(root):
        for raw in file_rows(path):
            if lo is not None and str(raw.get("for_date"))[:10] < lo:
                continue
            row = {k: typed(k, v) for k, v in raw.items()}
            k = _key(row)
            if k in have or not matches(row, filters) or not confirmed(raw, truth):
                continue
            have.add(k)
            rows.append({c: row.get(c) for c in set(select) | set(KEY)})
            stats["from_archive"] += 1

    rows = wh.sort_rows(rows, order)
    return [{c: r.get(c) for c in select} for r in rows]


def reset():
    """Forget what this process looked up (tests)."""
    _rows.clear()
    for k in stats:
        stats[k] = 0
    wh._boundary.pop(FORECAST_OUTCOMES, None)
