"""Checkpoint calls the database no longer holds, read from the private mirror.

prediction_checkpoints and variant_shadow_checkpoints keep 7 days of target
dates live (archive_observations: checkpoint_rows, variant_shadow; 15 Dec,
Hassan: "Supabase keeps recent data only, full history in the private
archive, the platform reads history from the archive"), and
s10_shadow_checkpoints too from 17 Dec (s10_shadow). Three jobs read further
back: tools/wxpredict/forward_audit.py (35 days of the first two tables),
scripts/predictive_validation.py (30 days of prediction_checkpoints) and
scripts/strategy_learn.py (every rd1 row of s10_shadow_checkpoints, from the
first S10 date). read() answers their read as if nothing had been pruned: the
database's rows, plus the private archive's copy of every row whose date the
database no longer holds.

WHERE THE OLDER ROWS COME FROM: data/mirror/<table> in the private archive
(hassansab00/Arbdesk4-archive-001), not data/archive/<dataset>. The mirror
copies every row of both tables each night, by decided_at, and is never
pruned; both prune functions refuse a row decided since the start of
yesterday (UTC), so a row leaves the database only after the mirror has it.
The data/archive files hold the same rows by target_date, but every workflow
job reaches forward_audit through private_capture_prepare -> private_training,
so naming data/archive here would make scripts/private_retirement.py require
all of them to mount these datasets before either could retire. The
s10_shadow_checkpoints mirror copies every row by decided_at the same way
(scripts/mirror_to_repo.py), and prune_s10_shadow refuses the same young rows.

THE BOUNDARY. A prune deletes every row dated before its cutoff, never part of
a date (prune_prediction_checkpoints, prune_variant_shadow). So with m the
oldest target_date the database holds, every row dated m or later is in the
database and no row dated before m is.
  * m at or before the read's first date: nothing it asks for was pruned, and
    the read IS the database call, unchanged.
  * otherwise the mirror's rows dated from the read's first date to the day
    before m are added. A key the database still holds is never added twice.
  * m is read before and after the database read. If it moved, a prune ran
    during the read, and the read refuses rather than return a hole.

THE MIRROR HAS THEM. Every pruned row was decided before the start of the
prune's yesterday (UTC), which is no later than the start of the reader's
yesterday. A mirror through that midnight holds every pruned row; an older
mirror refuses the read.

WHICH FILES. The mirror's files are by decided_at. Over every mirrored row on
15 Dec (20,390 checkpoint rows and 54,680 variant rows, through 15 Dec 00:00
UTC), a call was decided between 0.81 days before and 1.03 days after its
target date's UTC midnight; over the 22,463 s10_shadow_checkpoints rows in the
public repository's mirror (decided through 19 Nov 00:00 UTC; read 17 Dec),
between 0.14 days before and 1.03 days after. Files from MARGIN_DAYS before the first date to
MARGIN_DAYS after m are read, and a mirrored row decided more than
TRIPWIRE_DAYS from its date refuses the read: the margin would no longer be
known to hold.

VALUES come back as the REST API returns them: the mirror stored each one as
archive_observations._cell of what rest() returned (dicts as JSON, booleans as
True/False, a NULL as an empty field), so a typed read gives the same Python
value back. A CSV cannot tell an empty text from a NULL; both read as None.

Every mirror file is verified against the private snapshot's committed
receipt and the manifest's hash and row count before it is parsed. With no
private mirror configured the read refuses whenever it would need one; the
public checkout is not a fallback.

KEYS THE ARCHIVE STRIPPED (27 Dec, sql/ad4_more_payload_strips.sql). The
archive's checkpoint_context_payloads dataset removes early_forecast_audit,
ensemble_early and forecast_input from predictive_context of calls decided
before yesterday's UTC midnight, while the row stays in the database, and
archived_more_payload_parts names each stripped call (row_key), its
target_date (row_date) and the keys it lost. When a read selects
predictive_context, every database row that record names gets exactly those
keys back from the mirror's copy of the same call, which was taken before the
strip; the rest of its context must equal the mirror's, key for key, or the
read refuses. The record is read after the database read, so a call stripped
in between is named too and gets back the keys it still had: the same value.
A stripped call the mirror does not hold, or a stripped call with no mirror
mounted, refuses the read. Before the record exists (the migration not yet
applied), nothing can have been stripped and nothing is put back.
"""
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
from pathlib import Path

