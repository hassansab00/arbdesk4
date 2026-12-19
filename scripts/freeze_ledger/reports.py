"""The 23:00 and 08:00 Asia/Beirut reports, and settlement from the venue's winning token. Pure."""
import datetime as dt
import hashlib
import json
from decimal import Decimal
from zoneinfo import ZoneInfo

from . import policy


def due_reports(now, existing):
    """[(kind, report_date, trade_date)] whose Beirut time has passed today and that are not saved yet.

    asia_2300 on Beirut date X covers trade date X+1 (Hassan trades the evening
    before): the picks frozen so far. recap_0800 on Beirut date X covers trade
    date X: every pick, and what settled. One of each per Beirut date; a late
    run still writes today's, never a past day's.
    """
    local = now.astimezone(ZoneInfo(policy.REPORT_ZONE))
    out = []
    for kind, (hour, minute) in sorted(policy.REPORTS.items()):
        if (local.hour, local.minute) < (hour, minute):
            continue
        day = local.date()
        trade = day + dt.timedelta(days=1) if kind == 'asia_2300' else day
        if (kind, str(day)) not in existing:
            out.append((kind, str(day), str(trade)))
    return out


def _card(entry):
    keys = ('ledger', 'city_key', 'station', 'bucket', 'side', 'model', 'slot', 'stake', 'shares', 'cost', 'fee',
            'cost_per_share', 'p_conservative', 'edge', 'profit_if_win', 'loss_if_lose', 'state', 'pnl', 'entered_at')
    return {k: (str(entry.get(k)) if isinstance(entry.get(k), Decimal) else entry.get(k)) for k in keys}


def build(kind, report_date, trade_date, decisions, book, balances, now):
    picks = [_card(e) for e in book if str(e['target_date']) == trade_date]
    rows = [d for d in decisions if str(d['target_date']) == trade_date]
    counts = {s: sum(1 for d in rows if d['status'] == s) for s in policy.STATUSES}
    payload = {'kind': kind, 'report_date': report_date, 'trade_date': trade_date, 'policy': policy.VERSION,
               'built_at': now.isoformat(), 'zone': policy.REPORT_ZONE, 'picks': picks, 'decisions': counts,
               'blocked_reasons': sorted({d['reason'] for d in rows if d['status'] in ('Blocked', 'Unpriced')})[:40],
               'balances': [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in b.items()} for b in balances]}
    if kind == 'recap_0800':
        since = (now - dt.timedelta(days=1)).isoformat()
        payload['settled_since_last'] = [_card(e) for e in book if e.get('settled_at') and str(e['settled_at']) >= since]
    text = json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)
    return {'kind': kind, 'report_date': report_date, 'trade_date': trade_date, 'policy_version': policy.VERSION,
            'payload': payload, 'payload_sha256': hashlib.sha256(text.encode()).hexdigest()}


def settle(open_entries, resolutions):
    """Settlement rows for entries whose band the venue confirmed. Never from chart odds.

    resolutions: v_venue_band_resolution rows by band_id. Payout is 1 a share
    when the entry's own token is the winning token, else 0.
    """
    out = []
    for e in open_entries:
        r = resolutions.get(str(e['band_id']))
        if not r or r.get('resolution_state') != 'confirmed' or not r.get('winning_token'):
            continue
        payout = 1 if str(r['winning_token']) == str(e['token_id']) else 0
        pnl = Decimal(str(e['shares'])) * payout - Decimal(str(e['cost']))
        out.append({'entry_id': e['entry_id'], 'winning_token': str(r['winning_token']), 'payout_per_share': payout,
                    'pnl': str(pnl), 'confirmed_at': r.get('confirmed_at')})
    return out
