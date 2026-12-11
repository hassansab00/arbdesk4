#!/usr/bin/env python3
"""
The honest training record (plan v2.2 P2.9): what each public forecast said
about a day BEFORE that day.

WHY. scripts/weather_model.py trained on derived_city_day_features, where wind,
cloud and rain are the afternoon's OBSERVED values, then predicted from the
forecast versions of the same columns. Forward it lost to the public forecast
by 0.969 C on average (26 Sep). A model may only learn from what it will have
when it is used.

WHAT. Open-Meteo's Previous Runs API: for an hour H, `<var>_previous_dayN` is
the value from a run started at least N x 24 h before H. Reduced to one row per
(city, lead N, local day), EVERY WINDOW ENDING BY 17:00 LOCAL: a run started by
17:00 the day before and published within about 7 hours is out before the
local midnight the day-ahead call is frozen at. The delay is the providers'
schedule, assumed and not verified run by run (plan P2.6, P7.2). `tmax_c`
(00-23) is kept only as the comparison the engine used to read.

The same functions build the FORWARD rows - each model's current run for the
open days - so training and prediction read every feature from one definition
(the P2.9 test).

The record lives in the repository (data/training/previous_runs, README
there), not Postgres: the database is over its size target (P1.6) and a
training record is read whole once a night. This job appends the last
APPEND_DAYS days and archive_observations.yml commits it.

THE HOURLY LEAD-1 RECORD TOO (11 Oct). best_match_hourly_day1_utc.csv.gz
(WXPredict's hourly forecast features) was built once on 26 Sep and
extended by hand (tools/wxpredict/fetch_forecasts.py), so it stopped on
5 Oct while the daily files went on. The heating request below already asks
for its seven variables, hourly, `_previous_day1`, in UTC; hours through the
previous local calendar date in every active city are appended from the same
requests. The range includes late US hours after UTC midnight. A row already in
the file is never rewritten: an hour asked again is compared value by value
and a difference is reported, not merged (fetch_forecasts.py's rule). The
file was built with timezone=auto, so a city on a half-hour offset (Lucknow,
the only one on 11 Oct: 10,752 rows at :30) has its hours at :30 UTC, where
a UTC answer has them at :00. The nightly append now asks those cities for
their local-hour series separately and converts the answer with its stated
fixed offset, as fetch_forecasts.py does. Daily aggregates still use UTC.

  python scripts/honest_record.py [--days 10] [--dry-run]
"""
import argparse
import csv
import datetime as dt
import gzip
import math
import os
import sys
import time
from decimal import Decimal, ROUND_HALF_UP
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests

JOB = "P2.9_honest_record"
PREVIOUS_API = "https://previous-runs-api.open-meteo.com/v1/forecast"
CURRENT_API = "https://api.open-meteo.com/v1/forecast"
HEATING = ("temperature_2m", "dew_point_2m", "cloud_cover", "shortwave_radiation",
           "wind_speed_10m", "precipitation", "pressure_msl")
MODELS = ("ecmwf_ifs025", "gfs_seamless", "icon_seamless", "ukmo_seamless", "jma_seamless",
          "gem_seamless", "meteofrance_seamless")