ROOT_ENV = "AD4_PRIVATE_CHECKPOINT_ROOT"
COMMIT_ENV = "AD4_PRIVATE_CHECKPOINT_COMMIT"
MANIFEST = "data/mirror/manifest.json"
SOURCES = {
    "prediction_checkpoints": "checkpoint_id",
    "variant_shadow_checkpoints": "shadow_id",
    "s10_shadow_checkpoints": "checkpoint_id",
}
# The context keys the archive may strip, per table: (column, the record's
# dataset). scripts/archive_observations.py "checkpoint_context_payloads".
STRIPPED = {"prediction_checkpoints": ("predictive_context", "checkpoint_context_payloads")}
STRIPPED_KEYS = ("early_forecast_audit", "ensemble_early", "forecast_input")
PARTS = "archived_more_payload_parts"
MARGIN_DAYS = 3
TRIPWIRE_DAYS = 2
# How far back a mounted mirror reaches (private_capture_prepare
# --with-checkpoints): forward_audit's 35 days plus the margin, and a day over.
MIRROR_DAYS = 40
# Tables whose reader reads every day there is (strategy_learn: every rd1 row
# of s10_shadow_checkpoints), so the mount holds every mirror file of them.
WHOLE_HISTORY = {"s10_shadow_checkpoints"}

BOOLEANS = {"inputs_ok", "served_calibrated"}
JSONB = {"probs", "market", "raw_probs", "baseline_probs", "calibration", "predictive_context",
         "inputs"}
NUMBERS = {"top_prob", "second_prob", "centre_c", "sigma_c", "running_max_c", "raw_forecast_c",
           "day_ahead_centre_c", "day_ahead_sigma_c", "day_ahead_lead_days", "floor_c", "q_down",
           "q_up", "served_centre_c", "served_sigma_c", "corrected_centre_c", "corrected_width_c",
           "corrected_lead_days", "corrected_n_sources",
           "model_hour", "median_c", "q10_c", "q90_c"}
DATE_OPS = ("eq", "gt", "gte", "lt", "lte")
FILE = re.compile(r"[A-Za-z0-9_.-]+\.csv\.gz")


class HistoryUnavailable(RuntimeError):
    """The read needs rows the database no longer holds and cannot get them whole."""


# --------------------------------------------------------------------------
# the read's shape
# --------------------------------------------------------------------------

def parse(params):
    """(select, [(col, op, value)]) from a PostgREST parameter list.

    Only what the readers use: target_date compared to a date, and equality,
    membership or a LIKE pattern (strategy_learn's model_version=like.rd1:*)
    on a text column. Anything else refuses, so a reader that grows a new
    filter is not answered with rows the filter would drop.
    """
    select, filters = None, []
    for key, value in (params.items() if isinstance(params, dict) else params):
        if key == "select":
            select = [c.strip() for c in value.split(",")]
            continue
        if key in ("order", "limit", "offset"):
            raise ValueError(f"checkpoint_history: pass {key} to read(), not as a parameter")
        op, _, arg = value.partition(".")
        if key == "target_date" and op in DATE_OPS:
            dt.date.fromisoformat(arg)
            filters.append((key, op, arg))
        elif key not in BOOLEANS | JSONB | NUMBERS | {"target_date"} and op == "eq":
            filters.append((key, "eq", arg))
        elif key not in BOOLEANS | JSONB | NUMBERS | {"target_date"} and op == "in":
            filters.append((key, "in", [x.strip().strip('"') for x in arg.strip("()").split(",")]))
        elif key not in BOOLEANS | JSONB | NUMBERS | {"target_date"} and op == "like":
            filters.append((key, "like", like(arg)))
        else:
            raise ValueError(f"checkpoint_history: filter {key}={value} is not supported")
    if not select or "*" in select:
        raise ValueError("checkpoint_history: name the columns to select")
    return select, filters


