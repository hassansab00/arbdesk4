"""Does a served call know anything the market's prices did not, at the same instant?

A chronological, out-of-sample replay of saved first calls. For each checkpoint
and each target date it fits, on the dates before that date only (a rolling
window), three bounded transforms and scores them on that date:

  tempered model    p^t, renormalised (is the served spread right?)
  tempered market   q^a, renormalised (q = the book's mid at the call)
  fused             q^a * p^b, renormalised (does the call add to the price?)

The question that decides whether a calibration change can help a checkpoint is
the gain of `fused` over `tempered market`, per date, with a bootstrap interval
over dates: when its lower 90% bound is not above zero, the served call carries
no information the prices at that instant did not, and no recalibration of its
spread will change that. A gain from `tempered model` over the raw call says
the spread itself is off.

Nothing learned is evaluated on data it learned from (rule 11): a date is scored
only with exponents fitted on earlier dates, and the first MIN_FIT_DATES dates
are never scored. This is a report. It changes no setting, model or row, and it
reads only the mirror files under --root (the private archive's layout, or
AD4_PRIVATE_TRAINING_ROOT); it writes only --out. Its output is derived from
private calls and quotes, so it is never written into this repository.

    python3 tools/wxpredict/market_information.py --root <archive> --out <file>
"""
import argparse
import collections
import csv
import datetime as dt
import glob
import gzip
import json
import math
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from wxpredict import common  # noqa: E402

CHECKPOINTS = ("d1_eve", "day_ahead", "morning", "noon", "prepeak_2h", "prepeak_1h", "postpeak_1h")
FLOOR = 0.0005          # a quoted bucket with no bid is not impossible
MODEL_FLOOR = 1e-6
MIN_FIT_DATES = 10      # dates before the first scored date
WINDOW_DATES = 30       # rolling fit window
MARKET_GRID = tuple(x / 10 for x in range(4, 15))       # a in 0.4..1.4
MODEL_GRID = tuple(x / 20 for x in range(0, 21))        # b in 0..1.0
TEMPER_GRID = tuple(x / 20 for x in range(10, 41))      # t in 0.5..2.0
BOOTSTRAP = 2000
csv.field_size_limit(2 ** 31 - 1)


def _json(value):
    if value in (None, ""):
        return None
    return json.loads(value) if isinstance(value, str) else value


def _rows(root, table):
    """The newest mirrored copy of every row (later files win by id)."""
    out = {}
    for path in sorted(glob.glob(os.path.join(root, "data", "mirror", table, "*.csv.gz"))):
        with gzip.open(path, "rt", newline="") as fh:
            for row in csv.DictReader(fh):
                out[row.get("checkpoint_id") or ("#", len(out))] = row
    return list(out.values())


def book_mark(bid, ask, last):
    """public.book_mark (supabase/migrations/20260926090000): the mid of a
    two-sided book, else the last trade held inside the quoted side, else None.
    The same number the outcome banker uses to call a book complete."""
    if bid is not None and ask is not None:
        return (bid + ask) / 2
    if last is None:
        return None
    if ask is not None:
        return min(last, ask)
    if bid is not None:
        return max(last, bid)
    return last


def mid_prices(market, buckets):
    """The book's mark for each bucket, floored and renormalised, or None."""
    market = _json(market)
    if not market or set(map(str, market)) != set(buckets):
        return None
    q = {}
    for band, quote in market.items():
        quote = quote or {}
        num = lambda k: None if quote.get(k) is None else float(quote[k])  # noqa: E731
        mark = book_mark(num("bid"), num("ask"), num("last"))
        if mark is None:
            return None             # an unpriced bucket is not a price of zero
        q[str(band)] = mark
    if any(not math.isfinite(v) or v < 0 for v in q.values()) or sum(q.values()) <= 0:
        return None
    total = sum(q.values())
    q = {k: max(v / total, FLOOR) for k, v in q.items()}
    total = sum(q.values())
    return {k: v / total for k, v in q.items()}


def calls(checkpoints, outcomes, start=None):
    """{checkpoint: {date: [(market, model, winner)]}} for settled first calls."""
    facts = {str(o["checkpoint_id"]): o for o in outcomes}
    first = {}
    for p in checkpoints:
        if p.get("checkpoint") not in CHECKPOINTS or (start and str(p["target_date"]) < start):
            continue
        key = (p["city_key"], str(p["target_date"]), p["checkpoint"])
        rank = (str(p["decided_at"]), str(p["checkpoint_id"]))
        if key not in first or rank < first[key][0]:
            first[key] = (rank, p)
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    excluded = collections.Counter()
    for (_, date, checkpoint), (_, p) in sorted(first.items()):
        fact = facts.get(str(p["checkpoint_id"]))
        if not fact or not fact.get("winner_band_id"):
            excluded["not_settled"] += 1
            continue
        if str(fact.get("market_complete")).lower() not in ("true", "t", "1"):
            excluded["market_incomplete"] += 1
            continue
        probs = _json(p.get("probs"))
        if not probs:
            excluded["no_probs"] += 1
            continue
        model = {str(k): float(v) for k, v in probs.items()}
        if any(not math.isfinite(v) or not 0 <= v <= 1 for v in model.values()) or abs(sum(model.values()) - 1) > 1e-3:
            excluded["invalid_probs"] += 1
            continue
        market = mid_prices(p.get("market"), model)
        if market is None:
            excluded["no_matching_book"] += 1
            continue
        winner = str(fact["winner_band_id"])
        if winner not in model:
            excluded["winner_not_on_ladder"] += 1
            continue
        model = {k: max(v, MODEL_FLOOR) for k, v in model.items()}
        out[checkpoint][date].append((market, model, winner))
    return out, dict(excluded)


