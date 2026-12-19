"""The forecast skill standing at an instant, for the backtest, as if
derived_forecast_skill had never been pruned (19 Dec).

The backtest scores each city-day with the newest verified skill row of its
city and lead measured at or before the evaluation instant
(scripts/backtest/runner.py). The archive's forecast_skill dataset moves a
row out of the database once a newer row of its city, lead and evidence
scope exists and it is more than 14 days old (sql/ad4_forecast_history_easy.sql);
the newest row of each stays. So below the cut the row standing at an older
instant can be in data/archive/forecast_skill only.

as_of() answers that read:

  * The database's answer first, the same request the runner made.
  * The cut is the newest logged forecast_skill prune
    (weather_history.prune_boundary: ingest_log, job archive_forecast_skill,
    `archived_through`). Every pruned row was measured before it. A database
    row measured on or after the UTC midnight that follows the cut's day
    cannot be beaten by an archived one: then as_of() IS the database read
    and opens no file.
  * Otherwise the cut's own file must be in this checkout, or the read
    refuses (StaleCheckout): reading on would answer with an older row
    without saying so. Every file of the dataset is read once per process
    (it holds superseded measurements only), and the newer of the archive's
    row and the database's wins.
  * Values come back as the REST API returns them: the archive stored str()
    of what rest() returned, so numbers json.loads back to the same int or
    float and text stays text.
  * A long run can cross the nightly prune. confirm_cut() asks the log again
    before the runner banks a date, and refuses if the cut moved.

The backtest's jobs mount the dataset from the private archive
(private_capture_prepare --with-history forecast_skill), and archive_root
points this at the mount.
"""
import csv
import datetime as dt
import glob
import gzip
import os

import weather_history as wh
from private_archive_read import verify_file as verify_archive_file

ROOT = wh.ROOT
DATASET = "forecast_skill"
SELECT = ("mae_c", "bias_c", "n_days", "computed_at", "evidence_scope")
TEXT = {"city_key", "computed_at", "evidence_scope"}

_rows = {}                         # path -> [typed row]
_used = {}                         # the cut this process's reads used
stats = {"reads": 0, "from_archive": 0, "files_opened": 0}


def _ts(text):
    return dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))


def typed(name, text):
    """A CSV cell back to the value rest() returned before it was written."""
    if text is None or text == "":
        return None
    if name in TEXT:
        return text
    return wh._value(text)


def archive_paths(root):
    """Every file of the dataset in this checkout, verified."""
    paths = sorted(glob.glob(os.path.join(root, "data", "archive", "forecast_skill", "*.csv.gz")))
    for path in paths:
        verify_archive_file(path)
    return paths


def file_rows(path):
    """Every row of one archive file, typed. Once per process."""
    if path not in _rows:
        verify_archive_file(path)
        with gzip.open(path, "rt", newline="") as fh:
            _rows[path] = [{k: typed(k, v) for k, v in r.items()} for r in csv.DictReader(fh)]
        stats["files_opened"] += 1
    return _rows[path]


def complete_from(cut):
    """The first instant a database row is sure to be the answer, or None."""
    if cut is None:
        return None
    day = dt.date.fromisoformat(cut["before"]) + dt.timedelta(days=1)
    return dt.datetime.combine(day, dt.time(0), tzinfo=dt.timezone.utc)


def as_of(city_key, lead_days, at, *, scope, rest_fn, root=None):
    """The skill row of `city_key`, `lead_days` and evidence `scope` standing
    at `at` (newest computed_at at or before it), or None, as if nothing had
    been pruned."""
    rows = rest_fn("derived_forecast_skill", [
        ("select", ",".join(SELECT)), ("city_key", f"eq.{city_key}"),
        ("lead_days", f"eq.{lead_days}"), ("computed_at", f"lte.{at.isoformat()}"),
        ("evidence_scope", f"eq.{scope}"),
        ("order", "computed_at.desc"), ("limit", "1"),
    ])
    stats["reads"] += 1
    best = rows[0] if rows else None
    cut = wh.prune_boundary(DATASET, rest_fn=rest_fn)
    _used.setdefault(DATASET, cut)
    start = complete_from(cut)
    if start is None or (best is not None and _ts(best["computed_at"]) >= start):
        return best                                        # the read it replaces

    root = root or ROOT
    wh.check_checkout(cut, root)
    best_at = _ts(best["computed_at"]) if best else None
    hit = None
    for path in archive_paths(root):
        for r in file_rows(path):
            if (r.get("city_key") != city_key or r.get("lead_days") != lead_days
                    or r.get("evidence_scope") != scope or not r.get("computed_at")):
                continue
            t = _ts(r["computed_at"])
            if t <= at and (best_at is None or t > best_at):
                best_at, hit = t, r
    if hit is None:
        return best
    stats["from_archive"] += 1
    return {k: hit.get(k) for k in SELECT}


def confirm_cut(rest_fn):
    """Before a date is banked: the prune the reads were answered below is
    still the newest."""
    if DATASET not in _used:
        return
    used = _used.pop(DATASET)
    now = wh.prune_boundary(DATASET, rest_fn=rest_fn, fresh=True)
    if now != used:
        raise wh.StaleCheckout(
            f"the forecast skill prune ran while this date was read (cut {(used or {}).get('before')} "
            f"-> {(now or {}).get('before')}); its skill rows may be missing. Queue the run again.")


def reset():
    """Forget what this process looked up (tests)."""
    _rows.clear()
    _used.clear()
    for k in stats:
        stats[k] = 0
    wh._boundary.pop(DATASET, None)
