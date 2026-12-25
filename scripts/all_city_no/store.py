"""All-City NO: Supabase reads and append-only writes (service role). Paper only; no order route."""
from common import insert, rest, rest_all, rpc, upsert

from . import policy


class Store:
    def zones(self):
        rows = rest_all('cities', {'select': 'city_key,timezone'}, order='city_key')
        return {r['city_key']: r['timezone'] for r in rows if r['city_key'] in policy.PRIORS and r.get('timezone')}

    def inputs(self, target):
        """The target's d1_eve original-side calls, their quote receipts and the books they captured."""
        got = rpc('all_city_no_inputs', {'p_target': str(target)})
        return got['calls'], got['quotes'], got['books'], got['read_at']

    def decisions(self):
        return rest_all('all_city_no_decisions', {
            'select': 'decision_id,target_date,status,city_key,band_id,token_yes,token_no,shares,all_in,entered_at',
            'strategy_id': f'eq.{policy.STRATEGY_ID}'}, order='target_date')

    def settlements(self):
        return rest_all('all_city_no_settlements', {'select': 'decision_id,payout,verified_at'}, order='decision_id')

    def band_resolution(self, band_ids):
        out, ids = {}, sorted(band_ids)
        for i in range(0, len(ids), 100):
            for r in rest_all('v_venue_band_resolution', {
                    'select': 'band_id,resolution_state,winning_token,confirmed_at',
                    'band_id': 'in.(' + ','.join(ids[i:i + 100]) + ')'}, order='band_id'):
                out[str(r['band_id'])] = r
        return out

    def save_decision(self, row):
        insert('all_city_no_decisions', [row])

    def save_settlements(self, rows):
        # unique (decision_id): a replayed settlement is ignored, never counted twice
        return upsert('all_city_no_settlements', rows, 'decision_id')

    def picks(self):
        return rest_all('all_city_no_picks', {
            'select': 'pick_id,target_date,rank,city_key,band_id,token_yes,token_no,shares,all_in,quote_pair_at',
            'strategy_id': f'eq.{policy.STRATEGY_ID}'}, order='pick_id')

    def save_picks(self, rows):
        # unique (target, rank) and (target, city): a second run at once adds nothing
        return upsert('all_city_no_picks', rows, 'strategy_id,target_date,city_key')

    def pick_settlements(self):
        return rest_all('all_city_no_pick_settlements', {'select': 'pick_id'}, order='pick_id')

    def save_pick_settlements(self, rows):
        return upsert('all_city_no_pick_settlements', rows, 'pick_id')

    def book(self):
        """Every decision with its settlement (v_all_city_no_book), oldest first."""
        return rest_all('v_all_city_no_book', {'select': '*', 'strategy_id': f'eq.{policy.STRATEGY_ID}'},
                        order='target_date')

    def cards(self):
        """Every stored card's date and the instant it was built (its settlement window's end)."""
        return rest_all('all_city_no_cards', {'select': 'report_date,built_at:payload->>built_at',
                                               'strategy_id': f'eq.{policy.STRATEGY_ID}'}, order='report_date')

    def save_card(self, row):
        # unique (strategy_id, report_date): a rerun or a second job at once leaves the first card
        return upsert('all_city_no_cards', [row], 'strategy_id,report_date')
