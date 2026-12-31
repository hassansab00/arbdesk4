"""Supabase reads and append-only writes for FreezeLedger (service role)."""
import datetime as dt

import call_record_history
from common import insert, rest, rest_all

from ptw.store import Store as PtwStore, _in

from all_city_no import policy as acn_policy

from . import night, policy, replacement
from .build import call_ask

DECISION_COLUMNS = ('policy_version', 'calibration_version', 'calibration_promoted', 'city_key', 'target_date',
                    'station', 'freeze_at', 'status', 'reason', 'model', 'selection', 'call', 'market_id', 'band_id',
                    'bucket', 'side', 'calibration', 'quotes', 'edge_yes', 'edge_no', 'edge', 'observation_note')
ENTRY_COLUMNS = ('decision_id', 'ledger', 'policy_version', 'city_key', 'target_date', 'slot', 'side', 'band_id',
                 'token_id', 'stake', 'shares', 'cost', 'fee', 'cost_per_share', 'payout_if_win', 'profit_if_win',
                 'loss_if_lose', 'edge', 'snapshot_id')


class Store(PtwStore):
    def ad4_calls(self, dates):
        rows = rest_all('prediction_checkpoints', {
            'select': 'checkpoint_id,city_key,target_date,decided_at,engine_version,top_band_id,top_prob,inputs_ok,'
                      'block_reason,market,market_top_band_id', 'checkpoint': 'eq.d1_eve', 'target_date': _in(dates)}, order='checkpoint_id')
        out = {}
        for r in rows:
            out.setdefault((r['city_key'], str(r['target_date'])), []).append(r)
        return out

    def ptw_forecasts(self, dates):
        rows = rest_all('ptw_forecasts', {
            'select': 'forecast_id,city_key,target_date,model,model_version,pick_band_id,pick_prob,block_reason,'
                      'frozen_at', 'target_date': _in(dates)}, order='forecast_id')
        return {(r['city_key'], str(r['target_date'])): r for r in rows}

    def ptw_scores(self):
        return rest_all('ptw_scores', {'select': 'city_key,target_date,settled_at,hit,ad4_hit,log_loss,ad4_log_loss'},
                        order='forecast_id')

    def ad4_outcomes(self):
        """Settled d1_eve calls, each with `ask`: the YES ask on its top bucket recorded on the call (fl-cal-v2)."""
        rows = rest_all('fact_checkpoint_outcome', {'select': 'checkpoint_id,city_key,target_date,decided_at,hit,settled_at',
                                                     'checkpoint': 'eq.d1_eve'}, order='checkpoint_id')
        # The ask comes from the call record, not prediction_checkpoints: that table keeps 7 days of target dates
        # (archive_observations: checkpoint_rows), so a join there gave every older outcome no ask and fl-cal-v2
        # calibrated on a week. checkpoint_call_record keeps every call's top bucket and book, and
        # call_record_history adds the archive's copy of those its prune has moved out (tick mounts call_record).
        asks = {r['checkpoint_id']: call_ask(r) for r in call_record_history.read(
            'checkpoint_call_record', {'select': 'checkpoint_id,top_band_id,market', 'checkpoint': 'eq.d1_eve'},
            rest_fn=rest, rest_all_fn=rest_all, order='checkpoint_id')}
        return [dict(r, ask=asks.get(r['checkpoint_id'])) for r in rows]

    def market_state(self, dates):
        rows = rest_all('markets', {'select': 'market_id,closed', 'resolution_date': _in(dates)}, order='market_id')
        return {r['market_id']: bool(r.get('closed')) for r in rows}

    def correlation(self):
        rows = rest_all('derived_city_correlation', {'select': 'city_a,city_b,err_corr,n_days,computed_at'},
                        order='computed_at.desc')
        out = {}
        for r in rows:
            key = (r['city_a'], r['city_b'])
            if key not in out:
                out[key] = (None if r['err_corr'] is None else float(r['err_corr']), r['n_days'])
        return out

    def decided(self, policies, dates):
        """City-days any of these policy versions decided: one decision per city-day across versions."""
        rows = rest('freeze_ledger_decisions', {'select': 'city_key,target_date', 'policy_version': _in(policies),
                                                'target_date': _in(dates)})
        return {(r['city_key'], str(r['target_date'])) for r in rows}

    def decisions(self, policy, first, last):
        return rest_all('freeze_ledger_decisions', [('select', '*'), ('policy_version', f'eq.{policy}'),
                                                    ('target_date', f'gte.{first}'), ('target_date', f'lte.{last}')],
                        order='decision_id')

    def book(self, policy):
        return rest_all('v_freeze_ledger_book', {'select': '*', 'policy_version': f'eq.{policy}'}, order='entry_id')

    def balances(self, policy):
        return rest('v_freeze_ledger_balance', {'select': '*', 'policy_version': f'eq.{policy}'})

    def band_resolution(self, band_ids):
        out = {}
        ids = list(band_ids)
        for i in range(0, len(ids), 100):
            for r in rest_all('v_venue_band_resolution', {
                    'select': 'band_id,resolution_state,winning_token,confirmed_at',
                    'band_id': _in(ids[i:i + 100])}, order='band_id'):
                out[str(r['band_id'])] = r
        return out

    def reports(self, policy, kinds_dates):
        rows = rest('freeze_ledger_reports', {'select': 'kind,report_date', 'policy_version': f'eq.{policy}'})
        return {(r['kind'], str(r['report_date'])) for r in rows}

    def save_decision(self, row):
        body = {k: row.get(k) for k in DECISION_COLUMNS}
        body['detail'] = {k: v for k, v in row.items() if k not in DECISION_COLUMNS and k not in ('books',)}
        insert('freeze_ledger_decisions', [body])
        got = rest('freeze_ledger_decisions', {'select': 'decision_id', 'city_key': f'eq.{row["city_key"]}',
                                               'target_date': f'eq.{row["target_date"]}',
                                               'policy_version': f'eq.{row["policy_version"]}'})
        return got[0]['decision_id']

    def save_entry(self, entry):
        insert('freeze_ledger_entries', [{k: entry.get(k) for k in ENTRY_COLUMNS}])

    def save_settlement(self, row):
        insert('freeze_ledger_settlements', [row])

    def save_report(self, row):
        insert('freeze_ledger_reports', [row])

    # ---- the night pick (freeze-ledger-night-v1) ----
    def night_book(self, version):
        return rest_all('v_freeze_ledger_night_book', {
            'select': 'pick_id,target_date,city_key,band_id,token_id,shares,cost,state',
            'policy_version': f'eq.{version}'}, order='pick_id')

    def night_quotes(self, band_ids, since):
        """{band_id: its newest price snapshot since `since`}: the ladder prices cities are compared at."""
        out, ids = {}, list(band_ids)
        for i in range(0, len(ids), 100):
            for r in rest_all('book_snapshots', [('select', 'snapshot_id,band_id,observed_at,best_bid,best_ask,no_best_ask'),
                                                 ('band_id', _in(ids[i:i + 100])),
                                                 ('observed_at', f'gte.{since.isoformat()}')], order='snapshot_id'):
                key, seen = str(r['band_id']), dt.datetime.fromisoformat(str(r['observed_at']).replace('Z', '+00:00'))
                if key not in out or seen > out[key]['observed_at']:
                    out[key] = {'best_bid': r['best_bid'], 'best_ask': r['best_ask'],
                                'no_best_ask': r.get('no_best_ask'), 'observed_at': seen}
        return out

    def save_night_pick(self, row):
        insert('freeze_ledger_night_picks', [row])

    def save_night_settlement(self, row):
        insert('freeze_ledger_night_settlements', [row])

    def all_city_ranks(self, dates):
        """{target_date: the ranks All-City NO has recorded}: what it can still take (one_side.py)."""
        out = {}
        for r in rest_all('all_city_no_picks', {'select': 'pick_id,target_date,rank', 'target_date': _in(dates),
                                                'strategy_id': f'eq.{acn_policy.STRATEGY_ID}'}, order='pick_id'):
            out.setdefault(str(r['target_date']), []).append(int(r['rank']))
        return out

    # ---- replacement picks (pick-replacement-v1) ----
    def dated_picks(self, dates):
        """Every pick of these trade dates, from every daily strategy: the ones that can fall, and the cities taken."""
        when = {'target_date': _in(dates)}
        entries = rest_all('v_freeze_ledger_book', {'select': 'entry_id,ledger,slot,target_date,city_key,side,band_id,bucket',
                                                    'policy_version': f'eq.{policy.VERSION}', **when}, order='entry_id')
        decisions = rest_all('freeze_ledger_decisions', {
            'select': 'decision_id,target_date,city_key,status,band_id,bucket,decided_at,detail',
            'policy_version': f'eq.{policy.VERSION}', **when}, order='decision_id')
        nights = rest_all('v_freeze_ledger_night_book', {'select': 'pick_id,target_date,city_key,side,band_id,bucket',
                                                         'policy_version': f'eq.{night.VERSION}', **when}, order='pick_id')
        acn = rest_all('all_city_no_picks', {'select': 'pick_id,target_date,city_key,band_id,bucket',
                                             'strategy_id': f'eq.{acn_policy.STRATEGY_ID}', **when}, order='pick_id')
        return ([dict(e, strategy='FreezeLedger') for e in entries] + replacement.ledger_extras(decisions, entries)
                + [dict(p, strategy='Night pick') for p in nights]
                + [dict(p, side='NO', strategy='All-City NO') for p in acn])

    def replacement_book(self, version):
        return rest_all('v_pick_replacement_book', {
            'select': 'pick_id,target_date,for_city,for_side,for_band_id,city_key,band_id,token_id,shares,cost,state',
            'policy_version': f'eq.{version}'}, order='pick_id')

    def save_replacement_pick(self, row):
        insert('pick_replacements', [row])

    def save_replacement_settlement(self, row):
        insert('pick_replacement_settlements', [row])

    # ---- the one daily method (one-method-v1) ----
    def one_method_fit(self, version):
        rows = rest('one_method_fits', {'select': 'fit_id,state', 'policy_version': f'eq.{version}',
                                        'order': 'through.desc', 'limit': '1'})
        return (rows[0]['fit_id'], rows[0]['state']) if rows else (None, None)

    def save_one_method_fit(self, state):
        insert('one_method_fits', [{'policy_version': state['version'], 'through': state['through'],
                                    'learned': state['learned'], 'state': state}])

    def one_method_calls(self, dates, ids=None):
        want = {'select': 'checkpoint_id,city_key,target_date,decided_at,top_band_id,inputs_ok,market,probs',
                'checkpoint': 'eq.d1_eve', 'target_date': _in(dates)}
        if ids is not None:
            want['checkpoint_id'] = _in(ids)
        return rest_all('prediction_checkpoints', want, order='checkpoint_id')

    def one_method_clock(self, dates):
        """The calls of these dates without their ladders: enough to see which are new."""
        return rest_all('prediction_checkpoints', {
            'select': 'checkpoint_id,city_key,target_date,decided_at,top_band_id,inputs_ok',
            'checkpoint': 'eq.d1_eve', 'target_date': _in(dates)}, order='checkpoint_id')

    def one_method_winners(self, date):
        return {r['checkpoint_id']: str(r['winner_band_id']) for r in rest_all('fact_checkpoint_outcome', {
            'select': 'checkpoint_id,winner_band_id', 'checkpoint': 'eq.d1_eve', 'target_date': f'eq.{date}'},
            order='checkpoint_id')}

    def one_method_book(self, version):
        return rest_all('v_one_method_book', {
            'select': 'pick_id,target_date,city_key,side,tier,band_id,token_id,shares,cost,state',
            'policy_version': f'eq.{version}'}, order='pick_id')

    def save_one_method_pick(self, row):
        insert('one_method_picks', [row])

    def save_one_method_settlement(self, row):
        insert('one_method_settlements', [row])
