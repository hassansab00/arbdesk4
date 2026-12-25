"""All-City NO price filter: book each target date once, then settle confirmed entries (paper only).

    python scripts/all_city_no_run.py [--at ISO] [--dry-run]

Books a target date's entry in the hour its first city qualifies, the evening before; a date nothing
qualified for is closed with its reason once every registry city's d1_eve freeze has passed. Both come
from the original-side receipts (public.all_city_no_inputs) and the ledger's own cash. One
immutable decision per date; the database refuses a second one, an earlier date after a later
one, and an entry its cash does not cover. A date with no calls in the database is not decided:
the run stops there and says so, rather than write a decision it cannot evidence.

Settlement rows are written when ACN_SETTLEMENT_WRITES=on (on since 21 Dec); otherwise the run
reports what it would settle. Up to three picks a date are recorded as cities qualify (all_city_no/picks.py): the main one and
two more, tracked apart from the $30 ledger. From 08:00 Beirut it writes the day's card once, in the app only
(all_city_no/card.py). No order, signing key, notification or exchange route.
"""
import argparse
import datetime as dt
import json
import os
import sys

from all_city_no import card, evaluate, ledger, picks, policy

JOB = 'all_city_no'


def _now(at):
    return dt.datetime.fromisoformat(at.replace('Z', '+00:00')) if at else dt.datetime.now(dt.timezone.utc)


def run_decide(store, now, dry_run, writes_on=False):
    """Decide each due date, oldest first. With settlement writes on, confirmed payouts are recorded before
    every date (Codex on #610): a catch-up run must not record a date as short of cash when an earlier
    entry's payout was verified before its quote time, because a decision cannot be changed afterwards.
    A dry run carries its hypothetical entries forward, so its cash matches what a writing run would see."""
    decided = store.decisions()
    last = max((dt.date.fromisoformat(str(d['target_date'])) for d in decided), default=None)
    out = []
    for target in ledger.due_dates(now, store.zones(), last):
        if writes_on and not dry_run:
            run_settle(store, dry_run=False, writes_on=True)
        calls, quotes, books, read_at = store.inputs(target)
        firsts = evaluate.first_calls(calls, str(target))
        if not firsts:
            out.append({'target_date': str(target), 'written': False,
                        'stopped': 'no d1_eve call in the database for this date; later dates wait'})
            break
        entries, paid = ledger.ledger_inputs(decided, store.settlements())
        selectable = set(policy.PRIORS) - policy.EXCLUDED
        decision = evaluate.decide(str(target), calls, quotes, books, entries, paid,
                                   evidence_complete=selectable <= set(firsts))
        row = ledger.decision_row(decision, read_at)
        if not dry_run:
            store.save_decision(row)
            decided = store.decisions()
        else:
            decided = decided + [dict(row, decision_id=f'dry-run-{target}')]
        out.append(_decided(row, decision, dry_run))
    else:
        out.extend(_book_qualified(store, now, decided, dry_run, writes_on))
    return out


def _decided(row, decision, dry_run):
    return {'target_date': row['target_date'], 'written': not dry_run, 'status': row['status'],
            'booked': row['detail']['booked'],
            'reason': row['reason'], 'city_key': row.get('city_key'), 'shares': row.get('shares'),
            'all_in': row.get('all_in'), 'edge': row.get('edge'), 'cash_before': row['cash_before'],
            'evidence_complete': row['evidence_complete'], 'calls': decision['calls'],
            'passing': decision['passing']}


def _book_qualified(store, now, decided, dry_run, writes_on):
    """Book the next date's entry now if a city has qualified, without waiting for the other cities.

    Until 25 Dec the entry was written only after every city's freeze, about 05:37 Beirut on the trade date,
    when Asian cities had already observed most of the day (Hassan: "a discrepancy we need to fix"). The entry
    is the same one: it is the earliest quote pair to pass, and a pair received later has a later clock, so no
    later city can come before it. "No entry" does need every city, so that still waits for the close."""
    last = max((dt.date.fromisoformat(str(d['target_date'])) for d in decided), default=None)
    target = last + dt.timedelta(days=1) if last else ledger.FIRST_TARGET
    if target > now.astimezone(dt.timezone.utc).date() + dt.timedelta(days=1):
        return []
    calls, quotes, books, read_at = store.inputs(target)
    firsts = evaluate.first_calls(calls, str(target))
    if not any(c['status'] == 'passing' for c in evaluate.candidates_for(firsts, quotes, books)):
        return []
    if writes_on and not dry_run:
        run_settle(store, dry_run=False, writes_on=True)
    entries, paid = ledger.ledger_inputs(decided, store.settlements())
    decision = evaluate.decide(str(target), calls, quotes, books, entries, paid,
                               evidence_complete=set(policy.PRIORS) - policy.EXCLUDED <= set(firsts))
    if not decision['entry']:
        return []                                       # short of cash: the close records why
    row = ledger.decision_row(decision, read_at, booked='as_qualified')
    if not dry_run:
        store.save_decision(row)
    return [_decided(row, decision, dry_run)]