def like(pattern):
    """A PostgREST LIKE pattern as a compiled regex over the whole value:
    `*` and `%` match any run of characters, `_` any one; the rest literally,
    case-sensitive, as Postgres LIKE."""
    out = []
    for ch in pattern:
        out.append(".*" if ch in "*%" else "." if ch == "_" else re.escape(ch))
    return re.compile("".join(out), re.S)


def first_date(filters):
    """The earliest target_date the read can return."""
    lows = []
    for col, op, value in filters:
        if col != "target_date":
            continue
        if op in ("eq", "gte"):
            lows.append(value)
        elif op == "gt":
            lows.append((dt.date.fromisoformat(value) + dt.timedelta(days=1)).isoformat())
    if not lows:
        raise ValueError("checkpoint_history: the read needs a lower target_date bound")
    return max(lows)


def matches(row, filters):
    for col, op, want in filters:
        value = row.get(col)
        if value is None:
            return False
        if op == "in":
            ok = value in want
        elif op == "like":
            ok = want.fullmatch(value) is not None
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


def typed(column, text):
    """A mirror cell back to the value rest() returned before it was written."""
    if text is None or text == "":
        return None
    if column in BOOLEANS:
        if text in ("True", "true"):
            return True
        if text in ("False", "false"):
            return False
        raise ValueError(f"checkpoint_history: {column} holds {text!r}, not a boolean")
    if column in JSONB or column in NUMBERS:
        return json.loads(text)
    return text


# --------------------------------------------------------------------------
# the database side
# --------------------------------------------------------------------------

def oldest_date(table, rest_fn):
    """The oldest target_date the database holds, or None when it holds none."""
    rows = rest_fn(table, [("select", "target_date"), ("order", "target_date.asc"), ("limit", "1")])
    return str(rows[0]["target_date"])[:10] if rows else None


# --------------------------------------------------------------------------
# the mirror side
# --------------------------------------------------------------------------

def _midnight(day):
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(), dt.timezone.utc)


def _instant(text):
    return dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))


def configured():
    """(root, commit) of the private mirror this process may read, or None."""
    root = os.environ.get(ROOT_ENV)
    return (root, os.environ.get(COMMIT_ENV, "")) if root else None


def _verify(path, root, commit):
    from private_archive_read import verify_file
    verify_file(path, root=root, commit=commit)


