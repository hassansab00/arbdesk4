"""All-City NO price filter: decide each due target date once, then settle confirmed entries (paper only).

    python scripts/all_city_no_run.py [--at ISO] [--dry-run]

Decides every target date whose d1_eve freezes have passed for every registry city, oldest first,
from the original-side receipts (public.all_city_no_inputs) and the ledger's own cash. One
immutable decision per date; the database refuses a second one, an earlier date after a later
one, and an entry its cash does not cover. A date with no calls in the database is not decided:
the run stops there and says so, rather than write a decision it cannot evidence.

Settlement rows are written only when ACN_SETTLEMENT_WRITES=on (off until Hassan approves);
otherwise the run reports what it would settle. No order, signing key or exchange route.
"""
import argparse
import datetime as dt
import json
import os
import sys

from all_city_no import evaluate, ledger, policy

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
        out.append({'target_date': str(target), 'written': not dry_run, 'status': row['status'],
                    'reason': row['reason'], 'city_key': row.get('city_key'), 'shares': row.get('shares'),
                    'all_in': row.get('all_in'), 'edge': row.get('edge'), 'cash_before': row['cash_before'],
                    'evidence_complete': row['evidence_complete'], 'calls': decision['calls'],
                    'passing': decision['passing']})
    return out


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


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--at')
    p.add_argument('--dry-run', action='store_true')
    args = p.parse_args(argv)
    from common import log_run
    from all_city_no.store import Store
    store = Store()
    writes_on = os.environ.get('ACN_SETTLEMENT_WRITES') == 'on'
    result = {'strategy_id': policy.STRATEGY_ID, 'version': policy.VERSION,
              'decisions': run_decide(store, _now(args.at), args.dry_run, writes_on),
              'settlement': run_settle(store, args.dry_run, writes_on)}
    print(json.dumps(result, default=str, indent=1))
    if not args.dry_run:
        log_run(JOB, 'ok', sum(1 for d in result['decisions'] if d['written']),
                {'decisions': result['decisions'], 'settlement': {k: v for k, v in result['settlement'].items()}})
    return 0


if __name__ == '__main__':
    sys.exit(main())
