"""A proved unreadable report clock fails the job once, not every run.

Synthetic station and reports; no proprietary source responses or winners.
"""
import datetime as dt
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest

import weather_outcomes as w

UTC = dt.timezone.utc
DAY = dt.date(2026, 10, 12)
NOW = dt.datetime(2026, 10, 13, 2, tzinfo=UTC)
MESSAGE = 'AWC supplementary window contains unreadable or conflicting reports'
BROKEN = 'METAR KAAA 122000 11008KT CAVOK 28/14 Q1000 NOSIG'
OTHER = 'METAR KAAA 121900 11008KT CAVOK 31/14 Q1000 NOSIG'


def window_reply(right, broken):
    """Readable reports inside the window, plus the broken one in its window."""
    left = right - dt.timedelta(hours=7)
    lines = [f'METAR KAAA {t:%d%H%M}Z 25/10' for t in
             (left + dt.timedelta(hours=h) for h in range(1, 8)) if t <= right and t.date() == DAY]
    if broken and left < dt.datetime(2026, 10, 12, 20, tzinfo=UTC) <= right:
        lines.append(broken)
    return '\n'.join(lines).encode()


def failed_attempt(monkeypatch, broken=BROKEN):
    def get(session, url, **kwargs):
        right = dt.datetime.fromisoformat(parse_qs(urlsplit(url).query)['date'][0].replace('Z', '+00:00'))
        return SimpleNamespace(content=window_reply(right, broken))
    monkeypatch.setattr(w, '_get', get)
    with pytest.raises(w.OutcomeError, match=MESSAGE) as caught:
        w._awc_complete_day(object(), 'KAAA', DAY, ZoneInfo('UTC'), NOW, [])
    return caught.value


def test_a_proved_unreadable_clock_is_named_on_the_failure(monkeypatch):
    error = failed_attempt(monkeypatch)
    (defect,) = error.detail['unreadable_report_times']
    assert defect['time_token'] == '122000' and defect['reason'] == 'malformed_clock_token'
    assert defect['window_end'] == '2026-10-13T00:00:00+00:00'
    # Recomputed from the failure's own retained replies, it is the same report.
    assert w._retained_clock_defects(error.detail, 'KAAA') == {defect['report_sha256']}


@pytest.mark.parametrize('text,skipped', [
    (BROKEN, ['unreadable observation time', 'conflicting observation time']),
    (BROKEN, ['conflicting observation time']),
    ('METAR KBBB 122000 25/10', ['unreadable observation time']),
    ('METAR KAAA garbage 25/10', ['unreadable observation time']),
    ('SPECI KAAA 122000 25/10', ['unreadable observation time']),
    (BROKEN, ['unreadable observation time'] * 2),
    (BROKEN, []),
])
def test_anything_but_a_proved_unreadable_clock_is_not_named(text, skipped):
    assert w._demonstrated_clock_defects(text, 'KAAA', skipped) is None


def run_with_prior(monkeypatch, current, prior_rows, *, read_fails=False, review=None):
    target = dict(city_key='synthetic', resolution_date=str(DAY), market_id='m', rules_text='rules', unit='C')
    def rest_all(path, params=None, **kw):
        if path == 'weather_resolution_attempts':
            if read_fails:
                raise RuntimeError('read failed')
            return prior_rows
        return [{'city_key': 'synthetic', 'timezone': 'UTC'}]
    monkeypatch.setattr(w, 'rest_all', rest_all)
    monkeypatch.setattr(w, '_last_attempts', lambda _: {})
    monkeypatch.setattr(w, '_existing_evidence', lambda _: {('synthetic', str(DAY)): review} if review else {})
    monkeypatch.setattr(w, '_unparseable', lambda _: {})
    monkeypatch.setattr(w, '_load_targets', lambda *a: [target])
    monkeypatch.setattr(w, 'parse_rule_spec', lambda *a: w.RuleSpec('aviation_weather_metar', 'AWC', 'KAAA', 'saved', 'C', True))
    def collect(*args):
        current.source_url = 'saved'
        raise current
    monkeypatch.setattr(w, 'collect_with_fallback', collect)
    writes, logs = [], []
    monkeypatch.setattr(w, 'upsert', lambda table, rows, key: writes.extend((table, r) for r in rows))
    monkeypatch.setattr(w, 'log_run', lambda *a: logs.append(a))
    result = w.run(now=dt.datetime(2026, 10, 25, 8, tzinfo=UTC))
    assert [table for table, _ in writes] == ['weather_resolution_attempts']
    assert writes[0][1]['outcome_status'] == 'parse_error'
    assert logs[-1][1] == 'attention' and result['needs_attention'] == 1
    return result, writes[0][1]['detail']


def prior(error, **change):
    return dict({'attempt_id': 'first', 'station_id': 'KAAA', 'source_url': 'saved',
                 'captured_at': '2026-10-13T04:47:00+00:00',
                 'incomplete_retrieval': error.detail['incomplete_retrieval']}, **change)


def test_the_same_reports_seen_on_an_earlier_attempt_do_not_fail_the_job_again(monkeypatch):
    earlier = failed_attempt(monkeypatch)
    current = failed_attempt(monkeypatch)
    result, detail = run_with_prior(monkeypatch, current, [prior(earlier)])
    assert result['known_clock_defects'] == 1 and result['failures'] == 0
    assert detail['known_clock_defect'] is True and detail['first_seen_attempt_id'] == 'first'
    assert 'observed_max_c' not in detail  # The day's maximum stays unknown.


@pytest.mark.parametrize('rows,read_fails', [
    ('first', False),                                                  # first time seen
    (None, False),                                                     # a different broken report
    ('station', False), ('source', False), ('packet', False),
    ('earlier', True),                                                 # the history cannot be read
])
def test_a_new_or_unproved_defect_still_fails_the_job(monkeypatch, rows, read_fails):
    earlier = failed_attempt(monkeypatch)
    other = failed_attempt(monkeypatch, broken=OTHER.replace('121900', '122000'))
    current = failed_attempt(monkeypatch)
    history = {'first': [], None: [prior(other)], 'station': [prior(earlier, station_id='KBBB')],
               'source': [prior(earlier, source_url='changed')],
               'packet': [prior(earlier, incomplete_retrieval={'encoding': 'gzip+base64', 'data': 'not base64!'})],
               'earlier': [prior(earlier)]}[rows]
    result, detail = run_with_prior(monkeypatch, current, history, read_fails=read_fails)
    assert result['failures'] == 1 and result['known_clock_defects'] == 0
    assert 'known_clock_defect' not in detail


def test_a_failure_with_no_named_reports_is_never_treated_as_known(monkeypatch):
    earlier = failed_attempt(monkeypatch)
    current = w.OutcomeError('parse_error', MESSAGE)
    result, _ = run_with_prior(monkeypatch, current, [prior(earlier)])
    assert result['failures'] == 1 and result['known_clock_defects'] == 0


def test_an_explicit_review_still_takes_precedence(monkeypatch):
    earlier = failed_attempt(monkeypatch)
    current = failed_attempt(monkeypatch)
    review = dict(evidence_id='retained-review', record_status='disputed',
                  parser_version='awc-clock-evidence-review-v1', station_id='KAAA', source_url='saved')
    result, detail = run_with_prior(monkeypatch, current, [prior(earlier)], review=review)
    assert result['reviewed_unresolved'] == 1 and result['known_clock_defects'] == 0
    assert 'known_clock_defect' not in detail
