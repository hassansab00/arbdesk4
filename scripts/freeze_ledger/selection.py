"""Which model a city's pick comes from: ArbDesk4's d1_eve call or PolyTherm fitted weather.

Chosen on the record, never on the day: the two are compared on the same city's
earlier d1_eve calls that both made and the venue settled before this freeze
(ptw_scores rows that carry ArbDesk4's comparator). With fewer than MIN_MATCHED
such days the incumbent, ArbDesk4 d1_eve, is used and the row says why. With
enough, the one with more exact hits wins; a tie goes to the lower mean log
loss, then to the incumbent. If the chosen model made no usable call today the
city is blocked: the other model is not quietly substituted.
"""
from . import policy


def choose(matched, city, target_date, decided_at):
    """matched: dicts with city_key, target_date, settled_at (unix), hit, ad4_hit, log_loss, ad4_log_loss."""
    rows = [m for m in matched
            if m['city_key'] == city and m.get('ad4_hit') is not None and m['settled_at'] is not None
            and m['settled_at'] < decided_at and str(m['target_date']) < str(target_date)]
    n = len(rows)
    ptw_hits = sum(1 for m in rows if m['hit'])
    ad4_hits = sum(1 for m in rows if m['ad4_hit'])
    evidence = {'matched': n, 'ptw_hits': ptw_hits, 'ad4_hits': ad4_hits, 'min_matched': policy.MIN_MATCHED}
    if n < policy.MIN_MATCHED:
        return policy.DEFAULT_MODEL, dict(evidence, rule=f'fewer than {policy.MIN_MATCHED} matched settled calls: '
                                                         f'the incumbent ArbDesk4 d1_eve')
    ptw_ll = sum(float(m['log_loss']) for m in rows) / n
    ad4_ll = sum(float(m['ad4_log_loss']) for m in rows) / n
    evidence.update(ptw_mean_log_loss=round(ptw_ll, 6), ad4_mean_log_loss=round(ad4_ll, 6))
    if ptw_hits != ad4_hits:
        winner = 'ptw-fitted' if ptw_hits > ad4_hits else 'ad4-d1_eve'
        return winner, dict(evidence, rule='more exact hits on matched days')
    if ptw_ll != ad4_ll:
        winner = 'ptw-fitted' if ptw_ll < ad4_ll else 'ad4-d1_eve'
        return winner, dict(evidence, rule='equal hits; lower mean log loss')
    return policy.DEFAULT_MODEL, dict(evidence, rule='equal hits and log loss: the incumbent')
