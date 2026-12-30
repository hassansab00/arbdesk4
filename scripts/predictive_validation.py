"""Score original served calls; fit bounded city calibration on prior labels.

Run nightly to learn and score, or --score-only after venue confirmation.
No reads of blinded shadow experiments; no rewriting a call or outcome.
"""
import argparse
import datetime as dt
import json
import hashlib
import math
import random
import statistics
import time
import requests
from collections import Counter, defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

from common import get_cities, log_run, rest, rest_all, upsert_replace
from common import _cfg, _headers, _session, _request_kwargs
from common import TRANSIENT_WRITE_STATUS, _retry_after, _budget_sleep
from tick import CHECKPOINTS, PEAK_OFFSETS_H, decision_times
import wx_city_calibration as cal
import city_model_selection as selector
import early_forecast_audit
import early_city_adaptation as early
import predictive_regression
import ensemble_early
import checkpoint_history
import city_validation_share as share_mod

JOB = 'P7.10_city_prediction_validation'
HORIZONS = tuple(dict.fromkeys(('day_ahead', *CHECKPOINTS)))
OVERALL = tuple(h for h in HORIZONS if h != 'postpeak_1h')
SCOPES = ('served', 'wxrd3', 'wxrd3_raw')
ROOT = Path(__file__).resolve().parents[1]
REPORT_BATCH_BYTES = 512 * 1024  # request-memory bound, not a statistical parameter
REPORT_BATCH_ROWS = 25
REPORT_FINGERPRINT = '_payload_sha256'
TRIM_READY_RPC = 'city_validation_trim_ready'


def touch_reports(groups):
    """Refresh only proven unchanged cache rows, preserving their JSON/TOAST.

    The old as-of value is a concurrency guard. A newer writer's row cannot
    be marked with this run's older freshness stamp. No original fact is read
    or changed by this path.
    """
    touched = 0
    for (checkpoint,scope,old_asof,new_asof),cities in groups.items():
        options=dict(headers={**_headers(),'Prefer':'return=representation'},
                params=[('checkpoint','eq.'+checkpoint),('scope','eq.'+scope),('as_of','eq.'+old_asof),
                        ('city_key','in.('+','.join(json.dumps(city) for city in sorted(cities))+')'),
                        ('select','city_key')],json={'as_of':new_asof},timeout=20)
        for attempt in range(2):
            try:
                response=_session().patch(_cfg()['url']+'/rest/v1/derived_city_prediction_validation',
                                          **_request_kwargs(options))
            except (requests.ConnectionError,requests.Timeout):
                if attempt:raise
                _budget_sleep(1)
                continue
            if not attempt and getattr(response,'status_code',200) in TRANSIENT_WRITE_STATUS:
                delay=_retry_after(response)
                _budget_sleep(min(10,1 if delay is None else max(0,delay)))
                continue
            break
        response.raise_for_status()
        result=response.json()
        if not isinstance(result,list):
            raise ValueError('validation freshness update returned no row receipt')
        touched += len(result)
    return touched


def sharing_ready():
    """Whether the database's view puts shared report parts back.

    public.city_validation_trim_ready() exists once
    sql/ad4_city_validation_trim.sql is applied. Until then a trimmed row
    would reach the browser with parts missing, so the writer stores every
    report whole; any failure to ask means the same.
    """
    from common import rpc
    return rpc(TRIM_READY_RPC, timeout=15) is True