def mirrored(table, lo, before, filters, *, root, commit, now, verify=None):
    """Typed mirror rows with lo <= target_date < before that pass `filters`."""
    verify = verify or _verify
    root = Path(root).resolve()
    manifest = root / MANIFEST
    verify(manifest, root, commit)
    state = json.loads(manifest.read_text())["tables"][table]
    need = now.astimezone(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) - dt.timedelta(days=1)
    if not state.get("through") or _instant(state["through"]) < need:
        raise HistoryUnavailable(f"the private mirror of {table} stops at {state.get('through')}; "
                                 f"rows pruned since {need.isoformat()} may not be in it")
    start = _midnight(lo) - dt.timedelta(days=MARGIN_DAYS)
    end = _midnight(before) + dt.timedelta(days=MARGIN_DAYS)
    out = []
    for entry in state["files"]:
        if entry.get("from") and _instant(entry["from"]) >= end or _instant(entry["to"]) <= start:
            continue
        name = entry["file"]
        if not FILE.fullmatch(name):
            raise HistoryUnavailable("invalid private mirror file name")
        path = root / "data" / "mirror" / table / name
        verify(path, root, commit)
        try:
            blob = path.read_bytes()
        except OSError as exc:
            raise HistoryUnavailable(f"{table} mirror file {name} is not in this checkout") from exc
        if hashlib.sha256(blob).hexdigest() != entry["sha256"]:
            raise HistoryUnavailable(f"{table} mirror file {name} differs from its manifest")
        count = 0
        with gzip.GzipFile(fileobj=io.BytesIO(blob)) as raw:
            for row in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", newline="")):
                count += 1
                gap = (_instant(row["decided_at"]) - _midnight(row["target_date"])).total_seconds() / 86400
                if abs(gap) > TRIPWIRE_DAYS:
                    raise HistoryUnavailable(f"a {table} call decided {gap:.2f} days from its date; "
                                             f"the {MARGIN_DAYS}-day file margin is no longer known to hold")
                if lo <= row["target_date"] < before:
                    full = {k: typed(k, v) for k, v in row.items()}
                    if matches(full, filters):
                        out.append(full)
        if count != entry["rows"]:
            raise HistoryUnavailable(f"{table} mirror file {name} holds {count} rows, its manifest {entry['rows']}")
    return out


# --------------------------------------------------------------------------
# context keys the archive stripped from rows the database still holds
# --------------------------------------------------------------------------

def _missing_relation(exc):
    """A PostgREST read of a relation that does not exist (HTTP 404)."""
    return getattr(getattr(exc, "response", None), "status_code", None) == 404


def stripped_calls(table, select, rows, lo, rest_all_fn):
    """{pk: (row_date, [keys])} of the database rows in `rows` whose context
    the archive stripped, read from archived_more_payload_parts after the rows.
    Empty when the read does not select the column, or nothing was stripped."""
    if table not in STRIPPED or STRIPPED[table][0] not in select or not rows:
        return {}
    column, dataset = STRIPPED[table]
    pk = SOURCES[table]
    have = {str(r[pk]) for r in rows}
    try:
        parts = rest_all_fn(PARTS, [("select", "row_key,row_date,column_name,moved_keys"),
                                    ("dataset", f"eq.{dataset}"), ("row_date", f"gte.{lo}")],
                            order="row_key.asc", page_size=1000)
    except Exception as exc:
        # The record and the prune that strips come in one migration: with no
        # record, no row was stripped.
        if _missing_relation(exc):
            return {}
        raise
    out = {}
    for p in parts:
        if str(p["row_key"]) not in have:
            continue
        keys = list(p.get("moved_keys") or [])
        if p.get("column_name") != column or not keys or set(keys) - set(STRIPPED_KEYS):
            raise HistoryUnavailable(f"{PARTS} names {p['row_key']} with {p.get('column_name')} {keys}, "
                                     f"not {column} keys of {STRIPPED_KEYS}")
        out[str(p["row_key"])] = (str(p["row_date"])[:10], keys)
    return out


def jsonb_order(value):
    """A JSON value with every object's keys in the order Postgres's jsonb
    keeps and PostgREST returns them: shorter keys first, then by their UTF-8
    bytes. The mirror wrote its cells with sorted keys (_cell); this gives a
    put-back key the order the database read had."""
    if isinstance(value, dict):
        return {k: jsonb_order(value[k]) for k in sorted(value, key=lambda k: (len(k.encode()), k.encode()))}
    if isinstance(value, list):
        return [jsonb_order(v) for v in value]
    return value


