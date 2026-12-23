"""The routine-report temperature contract, separate from all-report weather.

Only contracts explicitly naming AWC's raw METAR endpoint use this definition.
Older WRH contracts and their frozen records keep their original definition.
"""
from __future__ import annotations

import calendar
import datetime as dt
import re
from decimal import Decimal, ROUND_FLOOR
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

AWC_URL = re.compile(r"https://aviationweather\.gov/api/data/metar\?[^\s<>\\]+", re.I)
HEADER = re.compile(r"^(?:(METAR|SPECI)\s+)?(?:COR\s+)?([A-Z0-9]{4})\s+(?:COR\s+)?(\d{2})(\d{2})(\d{2})Z(?:\s|$)")
STATION_PREFIX = re.compile(r"^(?:(?:METAR|SPECI)\s+)?(?:COR\s+)?([A-Z0-9]{4})(?:\s|$)")
T_GROUP = re.compile(r"(?<!\S)T([01])(\d{3})\d{4}(?!\S)")
BODY_TEMP = re.compile(r"(?<!\S)(M?\d{2})/(?:M?\d{2}|//)?(?!\S)")


def source_url(rules: str) -> str | None:
    match = AWC_URL.search(rules.replace("\\n", "\n"))
    return match.group().rstrip(".,)") if match else None


def source_parameters(url: str) -> tuple[str, dt.datetime]:
    parsed = urlsplit(url)
    q = parse_qs(parsed.query)
    if (parsed.scheme != "https" or parsed.netloc != "aviationweather.gov"
            or parsed.path != "/api/data/metar" or parsed.fragment
            or set(q) != {"ids", "format", "date", "hours"}
            or any(len(v) != 1 for v in q.values())
            or not re.fullmatch(r"[A-Z0-9]{4}", q["ids"][0].upper())
            or q["format"] != ["raw"]
            or not re.fullmatch(r"(?:[1-9]|[1-3][0-9]|4[0-8])", q["hours"][0])):
        raise ValueError("Unsupported AWC contract source parameters")
    at = dt.datetime.fromisoformat(q["date"][0].replace("Z", "+00:00"))
    if at.tzinfo is None or at.utcoffset() != dt.timedelta(0):
        raise ValueError("AWC source date must specify UTC")
    return q["ids"][0].upper(), at


def validate_window(url: str, for_date: dt.date, timezone: str):
    """The saved source may include padding, but must cover the whole local day."""
    station, anchor = source_parameters(url)
    zone = ZoneInfo(timezone)
    start = dt.datetime.combine(for_date, dt.time(), zone).astimezone(dt.timezone.utc)
    end = dt.datetime.combine(for_date + dt.timedelta(days=1), dt.time(), zone).astimezone(dt.timezone.utc)
    hours = int(parse_qs(urlsplit(url).query)['hours'][0])
    if anchor < end or anchor - dt.timedelta(hours=hours) > start:
        raise ValueError('AWC source window does not cover the target local day')
    return station, anchor


def temperature_c(report: str, routine_only: bool = True) -> Decimal | None:
    """SPECI is never qualifying; T+exactly eight digits wins over the body.

    This does not infer routine status from a report's minute, pressure or COR.
    The source's report text, including an absent METAR label, is decisive.
    """
    text = report.strip().rstrip("=").strip()
    if routine_only and text.startswith("SPECI"):
        return None
    body, separator, remarks = text.partition(" RMK ")
    matches = list(T_GROUP.finditer(remarks)) if separator else []
    if len(matches) > 1:
        raise ValueError("Ambiguous hourly temperature remarks")
    if matches:
        m = matches[0]
        return Decimal(m[2]) / 10 * (-1 if m[1] == "1" else 1)
    m = BODY_TEMP.search(body)
    if m is None:
        return None
    return Decimal(m[1][1:]) * -1 if m[1].startswith("M") else Decimal(m[1])