def run_close(store, now):
    """The whole day's counts for the date whose last city closed in the past hour, for the run log: an entry
    booked as it qualified holds only the cities in by then."""
    zones, today = store.zones(), now.astimezone(dt.timezone.utc).date()
    target = next((d for d in (today, today + dt.timedelta(days=1))
                   if dt.timedelta(0) <= now - ledger.due_at(d, zones) < dt.timedelta(hours=1)), None)
    if target is None:
        return None
    calls, quotes, books, _ = store.inputs(target)
    d = evaluate.decide(str(target), calls, quotes, books)
    return {'target_date': str(target), 'calls': d['calls'], 'priced': d['priced'], 'passing': d['passing'],
            'reject_breakdown': d['reject_breakdown'],
            'first_qualifier': d['ordering'][0][1] if d['ordering'] else None}


def run_picks(store, now, dry_run):
    """Record each date's picks as its cities qualify (picks.py). A date gets calls from the day before, so
    the window runs to tomorrow (UTC). It starts at the last decided date: that entry is booked as soon as it
    qualifies, and its second and third places can still fill. A decided date without a main pick gets none."""
    decided = store.decisions()
    last = max((dt.date.fromisoformat(str(d['target_date'])) for d in decided), default=None)
    target = max(policy.FIRST_PICK_TARGET, last or policy.FIRST_PICK_TARGET)
    stored, out = store.picks(), []
    while target <= now.astimezone(dt.timezone.utc).date() + dt.timedelta(days=1):
        existing = [p for p in stored if str(p['target_date']) == str(target)]
        if len(existing) < policy.MAX_PICKS and (existing or not last or target > last):
            calls, quotes, books, _ = store.inputs(target)
            rows = picks.new_picks(target, calls, quotes, books, existing)
            if rows and not dry_run:
                store.save_picks(rows)
            out.extend({'target_date': str(target), 'rank': r['rank'], 'city_key': r['city_key'],
                        'quote_pair_at': r['quote_pair_at'], 'written': not dry_run} for r in rows)
        target += dt.timedelta(days=1)
    return out


def run_pick_settle(store, dry_run, writes_on):
    """Settle recorded picks from the venue's confirmed winning token, as the main entries are."""
    settled = {s['pick_id'] for s in store.pick_settlements()}
    open_picks = [dict(p, decision_id=p['pick_id']) for p in store.picks() if p['pick_id'] not in settled]
    rows, blocked = ledger.settlement_rows(open_picks, store.band_resolution({str(p['band_id']) for p in open_picks}))
    rows = [{('pick_id' if k == 'decision_id' else k): v for k, v in row.items()} for row in rows]
    if writes_on and not dry_run and rows:
        store.save_pick_settlements(rows)
    return {'open': len(open_picks), 'confirmed': len(rows), 'blocked': blocked}


def run_settle(store, dry_run, writes_on):
    decided = store.decisions()
    settled = {s['decision_id'] for s in store.settlements()}
    open_entries = [d for d in decided if d['status'] == 'entered' and d['decision_id'] not in settled]
    rows, blocked = ledger.settlement_rows(open_entries, store.band_resolution({str(d['band_id']) for d in open_entries}))
    write = writes_on and not dry_run
    if write and rows:
        store.save_settlements(rows)
    return {'open': len(open_entries), 'confirmed': len(rows), 'blocked': blocked,
            'settlement_writes': 'on' if writes_on else 'off (ACN_SETTLEMENT_WRITES)',
            'written' if write else 'would_write': rows}


def run_card(store, now, dry_run):
    """Today's 08:00 Beirut card for today's target date, once; built from the stored decision only."""
    cards = store.cards()
    state, report_date = card.due(now, [c['report_date'] for c in cards])
    if state != 'due':
        return {'report_date': report_date, 'state': state}
    row = card.build(report_date, store.book(), now, since=card.previous_cutoff(cards, report_date))
    if row is None:
        return {'report_date': report_date, 'state': 'waiting: no decision for this target date yet'}
    if not dry_run:
        store.save_card(row)
    return {'report_date': report_date, 'state': 'written' if not dry_run else 'would_write',
            'status': row['payload']['decision']['status'], 'city_key': row['payload']['decision']['city_key'],
            'sha256': row['payload_sha256']}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--at')
    p.add_argument('--dry-run', action='store_true')
    args = p.parse_args(argv)
    from common import log_run
    from all_city_no.store import Store
    store = Store()
    writes_on = os.environ.get('ACN_SETTLEMENT_WRITES') == 'on'
    # picks first: rank 1 is the same city the decision books next
    result = {'strategy_id': policy.STRATEGY_ID, 'version': policy.VERSION,
              'picks': run_picks(store, _now(args.at), args.dry_run),
              'decisions': run_decide(store, _now(args.at), args.dry_run, writes_on),
              'settlement': run_settle(store, args.dry_run, writes_on)}
    result['pick_settlement'] = run_pick_settle(store, args.dry_run, writes_on)
    result['closed'] = run_close(store, _now(args.at))
    result['card'] = run_card(store, _now(args.at), args.dry_run)
    print(json.dumps(result, default=str, indent=1))
    if not args.dry_run:
        log_run(JOB, 'ok', sum(1 for d in result['decisions'] if d['written']),
                {'picks': result['picks'], 'pick_settlement': result['pick_settlement'],
                 'decisions': result['decisions'], 'settlement': {k: v for k, v in result['settlement'].items()},
                 'closed': result['closed'], 'card': result['card']})
    return 0


if __name__ == '__main__':
    sys.exit(main())