LEADS = (1, 2)
LAST_HOUR = 17          # every window ends by 17:00 local
MIN_HOURS = 20          # a day with fewer hourly temperatures is left out
APPEND_DAYS = 10
# MANY CITIES A REQUEST, ONE REQUEST AT A TIME (10 Oct). Open-Meteo takes a
# comma-separated list of coordinates and answers with one object per place,
# in the order asked; each place's answer is the one a request for it alone
# gets, series for series (asked through the database's pg_net on 10 Oct:
# 12 places on the Previous Runs API, 3 on the ensemble API, 2 on the
# forecast API's seven models; the only extra field is `location_id`). So the
# record asks CHUNK cities a request: 8 requests a night, not 94, never two
# at once (WORKERS).
#
# WHY. Each of the record's 13 logged runs from 27 Sep to 10 Oct was partial,
# and so were the ensemble record's and 5 of the station model's 6 in the
# week to 10 Oct, all three asking one city a request, four at a time, from a
# GitHub runner. n8n's P1.5, which asks every city in ONE request, logged ok
# on 55 of 55 runs in that week (ingest_log). Open-Meteo limits how many
# requests one address has open: of 8 sent at once from the database on
# 10 Oct, 3 came back 429 "Too many concurrent requests", and a runner's
# address is shared with other people's jobs. The run logs show what a full
# allowance looks like from our side: requests that hang. The station model on
# 10 Oct (04:59:25-05:01:27Z, 20 s a request) had 24 of 28 consecutive
# requests hang, 4 at a time, while the requests either side answered in under
# a second; the forecast ingest before it in the same job had hangs and two
# 429s "Too Many Requests" (04:37-04:47Z).
#
# ASKED AGAIN IN ROUNDS. A chunk with no answer is asked again after each wait
# below while the deadline leaves time, the missing part only
# (common.ask_in_rounds); each round is in the run's detail. On 10 Oct a URL
# asked again soon after hanging hung again (16 asks of 4 URLs in the record;
# the 12 the station model's second round reached before its deadline), so the
# waits are long.
CHUNK = 12
WORKERS = 1
RETRY_WAITS = (10, 30, 60, 90, 120, 150)
# A 12-city answer is about 0.3 MB (314,169 and 324,875 bytes on 10 Oct;
# Open-Meteo reported 87 ms to build the first); single-city answers came
# back in 0.59-1.09 s, and no hung request answered inside 60 s.
TIMEOUT = 30
# A run that outlives its step is killed before it writes anything. On 28 Sep
# (02:41-02:46Z) eight cities' requests read-timed out, the 5-minute step
# ended, and the whole night was lost, the forty cities that had answered
# included. main() sets a deadline RUN_SECONDS after it starts: no request
# waits past it, no retry starts without MIN_LEFT seconds, and what arrived is
# written (status partial). A city left out is asked again the next night:
# every run re-asks the last APPEND_DAYS days. Reading, merging and writing the
# two files took 2.7 s on 28 Sep (42,234 and 293,313 rows), so the deadline
# leaves the step a minute to spare. 240 s in a 5-minute step until 9 Oct,
# when the run hit it with 14 of 47 cities unreached (step 02:46:07-02:50:10Z);
# the repository is public from 9 Oct, its runners are not billed, and 600 s
# in an 11-minute step (archive_observations.yml) lets every city answer.
RUN_SECONDS = 600
MIN_LEFT = 5
_deadline = None                # time.monotonic() value, or None: no deadline
_forward_not_before = {}

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DIR = os.path.join(os.environ.get('AD4_PRIVATE_TRAINING_ROOT') or ROOT, "data", "training", "previous_runs")
BEST_MATCH_FILE = os.path.join(DIR, "best_match_daily.csv.gz")
MODELS_FILE = os.path.join(DIR, "models_daily.csv.gz")
HOURLY_FILE = os.path.join(DIR, "best_match_hourly_day1_utc.csv.gz")
HOURLY_HEADER = ["city_key", "utc", "t", "td", "cloud", "sw", "wind", "precip", "pmsl"]   # HEATING's order
BEST_MATCH_HEADER = ["city_key", "lead_days", "for_date", "tmax_c", "tmax_00_17_c", "tmin_00_08_c", "t_08_c",
                     "td_08_c", "td_09_17_c", "cloud_09_17_pct", "cloud_max_09_17_pct", "shortwave_06_17_wh_m2",
                     "wind_09_17_kmh", "precip_00_17_mm", "pressure_msl_08_hpa", "n_hours"]
MODELS_HEADER = ["city_key", "lead_days", "model", "for_date", "tmax_c", "tmax_00_17_c"]