def stated_temperatures_c(report: str) -> list[Decimal]:
    """Every temperature a report could be stating: each T group and the body's."""
    body, _, remarks = report.strip().rstrip("=").strip().partition(" RMK ")
    values = [Decimal(x[2]) / 10 * (-1 if x[1] == "1" else 1) for x in T_GROUP.finditer(remarks)]
    m = BODY_TEMP.search(body)
    if m:
        values.append(Decimal(m[1].replace("M", "-")))
    return values


def refuse_decisive_ambiguity(rows, selected):
    """Raise unless every ambiguous routine report is below the day's high.

    selected: the day's readable routine rows. A report stating several
    temperatures cannot change the maximum when all of them are below it.
    """
    for row in rows:
        values = row.get("ambiguous_c")
        if values is None or not row["routine"]:
            continue
        if not values or not selected or max(values) >= max(r["temp_c"] for r in selected):
            raise ValueError("Ambiguous hourly temperature remarks")


def rounded_unit(celsius: Decimal, unit: str) -> int:
    value = celsius * Decimal(9) / 5 + 32 if unit == "F" else celsius
    if unit not in ("C", "F"):
        raise ValueError("Unknown market unit")
    return int((value + Decimal("0.5")).to_integral_value(rounding=ROUND_FLOOR))


def raw_reports(raw: bytes, station: str, reference: dt.datetime, *, strict=True, skipped=None,
                target_day: tuple[ZoneInfo, dt.date] | None = None):
    """Parse AWC's current raw response, refusing conflicting duplicate times.

    METAR times omit month/year. The source query's dated UTC anchor selects
    the nearest month, including year transitions. No station substitution.

    With target_day (zone, local date), a report whose temperature is
    ambiguous keeps its time and routine status with no temperature. On the
    target date it also carries ambiguous_c, every temperature it could be
    stating; the caller must refuse the day unless none of them could be its
    high (refuse_decisive_ambiguity).
    """
    text = raw.decode("utf-8-sig").strip()
    if sum(bool(line.strip()) for line in text.splitlines()) >= 400:
        raise ValueError('AWC response reached its documented result limit')
    rows = {}
    conflicted=set()
    for line in text.splitlines():
        line = line.strip().rstrip("=").strip()
        if not line:
            continue
        m = HEADER.match(line)
        if m is None and not strict:
            prefix=STATION_PREFIX.match(line)
            if prefix and prefix[1]==station:
                if skipped is not None: skipped.append('unreadable observation time')
                continue
        if m is None or m[2] != station:
            raise ValueError("AWC response contains an unrecognized report or wrong station")
        day, hour, minute = map(int, m.group(3, 4, 5))
        candidates = []
        for shift in (-1, 0, 1):
            month_index = reference.year * 12 + reference.month - 1 + shift
            year, month0 = divmod(month_index, 12)
            if day <= calendar.monthrange(year, month0 + 1)[1]:
                candidates.append(dt.datetime(year, month0 + 1, day, hour, minute, tzinfo=dt.timezone.utc))
        when = min(candidates, key=lambda x: abs((x - reference).total_seconds()))
        if abs((when - reference).total_seconds()) > 4 * 86400:
            raise ValueError("AWC report is outside the requested date window")
        if when in rows and rows[when]["raw"] != line:
            if not strict:
                rows.pop(when)
                conflicted.add(when)
                if skipped is not None: skipped.append('conflicting observation time')
                continue
            raise ValueError("AWC shows conflicting reports for one observation time")
        if when in conflicted: continue
        ambiguous = None
        try:
            temp, weather_temp = temperature_c(line), temperature_c(line, routine_only=False)
        except ValueError:
            if target_day is None:
                raise
            temp = weather_temp = None
            if when.astimezone(target_day[0]).date() == target_day[1]:
                ambiguous = stated_temperatures_c(line)
        rows[when] = {"when": when, "routine": m[1] != "SPECI",
                      "temp_c": temp, "weather_temp_c": weather_temp, "raw": line}
        if ambiguous is not None:
            rows[when]["ambiguous_c"] = ambiguous
    return [rows[k] for k in sorted(rows)]
