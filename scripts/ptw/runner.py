"""PolyTherm fitted weather inside ArbDesk4: inputs, labels, fit and the d1_eve forecast.

Pure orchestration over an injected `engine` (the verified private module) and
`store` (scripts/ptw/store.py, or a fake in tests). Nothing here reads a
price, a quote or a market favourite: the store has no such method.

Policy `ad4-ptw-d1eve-v1`, the ArbDesk4 successor of the pinned engine:

- the roster is every active ArbDesk4 city with a station, an IANA zone and
  coordinates (the original fits twelve);
- the forecast is made at each city's own d1_eve freeze, 18:00 local on the
  day before, from the cycles published by then (the original runs once at
  23:30 Beirut for all cities);
- labels are verified venue winners, available from the moment ArbDesk4
  recorded the verification (`markets.resolution_verified_at`), and only
  labels available before the fit's cutoff train it;
- the "52°F to 53°F" label form is read (scripts/ptw/contract.py);
- no observation of the target day can exist at a d1_eve freeze, so the
  observed floor is recorded as not applicable rather than silently absent.
"""
import datetime as dt
import hashlib
import json
import math
from zoneinfo import ZoneInfo

from ptw import contract

POLICY = 'ad4-ptw-d1eve-v1'
CHECKPOINT = 'd1_eve'
FREEZE_LOCAL = (-1, 18, 0)        # the same clock as scripts/tick.py FIXED_LOCAL['d1_eve']
AHEAD_MIN = 190                   # `ahead` asks for a city's cycles from this long before its freeze (three hourly runs)
GRACE_MIN = 75                    # the same window the checkpoint trigger enforces
TRAIN_FIRST_LAG = 32              # labels from D-32 ...
TRAIN_LAST_LAG = 2                # ... through D-2, inclusive (the pinned loader)
FORWARD = 'available-at-freeze'   # cycles fetched at the city's own freeze
AHEAD = 'available-before-freeze'  # the same cycle order, fetched up to AHEAD_MIN before the freeze
BACKFILL = 'polytherm-d1-latest'  # the original D-1 12Z/06Z/00Z order, fetched later (training only)


def sha256_json(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False, default=str).encode()).hexdigest()


def unix(value):
    if value is None or value == '':
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()