def _fingerprint(stored):
    return hashlib.sha256(json.dumps(stored,sort_keys=True,separators=(',',':'),
        ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def publish_reports(rows, prior=(), detail=None, share=False):
    """Keep every derived report; bound each idempotent write by UTF-8 bytes.

    A report holds nested evidence, so a row-count-only batch can send many
    megabytes in one request. Reject an oversized single report explicitly;
    never truncate its evidence or apply this writer to original facts.

    With share, a non-served report stores only what differs from the served
    report of the same city and checkpoint (city_validation_share), and the
    view puts the rest back. So a city and checkpoint's rows are written
    together: if any of them changed, all of them go in one request (one
    statement, one transaction), and if the served row in the table is newer
    than this run's, none of them is written. The fingerprint is of the
    stored form, so a row is only touched when the table already holds
    exactly what this run would store. A group too big for one request is
    written with every report whole, the non-served rows first.
    """
    previous = {(r['city_key'],r['checkpoint'],r['scope']):r for r in prior}
    grouped={}
    for original in rows:
        report=original['report']
        if not isinstance(report,dict):raise ValueError('validation report must be an object')
        if share_mod.SHARED_KEY in report:
            raise ValueError('a validation report cannot already name shared parts')
        grouped.setdefault((original.get('city_key'),original.get('checkpoint')),[]).append(original)
    groups,changed,skipped,shared_rows,whole_groups={},[],0,0,0
    unshared_bytes=0
    for members in grouped.values():
        olds=[previous.get(tuple(m.get(k) for k in ('city_key','checkpoint','scope'))) for m in members]
        if any(old and old.get('as_of') and m.get('as_of')
               and cal.timestamp(old['as_of'])>cal.timestamp(m['as_of']) for old,m in zip(olds,members)):
            skipped+=len(members)
            continue
        payloads=[{k:v for k,v in m['report'].items() if k!=REPORT_FINGERPRINT} for m in members]
        served=next((p for m,p in zip(members,payloads) if m.get('scope')=='served'),None) if share else None
        stored=[p if m.get('scope')=='served' else share_mod.stored_report(p,served)
                for m,p in zip(members,payloads)]
        prints=[_fingerprint(s) for s in stored]
        if all(old and old.get('payload_fingerprint')==fp and old.get('as_of') and m.get('as_of')
               and cal.timestamp(old['as_of'])<=cal.timestamp(m['as_of'])
               for old,m,fp in zip(olds,members,prints)):
            for old,m in zip(olds,members):
                groups.setdefault((m['checkpoint'],m['scope'],old['as_of'],m['as_of']),set()).add(m['city_key'])
            continue
        out=[dict(m,report=dict(s,**{REPORT_FINGERPRINT:fp})) for m,s,fp in zip(members,stored,prints)]
        whole=[dict(m,report=dict(p,**{REPORT_FINGERPRINT:_fingerprint(p)})) for m,p in zip(members,payloads)]
        unshared_bytes+=sum(len(json.dumps(r).encode('utf-8')) for r in whole)
        fits=(2+sum(len(json.dumps(r).encode('utf-8')) for r in out)+2*(len(out)-1)<=REPORT_BATCH_BYTES
              and len(out)<=REPORT_BATCH_ROWS)
        if fits:
            # One request, one transaction: the table may already hold trimmed
            # non-served rows that read their shared parts from this city and
            # checkpoint's served row, so the group is never split, whether
            # this run shares or not (Codex on #611).
            changed.append(out)
            shared_rows+=sum(share_mod.SHARED_KEY in r['report'] for r in out)
            continue
        if any(share_mod.SHARED_KEY in r['report'] for r in out):
            whole_groups+=1
            out=whole
        # Too big for one request: every report whole, the non-served rows
        # first, so a trimmed row in the table never reads a served row newer
        # than itself.
        out=sorted(out,key=lambda r:r.get('scope')=='served')
        changed.extend([row] for row in out)
    batches, batch, size = [], [], 2
    for unit in changed:
        unit_size = sum(len(json.dumps(row).encode('utf-8')) for row in unit)+2*(len(unit)-1)
        if unit_size + 2 > REPORT_BATCH_BYTES:
            raise ValueError('city validation report exceeds its request byte budget')
        added = unit_size + (2 if batch else 0)
        if batch and (len(batch)+len(unit) > REPORT_BATCH_ROWS or size + added > REPORT_BATCH_BYTES):
            batches.append(batch)
            batch, size, added = [], 2, unit_size
        batch.extend(unit)
        size += added
    if batch:
        batches.append(batch)
    written=sum(upsert_replace('derived_city_prediction_validation', batch,
               'city_key,checkpoint,scope', chunk=len(batch)) for batch in batches)
    touched=touch_reports(groups)
    if detail is not None:
        detail.update(report_payload_rows=written,report_freshness_rows=touched,
                      report_write_batches=len(batches),report_touch_batches=len(groups),
                      report_newer_rows_preserved=skipped,
                      report_payload_bytes=sum(len(json.dumps(b).encode('utf-8')) for b in batches),
                      report_sharing='on' if share else 'off',report_shared_rows=shared_rows,
                      report_whole_groups=whole_groups,report_unshared_row_bytes=unshared_bytes)
    return written+touched


def capture_timing(p, city):
    """A reporting-only eligibility test using evidence saved with the call.

    The earliest saved peak estimate is conservative. Neither this estimate
    nor an eventual high hit rate proves the day's final maximum was unknown.
    Never rebuild an old forecast or use today's mutable peak table here.
    """
    zone = ZoneInfo(city['timezone'])
    context = p.get('predictive_context') or {}
    frozen = cal.timestamp(p['frozen_at']) if p.get('frozen_at') else None
    received = frozen or cal.timestamp(p['decided_at'])
    scheduled = dt.datetime.fromisoformat(p['local_decision_time']).replace(tzinfo=zone)
    start = dt.datetime.combine(dt.date.fromisoformat(p['target_date']), dt.time(), zone)
    peaks = []
    # The immutable peak-relative schedule also preserves its original anchor.
    offsets = {'prepeak_2h': -2, 'prepeak_1h': -1, 'postpeak_1h': 1}
    if p['checkpoint'] in offsets:
        peaks.append(('checkpoint schedule', scheduled-dt.timedelta(hours=offsets[p['checkpoint']])))
    for key in ('clim_peak_hour', 'fch_peak_local_hour'):
        value = context.get(key)
        try:
            hour = float(value) if value is not None else None
        except (TypeError, ValueError):
            hour = None
        if hour is not None and math.isfinite(hour) and 0 <= hour < 24:
            peaks.append((key, start+dt.timedelta(minutes=round(hour*60))))
    reference = context.get('timing_reference') or {}
    try:
        hour = float(reference['peak_hour_local'])
        fitted = cal.timestamp(reference['computed_at'])
        if (reference.get('source') == 'derived_weather_peak'
            and reference.get('city_key') == p['city_key']
            and reference.get('timezone') == city['timezone']
            and int(reference['month']) == start.month
            and fitted is not None and fitted <= received
            and math.isfinite(hour) and 0 <= hour < 24):
            peaks.append(('saved monthly peak', start+dt.timedelta(minutes=round(hour*60))))
    except (KeyError, TypeError, ValueError):
        pass
    cutoff = min((stamp for _, stamp in peaks), default=None)
    if not frozen:
        reason = 'missing_server_receipt'
    elif p['checkpoint'] == 'postpeak_1h':
        reason = 'explicit_postpeak_call'
    elif frozen < start:
        reason, cutoff = 'eligible', start
    elif cutoff is None:
        reason = 'missing_saved_peak'
    elif frozen >= cutoff:
        reason = 'at_or_after_expected_peak'
    else:
        reason = 'eligible'
    return dict(scheduled_local=scheduled.isoformat(), received_at=received.isoformat(),
        frozen_at=frozen.isoformat() if frozen else None,
        received_local=received.astimezone(zone).isoformat(),
        delay_minutes=round((received-scheduled.astimezone(dt.timezone.utc)).total_seconds()/60, 2),
        cutoff_local=cutoff.isoformat() if cutoff else None,
        minutes_before_expected_peak=round((cutoff-received).total_seconds()/60, 2) if cutoff else None,
        peak_sources=[name for name, _ in peaks], before_expected_peak=reason=='eligible', reason=reason)


def observed_peak_timing(row, city, review, now):
    """Retrospective timing only: never feeds calibration or model selection.

    The reviewed station high is not a venue finality signal. Missing reviews,
    mismatched winners and legacy calls remain unknown, not pre-peak successes.
    """
    if not row.get('settled'):
        return dict(relation='pending')
    receipt = (row.get('timing') or {}).get('frozen_at')
    if not row.get('verified') or not receipt:
        return dict(relation='unknown', reason='missing_server_receipt')
    try:
        if not review or not row.get('winner') or str(review.get('winner_band_id')) != row['winner']:
            return dict(relation='unknown', reason='missing_matching_review')
        computed = cal.timestamp(review.get('computed_at'))
        hour = float(review['peak_local_hour'])
        if (not computed or computed > now or not math.isfinite(hour) or not 0 <= hour < 24):
            return dict(relation='unknown', reason='missing_reviewed_peak')
        peak = dt.datetime.combine(dt.date.fromisoformat(row['target_date']), dt.time(),
                                   ZoneInfo(city['timezone']))+dt.timedelta(minutes=round(hour*60))
        frozen = cal.timestamp(receipt)
        return dict(relation='before' if frozen < peak else 'at_or_after',
                    peak_local=peak.isoformat(), source='derived_day_review',
                    minutes_before_peak=round((peak-frozen).total_seconds()/60, 2))
    except (KeyError, TypeError, ValueError):
        return dict(relation='unknown', reason='missing_reviewed_peak')


def observed_peak_report(rows, horizon):
    groups = {key: [r for r in rows if (r.get('observed_timing') or {}).get('relation', 'unknown') == key]
              for key in ('before', 'at_or_after', 'unknown', 'pending')}
    return dict(policy='reviewed-station-peak-v1', calls=len(rows),
                before=summarize(groups['before'], horizon),
                before_60m=summarize([r for r in groups['before']
                    if r['observed_timing']['minutes_before_peak'] >= 60], horizon),
                before_120m=summarize([r for r in groups['before']
                    if r['observed_timing']['minutes_before_peak'] >= 120], horizon),
                at_or_after=summarize(groups['at_or_after'], horizon),
                unknown_calls=len(groups['unknown']), pending_calls=len(groups['pending']))


# What the Predictive page shows of a call's input (web/lib/cityValidation.ts
# CaptureCall.forecast_input). The whole input stays with the original call in
# prediction_checkpoints and its archive.
INPUT_SHOWN = ('source_model', 'run_at', 'raw_max_c', 'sigma_c')
WIDTH_SHOWN = ('applied', 'policy', 'reason', 'advance_lead_days')


def shown_input(value):
    """The part of a saved input the report carries (28 Dec).

    610 saved calls of 22-24 Dec averaged 1,634 bytes of input each, 112 of
    them shown; station_combination alone was 1,026. A report repeats 14 calls,
    and about 1,128 reports are rewritten every night.
    """
    if not isinstance(value, dict):
        return value
    out = {key: value[key] for key in INPUT_SHOWN if key in value}
    if 'uncertainty' in value:
        width = value['uncertainty']
        out['uncertainty'] = ({key: width[key] for key in WIDTH_SHOWN if key in width}
                              if isinstance(width, dict) else width)
    return out


# Parts of a report that no reader takes: the Predictive page
# (web/components/CityPredictionValidation.tsx, web/lib/cityValidation.ts,
# web/lib/cityManualGuide.ts), predictive_primary and
# predictive_regression_audit. Every report is rewritten several times a day,
# and all of it is computed again from the original calls each time.
CALL_NOT_READ = ('received_at', 'received_local', 'peak_sources')
OBSERVED_NOT_READ = ('source', 'minutes_before_peak')
SCORE_READ = ('n', 'hits', 'hit_rate')
OBSERVED_SCORES = ('before', 'before_60m', 'before_120m', 'at_or_after')
DAY_NOT_READ = ('metrics', 'claimed')


def stored_fields(report):
    """The report without what no reader takes (30 Dec). Changes no score."""
    out = dict(report)
    observed = out.get('observed_peak_timing')
    if isinstance(observed, dict):
        out['observed_peak_timing'] = {key: ({k: value[k] for k in SCORE_READ if k in value}
            if key in OBSERVED_SCORES and isinstance(value, dict) else value) for key, value in observed.items()}
    timing = out.get('capture_timing')
    if isinstance(timing, dict):
        calls = []
        for call in timing.get('recent_calls') or []:
            call = {k: v for k, v in call.items() if k not in CALL_NOT_READ}
            if isinstance(call.get('observed_timing'), dict):
                call['observed_timing'] = {k: v for k, v in call['observed_timing'].items() if k not in OBSERVED_NOT_READ}
            calls.append(call)
        strict = dict(timing.get('strict') or {})
        strict.pop('reliability', None)
        if 'recent_dates' in strict:
            strict['recent_dates'] = [{k: v for k, v in day.items() if k not in (*DAY_NOT_READ, 'early_comparison')}
                                      for day in strict['recent_dates'] or []]
        out['capture_timing'] = dict(timing, strict=strict, recent_calls=calls)
    if isinstance(out.get('recent_dates'), list):
        # predictive_regression_audit reads a served day's paired correction.
        drop = DAY_NOT_READ if out.get('scope') == 'served' else (*DAY_NOT_READ, 'early_comparison')
        out['recent_dates'] = [{k: v for k, v in day.items() if k not in drop} for day in out['recent_dates']]
    return out


def timing_report(rows, horizon):
    """Preserve every scheduled call and expose all strict exclusions."""
    eligible = [r for r in rows if (r.get('timing') or {}).get('before_expected_peak')]
    if horizon == 'overall':
        required = {r['checkpoint'] for r in rows}
        dates = [{r['target_date'] for r in eligible if r['checkpoint']==h} for h in required]
        common = set.intersection(*dates) if dates else set()
        eligible = [r for r in eligible if r['target_date'] in common]
    included = {id(r) for r in eligible}
    reasons = Counter()
    for r in rows:
        if id(r) not in included:
            reason = (r.get('timing') or {}).get('reason', 'missing_server_receipt')
            reasons['incomplete_strict_date' if reason=='eligible' else reason] += 1
    recent = sorted(rows, key=lambda r: (r['target_date'],
        (r.get('timing') or {}).get('received_at', ''), r['checkpoint']), reverse=True)[:14]
    return dict(policy='before-expected-peak-v1', calls=len(rows), eligible_calls=len(eligible),
        excluded_calls=len(rows)-len(eligible), exclusions=dict(reasons),
        strict=dict(summarize(eligible, horizon), recent_dates=daily_scores(eligible)),
        recent_calls=[dict(date=r['target_date'], checkpoint=r['checkpoint'],
            hit=r['metrics']['hit'] if r.get('settled') else None,
            observed_timing=r.get('observed_timing'),
            forecast_input=shown_input((r.get('paired_context') or {}).get('forecast_input')),
            **(r.get('timing') or dict(reason='missing_server_receipt', before_expected_peak=False)))
            for r in recent])


def wilson(hits, n):
    if not n:
        return None
    p, z = hits/n, 1.95996398454
    d = 1+z*z/n
    mid, delta = (p+z*z/(2*n))/d, z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return [max(0,mid-delta),min(1,mid+delta)]


def saved_capture_plan(p, city):
    """Validate the immutable city-local schedule, never today's peak table.

    Fixed checkpoints still have exact clocks. A relative checkpoint retains
    its original peak anchor in its saved schedule. Receipt/window/outcome
    checks remain separate; legacy calls never gain a server receipt here.
    """
    try:
        day = dt.date.fromisoformat(p['target_date'])
        local = dt.datetime.fromisoformat(p['local_decision_time'])
        if local.tzinfo is not None or local.second or local.microsecond:
            return None
        fixed = decision_times(p['target_date'], city['timezone'], None)
        if p['checkpoint'] in fixed:
            return fixed[p['checkpoint']] if local == fixed[p['checkpoint']][0] else None
        offset = PEAK_OFFSETS_H.get(p['checkpoint'])
        if offset is None:
            return None
        peak = local-dt.timedelta(hours=offset)
        if peak.date() != day:
            return None
        return local, local.replace(tzinfo=ZoneInfo(city['timezone'])).astimezone(dt.timezone.utc)
    except (KeyError, TypeError, ValueError):
        return None


def collect(checkpoints, outcomes, day_ahead, cities, peaks, now):
    """A later perfect replacement never wins selection over an original miss."""
    city_of = {c['city_key']:c for c in cities}
    facts = {f['checkpoint_id']:f for f in outcomes}
    first = {}
    for p in checkpoints:
        key = (p['city_key'],p['target_date'],p['checkpoint'])
        if key not in first or (p['decided_at'],p['checkpoint_id']) < (first[key]['decided_at'],first[key]['checkpoint_id']):
            first[key] = p
    out = []
    for p in first.values():
        c = city_of.get(p['city_key'])
        if c is None:
            continue
        day = dt.date.fromisoformat(p['target_date'])
        end = dt.datetime.combine(day+dt.timedelta(days=1),dt.time(),ZoneInfo(c['timezone']))
        received = cal.timestamp(p.get('frozen_at') or p['decided_at'])
        # `peaks` is retained for callers' compatibility, not historical eligibility.
        plan = saved_capture_plan(p,c)
        if (not plan or not plan[1] <= received <= plan[1]+dt.timedelta(minutes=75)
            or received >= end or received > now or cal.timestamp(p['decided_at']) > received):
            continue
        f = facts.get(p['checkpoint_id'])
        settled = (f and f.get('settled_at') and received < cal.timestamp(f['settled_at']) <= now
                   and cal.timestamp(f['banked_at']) <= now and now >= end)
        winner = f['winner_band_id'] if settled else None
        probs = p['probs']
        top = min(probs,key=lambda k:(-float(probs[k]),k))
        r = dict(city_key=p['city_key'],target_date=p['target_date'],checkpoint=p['checkpoint'],
                 version=p.get('priced_from') or p['engine_version'],settled=bool(settled),
                 top_prob=float(probs[top]),verified=p.get('frozen_at') is not None,
                 metrics=cal.metrics(probs,winner) if settled else None,
                 baseline=None,raw=None,
                 market_metrics=({'hit': int(f['market_hit']), 'log_loss': f.get('log_loss_market'),
                                  'brier': f.get('brier_market')}
                                 if settled and f.get('market_complete') and f.get('market_hit') is not None else None),
                 raw_model_version=(p.get('predictive_context') or {}).get('raw_model_version') or p.get('priced_from'),
                 timing=capture_timing(p,c),
                 paired_context=p.get('predictive_context') or {},probs=probs,
                 ensemble_packet=(p.get('predictive_context') or {}).get('ensemble_early'),
                 ensemble_capture=(p.get('predictive_context') or {}).get('ensemble_capture'),
                 station=p.get('station'),inputs_ok=p.get('inputs_ok'),
                 frozen_at=p.get('frozen_at'),settled_at=f.get('settled_at') if f else None,
                 label_received_at=f.get('banked_at') if f else None,
                 raw_probs=p.get('raw_probs'),baseline_probs=p.get('baseline_probs'),winner=winner)
        if settled:
            if p['checkpoint'] in early.CHECKPOINTS and p.get('frozen_at'):
                r['early_comparison'] = early_forecast_audit.score(
                    (p.get('predictive_context') or {}).get('early_forecast_audit') or {}, probs, winner)
            for src,dest in [('baseline_probs','baseline'),('raw_probs','raw')]:
                q=p.get(src)
                if q and set(q)==set(probs):
                    r[dest]=cal.metrics(q,winner)
        out.append(r)
    for p in day_ahead:
        c=city_of.get(p['city_key'])
        if (p['city_key'],p['for_date'],'day_ahead') in first:
            continue  # a real frozen call owns its cohort, including a pending call
        if not c or not p.get('called_at') or p.get('hit') is None:
            continue
        start=dt.datetime.combine(dt.date.fromisoformat(p['for_date']),dt.time(),ZoneInfo(c['timezone']))
        if not cal.timestamp(p['called_at']) < start or now < start+dt.timedelta(days=1):
            continue
        prob=p.get('prob_on_winner')
        out.append(dict(city_key=p['city_key'],target_date=p['for_date'],checkpoint='day_ahead',
            version=p.get('engine_version') or 'day-ahead served',settled=True,verified=False,
            top_prob=float(p.get('predicted_pct') or 0)/100,
            metrics={'hit':int(p['hit']),'log_loss':-math.log(max(1e-6,float(prob))) if prob is not None else None,
                     'brier':None},baseline=None,raw=None))
    return out


def paired_diagnostic(rows):
    pairs=[r for r in rows if r.get('raw') and r.get('baseline') and r.get('verified')]
    result=dict(calls=len(pairs),dates=len({r['target_date'] for r in pairs}),
        raw_hits=sum(r['raw']['hit'] for r in pairs),baseline_hits=sum(r['baseline']['hit'] for r in pairs),
        raw_only_hits=0,baseline_only_hits=0,both_missed=0,raw_warmer_misses=0,raw_cooler_misses=0,
        interpretation='Matched original calls; input associations are not causal attribution.')
    ages=[]
    for r in pairs:
        a,b=r['raw']['hit'],r['baseline']['hit']
        result['raw_only_hits']+=int(a and not b)
        result['baseline_only_hits']+=int(b and not a)
        result['both_missed']+=int(not a and not b)
        ids=r.get('paired_context',{}).get('band_ids') or []
        q=r.get('raw_probs') or {}
        top=min(q,key=lambda k:(-float(q[k]),k)) if q else None
        if not a and top in ids and r.get('winner') in ids:
            result['raw_warmer_misses']+=int(ids.index(top)>ids.index(r['winner']))
            result['raw_cooler_misses']+=int(ids.index(top)<ids.index(r['winner']))
        age=r.get('paired_context',{}).get('obs_age_min')
        if age is not None and math.isfinite(float(age)):
            ages.append(float(age))
    result['mean_report_age_min']=statistics.fmean(ages) if ages else None
    return result


def average_metrics(rows, key='metrics'):
    pairs=[r[key] for r in rows if r.get(key)]
    return dict(n=len(pairs),**{k:statistics.fmean(p[k] for p in pairs if p[k] is not None)
                if any(p[k] is not None for p in pairs) else None for k in ('hit','log_loss','brier')})


def daily_scores(rows):
    """Show recent deterioration without claiming a target date is complete."""
    by_date = defaultdict(list)
    for r in rows:
        by_date[r['target_date']].append(r)
    result = []
    for day in sorted(by_date, reverse=True)[:7]:
        group = by_date[day]
        settled = [r for r in group if r['settled']]
        hits = sum(r['metrics']['hit'] for r in settled)
        result.append(dict(date=day, n=len(settled), hits=hits,
            hit_rate=hits/len(settled) if settled else None,
            pending=None if any(r['checkpoint']=='day_ahead' for r in group) else sum(not r['settled'] for r in group),
            claimed=statistics.fmean(r['top_prob'] for r in settled) if settled else None,
            metrics=average_metrics(settled),early_comparison=early_forecast_audit.summarize(settled)))
    return result


def summarize(rows, horizon):
    settled=[r for r in rows if r['settled']]
    hits=sum(r['metrics']['hit'] for r in settled)
    n=len(settled)
    interval=wilson(hits,n)
    if horizon=='overall' and settled:
        by_date=defaultdict(list)
        for r in settled:
            by_date[r['target_date']].append(r['metrics']['hit'])
        values=[statistics.fmean(v) for v in by_date.values()]
        rng=random.Random(20261017)
        boot=sorted(statistics.fmean(rng.choices(values,k=len(values))) for _ in range(1000))
        interval=[boot[25],boot[974]]
    bins=[]
    for lo in range(0,100,10):
        bucket=[r for r in settled if lo/100<=r['top_prob']<(lo+10)/100 or lo==90 and r['top_prob']==1]
        if bucket:
            bins.append(dict(lo=lo/100,n=len(bucket),stated=statistics.fmean(r['top_prob'] for r in bucket),
                             actual=statistics.fmean(r['metrics']['hit'] for r in bucket)))
    gap=sum(b['n']*abs(b['stated']-b['actual']) for b in bins)/n if n else None
    paired = [r for r in settled if r.get('market_metrics')]
    market_comparison = dict(n=len(paired), dates=len({r['target_date'] for r in paired}),
                             model=average_metrics(paired),
                             market=average_metrics(paired,'market_metrics'),
                             policy='same original call; saved complete market; no executable-return claim')
    return dict(n=n,hits=hits,hit_rate=hits/n if n else None,interval95=interval,
                dates=len({r['target_date'] for r in settled}),pending=None if horizon in ('day_ahead','overall') else sum(not r['settled'] for r in rows),
                verified=sum(r['verified'] for r in settled),legacy=sum(not r['verified'] for r in settled),
                metrics=average_metrics(settled),baseline=average_metrics(settled,'baseline'),
                raw=average_metrics(settled,'raw'),calibration_gap=gap,reliability=bins,
                versions=dict(Counter(r['version'] for r in settled)),market_comparison=market_comparison)


def diagnostic(rows,reviews):
    misses={r['target_date'] for r in rows if r['settled'] and not r['metrics']['hit']}
    checked=[r for r in reviews if r['target_date'] in misses]
    weather=Counter()
    shifts=[]
    errors=[]
    for r in checked:
        for s in r.get('surprises') or []:
            if abs(float(s.get('z') or 0))>=1:
                weather[s['what']]+=1
        if r.get('peak_local_hour') is not None and r.get('usual_peak_hour') is not None:
            shifts.append(abs(float(r['peak_local_hour'])-float(r['usual_peak_hour'])))
        if r.get('forecast_error_c') is not None:
            errors.append(float(r['forecast_error_c']))
    return dict(missed_dates=len(misses),reviewed_dates=len(checked),weather=dict(weather.most_common()),
                mean_peak_shift_h=statistics.fmean(shifts) if shifts else None,
                public_forecast_mae_c=statistics.fmean(abs(x) for x in errors) if errors else None,
                public_forecast_bias_c=statistics.fmean(errors) if errors else None,
                interpretation='Observed associations on reviewed misses; not causal attribution to WXPredict.')


def reports(rows,cities,reviews,states,now,model_version=None,selections=(),early_states=(),model_versions=None):
    period_start=(now.date()-dt.timedelta(days=29)).isoformat()
    period_end=now.date().isoformat()
    rows=[r for r in rows if period_start<=r['target_date']<=period_end]
    city_of = {c['city_key']: c for c in cities}
    review_of = {(r['city_key'], r['target_date']): r for r in reviews}
    rows = [dict(r, observed_timing=observed_peak_timing(r, city_of[r['city_key']],
                review_of.get((r['city_key'], r['target_date'])), now))
            for r in rows if r['city_key'] in city_of]
    result=[]
    for c in cities:
        city=c['city_key']
        active_version=(model_versions or {}).get(city,model_version)
        local_target=now.astimezone(ZoneInfo(c['timezone'])).date().isoformat()
        for scope in SCOPES:
            group=[]
            for r in rows:
                if r['city_key']!=city:
                    continue
                if scope=='served' or scope=='wxrd3' and r['version'].startswith('wxrd3:'):
                    group.append(r)
                elif (scope=='wxrd3_raw' and r.get('verified') and r.get('raw_probs') and r.get('baseline_probs')
                      and set(r['raw_probs'])==set(r['baseline_probs']) and str(r.get('raw_model_version') or '').startswith('wxrd3:')):
                    q=r['raw_probs'];top=min(q,key=lambda k:(-float(q[k]),k))
                    group.append(dict(r,metrics=r['raw'],top_prob=float(q[top]),version=r['raw_model_version']))
            for horizon in (*HORIZONS,'overall'):
                if horizon=='overall':
                    overall=OVERALL if scope=='served' else tuple(h for h in OVERALL if h in selector.SUPPORTED)
                    dates=[{r['target_date'] for r in group if r['checkpoint']==h and r['settled']} for h in overall]
                    common=set.intersection(*dates) if dates else set()
                    chosen=[r for r in group if r['checkpoint'] in overall and r['target_date'] in common]
                else:
                    chosen=[r for r in group if r['checkpoint']==horizon]
                report=summarize(chosen,horizon)
                report.update(city=city,display_name=c.get('display_name') or city,timezone=c['timezone'],
                    capture_timing=timing_report(chosen,horizon),capture_schedule_policy='saved-city-clock-v1',
                    observed_peak_timing=observed_peak_report(chosen,horizon),
                    scope=scope,horizon=horizon,period_start=period_start,period_end=period_end,
                    why=diagnostic(chosen,[r for r in reviews if r['city_key']==city]),
                    paired_audit=paired_diagnostic(chosen),
                    recent_dates=daily_scores(chosen),
                    regression=predictive_regression.audit(chosen,local_target) if horizon!='overall' else None,
                    early_comparison=early_forecast_audit.summarize(chosen),
                    early_adaptation=[dict(s,active=early.usable(s,local_target,s['model_version'],s['phase']),
                        effective_strength=s['strength'] if early.usable(s,local_target,s['model_version'],s['phase']) else early.PRIOR)
                        for s in states if s.get('policy') == early.POLICY and s['city_key'] == city
                        and scope == 'served' and horizon in (s['phase'],'overall')],
                    active_model_version=active_version,
                    ensemble=[ensemble_early.summary(s) for s in states if s.get('policy')==ensemble_early.POLICY
                        and s['city_key']==city and s['phase']==horizon and scope=='served'],
                    ensemble_coverage=dict(calls=len(chosen),
                        market_comparable=sum((r.get('ensemble_packet') or {}).get('market_probs') is not None for r in chosen),
                        captured=sum(bool(r.get('ensemble_packet')) for r in chosen),
                        missing=dict(Counter((r.get('ensemble_capture') or {}).get('reason','no original ensemble packet')
                            for r in chosen if not r.get('ensemble_packet')))),
                    learning=[dict(s,active=cal.usable(s,local_target,active_version),
                                   readiness=(cal.readiness(s['train_dates'],s['validation_dates'],
                                       s.get('priors') or cal.PRIORS,s.get('pool_rows'),s.get('pool_dates'))
                                       if 'train_dates' in s and 'validation_dates' in s else None),
                                   effective_params=s['params'] if cal.usable(s,local_target,active_version) else cal.IDENTITY)
                              for s in states if s['city_key']==city and s['model_version']==active_version
                              and horizon in (*selector.SUPPORTED, 'overall')],
                    early_learning=[s for s in early_states if s['city_key']==city]
                        if scope=='served' and horizon in ('day_ahead','d1_eve') else [])
                state=next((s for s in selections if s['city_key']==city and s['checkpoint']==horizon and s['model_version']==active_version),None)
                report['model_selection']=dict(state,
                    readiness=cal.readiness(state['train_dates'],state['validation_dates'],state.get('priors') or selector.PRIORS),
                    effective=selector.choose(state,city,horizon,active_version,local_target,now)) if state else None
                result.append(dict(city_key=city,checkpoint=horizon,scope=scope,as_of=now.isoformat(),report=report))
    return result


def learning_pairs(checkpoints, outcomes, cities):
    """The SQL paired view's first-original-call join, reusing loaded evidence."""
    first = {}
    for row in checkpoints:
        key = (row['city_key'], row['target_date'], row['checkpoint'])
        if key not in first or (row['decided_at'], row['checkpoint_id']) < (first[key]['decided_at'], first[key]['checkpoint_id']):
            first[key] = row
    facts = {r['checkpoint_id']: r for r in outcomes}
    city_of = {c['city_key']: c for c in cities}
    out = []
    for row in first.values():
        fact, city = facts.get(row['checkpoint_id']), city_of.get(row['city_key'])
        version = (row.get('predictive_context') or {}).get('raw_model_version') or row.get('priced_from')
        if not fact or not city or not str(version).startswith('wxrd3:') or not row.get('raw_probs') or not row.get('baseline_probs'):
            continue
        out.append(dict(row, timezone=city['timezone'], unit=city.get('unit'), model_version=version,
                        winning_band_id=fact.get('winner_band_id'), settled_at=fact.get('settled_at'),
                        label_received_at=fact.get('banked_at')))
    return out


def older_predictor_calls(root, as_of, report_first):
    """Read verified mirrored originals; chronology gates remain in each fitter."""
    import sys
    sys.path.insert(0, str(Path(root)/'tools'))
    from wxpredict import arrival_dataset as arrival
    midnight = dt.datetime.combine(as_of, dt.time(), dt.timezone.utc)
    start = midnight-dt.timedelta(days=cal.PRIORS['window_days']+2)
    first = str(as_of-dt.timedelta(days=cal.PRIORS['window_days']))
    calls = arrival.mirrored_rows('prediction_checkpoints', start.timestamp(), midnight.timestamp(), root=str(root),
        where=lambda r: first <= r['target_date'] < report_first)
    ids = {p['checkpoint_id'] for p in calls}
    facts = arrival.mirrored_rows('fact_checkpoint_outcome', start.timestamp(), midnight.timestamp(), root=str(root),
        where=lambda r: r['checkpoint_id'] in ids)
    for row in calls:
        for field in ('probs', 'predictive_context', 'raw_probs', 'baseline_probs'):
            row[field] = json.loads(row[field]) if isinstance(row.get(field), str) and row[field] else row.get(field) or None
        row['frozen_at'] = row.get('frozen_at') or None
        value = row.get('inputs_ok')
        if value is None or value == '':
            row['inputs_ok'] = None
        elif isinstance(value, bool):
            pass
        elif str(value).lower() in ('true', 't', '1', 'false', 'f', '0'):
            row['inputs_ok'] = str(value).lower() in ('true', 't', '1')
        else:
            raise ValueError('invalid mirrored checkpoint boolean: inputs_ok')
    for fact in facts:
        # CSV mirrors preserve values as text. Decode evidence types before
        # collect() applies the same logic as the typed live REST response.
        for field in ('market_complete', 'market_hit'):
            value = fact.get(field)
            if value is None or value == '':
                fact[field] = None
            elif isinstance(value, bool):
                pass
            elif str(value).lower() in ('true', 't', '1', 'false', 'f', '0'):
                fact[field] = str(value).lower() in ('true', 't', '1')
            else:
                raise ValueError('invalid mirrored outcome boolean: '+field)
        for field in ('log_loss_market', 'brier_market'):
            value = fact.get(field)
            fact[field] = None if value is None or value == '' else float(value)
        for field in ('settled_at', 'banked_at'):
            fact[field] = fact.get(field) or None
    return calls, facts


def run(score_only=False, now=None):
    started=time.monotonic()
    now=now or dt.datetime.now(dt.timezone.utc)
    first=(now.date()-dt.timedelta(days=30)).isoformat()
    cities=get_cities(require_coords=False,extra=('display_name',))
    # The database keeps 7 days of calls; the older days of the 30 come from
    # the private mirror, the same rows it returned before it was pruned.
    p=checkpoint_history.read('prediction_checkpoints',[('select','checkpoint_id,city_key,target_date,checkpoint,station,inputs_ok,decided_at,local_decision_time,frozen_at,input_as_of,input_sha256,priced_from,engine_version,probs,raw_probs,baseline_probs,predictive_context'),('target_date','gte.'+first)],
                              rest_fn=rest,rest_all_fn=rest_all,order='checkpoint_id.asc',page_size=1000,now=now)
    outcomes=rest_all('v_checkpoint_outcome',[('select','checkpoint_id,winner_band_id,settled_at,banked_at,market_complete,market_hit,log_loss_market,brier_market'),('target_date','gte.'+first)],order='checkpoint_id.asc',page_size=1000)
    da=rest_all('v_day_ahead_frozen_validation',[('select','*'),('for_date','gte.'+first)],order='city_key.asc,for_date.asc',page_size=1000)
    reviews=rest_all('derived_day_review',[('select','*'),('target_date','gte.'+first)],order='city_key.asc,target_date.asc',page_size=1000)
    states=[r['state'] for r in rest_all('derived_wx_city_calibration',[('select','state')],order='model_version.asc,city_key.asc,phase.asc',page_size=1000)]
    prior_reports=rest_all('derived_city_prediction_validation',[
        ('select','city_key,checkpoint,scope,as_of,payload_fingerprint:report->>'+REPORT_FINGERPRINT+',model_selection:report->model_selection')],
        order='city_key.asc,checkpoint.asc,scope.asc',page_size=1000)
    selections=[r['model_selection'] for r in prior_reports if r['scope']=='served' and r.get('model_selection')]
    early_states=rest_all('derived_mos_coefficients',[
        ('select','city_key,lead_days,as_of,computed_at,version,calibration')],
        order='city_key.asc,lead_days.asc',page_size=1000)
    meta=json.loads((ROOT/'data/models/wxrd/wxrd-v3_remaining.json').read_text())
    # Same version identity as the serving/shadow readers; no ML dependency.
    import sys
    sys.path.insert(0,str(ROOT/'tools'))
    from wxpredict.wxrd_live import variant_version
    version=variant_version(meta,'wxrd3')
    import contract_inputs
    regime_prefix=contract_inputs.version(version,contract_inputs.CONTRACT)
    active_versions={c['city_key']:version for c in cities}
    for checkpoint in sorted(p,key=lambda r:(str(r.get('target_date','')),str(r.get('decided_at','')))):
        raw=(checkpoint.get('predictive_context') or {}).get('raw_model_version') or checkpoint.get('priced_from')
        if raw==version or str(raw).startswith(regime_prefix+':'):
            active_versions[checkpoint['city_key']]=raw
    version_cities={}
    for city,input_version in active_versions.items():
        version_cities.setdefault(input_version,[]).append(city)
    versions=tuple(sorted(version_cities))
    detail={'score_only':score_only,'active_cities':len(cities),'capture_schedule_policy':'saved-city-clock-v1',
            'load_seconds':round(time.monotonic()-started,3)}
    if not score_only:
        older_p, older_outcomes = [], []
        try:
            older_p, older_outcomes = older_predictor_calls(ROOT, now.date(), first)
            detail['learning_history'] = 'verified mirrored originals plus current original calls'
        except (OSError, ValueError, KeyError) as exc:
            detail['learning_history'] = 'older mirror unavailable: '+type(exc).__name__
            # A 30-day reporting slice is not a substitute for the verified
            # learning window. Never refresh/replace fitted state after an
            # integrity, completeness or I/O failure in that history.
            detail['calibration_state_preserved'] = True
            log_run(JOB, 'error', 0, detail)
            raise RuntimeError('Learning history unavailable; calibration state preserved') from exc
        learning = learning_pairs(older_p+p, older_outcomes+outcomes, cities)
        fitted=[]
        selected=[]
        for input_version in versions:
            fitted.extend(cal.fit(learning,version_cities[input_version],input_version,now.date(),states))
            selected.extend(selector.fit(learning,version_cities[input_version],input_version,now,selections))
        selections=selected
        detail['early_history'] = detail['learning_history']
        early_fitted=early.fit(collect(older_p+p,older_outcomes+outcomes,[],cities,{},now),now.date(),states)
        fitted.extend(early_fitted)
        ensemble_eligibility={}
        ensemble_fitted=ensemble_early.fit(collect(older_p+p,older_outcomes+outcomes,[],cities,{},now),now.date(),states,
                                           diagnostics=ensemble_eligibility)
        fitted.extend(ensemble_fitted)
        path=ROOT/'data/eval/wxpredict/city_calibration'/f'{now.date()}.json'
        path.parent.mkdir(parents=True,exist_ok=True)
        public_states=[ensemble_early.summary(s) if s.get('policy')==ensemble_early.POLICY else s for s in fitted]
        path.write_text(json.dumps(dict(as_of=now.isoformat(),policy=cal.POLICY,states=public_states,model_selection=selections),sort_keys=True,indent=2)+'\n')
        upsert_replace('derived_wx_city_calibration',[dict(model_version=s['model_version'],city_key=s['city_key'],phase=s['phase'],as_of=s['as_of'],version=s['version'],state=s) for s in fitted], 'model_version,city_key,phase')
        import predictive_product
        from common import rpc
        detail['product_releases']=predictive_product.publish_sources(ensemble_fitted,rpc)
        states=[s for s in states if s['model_version'] not in versions and s.get('policy') not in (early.POLICY,ensemble_early.POLICY)]+fitted
        detail.update(calibration_cells=len(fitted),decisions=dict(Counter(s['decision'] for s in fitted)),
                      eligible_learning_calls=sum(len(cal.eligible_rows(learning,now.date(),v)) for v in versions),
                      input_versions=list(versions))
        detail.update(selection_cells=len(selections),selection_decisions=dict(Counter(s['decision'] for s in selections)))
        detail.update(early_adaptation_cells=len(early_fitted),early_adaptation_decisions=dict(Counter(s['decision'] for s in early_fitted)))
        detail.update(ensemble_cells=len(ensemble_fitted),ensemble_decisions=dict(Counter(s['decision'] for s in ensemble_fitted)),
                      ensemble_eligibility=ensemble_eligibility)
    data=reports(collect(p,outcomes,da,cities,{},now),cities,reviews,states,now,version,selections,early_states,
                 model_versions=active_versions)
    from wxpredict import cycle_registry
    registry_state = cycle_registry.registry()
    shadow = registry_state.get('current')
    for row in data:
        row['report']['learning_pipeline'] = dict(raw_model_fit_through=meta.get('fit_last'),
            challenger_status=('forward validated research challenger' if registry_state.get('forward_validated')
                               else 'awaiting forward validation') if shadow else 'no challenger registered',
            challenger_available_at=(shadow or {}).get('available_at'),
            challenger_model_sha256=(shadow or {}).get('model_sha256'))
        row['report'] = stored_fields(row['report'])
    publishing=time.monotonic()
    alerts=[dict(city=r['city_key'],checkpoint=r['checkpoint'],flags=r['report']['regression']['flags'])
            for r in data if r['scope']=='served' and r['report'].get('regression',{} )
            and r['report']['regression']['flags']]
    detail['regression_watch']=dict(policy=predictive_regression.POLICY,attention_cells=len(alerts),alerts=alerts)
    detail['prepare_seconds']=round(publishing-started-detail['load_seconds'],3)
    try:
        share=sharing_ready()
    except Exception as exc:  # never a reason to fail the run: store whole reports
        share=False
        detail['report_sharing_error']=type(exc).__name__
    n=publish_reports(data,prior_reports,detail,share=share)
    detail['publish_seconds']=round(time.monotonic()-publishing,3)
    log_run(JOB,'attention' if alerts else 'ok',n,detail)
    print(json.dumps(dict(rows=n,**detail)),flush=True)
    return detail


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--score-only',action='store_true')
    run(parser.parse_args().score_only)
