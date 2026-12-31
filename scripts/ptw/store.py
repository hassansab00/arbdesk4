"""Supabase reads and immutable writes for the fitted-weather runner (service role).

The only market data read is contract structure (bands, units, the verified
winner and when it was verified). No price, book, quote or favourite column is
selected anywhere in this file; tests/test_ptw.py checks that.
"""
import datetime as dt

from common import insert, rest, rest_all, rpc

FORECAST_COLUMNS = ('city_key', 'target_date', 'checkpoint', 'policy_version', 'model_version', 'model', 'station',
                    'market_id', 'local_freeze_time', 'scheduled_at', 'cutoff_at', 'fit_id', 'input_id', 'probs',
                    'pick_band_id', 'pick_prob', 'raw08_band_id', 'raw08_prob', 'mu_c', 'sigma_c', 'observed_max_c',
                    'observation_note', 'ladder', 'engine_manifest_sha256', 'block_reason')
INPUT_COLUMNS = ('city_key', 'target_date', 'policy_version', 'purpose', 'cycle_policy', 'complete', 'families',
                 'attempts', 'maxima_c', 'features', 'peak_at', 'source_hashes', 'input_sha256', 'captured_at', 'attempt')
# What each reader uses, and no more: egress is capped on the free plan. On 31 Dec
# (10:36Z tick) these reads were 5.2 of the 7.3 MB the hour received, most of it
# request receipts and token ids that nothing downstream looks at.
TRAINING_COLUMNS = ('city_key', 'target_date', 'policy_version', 'cycle_policy', 'complete', 'attempt', 'maxima_c',
                    'features', 'peak_at', 'source_hashes')
STATUS_COLUMNS = ('city_key', 'target_date', 'purpose', 'complete', 'attempt')
FIT_COLUMNS = ('policy_version', 'model_version', 'fit_for_target', 'fit_cutoff', 'status', 'refusal', 'roster', 'row_count',
               'date_count', 'cycle_mix', 'training_keys', 'exclusions', 'state', 'state_sha256', 'latest_label_at',
               'engine_manifest_sha256', 'attempt')


def _in(values):
    return 'in.(' + ','.join(str(v) for v in values) + ')'


class Store:
    def cities(self):
        return rest('cities', {'select': 'city_key,icao,timezone,latitude,longitude,status,unit'})

    def markets(self, dates):
        rows = rest_all('v_canonical_markets', {'select': 'market_id,city_key,resolution_date,unit',
                                                'resolution_date': _in(dates)}, order='market_id')
        if not rows:
            return []
        verified = {r['market_id']: r.get('resolution_verified_at') for r in rest_all(
            'markets', {'select': 'market_id,resolution_verified_at', 'resolution_date': _in(dates)},
            order='market_id')}
        for r in rows:
            r['resolution_verified_at'] = verified.get(r['market_id'])
        return rows

    def bands(self, market_ids, ids=True):
        """Each market's buckets; ids=False leaves out the venue's condition and token ids."""
        columns = ('band_id,market_id,band_index,band_label,band_lo,band_hi,open_low,open_high'
                   + (',condition_id,token_yes,token_no' if ids else ''))
        out = {}
        wanted = list(market_ids)
        for i in range(0, len(wanted), 100):
            for b in rest_all('v_canonical_bands', {
                    'select': columns, 'market_id': _in(wanted[i:i + 100])}, order='band_id'):
                out.setdefault(b['market_id'], []).append(b)
        return out

    def resolutions(self, market_ids):
        out = {}
        ids = list(market_ids)
        for i in range(0, len(ids), 100):
            for r in rest_all('v_venue_market_resolution', {
                    'select': 'market_id,resolution_state,winning_band_id,confirmed_at',
                    'market_id': _in(ids[i:i + 100])}, order='market_id'):
                out[r['market_id']] = r
        return out

    def _inputs(self, columns, first, last, *where):
        return rest_all('ptw_inputs', [('select', ','.join(columns)), ('target_date', f'gte.{first}'),
                                       ('target_date', f'lte.{last}'), *where], order='input_id')

    def inputs(self, first, last):
        """The rows a fit trains on, without their request receipts."""
        return self._inputs(TRAINING_COLUMNS, first, last)

    def input_status(self, first, last):
        """Which station-days are held; the request receipts of the incomplete ones only."""
        return (self._inputs(STATUS_COLUMNS, first, last, ('complete', 'is.true'))
                + self._inputs(STATUS_COLUMNS + ('attempts',), first, last, ('complete', 'is.false')))

    def input_for(self, city, target, purpose='forecast'):
        """The latest attempt for the key (20261225090000: a refused training input may be retried)."""
        rows = rest('ptw_inputs', {'select': '*', 'city_key': f'eq.{city}', 'target_date': f'eq.{target}',
                                   'purpose': f'eq.{purpose}', 'order': 'attempt.desc', 'limit': '1'})
        return rows[0] if rows else None

    def fits_for(self, policy, target):
        """Every attempt for the target, oldest first: refused ones, then at most one fitted."""
        return rest('ptw_fits', {'select': '*', 'policy_version': f'eq.{policy}', 'fit_for_target': f'eq.{target}',
                                 'order': 'attempt.asc'})

    def fit_for(self, policy, target):
        """The target's fitted state if there is one, else its latest refusal."""
        rows = self.fits_for(policy, target)
        fitted = [r for r in rows if r.get('status') == 'fitted']
        return fitted[0] if fitted else (rows[-1] if rows else None)

    def written(self, policy, dates):
        rows = rest('ptw_forecasts', {'select': 'city_key,target_date', 'policy_version': f'eq.{policy}',
                                      'target_date': _in(dates)})
        return {(r['city_key'], str(r['target_date'])) for r in rows}

    def save_input(self, row):
        insert('ptw_inputs', [{k: row.get(k) for k in INPUT_COLUMNS}])
        return self.input_for(row['city_key'], row['target_date'], row['purpose'])

    def save_fit(self, record):
        body = dict(record, row_count=record['rows'], date_count=record['dates'])
        insert('ptw_fits', [{k: body.get(k) for k in FIT_COLUMNS}])
        return self.fit_for(record['policy_version'], record['fit_for_target'])

    def score(self):
        """Score every made forecast whose market the venue confirmed (ptw_score())."""
        return rpc('ptw_score')

    def accuracy(self):
        return {'accuracy': rest('v_ptw_accuracy', {'select': '*', 'order': 'win,split'}),
                'coverage': rest('v_ptw_coverage', {'select': '*', 'order': 'win'}),
                'reliability': rest('v_ptw_reliability', {'select': '*', 'order': 'model,decile'})}

    def save_forecast(self, row):
        body = {k: row.get(k) for k in FORECAST_COLUMNS}
        body['detail'] = {k: v for k, v in row.items() if k not in FORECAST_COLUMNS}
        insert('ptw_forecasts', [body])


def today_utc():
    return dt.datetime.now(dt.timezone.utc).date()
