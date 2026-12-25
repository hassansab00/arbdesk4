"""All-City NO: the daily card at 08:00 Beirut, kept in the app. Paper only; nothing is sent anywhere.

The handoff (20 Dec, section 4): "Match the existing daily card window: 08:00 Beirut in December",
"Target is the daily card's intended Beirut calendar date", and "Support report reruns idempotently;
keep native publishing disabled until parity and authorized cutover. The existing Dot report remains
the official sender until then." Hassan, for FreezeLedger on 19 Dec: "Just report in app".

So: on Beirut date X, from 08:00 Beirut, one card for target date X, written once
(`all_city_no_cards`, unique per strategy and date, append-only). It is built from the stored
decision for X, never from a fresh quote, so a rerun builds the same card. A run before 08:00
writes nothing. A late run still writes today's card, never an earlier day's. If X has no decision
yet, nothing is written and the run says it is waiting.
"""
import datetime as dt
import hashlib
import json
from decimal import Decimal
from zoneinfo import ZoneInfo

from . import ledger, policy

ZONE = 'Asia/Beirut'
AT = (8, 0)
KIND = 'card_0800'
FIRST_CARD = dt.date(2026, 12, 21)   # the day writes went on; no card is written for an earlier date


def due(now, written_dates):
    """(state, report_date): 'early' before 08:00 Beirut, 'written' if today's card exists, else 'due'."""
    local = now.astimezone(ZoneInfo(ZONE))
    day = local.date()
    if (local.hour, local.minute) < AT or day < FIRST_CARD:
        return 'early', str(day)
    if str(day) in {str(d) for d in written_dates}:
        return 'written', str(day)
    return 'due', str(day)


def _s(v):
    return None if v is None else str(v)


def _ts(v):
    return dt.datetime.fromisoformat(str(v).replace('Z', '+00:00'))


def balance(book):
    """Cash from the stored book: $30, less open entries at cost, plus settled P&L."""
    entered = [r for r in book if r['status'] == 'entered']
    open_cost = sum((Decimal(str(r['all_in'])) for r in entered if r.get('state') == 'open'), Decimal(0))
    realized = sum((Decimal(str(r['pnl'])) for r in entered if r.get('state') in ('won', 'lost')), Decimal(0))
    return {'start': str(policy.BANKROLL), 'available': str(policy.BANKROLL + realized - open_cost),
            'open_cost': str(open_cost), 'realized': str(realized), 'entries': len(entered),
            'won': sum(1 for r in entered if r.get('state') == 'won'),
            'lost': sum(1 for r in entered if r.get('state') == 'lost'),
            'open': sum(1 for r in entered if r.get('state') == 'open')}


def previous_cutoff(cards, report_date):
    """The build time of the newest stored card before `report_date`, or None if there is none.

    cards: [{'report_date', 'built_at'}]. The next card lists settlements verified after this instant,
    so consecutive cards never list one twice and a skipped day loses none (Codex on #616).
    """
    earlier = [c for c in cards if str(c['report_date']) < report_date and c.get('built_at')]
    return _ts(max(earlier, key=lambda c: str(c['report_date']))['built_at']) if earlier else None


def build(report_date, book, now, since=None):
    """The card row for target date `report_date`, or None while that date has no decision.

    book: v_all_city_no_book rows (each decision with its settlement state, payout, pnl, verified_at).
    since: the previous card's build time (previous_cutoff); settlements verified after it and at or
    before `now` are listed. None (the first card): every settlement verified by `now`.
    """
    today = [r for r in book if str(r['target_date']) == report_date]
    if not today:
        return None
    d = today[0]
    detail = d.get('detail') or {}
    entry = detail.get('entry') or {}
    shares = Decimal(str(d['shares'])) if d.get('shares') is not None else None
    all_in = Decimal(str(d['all_in'])) if d.get('all_in') is not None else None
    decision = {
        'status': d['status'], 'reason': d['reason'], 'evidence_complete': d['evidence_complete'],
        'city_key': d.get('city_key'), 'bucket': d.get('bucket'), 'side': 'NO' if d['status'] == 'entered' else None,
        'shares': _s(d.get('shares')), 'all_in': _s(d.get('all_in')),
        'cost_per_share': _s((all_in / shares).quantize(Decimal('0.000001'))) if shares else None,
        'p_no': _s(d.get('p_no')), 'edge': _s(d.get('edge')),
        'payout_if_win': _s(shares), 'profit_if_win': _s(shares - all_in) if shares is not None else None,
        'loss_if_lose': _s(-all_in) if all_in is not None else None,
        'start_ask': entry.get('start_ask'), 'levels': entry.get('levels'),
        'local_freeze': entry.get('local_freeze'), 'city_zone': entry.get('zone'), 'station': entry.get('station'),
        'quote_pair_complete_at': _s(d.get('entered_at')), 'cash_before': _s(d.get('cash_before')),
        'calls': detail.get('calls'), 'passing': detail.get('passing'),
        'reject_breakdown': detail.get('reject_breakdown'), 'missing_cities': detail.get('missing_cities'),
        'state': d.get('state'), 'decided_at': _s(d.get('decided_at')),
        # False: written after the city's target day began, so a retrospective simulation, not a prospective trade
        'booked_before_day': (ledger.booked_before_day(d.get('decided_at'), entry.get('zone'), report_date)
                              if d['status'] == 'entered' else None),
    }
    settled = [{'target_date': str(r['target_date']), 'city_key': r.get('city_key'), 'bucket': r.get('bucket'),
                'state': r.get('state'), 'payout': _s(r.get('payout')), 'pnl': _s(r.get('pnl')),
                'verified_at': _s(r.get('verified_at'))}
               for r in sorted(book, key=lambda r: str(r['target_date']))
               if r.get('state') in ('won', 'lost') and r.get('verified_at')
               and (since is None or since < _ts(r['verified_at'])) and _ts(r['verified_at']) <= now]
    payload = {'kind': KIND, 'strategy_id': policy.STRATEGY_ID, 'record_type': policy.RECORD_TYPE,
               'version': policy.VERSION, 'report_date': report_date, 'target_date': report_date,
               'zone': ZONE, 'at': '%02d:%02d' % AT, 'built_at': now.isoformat(),
               'quotes_are': 'historical checkpoint quotes, not live', 'paper_only': True,
               'decision': decision, 'settled_since_last_card': settled, 'balance': balance(book)}
    text = json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)
    return {'strategy_id': policy.STRATEGY_ID, 'kind': KIND, 'report_date': report_date,
            'target_date': report_date, 'decision_id': d['decision_id'], 'payload': json.loads(text),
            'payload_sha256': hashlib.sha256(text.encode()).hexdigest()}