# The hours each best_match column reads, (first, last) inclusive, local time.
# tests/test_honest_record.py holds every window to LAST_HOUR.
WINDOWS = {
    "tmax_c": (0, 23),              # comparison only, never a training input
    "tmax_00_17_c": (0, 17),
    "tmin_00_08_c": (0, 8),
    "t_08_c": (8, 8), "td_08_c": (8, 8), "pressure_msl_08_hpa": (8, 8),
    "td_09_17_c": (9, 17), "cloud_09_17_pct": (9, 17), "cloud_max_09_17_pct": (9, 17),
    "wind_09_17_kmh": (9, 17),
    "shortwave_06_17_wh_m2": (6, 17),
    "precip_00_17_mm": (0, 17),
}
COMPARISON_ONLY = {"tmax_c"}


# ---------------------------------------------------------------------------
# hourly -> daily, one definition for the record and for tomorrow
# ---------------------------------------------------------------------------
def _dec(v):
    return None if v is None else Decimal(str(v))


def _round(v, places):
    """Postgres round(numeric, n): half away from zero. The record was made in
    SQL, so the nightly append must round the same way to write the same row."""
    if v is None:
        return None
    q = v.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return int(q) if places == 0 else float(q)


def local_stamps(times, tz):
    """[(local date, local hour)] for UTC hourly stamps, on the city's own wall
    clock.

    THE REQUESTS ASK FOR UTC (timezone=GMT), NOT timezone=auto. Measured 26 Sep
    on 48 cities x 439 days: with timezone=auto Open-Meteo returns the WHOLE
    range at ONE fixed offset - the city's offset at the moment of the request
    (every series exactly 439 x 24 hours, no daylight-saving step anywhere;
    Wellington +13 even for July, when it is +12). So a winter day fetched in
    summer sat an hour away from its wall-clock day, and the same day fetched
    again in winter would have come out differently. Converting UTC with the
    city's IANA zone gives the same row whenever it is fetched."""
    zone = ZoneInfo(tz)
    out = []
    for t in times:
        loc = dt.datetime.fromisoformat(t).replace(tzinfo=dt.timezone.utc).astimezone(zone)
        out.append((loc.date().isoformat(), loc.hour))
    return out


def _by_day(hourly, key, stamps):
    """{local date: [(hour, value)]} for one series."""
    vals = hourly.get(key) or []
    out = {}
    for (d, h), v in zip(stamps, vals):
        out.setdefault(d, []).append((h, v))
    return out


def _pick(pairs, lo, hi):
    return [v for h, v in pairs if lo <= h <= hi and v is not None]


def daily_best_match(hourly, key, tz):
    """[[lead-less row from tmax_c to n_hours], keyed by local date] for one
    lead. `key(var)` names that variable's hourly series in the response;
    the response's times are UTC and `tz` is the city's IANA zone."""
    stamps = local_stamps(hourly.get("time") or [], tz)
    days = {var: _by_day(hourly, key(var), stamps) for var in HEATING}
    rows = {}
    for d, tt_pairs in days["temperature_2m"].items():
        tt = [(h, _dec(v)) for h, v in tt_pairs]
        n = sum(1 for _, v in tt if v is not None)
        if n < MIN_HOURS:
            continue
        get = lambda var, lo, hi: [_dec(v) for v in _pick(days[var].get(d, []), lo, hi)]
        mx = lambda xs: max(xs) if xs else None
        mn = lambda xs: min(xs) if xs else None
        avg = lambda xs: (sum(xs) / len(xs)) if xs else None
        sm = lambda xs: sum(xs) if xs else None
        raw_cloud = _pick(days["cloud_cover"].get(d, []), *WINDOWS["cloud_max_09_17_pct"])
        rows[d] = [
            _round(mx(_pick(tt, 0, 23)), 1),
            _round(mx(_pick(tt, *WINDOWS["tmax_00_17_c"])), 1),
            _round(mn(_pick(tt, *WINDOWS["tmin_00_08_c"])), 1),
            _round(mx(get("temperature_2m", *WINDOWS["t_08_c"])), 1),
            _round(mx(get("dew_point_2m", *WINDOWS["td_08_c"])), 1),
            _round(avg(get("dew_point_2m", *WINDOWS["td_09_17_c"])), 2),
            _round(avg(get("cloud_cover", *WINDOWS["cloud_09_17_pct"])), 1),
            max(raw_cloud) if raw_cloud else None,
            _round(sm(get("shortwave_radiation", *WINDOWS["shortwave_06_17_wh_m2"])), 0),
            _round(avg(get("wind_speed_10m", *WINDOWS["wind_09_17_kmh"])), 2),
            _round(sm(get("precipitation", *WINDOWS["precip_00_17_mm"])), 2),
            _round(mx(get("pressure_msl", *WINDOWS["pressure_msl_08_hpa"])), 1),
            n,
        ]
    return rows