def restored(table, rows, stripped, *, root, commit, now, verify=None):
    """`rows` with each stripped row's keys put back from the mirror's copy of
    the same call. Every other key of its context must be the mirror's."""
    column, _ = STRIPPED[table]
    pk = SOURCES[table]
    dates = sorted(d for d, _ in stripped.values())
    upto = (dt.date.fromisoformat(dates[-1]) + dt.timedelta(days=1)).isoformat()
    copies = {str(r[pk]): r for r in mirrored(table, dates[0], upto, [], root=root, commit=commit,
                                              now=now, verify=verify)
              if str(r[pk]) in stripped}
    out = []
    for row in rows:
        key = str(row[pk])
        if key not in stripped:
            out.append(row)
            continue
        _, keys = stripped[key]
        copy = copies.get(key)
        if copy is None:
            raise HistoryUnavailable(f"{table} {key} lost {keys} to the archive and is not in the private mirror")
        live, whole = row.get(column), copy.get(column)
        if not isinstance(live, dict) or not isinstance(whole, dict):
            raise HistoryUnavailable(f"{table} {key}: {column} is not an object in the database and the mirror")
        # The database's context is the mirror's less the stripped keys (or,
        # stripped after the database read, with them still there).
        if (any(k not in whole for k in keys) or set(live) - set(whole)
                or any(live.get(k, whole[k]) != whole[k] for k in keys)
                or {k: v for k, v in whole.items() if k not in keys} != {k: v for k, v in live.items() if k not in keys}):
            raise HistoryUnavailable(f"{table} {key}: the database's {column} is not the mirror's less {keys}")
        out.append(dict(row, **{column: jsonb_order({**live, **{k: whole[k] for k in keys}})}))
    return out


# --------------------------------------------------------------------------
# the read
# --------------------------------------------------------------------------

def read(table, params, *, rest_fn, rest_all_fn, order, page_size=None, now=None,
         root=None, commit=None, verify=None):
    """What `rest_all_fn(table, params, order=order, page_size=page_size)`
    returned before the database was pruned to its recent days. With no
    page_size, rest_all_fn's own default is kept."""
    pk = SOURCES[table]
    if order not in (None, f"{pk}.asc"):
        raise ValueError(f"checkpoint_history: only order={pk}.asc is supported")
    params = list(params.items()) if isinstance(params, dict) else list(params)
    select, filters = parse(params)
    lo = first_date(filters)
    db_params = params if pk in select else (
        [(k, v) for k, v in params if k != "select"] + [("select", ",".join(select + [pk]))])

    before = oldest_date(table, rest_fn)
    paging = {"page_size": page_size} if page_size else {}
    rows = rest_all_fn(table, db_params, order=order or f"{pk}.asc", **paging)
    after = oldest_date(table, rest_fn)
    if before != after:
        raise HistoryUnavailable(f"{table} was pruned during the read ({before} -> {after}); read again")
    now = now or dt.datetime.now(dt.timezone.utc)
    stripped = stripped_calls(table, select, rows, max(lo, after) if after else lo, rest_all_fn)
    if stripped:
        if root is None:
            mount = configured()
            if mount is None:
                raise HistoryUnavailable(f"{len(stripped)} {table} rows lost context keys to the archive, "
                                         f"and no private mirror is mounted ({ROOT_ENV}) to put them back")
            root, commit = mount
        rows = restored(table, rows, stripped, root=root, commit=commit, now=now, verify=verify)
    if after is not None and after <= lo:
        return rows if pk in select else [{c: r.get(c) for c in select} for r in rows]

    if root is None:
        mount = configured()
        if mount is None:
            raise HistoryUnavailable(f"{table} holds nothing dated before {after}, the read starts at {lo}, "
                                     f"and no private mirror is mounted ({ROOT_ENV})")
        root, commit = mount
    upto = after or (now.date() + dt.timedelta(days=MARGIN_DAYS)).isoformat()
    have = {str(r[pk]) for r in rows}
    rows = list(rows)
    for r in mirrored(table, lo, upto, filters, root=root, commit=commit, now=now, verify=verify):
        if r[pk] not in have:
            have.add(r[pk])
            rows.append({c: r.get(c) for c in set(select) | {pk}})
    rows.sort(key=lambda r: str(r[pk]))
    return [{c: r.get(c) for c in select} for r in rows]
