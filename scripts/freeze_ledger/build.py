"""Turn what the database holds at the freeze into decide.evaluate() candidates. Pure."""
import datetime as dt
from zoneinfo import ZoneInfo

from ptw import contract
from . import calibration, policy, selection


def call_ask(call):
    """The YES ask on the call's top bucket, as the call recorded it (prediction_checkpoints.market), or None."""
    market = call.get('market') or {}
    quote = market.get(str(call.get('top_band_id'))) if isinstance(market, dict) else None
    ask = quote.get('ask') if isinstance(quote, dict) else None
    return None if ask is None else float(ask)


def freeze_at(target, zone):
    day = dt.date.fromisoformat(str(target))
    local = dt.datetime.combine(day + dt.timedelta(days=policy.FREEZE_LOCAL[0]),
                                dt.time(policy.FREEZE_LOCAL[1], policy.FREEZE_LOCAL[2]))
    return local.replace(tzinfo=ZoneInfo(zone)).astimezone(dt.timezone.utc)


def roster(cities):
    """Active cities with a station, a clock and coordinates (research-only cities included, to be blocked)."""
    out = {}
    for c in cities:
        if c.get('status') != 'active' or not c.get('icao') or not c.get('timezone'):
            continue
        try:
            ZoneInfo(c['timezone'])
        except Exception:  # noqa: BLE001 - an unknown zone is a city we cannot clock
            continue
        out[c['city_key']] = {'city_key': c['city_key'], 'icao': c['icao'], 'zone': c['timezone'],
                              'lat': float(c['latitude']), 'lon': float(c['longitude'])}
    return out


def schedule(now, sites, targets, decided):
    """(due, missed): cities whose window holds now, and cities whose window closed with no row.

    Missed rows are recorded as missed, at the time they are noticed, never as a
    decision made in the window. Only windows that closed in the last day count.
    """
    due, missed = [], []
    for city, site in sorted(sites.items()):
        for target in targets:
            if (city, str(target)) in decided:
                continue
            start = freeze_at(target, site['zone'])
            end = start + dt.timedelta(minutes=policy.WINDOW_MINUTES)
            if start <= now <= end:
                due.append((city, str(target)))
            elif end < now <= end + dt.timedelta(days=1):
                missed.append((city, str(target)))
    return due, missed


def first_call(rows):
    """The original d1_eve call: the earliest decided row for the city-day."""
    rows = sorted(rows, key=lambda r: (str(r['decided_at']), str(r['checkpoint_id'])))
    return rows[0] if rows else None


def candidate(city, target, site, *, ad4_calls, ptw_forecasts, matched, ad4_outcomes, ptw_outcomes,
              markets, bands_by_market, now):
    """Everything evaluate() needs for one city-day except the books."""
    model, evidence = selection.choose(matched, city, target, now.timestamp())
    base = {'city_key': city, 'target_date': str(target), 'station': site['icao'],
            'freeze_at': freeze_at(target, site['zone']), 'model': model, 'selection': evidence,
            'call': None, 'market_id': None, 'band_id': None, 'bucket': None, 'calibration': None,
            'books': {}, 'tradeable': False, 'unit': None, 'bucket_lower_c': None, 'bucket_upper_c': None,
            'observed_max_c': None,
            'observation_note': 'not applicable: the target local day has not started at the d1_eve freeze'}
    if city in policy.RESEARCH_ONLY:
        return base
    if model == 'ad4-d1_eve':
        call = first_call(ad4_calls.get((city, str(target)), []))
        if not call or not call.get('inputs_ok', True) or not call.get('top_band_id'):
            why = (call or {}).get('block_reason') or 'no call saved'
            return dict(base, block=f'the chosen model (ArbDesk4 d1_eve) made no usable call: {why}')
        base['call'] = {'source': 'prediction_checkpoints', 'id': call['checkpoint_id'], 'band_id': call['top_band_id'],
                        'model_prob': call.get('top_prob'), 'engine_version': call.get('engine_version'),
                        'decided_at': str(call['decided_at']), 'ask': call_ask(call),
                        'market_top_band_id': call.get('market_top_band_id')}
        outcomes = ad4_outcomes
    else:
        f = ptw_forecasts.get((city, str(target)))
        if not f or f.get('model') == 'missing' or not f.get('pick_band_id'):
            why = (f or {}).get('block_reason') or 'no forecast saved'
            return dict(base, block=f'the chosen model (PolyTherm fitted weather) made no usable call: {why}')
        base['call'] = {'source': 'ptw_forecasts', 'id': f['forecast_id'], 'band_id': f['pick_band_id'],
                        'model_prob': f.get('pick_prob'), 'engine_version': f.get('model_version'),
                        'decided_at': str(f.get('frozen_at'))}
        outcomes = ptw_outcomes
    ms = markets.get((city, str(target)), [])
    if len(ms) != 1:
        return dict(base, block=f'{len(ms)} markets for the city-day; exactly one verified market is required')
    m = ms[0]
    base.update(market_id=m['market_id'], unit=m.get('unit'), tradeable=not m.get('closed', False))
    try:
        lad = contract.ladder(bands_by_market.get(m['market_id'], []), m.get('unit'))
    except contract.LadderRefused as error:
        return dict(base, block=f'ladder refused: {error}')
    bucket = next((b for b in lad if b['band_id'] == base['call']['band_id']), None)
    if bucket is None:
        return dict(base, block='the call\'s bucket is not on the verified ladder')
    base.update(band_id=bucket['band_id'], bucket=bucket['bucket'], bucket_lower_c=bucket['lowerC'],
                bucket_upper_c=bucket['upperC'], token_yes=bucket.get('token_yes'), token_no=bucket.get('token_no'))
    if model != 'ad4-d1_eve':
        # fl-cal-v2 needs the YES ask each settled call recorded on its bucket; PolyTherm's
        # forecasts record none yet, so a PolyTherm call has no price-conditioned record.
        return dict(base, block=f'{calibration.VERSION_V2}: no price-conditioned record for PolyTherm fitted '
                                'weather yet (its calls record no YES ask on their bucket)')
    try:
        base['calibration'] = calibration.conservative_at_price(outcomes, city, target, now.timestamp(),
                                                                base['call']['ask'])
    except calibration.ColdStart as error:
        return dict(base, block=str(error))
    if not base['token_yes'] or not base['token_no']:
        return dict(base, block='the bucket is missing its YES or NO token')
    return base