def daily_models(hourly, key, tz):
    """{(model, date): [tmax_c, tmax_00_17_c]} for one lead; `key(model)`
    names that model's hourly temperature series (times UTC, `tz` the zone)."""
    stamps = local_stamps(hourly.get("time") or [], tz)
    out = {}
    for model in MODELS:
        for d, pairs in _by_day(hourly, key(model), stamps).items():
            vals = [(h, _dec(v)) for h, v in pairs]
            if sum(1 for _, v in vals if v is not None) < MIN_HOURS:
                continue
            all_day = _pick(vals, 0, 23)
            early = _pick(vals, 0, LAST_HOUR)
            out[(model, d)] = [_round(max(all_day), 1), _round(max(early), 1) if early else None]
    return out


def previous_rows(city_key, heating_js, models_js, tz, first=None, last=None):
    """(best_match rows, model rows) for both leads, in the files' column order,
    for local days from `first` to `last` (ISO dates, inclusive) if given - the
    request reaches a day further each side, so the edge days are partial."""
    keep = lambda d: (first is None or d >= first) and (last is None or d <= last)
    bm, md = [], []
    for lead in LEADS:
        if heating_js:
            for d, vals in daily_best_match(heating_js.get("hourly") or {},
                                            lambda v: f"{v}_previous_day{lead}", tz).items():
                if keep(d):
                    bm.append([city_key, lead, d] + vals)
        if models_js:
            for (m, d), vals in daily_models(models_js.get("hourly") or {},
                                             lambda m: f"temperature_2m_previous_day{lead}_{m}", tz).items():
                if keep(d):
                    md.append([city_key, lead, m, d] + vals)
    return bm, md


def current_rows(city_key, heating_js, models_js, fetched_at, tz):
    """The same rows from each model's CURRENT run, for the days after the
    city's own today: lead = days ahead of its wall-clock date at fetch time."""
    today = fetched_at.astimezone(ZoneInfo(tz)).date()
    bm, md = [], []
    if heating_js:
        for d, vals in daily_best_match(heating_js.get("hourly") or {}, lambda v: v, tz).items():
            lead = (dt.date.fromisoformat(d) - today).days
            if lead in LEADS:
                bm.append([city_key, lead, d] + vals)
    if models_js:
        for (m, d), vals in daily_models(models_js.get("hourly") or {}, lambda m: f"temperature_2m_{m}", tz).items():
            lead = (dt.date.fromisoformat(d) - today).days
            if lead in LEADS:
                md.append([city_key, lead, m, d] + vals)
    return bm, md


# ---------------------------------------------------------------------------
# requests
# ---------------------------------------------------------------------------
def _left():
    """Seconds before the run's deadline, or None when it has none."""
    return None if _deadline is None else _deadline - time.monotonic()


