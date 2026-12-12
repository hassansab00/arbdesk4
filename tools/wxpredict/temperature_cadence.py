"""Measure temperature peak loss from coarser sampling of frozen forecasts."""
import collections
import random
from decimal import Decimal
from statistics import mean

from wxpredict import temperature_evaluation as scoring, temperature_model as model
from wxpredict import temperature_points as points


def sampled_peaks(hours, step):
    """One maximum per UTC phase over the same complete station-local day."""
    return [max(model.number(h['values'][0]) for h in hours if h['utc'] // 3600 % step == phase)
            for phase in range(step)]


def scores(record, centre, winner, actual):
    from metar_contract import rounded_unit

    sigma = model.PRIOR_SIGMA
    floor = record.get('floor_c')
    result = scoring.metrics(model.distribution(record, centre, sigma), winner)
    # A distribution can favour a different band from the rounded point,
    # particularly near an open tail. Report both on the same cases.
    point_c = max(centre, floor) if floor is not None else centre
    rounded = rounded_unit(Decimal(str(point_c)), record['unit'])
    lo, hi = record['bounds'][record['band_ids'].index(winner)]
    point_hit = (lo is None or rounded >= lo) and (hi is None or rounded < hi)
    result = dict(bucket_hit=result['hit'], rounded_peak_hit=int(point_hit), brier=result['brier'])
    if actual is not None:
        result.update(model.point_metrics(centre, sigma, actual, floor))
        radius = sigma * model.NORMAL.inv_cdf(.9)
        low, high = centre - radius, centre + radius
        if floor is not None:
            low, high = max(low, floor), max(high, floor)
        result['interval80_coverage'] = int(low <= actual <= high)
    return result


def summarize(rows, replicates=0):
    """Average over phases within each call, then compare paired calls."""
    summary = dict(calls=len(rows), dates=len({r['date'] for r in rows}),
                   point_calls=sum('absolute_error_c' in r['hourly'] for r in rows))
    summary['mean_peak_deficit_c'] = mean(r['deficit'] for r in rows) if rows else None
    summary['metrics'] = {}
    for metric in ('bucket_hit', 'rounded_peak_hit', 'brier', 'absolute_error_c', 'crps_c', 'interval80_coverage'):
        paired = [r for r in rows if metric in r['hourly']]
        if not paired:
            continue
        hourly = mean(r['hourly'][metric] for r in paired)
        coarse = mean(r['coarse'][metric] for r in paired)
        result = dict(pairs=len(paired), hourly=hourly, coarse_phase_mean=coarse,
                      coarse_minus_hourly=coarse-hourly)
        by_date = collections.defaultdict(list)
        for row in paired:
            by_date[row['date']].append(row['coarse'][metric]-row['hourly'][metric])
        if replicates and len(by_date) >= 2:
            blocks = [(sum(v), len(v)) for _, v in sorted(by_date.items())]
            rng = random.Random(470)
            differences = []
            for _ in range(replicates):
                sample = rng.choices(blocks, k=len(blocks))
                differences.append(sum(v[0] for v in sample)/sum(v[1] for v in sample))
            differences.sort()
            result['paired_date_bootstrap_95'] = [differences[int(.025*replicates)],
                                                  differences[int(.975*replicates)]]
        summary['metrics'][metric] = result
    return summary


def evaluate(items, evidence, now, *, replicates=2000):
    """Evaluate one trial already checked by temperature_evaluation.evaluate_trial."""
    by_key = {}
    for point in evidence:
        key = point['city_key'], str(point['for_date'])
        if key in by_key and by_key[key] != point:
            raise ValueError('ambiguous current point evidence')
        by_key[key] = point
    groups = {slot: {step: [] for step in (3, 6)} for slot in model.SLOTS}
    exclusions = {slot: collections.Counter() for slot in model.SLOTS}
    for item in items:
        call, score = item['call'], item.get('score')
        slot = call['checkpoint']
        if not score:
            exclusions[slot]['pending_outcome'] += 1
            continue
        record = call['record']
        hourly = record['hourly']
        if hourly.get('provenance') != 'atomic_current_snapshot':
            exclusions[slot]['mixed_or_unknown_hourly_provenance'] += 1
            continue
        model.validate(record)
        winner = score['winner_band_id']
        actual = None
        point = by_key.get((record['city'], record['date']))
        if point is None:
            exclusions[slot]['missing_verified_point'] += 1
        else:
            try:
                actual = points.measured_point(point, record, winner, now)
                if record.get('floor_c') is not None and actual < record['floor_c']:
                    raise ValueError('point contradicts frozen observation floor')
            except (ValueError, KeyError, TypeError, OSError, EOFError):
                exclusions[slot]['invalid_verified_point'] += 1
                actual = None
        hours = hourly['hours']
        full_peak = max(model.number(h['values'][0]) for h in hours)
        full_scores = scores(record, full_peak, winner, actual)
        for step, rows in groups[slot].items():
            peaks = sampled_peaks(hours, step)
            variants = [scores(record, peak, winner, actual) for peak in peaks]
            rows.append(dict(city=record['city'], date=record['date'], deficit=full_peak-mean(peaks),
                             hourly=full_scores, coarse={k: mean(v[k] for v in variants) for k in full_scores}))
    result = {}
    for slot, cadences in groups.items():
        result[slot] = dict(exclusions=dict(exclusions[slot]), comparisons={})
        for step, rows in cadences.items():
            cities = collections.defaultdict(list)
            for row in rows:
                cities[row['city']].append(row)
            result[slot]['comparisons'][str(step)] = dict(
                **summarize(rows, replicates), by_city={c: summarize(v) for c, v in sorted(cities.items())})
    return dict(method='same frozen hourly forecast, all UTC sampling phases averaged within call',
                point_target='verified routine-METAR sampled maximum, when available',
                standard_deviation_c=model.PRIOR_SIGMA, by_horizon=result)