def nll(market, model, winner, a, b):
    """-log P(winner) under q^a * p^b, renormalised."""
    z = {k: a * math.log(market[k]) + b * math.log(model[k]) for k in market}
    top = max(z.values())
    return -(z[winner] - top - math.log(sum(math.exp(v - top) for v in z.values())))


def _totals(rows, grid):
    """Summed loss of `rows` at each grid point (each date is summed once)."""
    return [sum(nll(q, p, w, *ab) for q, p, w in rows) for ab in grid]


def _fit(totals, grid):
    """The grid point with the least loss over the summed dates (ties: smallest)."""
    sums = [sum(col) for col in zip(*totals)]
    return min(zip(sums, grid))[1]


def _interval(gains, seed):
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(gains, k=len(gains))) for _ in range(BOOTSTRAP))
    return [round(means[int(0.05 * BOOTSTRAP)], 4), round(means[int(0.95 * BOOTSTRAP) - 1], 4)]


def replay(by_date, min_fit=MIN_FIT_DATES, window=WINDOW_DATES, seed=11):
    """Score each date after the first `min_fit` with exponents fitted before it."""
    dates = sorted(by_date)
    fused_grid = [(a, b) for a in MARKET_GRID for b in MODEL_GRID]
    temper_grid = [(0.0, t) for t in TEMPER_GRID]
    # The control can make every market-only transform the fusion can: a call
    # that copies the price turns q^a * p^b into q^(a+b), so tempering the
    # price alone is never credited to the call.
    market_grid = [(a, 0.0) for a in sorted({round(a + b, 6) for a, b in fused_grid})]
    grids = (fused_grid, temper_grid, market_grid)
    totals = {d: [_totals(by_date[d], g) for g in grids] for d in dates}
    per_date, fitted = [], []
    for i, date in enumerate(dates):
        if i < min_fit:
            continue
        past = dates[max(0, i - window):i]
        fused, tempered, market_a = (_fit([totals[d][j] for d in past], g) for j, g in enumerate(grids))
        rows = by_date[date]
        mean = lambda ab: statistics.fmean(nll(q, p, w, *ab) for q, p, w in rows)  # noqa: E731
        per_date.append({"date": date, "calls": len(rows),
                         "model": mean((0.0, 1.0)), "tempered_model": mean(tempered),
                         "market": mean((1.0, 0.0)), "tempered_market": mean(market_a),
                         "fused": mean(fused)})
        fitted.append({"date": date, "t": tempered[1], "a": fused[0], "b": fused[1], "market_a": market_a[0]})
    if not per_date:
        return {"scored_dates": 0, "calls": 0, "fit_dates": len(dates),
                "verdict": "insufficient dates"}
    avg = lambda key: round(statistics.fmean(r[key] for r in per_date), 4)  # noqa: E731
    adds = [r["tempered_market"] - r["fused"] for r in per_date]
    spread = [r["model"] - r["tempered_model"] for r in per_date]
    adds_ci, spread_ci = _interval(adds, seed), _interval(spread, seed + 1)
    return {
        "scored_dates": len(per_date), "first_scored": per_date[0]["date"], "last_scored": per_date[-1]["date"],
        "calls": sum(r["calls"] for r in per_date),
        "nll": {k: avg(k) for k in ("model", "tempered_model", "market", "tempered_market", "fused")},
        "model_adds_over_market": {"mean": round(statistics.fmean(adds), 4), "ci90": adds_ci},
        "spread_tempering_gain": {"mean": round(statistics.fmean(spread), 4), "ci90": spread_ci},
        "fitted_first": fitted[0], "fitted_last": fitted[-1],
        "verdict": ("call adds information beyond the price" if adds_ci[0] > 0
                    else "no measured information beyond the price"),
        "spread_verdict": ("spread miscalibrated: tempering helps out of sample" if spread_ci[0] > 0
                           else "no measured spread gain from tempering"),
    }


def run(root, start=None, checkpoints=CHECKPOINTS):
    data, excluded = calls(_rows(root, "prediction_checkpoints"), _rows(root, "fact_checkpoint_outcome"), start)
    return {"made": dt.datetime.now(dt.timezone.utc).isoformat(), "start": start,
            "min_fit_dates": MIN_FIT_DATES, "window_dates": WINDOW_DATES,
            "excluded": excluded, "changes_serving": False,
            "checkpoints": {cp: replay(data[cp]) for cp in checkpoints if cp in data}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=common.DATA_ROOT, help="tree holding data/mirror/ (the private archive)")
    ap.add_argument("--out", required=True, help="where to write the report; never inside this repository")
    ap.add_argument("--start", help="first target date to read (YYYY-MM-DD)")
    ap.add_argument("--checkpoint", action="append", choices=CHECKPOINTS)
    args = ap.parse_args(argv)
    out = os.path.abspath(args.out)
    if out == common.ROOT or out.startswith(common.ROOT + os.sep):
        ap.error("--out is inside the repository; this report is derived from private calls")
    result = run(args.root, args.start, tuple(args.checkpoint or CHECKPOINTS))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as fh:
        json.dump(result, fh, indent=1)
    for cp, r in result["checkpoints"].items():
        if not r["scored_dates"]:
            print(f"{cp}: {r['verdict']} ({r['fit_dates']} dates)")
            continue
        print(f"{cp}: {r['scored_dates']} dates, {r['calls']} calls; nll model {r['nll']['model']} "
              f"market {r['nll']['market']} fused {r['nll']['fused']}; model adds "
              f"{r['model_adds_over_market']['mean']} {r['model_adds_over_market']['ci90']}; "
              f"tempering {r['spread_tempering_gain']['mean']} {r['spread_tempering_gain']['ci90']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