def iso(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat()


# --------------------------------------------------------------------------
# roster and clock
# --------------------------------------------------------------------------
def roster(cities):
    """[(city_key, lat, lon, zone, icao)] sorted by city_key; incomplete cities are listed as excluded."""
    keep, excluded = [], []
    for c in cities:
        if c.get('status') != 'active':
            continue
        missing = [k for k in ('icao', 'timezone', 'latitude', 'longitude') if c.get(k) in (None, '')]
        try:
            ZoneInfo(c.get('timezone') or 'invalid/zone')
        except Exception:
            missing.append('valid timezone')
        if missing:
            excluded.append({'city_key': c['city_key'], 'reason': 'missing ' + ', '.join(missing)})
            continue
        keep.append((c['city_key'], float(c['latitude']), float(c['longitude']), c['timezone'], c['icao']))
    keep.sort()
    return keep, excluded


def freeze_time(target_date, zone):
    """(local naive, UTC) of the d1_eve freeze for a local target date."""
    day = dt.date.fromisoformat(str(target_date))
    off, hh, mm = FREEZE_LOCAL
    local = dt.datetime.combine(day + dt.timedelta(days=off), dt.time(hh, mm))
    return local, local.replace(tzinfo=ZoneInfo(zone)).astimezone(dt.timezone.utc)


def local_day_start(target_date, zone):
    return dt.datetime.combine(dt.date.fromisoformat(str(target_date)), dt.time()).replace(
        tzinfo=ZoneInfo(zone)).astimezone(dt.timezone.utc)


def due(now, stations, target_dates, written):
    """[(station, target_date, local, utc)] whose d1_eve freeze fell in the last GRACE_MIN minutes."""
    lo = now - dt.timedelta(minutes=GRACE_MIN)
    out = []
    for station in stations:
        for target in target_dates:
            local, utc = freeze_time(target, station[3])
            if lo < utc <= now and (station[0], str(target)) not in written:
                out.append((station, str(target), local, utc))
    return out


def upcoming(now, stations, target_dates):
    """The same tuples for freezes in the next AHEAD_MIN minutes."""
    out = []
    for station in stations:
        for target in target_dates:
            local, utc = freeze_time(target, station[3])
            if now < utc <= now + dt.timedelta(minutes=AHEAD_MIN):
                out.append((station, str(target), local, utc))
    return out


def off_the_hour(zone, day):
    """True when the zone's local midnight is not a whole UTC hour (Lucknow: +5:30)."""
    return local_day_start(day, zone).minute != 0


def best_input(fresh, ahead):
    """The input a forecast is made from: the one fetched at the freeze unless it lacks a family
    and the one fetched before the freeze has more of them."""
    if ahead is None or fresh.get('complete'):
        return fresh
    more = (bool(ahead.get('complete')), len(ahead.get('maxima_c') or {})) > (False, len(fresh.get('maxima_c') or {}))
    return ahead if more else fresh


# --------------------------------------------------------------------------
# inputs
# --------------------------------------------------------------------------
def input_row(engine, station, day, packets, receipts, purpose, cycle_policy, captured_at, attempt=1):
    city, lat, lon, zone, _ = station
    row = {'city_key': city, 'target_date': str(day), 'policy_version': POLICY, 'purpose': purpose,
           'cycle_policy': cycle_policy, 'captured_at': captured_at.isoformat(), 'attempt': attempt,
           'families': {r['family']: {k: r[k] for k in ('initialization_at', 'fallback', 'packet_sha256',
                                                       'returned_grid', 'received_at')}
                        for r in receipts if r['city_key'] == city and r['accepted']},
           'attempts': [r for r in receipts if r['city_key'] == city]}
    maxima = engine.family_maxima(day, zone, packets)
    row['maxima_c'] = maxima
    row['complete'] = False
    row['features'] = None
    row['peak_at'] = None
    row['source_hashes'] = None
    if set(packets) == set(engine.FAMILIES):
        try:
            w = engine.weather_input(city, day, zone, packets)
            row.update(complete=True, features=list(w.physical_features), peak_at=iso(w.peak_at),
                       source_hashes=list(w.source_hashes),
                       maxima_c=dict(zip(engine.FAMILIES, w.family_maxima_c)))
        except ValueError as error:
            row['incomplete_reason'] = str(error)
    row['input_sha256'] = sha256_json({k: row[k] for k in ('city_key', 'target_date', 'maxima_c', 'features',
                                                           'peak_at', 'source_hashes', 'cycle_policy')})
    return row


def weather_of(engine, row):
    if not row.get('complete'):
        return None
    return engine.WeatherInput(row['city_key'], str(row['target_date']),
                               tuple(float(row['maxima_c'][f]) for f in engine.FAMILIES),
                               tuple(float(x) for x in row['features']), unix(row['peak_at']),
                               tuple(row['source_hashes']))


# --------------------------------------------------------------------------
# labels
# --------------------------------------------------------------------------
def labels(engine, markets, bands_by_market, resolutions):
    """{(city, date): TemperatureLabel} from verified venue winners; [exclusions].

    markets: v_canonical_markets rows plus resolution_verified_at;
    resolutions: v_venue_market_resolution rows keyed by market_id (confirmed_at: the venue's
    latest verdict capture).
    """
    out, excluded = {}, []
    for m in markets:
        key = (m['city_key'], str(m['resolution_date']))
        res = resolutions.get(m['market_id'])
        if not res or res.get('resolution_state') != 'confirmed' or not res.get('winning_band_id'):
            excluded.append({'key': '/'.join(key), 'reason': 'no unique verified venue winner'})
            continue
        # Available from the later of the verification stamp and the venue's latest verdict:
        # a label is never seen by a fit before both exist.
        available = unix(m.get('resolution_verified_at'))
        if available is None:
            excluded.append({'key': '/'.join(key), 'reason': 'verification time not recorded'})
            continue
        verdict_at = unix(res.get('confirmed_at'))
        if verdict_at is not None:
            available = max(available, verdict_at)
        try:
            ladder = contract.ladder(bands_by_market.get(m['market_id'], []), m.get('unit'))
            lo, hi = contract.winner_interval(ladder, res['winning_band_id'])
        except contract.LadderRefused as error:
            excluded.append({'key': '/'.join(key), 'reason': str(error)})
            continue
        if key in out:
            excluded.append({'key': '/'.join(key), 'reason': 'more than one market for the city-day'})
            out[key] = None
            continue
        out[key] = engine.TemperatureLabel(key[0], key[1], float(lo), float(hi), available,
                                           sha256_json({'market_id': m['market_id'],
                                                        'winning_band_id': res['winning_band_id']}))
    return {k: v for k, v in out.items() if v is not None}, excluded


# --------------------------------------------------------------------------
# training and fit
# --------------------------------------------------------------------------
def training_window(target):
    d = dt.date.fromisoformat(str(target))
    return d - dt.timedelta(days=TRAIN_FIRST_LAG), d - dt.timedelta(days=TRAIN_LAST_LAG)


def training_rows(engine, inputs, label_map, target, cutoff, cities):
    """Rows for target D: D-32..D-2, complete inputs, labels available before the cutoff.

    For one city-day a complete input is preferred to an incomplete one, then
    one fetched at the freeze to one fetched up to three hours before it, then
    either to a backfilled one, then the latest attempt (20261225090000); the
    mix is returned with the exclusions.
    """
    first, last = training_window(target)
    best = {}
    for row in inputs:
        d = dt.date.fromisoformat(str(row['target_date']))
        if not first <= d <= last or row['city_key'] not in cities or row.get('policy_version') != POLICY:
            continue
        key = (row['city_key'], str(d))
        rank = (0 if row.get('complete') else 1, {FORWARD: 0, AHEAD: 1}.get(row.get('cycle_policy'), 2),
                -int(row.get('attempt') or 1))
        if key not in best or rank < best[key][0]:
            best[key] = (rank, row)
    rows, excluded, mix = [], [], {}
    for key, (_, row) in sorted(best.items()):
        label = label_map.get(key)
        weather = weather_of(engine, row)
        if weather is None:
            excluded.append({'key': '/'.join(key), 'reason': 'incomplete weather input'})
        elif label is None:
            excluded.append({'key': '/'.join(key), 'reason': 'no verified label'})
        elif not label.available_at < cutoff:
            excluded.append({'key': '/'.join(key), 'reason': 'label verified after the fit cutoff'})
        else:
            rows.append(engine.TrainingRow(weather, label))
            mix[row['cycle_policy']] = mix.get(row['cycle_policy'], 0) + 1
    return rows, excluded, mix


def fit(engine, stations, inputs, label_map, label_exclusions, target, cutoff, manifest_sha256):
    cities = tuple(s[0] for s in stations)
    rows, excluded, mix = training_rows(engine, inputs, label_map, target, cutoff, set(cities))
    record = {'policy_version': POLICY, 'model_version': engine.VERSION, 'fit_for_target': str(target),
              'fit_cutoff': iso(cutoff), 'roster': list(cities), 'rows': len(rows),
              'dates': len({r.weather.target_date for r in rows}), 'cycle_mix': mix,
              'exclusions': excluded + label_exclusions, 'engine_manifest_sha256': manifest_sha256}
    try:
        model = engine.WeatherForecaster(cities).fit(rows, cutoff)
    except (ValueError, RuntimeError) as error:
        record.update(status='refused', refusal=str(error), state=None, state_sha256=None,
                      training_keys=[r.weather.city + '/' + r.weather.target_date for r in rows],
                      latest_label_at=None)
        return record, None
    state = model.state()
    record.update(status='fitted', state=state, state_sha256=sha256_json(state),
                  training_keys=state['trainingKeys'], latest_label_at=iso(state['maxLabelAvailableAt']))
    return record, model


# --------------------------------------------------------------------------
# forecast
# --------------------------------------------------------------------------
def forecast(engine, *, station, target, market, bands, input_row_saved, fit_record, training, cutoff,
             manifest_sha256):
    """One immutable d1_eve forecast row (or a row that says why there is none)."""
    city, _, _, zone, icao = station
    local, scheduled = freeze_time(target, zone)
    row = {'city_key': city, 'target_date': str(target), 'checkpoint': CHECKPOINT, 'policy_version': POLICY,
           'model_version': engine.VERSION, 'station': icao, 'local_freeze_time': local.isoformat(),
           'scheduled_at': scheduled.isoformat(), 'cutoff_at': iso(cutoff),
           'market_id': market['market_id'] if market else None,
           'fit_id': fit_record.get('fit_id') if fit_record else None,
           'input_id': input_row_saved.get('input_id') if input_row_saved else None,
           'engine_manifest_sha256': manifest_sha256,
           'observed_max_c': None,
           'observation_note': 'not applicable: the target local day has not started at the d1_eve freeze',
           'model': 'missing', 'probs': None, 'pick_band_id': None, 'pick_prob': None,
           'raw08_band_id': None, 'raw08_prob': None, 'mu_c': None, 'sigma_c': None, 'ladder': None,
           'block_reason': None}
    if cutoff >= local_day_start(target, zone).timestamp():
        row['block_reason'] = 'target local day already started'
        return row
    if market is None:
        row['block_reason'] = 'no single market for the city-day'
        return row
    try:
        ladder = contract.ladder(bands, market.get('unit'))
    except contract.LadderRefused as error:
        row['block_reason'] = 'ladder refused: ' + str(error)
        return row
    row['ladder'] = [{'band_id': b['band_id'], 'bucket': b['bucket'],
                      'lower_c': None if math.isinf(b['lowerC']) else b['lowerC'],
                      'upper_c': None if math.isinf(b['upperC']) else b['upperC']} for b in ladder]
    if not fit_record or fit_record.get('status') != 'fitted':
        row['block_reason'] = 'no fitted state: ' + (fit_record or {}).get('refusal', 'none saved')
        return row
    if unix(fit_record['fit_cutoff']) >= cutoff:
        row['block_reason'] = 'fit is not older than the freeze'
        return row
    if input_row_saved is None or not input_row_saved.get('maxima_c'):
        row['block_reason'] = 'zero valid weather families'
        return row
    weather = weather_of(engine, input_row_saved)
    if weather is not None:
        model = engine.WeatherForecaster.from_state(fit_record['state'])
        if city not in model.cities:
            row['block_reason'] = 'city not in the fitted roster'
            return row
        out = engine.select_forecast(model, weather, ladder, None, ladder[0]['unit'])
        probs = [b['probability'] for b in out['buckets']]
        row.update(model='fitted-weather', mu_c=out['unroundedMeanC'], sigma_c=out['sigmaC'],
                   raw08_band_id=ladder[out['raw08Index']]['band_id'], raw08_prob=out['raw08Probability'],
                   raw08_detail={k: out[k] for k in ('rawWeightedMeanC', 'selectionInputTemperature',
                                                     'roundedRawTemperature', 'selectionPolicySha256')})
    else:
        if not training:
            row['block_reason'] = 'subset fallback needs the training panel'
            return row
        bounds = [(b['lowerC'], b['upperC']) for b in ladder]
        q, mean, sigma, calibration = engine.temperature_only(training, fit_record['roster'],
                                                              input_row_saved['maxima_c'], city, bounds, None)
        probs = [float(x) for x in q]
        row.update(model=engine.SUBSET_VERSION, mu_c=mean, sigma_c=sigma,
                   subset_families=sorted(input_row_saved['maxima_c']), subset_calibration=calibration)
    total = sum(probs)
    if not all(math.isfinite(p) and p >= 0 for p in probs) or abs(total - 1) > 1e-6:
        row.update(model='missing', block_reason='invalid distribution')
        return row
    pick = max(range(len(probs)), key=lambda i: (probs[i], -i))  # first (lower) bucket wins a tie
    row.update(probs={b['band_id']: round(p, 9) for b, p in zip(ladder, probs)},
               pick_band_id=ladder[pick]['band_id'], pick_prob=probs[pick], pick_bucket=ladder[pick]['bucket'])
    # the saved, rounded vector must still sum to one for the database
    drift = 1 - sum(row['probs'].values())
    row['probs'][row['pick_band_id']] = round(row['probs'][row['pick_band_id']] + drift, 9)
    return row
