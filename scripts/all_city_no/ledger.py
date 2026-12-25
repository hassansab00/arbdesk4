"""All-City NO: when a target date is due, the stored decision row, and settlement rows. Pure: no I/O.

The runner (scripts/all_city_no_run.py) reads and writes through a store; everything it decides
is here so the tests can check it without a database.
"""
import datetime as dt
import json
from decimal import Decimal
from zoneinfo import ZoneInfo

from . import evaluate, policy

FIRST_TARGET = dt.date(2026, 12, 19)      # the first target any call on or after activation can be for
FREEZE_LOCAL = dt.time(18, 0)             # d1_eve: 18:00 station-local on the day before the target
# A city's call is frozen at the first tick after its 18:00 (the tick runs hourly, so up to an hour
# later: Istanbul's 19 Dec call was frozen at 18:37:35 local), and its receipts arrive within the
# 120 s window. A target is due once that has passed for every registry city, with a quarter hour
# to spare for a slow tick. Not measured for every city: a call frozen later than this is still
# read if it is in by the decision, and a city with no call yet is reported, not waited for.
SETTLE_LAG = dt.timedelta(hours=1, seconds=policy.QUOTE_WINDOW_S, minutes=15)


def due_at(target, zones):
    """The UTC instant after which `target` is decided: the latest city's freeze lag after its local 18:00."""
    day_before = target - dt.timedelta(days=1)
    return max(dt.datetime.combine(day_before, FREEZE_LOCAL, tzinfo=ZoneInfo(z)).astimezone(dt.timezone.utc)
               for z in zones.values()) + SETTLE_LAG


def due_dates(now, zones, last_decided):
    """Target dates to decide now, oldest first: from the day after the last decision (or the first target)
    through the newest one whose freeze lag has passed everywhere. Never one before a decided date."""
    missing = sorted(set(policy.PRIORS) - set(zones))
    if missing:
        raise ValueError(f'no time zone for registry cities {missing}')
    start = (last_decided + dt.timedelta(days=1)) if last_decided else FIRST_TARGET
    out, day = [], start
    while due_at(day, zones) <= now:
        out.append(day)
        day += dt.timedelta(days=1)
    return out


def booked_before_day(booked_at, zone, target):
    """Whether a record was written before the target date began in the city's own zone. One written later is
    a retrospective simulation, whatever time its quotes carry (Hassan, 25 Dec). No zone: not shown, so False."""
    if not booked_at or not zone:
        return False
    at = booked_at if isinstance(booked_at, dt.datetime) else dt.datetime.fromisoformat(
        str(booked_at).replace('Z', '+00:00'))
    return at.astimezone(ZoneInfo(zone)).date() < dt.date.fromisoformat(str(target))


def _num(x):
    return None if x is None else str(x)


def _compact(c):
    keep = ('city_key', 'call_id', 'status', 'reason', 'clock', 'freeze_at', 'local_freeze', 'bucket', 'band_id',
            'yes_quote', 'no_quote', 'yes_snapshot', 'no_snapshot', 'yes_received_at', 'no_received_at',
            'p_no', 'edge', 'shares', 'all_in', 'start_ask')
    return {k: (_num(v) if isinstance(v, Decimal) else v) for k, v in c.items() if k in keep}


def decision_row(decision, read_at, booked='at_close'):
    """The all_city_no_decisions row for evaluate.decide()'s result. `booked`: 'as_qualified' when written in the
    hour its city qualified, 'at_close' when written after every city's freeze."""
    e = decision['entry']
    selectable = set(policy.PRIORS) - policy.EXCLUDED
    detail = {
        'reason_detail': decision['reason'], 'calls': decision['calls'], 'priced': decision['priced'],
        'passing': decision['passing'], 'reject_breakdown': decision['reject_breakdown'],
        'ordering': [list(o) for o in decision['ordering']],
        'missing_cities': sorted(selectable - {c['city_key'] for c in decision['candidates']}),
        'candidates': [_compact(c) for c in decision['candidates']],
        'inputs_read_at': str(read_at), 'booked': booked, 'quotes_are': 'historical checkpoint quotes, not live',
        'prior': {'strength': policy.PRIOR_STRENGTH, 'pooled_no': str(policy.POOLED_NO_RATE)},
    }
    if e:
        detail['entry'] = {'yes_quote': e['yes_quote'], 'no_quote': e['no_quote'], 'yes_snapshot': e['yes_snapshot'],
                           'no_snapshot': e['no_snapshot'], 'levels': e['levels'], 'notional': str(e['notional']),
                           'fee': str(e['fee']), 'effective_cost': str(e['effective_cost']),
                           'start_ask': str(e['start_ask']), 'limit_price': str(e['limit_price']),
                           'local_freeze': e['local_freeze'], 'station': e['station'], 'zone': e['zone']}
    row = {'strategy_id': policy.STRATEGY_ID, 'record_type': policy.RECORD_TYPE, 'version': policy.VERSION,
           'target_date': decision['target_date'], 'status': 'entered' if e else 'no_entry',
           'reason': decision['reason'], 'evidence_complete': bool(decision['evidence_complete']),
           'cash_before': str(decision['cash_before']), 'detail': json.loads(json.dumps(detail, default=str))}
    if e:
        row.update({'city_key': e['city_key'], 'call_id': str(e['call_id']), 'band_id': str(e['band_id']),
                    'bucket': e.get('bucket'), 'token_yes': str(e['token_yes']), 'token_no': str(e['token_no']),
                    'shares': str(e['shares']), 'all_in': str(e['all_in']), 'p_no': str(e['p_no']),
                    'edge': str(e['edge']), 'entered_at': e['clock']})
    return row


def ledger_inputs(decisions, settlements):
    """evaluate.cash_available()'s entries and settlements from the stored rows."""
    entries = [{'entry_id': d['decision_id'], 'all_in': d['all_in'], 'entered_at': d['entered_at']}
               for d in decisions if d['status'] == 'entered']
    paid = [{'entry_id': s['decision_id'], 'payout': s['payout'], 'verified_at': s['verified_at']}
            for s in settlements]
    return entries, paid


def settlement_rows(open_entries, resolutions):
    """(rows, blocked): a settlement per entry whose band the venue confirmed with one of the entry's own
    tokens winning. Never from chart odds. A confirmed band whose winner is neither token is blocked."""
    rows, blocked = [], []
    for d in open_entries:
        r = resolutions.get(str(d['band_id']))
        if (not r or r.get('resolution_state') != 'confirmed' or not r.get('winning_token')
                or not r.get('confirmed_at')):
            continue
        token = str(r['winning_token'])
        if token not in (str(d['token_yes']), str(d['token_no'])):
            blocked.append({'decision_id': d['decision_id'], 'winning_token': token,
                            'reason': 'winning token is neither side of the entry'})
            continue
        result = evaluate.settle({'shares': Decimal(str(d['shares'])), 'all_in': Decimal(str(d['all_in']))},
                                 1 if token == str(d['token_no']) else 0, verified=True)
        rows.append({'decision_id': d['decision_id'], 'outcome': result['state'], 'winning_token': token,
                     'payout_per_share': 1 if result['state'] == 'won' else 0, 'payout': str(result['payout']),
                     'pnl': str(result['pnl']), 'verified_at': r.get('confirmed_at')})
    return rows, blocked