def _get(url, params, label, timeout_s=None):
    """One ask: the answer, or None. Asked again later by fetch_each's rounds,
    not here: on 10 Oct no hung URL answered when asked again at once."""
    left = _left()
    host = urlsplit(url).netloc
    if timeout_s is not None and time.monotonic() < _forward_not_before.get(host, 0):
        print(f"  ! {label} deferred: provider cooldown", file=sys.stderr)
        return None
    if left is not None and left < MIN_LEFT:
        print(f"  ! {label} not asked: the run's deadline", file=sys.stderr)
        return None
    try:
        timeout = TIMEOUT if timeout_s is None else float(timeout_s)
        if left is not None:
            timeout = min(timeout, left)
        # The short forward refresh must keep room for later retry rounds.
        # requests applies a scalar separately to connect and read.
        if timeout_s is not None:
            timeout = (min(3.0, timeout / 2), timeout / 2)
        # Forward retries reuse TCP/TLS connections instead of opening a new
        # connection for every city group. Existing test fakes, timeouts,
        # missing-city rounds and provider Retry-After gates still apply.
        if timeout_s is not None:
            from common import _get as pooled_get
            r = pooled_get(url, params=params, timeout=timeout)
        else:
            r = requests.get(url, params=params, timeout=timeout)
        if timeout_s is not None and r.status_code in {429, 503}:
            value = (getattr(r, 'headers', None) or {}).get('Retry-After')
            wait = 0.0
            try:
                wait = float(value)
            except (TypeError, ValueError):
                try:
                    until = parsedate_to_datetime(value)
                    if until.tzinfo is None:
                        until = until.replace(tzinfo=dt.timezone.utc)
                    wait = (until - dt.datetime.now(dt.timezone.utc)).total_seconds()
                except (TypeError, ValueError, OverflowError):
                    pass
            if math.isfinite(wait) and wait > 0:
                _forward_not_before[host] = time.monotonic() + wait
        if r.status_code == 400:
            print(f"  ! {label} 400: {r.text[:200]}", file=sys.stderr)
            return None
        r.raise_for_status()
        return r.json()
    except Exception as e:                             # timeout, reset, 429, 5xx
        print(f"  ! {label} unreached: {str(e)[:120]}", file=sys.stderr)
        return None


PARTS = ("heating", "models")


def _places(cities):
    return {"latitude": ",".join(str(c["latitude"]) for c in cities),
            "longitude": ",".join(str(c["longitude"]) for c in cities)}


def _per_place(js, cities, label):
    """One answer per city, in the order asked, or None. Open-Meteo answers a
    single place with an object and several with a list."""
    if js is None:
        return None
    answers = [js] if isinstance(js, dict) else js
    if not isinstance(answers, list) or len(answers) != len(cities):
        print(f"  ! {label}: {len(answers) if isinstance(answers, list) else 'no'} answers "
              f"for {len(cities)} places", file=sys.stderr)
        return None
    return answers


def _label(cities, what):
    return f"{cities[0]['city_key']}..{cities[-1]['city_key']} ({len(cities)}) {what}"


def previous_request(cities, part, start, end):
    """One part's request to the Previous Runs API for a chunk of cities: UTC
    hours from the day before `start` to the day after `end`, so every local
    day between them is whole whatever the city's offset. A list of answers,
    one per city, or None."""
    base = dict(_places(cities), timezone="GMT", start_date=(start - dt.timedelta(days=1)).isoformat(),
                end_date=(end + dt.timedelta(days=1)).isoformat())
    if part == "heating":
        params = dict(base, hourly=",".join(f"{v}_previous_day{l}" for v in HEATING for l in LEADS))
    else:
        params = dict(base, hourly=",".join(f"temperature_2m_previous_day{l}" for l in LEADS),
                      models=",".join(MODELS))
    label = _label(cities, f"previous {part}")
    return _per_place(_get(PREVIOUS_API, params, label), cities, label)


def current_request(cities, part, timeout_s=None, extra_hourly=()):
    base = dict(_places(cities), timezone="GMT",
                forecast_days=4)        # UTC days: enough for local day+2 at any offset
    if part == "heating":
        params = dict(base, hourly=",".join(dict.fromkeys((*HEATING, *extra_hourly))))
        if extra_hourly:
            params.update(past_days=1, wind_speed_unit="kmh", precipitation_unit="mm", temperature_unit="celsius")
    else:
        params = dict(base, hourly="temperature_2m", models=",".join(MODELS))
    label = _label(cities, f"current {part}")
    answer = (_get(CURRENT_API, params, label) if timeout_s is None else
              _get(CURRENT_API, params, label, timeout_s=timeout_s))
    return _per_place(answer, cities, label)


def fetch_each(ask, cities, rounds=None):
    """[(city, (heating, models))] in `cities` order, a part never answered
    None. ask(chunk, part) makes one request for a chunk of CHUNK cities and
    gives one answer per city, or None. Every chunk's parts are asked once,
    then the missing ones alone again after each of RETRY_WAITS while the
    deadline leaves time (common.ask_in_rounds); `rounds`, a list, gets each
    round's counts."""
    from common import ask_in_rounds
    chunks = [cities[i:i + CHUNK] for i in range(0, len(cities), CHUNK)]
    keys = [(k, part) for k in range(len(chunks)) for part in PARTS]
    answers, done = ask_in_rounds(keys, lambda key: ask(chunks[key[0]], key[1]), WORKERS, RETRY_WAITS,
                                  _left, MIN_LEFT)
    if rounds is not None:
        rounds.extend(done)
    out = []
    for k, chunk in enumerate(chunks):
        got = [answers.get((k, part)) or [None] * len(chunk) for part in PARTS]
        out += [(city, (got[0][j], got[1][j])) for j, city in enumerate(chunk)]
    return out


def forward_rows(cities, fetched_at=None, rounds=None):
    """Tomorrow's and the day after's rows from each model's current run."""
    fetched_at = fetched_at or dt.datetime.now(dt.timezone.utc)
    bm, md, missing = [], [], []
    for city, (h, m) in fetch_each(current_request, cities, rounds):
        if h is None or m is None:
            missing.append(city["city_key"])
        b, x = current_rows(city["city_key"], h, m, fetched_at, city["timezone"])
        bm += b
        md += x
    return bm, md, missing


# ---------------------------------------------------------------------------
# the files
# ---------------------------------------------------------------------------
def read_rows(path):
    private = os.environ.get('AD4_PRIVATE_TRAINING_ROOT')
    if private:
        from private_archive_read import verify_file
        verify_file(path, root=private, commit=os.environ.get('AD4_PRIVATE_TRAINING_COMMIT', ''))
    if not os.path.exists(path):
        return []
    with gzip.open(path, "rt", newline="") as f:
        rd = csv.reader(f)
        next(rd)
        return [row for row in rd]


def write_rows(path, header, rows):
    if os.environ.get('AD4_PRIVATE_TRAINING_ROOT'):
        raise ValueError('A pinned private training reader cannot write its snapshot')
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    os.replace(tmp, path)


def _text(row):
    """One spelling per number, the record's: a whole number without '.0'
    (the record was first written through JSON, which drops it)."""
    def one(v):
        if v is None:
            return ""
        if isinstance(v, float):
            return str(int(v)) if v.is_integer() else repr(v)
        return str(v)
    return [one(v) for v in row]


def hourly_day1_rows(city_key, heating_js, before):
    """Hourly lead-1 rows before `before` (naive UTC), with a temperature and
    the seven HEATING values in HOURLY_HEADER order. Ordinary answers are UTC;
    supplemental local-hour answers carry their fixed utc_offset_seconds.
    """
    h = (heating_js or {}).get("hourly") or {}
    offset = dt.timedelta(seconds=(heating_js or {}).get("utc_offset_seconds", 0))
    cols = [h.get(f"{v}_previous_day1") or [] for v in HEATING]
    out = []
    for i, t in enumerate(h.get("time") or []):
        stamp = dt.datetime.fromisoformat(t) - offset
        vals = [c[i] if i < len(c) else None for c in cols]
        if stamp >= before or vals[0] is None:
            continue
        out.append([city_key, stamp.strftime("%Y-%m-%dT%H:%M"), *vals])
    return out


def record_grid_hourly(cities, grids, start, end, before, rounds):
    """Extend non-:00 records from actual local-hour forecasts, never by
    relabelling/interpolating a UTC answer. Reuse the run's deadline, retry
    waits and single-worker policy; a failed supplemental ask is partial.
    Daily feature aggregates continue to read the ordinary UTC answers.
    """
    from common import ask_in_rounds
    selected = [c for c in cities if grids.get(c["city_key"], 0) != 0]
    chunks = [selected[i:i + CHUNK] for i in range(0, len(selected), CHUNK)]
    if not chunks:
        return [], []

    def ask(k):
        chunk = chunks[k]
        params = dict(_places(chunk), timezone="auto", start_date=(start - dt.timedelta(days=1)).isoformat(),
                      end_date=(end + dt.timedelta(days=1)).isoformat(),
                      hourly=",".join(f"{v}_previous_day1" for v in HEATING))
        label = _label(chunk, "record-grid hourly")
        answers = _per_place(_get(PREVIOUS_API, params, label), chunk, label)
        if answers is None:
            return None
        rows = []
        try:
            for city, answer in zip(chunk, answers):
                offset = answer.get("utc_offset_seconds")
                if not isinstance(offset, (int, float)) or isinstance(offset, bool):
                    raise ValueError("missing numeric UTC offset")
                stamps = [dt.datetime.fromisoformat(t) for t in answer["hourly"]["time"]]
                if any(b - a != dt.timedelta(hours=1) for a, b in zip(stamps, stamps[1:])):
                    raise ValueError("local hours are not evenly spaced")
                made = hourly_day1_rows(city["city_key"], answer, before)
                if not made or any(dt.datetime.fromisoformat(r[1]).minute != grids[city["city_key"]] for r in made):
                    raise ValueError("no usable hours on the recorded grid")
                rows.extend(made)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            print(f"  ! {label}: {exc}", file=sys.stderr)
            return None
        return rows

    answers, done = ask_in_rounds(list(range(len(chunks))), ask, WORKERS, RETRY_WAITS, _left, MIN_LEFT)
    rounds.extend(done)
    rows = [r for k in sorted(answers) for r in answers[k]]
    missing = [c["city_key"] for k, chunk in enumerate(chunks) if k not in answers for c in chunk]
    return rows, missing


def append_hourly(existing, new):
    """New hours are added; a row already in the record is never rewritten. An
    hour asked again is compared value by value: the same counts as identical,
    a difference is returned to be reported, not merged. An hour off its
    city's grid (the minute its rows already have) is counted, not added.
    Returns (rows sorted by city and hour, added, identical, differing keys,
    off-grid hours)."""
    by = {(r[0], r[1]): r for r in existing}
    grid = {r[0]: r[1][14:16] for r in existing}
    added, same, differ, off = 0, 0, [], 0

    def nums(row):
        return [float(x) if x != "" else None for x in row[2:]]
    for r in new:
        t = _text(r)
        if grid.get(t[0], t[1][14:16]) != t[1][14:16]:
            off += 1
            continue
        old = by.get((t[0], t[1]))
        if old is None:
            by[(t[0], t[1])] = t
            added += 1
        elif nums(old) == nums(t):
            same += 1
        else:
            differ.append((t[0], t[1]))
    return [by[k] for k in sorted(by)], added, same, differ, off


def hourly_record_boundary(today, cities):
    """UTC end of the previous calendar date in every active city's zone.

    The old UTC-midnight cutoff truncated late American local-day forecasts.
    These are lead-one forecasts, not observations from an unfinished day.
    """
    ends = [dt.datetime.combine(today, dt.time())]
    for city in cities:
        end = dt.datetime.combine(today, dt.time(), ZoneInfo(city["timezone"]))
        ends.append(end.astimezone(dt.timezone.utc).replace(tzinfo=None))
    return max(ends)


def merge(existing, new, key_len):
    """Rows keyed by their first `key_len` columns; a new row replaces the old
    one with the same key (a run re-read later is the same run). Sorted."""
    by = {tuple(r[:key_len]): r for r in existing}
    for r in new:
        t = _text(r)
        by[tuple(t[:key_len])] = t
    return [by[k] for k in sorted(by)]


def main(argv=None, now=None):
    """`now` (an aware UTC datetime) is for tests; the job reads the clock."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=APPEND_DAYS)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    from common import get_cities, log_run
    global _deadline
    _deadline = time.monotonic() + RUN_SECONDS

    today = (now or dt.datetime.now(dt.timezone.utc)).date()
    start, end = today - dt.timedelta(days=args.days), today - dt.timedelta(days=1)
    cities = [c for c in get_cities() if c.get("latitude") is not None and c.get("timezone")
              and c.get("status", "active") == "active"]
    before = hourly_record_boundary(today, cities)
    request_end = max(end, (before - dt.timedelta(microseconds=1)).date())
    old_hr = read_rows(HOURLY_FILE)
    grids = {r[0]: dt.datetime.fromisoformat(r[1]).minute for r in old_hr}
    bm, md, hourly, missing, rounds = [], [], [], [], []
    for city, (h, m) in fetch_each(lambda chunk, part: previous_request(chunk, part, start, request_end), cities, rounds):
        if h is None or m is None:
            missing.append(city["city_key"])
        b, x = previous_rows(city["city_key"], h, m, city["timezone"], start.isoformat(), end.isoformat())
        bm += b
        md += x
        if grids.get(city["city_key"], 0) == 0:
            hourly += hourly_day1_rows(city["city_key"], h, before)
    grid_rounds = []
    extra, hourly_missing = record_grid_hourly(cities, grids, start, end, before, grid_rounds)
    hourly += extra
    old_bm, old_md = read_rows(BEST_MATCH_FILE), read_rows(MODELS_FILE)
    new_bm, new_md = merge(old_bm, bm, 3), merge(old_md, md, 4)
    new_hr, hr_added, hr_same, hr_differ, hr_off = append_hourly(old_hr, hourly)
    detail = {"from": start.isoformat(), "to": end.isoformat(), "cities": len(cities),
              "hourly_before_utc": before.isoformat(), "request_to_utc": request_end.isoformat(),
              "unreached": missing, "best_match_rows": len(bm), "model_rows": len(md),
              "best_match_total": len(new_bm), "models_total": len(new_md), "rounds": rounds,
              "hourly_added": hr_added, "hourly_identical": hr_same, "hourly_differ": len(hr_differ),
              "hourly_differ_first": hr_differ[:5], "hourly_off_grid": hr_off, "hourly_total": len(new_hr),
              "hourly_unreached": hourly_missing, "hourly_grid_rounds": grid_rounds}
    print(detail)
    if args.dry_run:
        return 0
    write_rows(BEST_MATCH_FILE, BEST_MATCH_HEADER, new_bm)
    write_rows(MODELS_FILE, MODELS_HEADER, new_md)
    write_rows(HOURLY_FILE, HOURLY_HEADER, new_hr)
    status = "error" if cities and len(missing) == len(cities) else ("partial" if missing or hourly_missing else "ok")
    log_run(JOB, status, len(bm) + len(md), detail)
    return 0 if status != "error" else 1


if __name__ == "__main__":
    sys.exit(main())
