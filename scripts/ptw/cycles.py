"""Fetch initialized model cycles for a set of stations and one local target day.

Per family, the cycles are tried newest first (the engine's CYCLES order) and
each station keeps the first packet that covers its whole local day. One
request carries every still-pending station of that family and cycle, as the
original collector does. A cycle not yet published simply fails to cover the
day, so a forward run can only accept what existed when it ran.

Receipts record what was asked, what came back and when; no request carries a
credential. Packets themselves are returned to the caller, never cached here:
a failed refresh cannot fall back to an older packet.
"""
import datetime as dt
import re
import threading
import time
from urllib.parse import urlencode

TIMEOUT_S = 25


class OutOfTime(Exception):
    """The caller's deadline passed before the next request; nothing of this call is complete."""

    def __init__(self, receipts):
        super().__init__('deadline passed before the next request')
        self.receipts = receipts


# A refusal that says nothing about whether the API serves the cycle: the
# request did not complete (a requests exception's name), or the API was
# rate-limited or failing (429, 5xx, its daily or minutely limit). Seen on
# 20 Dec: "ReadTimeout", "Daily API request limit exceeded" and, with
# parallel requests, "Too many concurrent requests". A cycle the
# API answered and could not serve is not transient.
TRANSIENT_STATUS = {429} | set(range(500, 600))
TRANSIENT_REASON = re.compile(r'Timeout|Connection|ProxyError|SSLError|ChunkedEncoding|limit exceeded|too many',
                              re.IGNORECASE)


def transient(receipt):
    """True when this receipt's refusal can be asked again (see TRANSIENT_REASON)."""
    if receipt.get('accepted') or not receipt.get('refusal'):
        return False
    status = receipt.get('status')
    return (isinstance(status, int) and status in TRANSIENT_STATUS) or bool(TRANSIENT_REASON.search(receipt['refusal']))


def http_get(session=None, timeout=TIMEOUT_S):
    import requests
    local = threading.local()   # one session per thread: the catch-up asks stations in parallel

    def get(url):
        s = session or getattr(local, 'session', None)
        if s is None:
            s = local.session = requests.Session()
        r = s.get(url, timeout=timeout)
        if r.status_code != 200:
            return {'error': True, 'status': r.status_code, 'reason': (r.text or '')[:200]}
        return r.json()
    return get


def fetch_day(engine, stations, day, get, clock=None, cycles=None, deadline=None, monotonic=time.monotonic,
              stop_on_transient=False):
    """stations: [(city_key, lat, lon, zone)]. Returns (selected, receipts).

    selected: {city_key: {family: packet}}; receipts: one per station, family
    and attempted cycle, accepted or not. `cycles` overrides the cycle order
    (the backfill uses the original D-1 order; forward runs use the engine's).
    `deadline` (a `monotonic` value): no request starts after it; OutOfTime is
    raised instead, carrying the receipts so far, and the day is not complete.
    `stop_on_transient` (the catch-up): a station whose cycle was refused for a
    transient reason (see `transient`) is not offered the next, older cycle of
    that family. Falling back is for a cycle the API does not have; after a
    timeout or a rate limit it would train on an older run than the collector
    would have used. The station-day stays incomplete and is asked again.
    """
    clock = clock or (lambda: dt.datetime.now(dt.timezone.utc))
    selected = {s[0]: {} for s in stations}
    receipts = []
    for family, order in (cycles or engine.CYCLES).items():
        pending = {s[0]: s for s in stations}
        needed = engine.variables(family)
        for hour in order:
            if not pending:
                break
            roster = list(pending.values())
            run = engine.run_string(day, hour)
            query = dict(latitude=','.join(str(s[1]) for s in roster), longitude=','.join(str(s[2]) for s in roster),
                         timezone='UTC', forecast_days=3, hourly=','.join(needed), models=family, run=run)
            url = engine.ENDPOINT + '?' + urlencode(query)
            if deadline is not None and monotonic() >= deadline:
                raise OutOfTime(receipts)
            asked_at = clock()
            try:
                result = get(url)
            except Exception as error:  # a network failure is a refused cycle, recorded
                result = {'error': True, 'reason': type(error).__name__}
            received_at = clock()
            if isinstance(result, dict) and result.get('error'):
                packets = [result] * len(roster)   # one failed request refuses every station in it, recorded
            else:
                packets = [result] if isinstance(result, dict) and len(roster) == 1 else result
            if not isinstance(packets, list) or len(packets) != len(roster):
                packets = [None] * len(roster)
            for station, packet in zip(roster, packets):
                city, lat, lon, zone = station
                accepted = isinstance(packet, dict) and engine.usable_packet(packet, lat, lon, zone, day, needed)
                receipt = {'city_key': city, 'family': family, 'initialization_at': run + ':00Z',
                           'fallback': hour != order[0], 'accepted': bool(accepted),
                           'asked_at': asked_at.isoformat(), 'received_at': received_at.isoformat(),
                           'source_url': url}
                if accepted:
                    receipt['packet_sha256'] = engine.packet_sha256(packet)
                    receipt['returned_grid'] = {'latitude': packet.get('latitude'),
                                                'longitude': packet.get('longitude'),
                                                'elevation_m': packet.get('elevation')}
                    selected[city][family] = packet
                    del pending[city]
                elif isinstance(packet, dict) and packet.get('error'):
                    receipt['refusal'] = str(packet.get('reason') or packet.get('status'))[:200]
                    if isinstance(packet.get('status'), int):
                        receipt['status'] = packet['status']
                    if stop_on_transient and transient(receipt):
                        del pending[city]   # not offered an older cycle; asked again later
                receipts.append(receipt)
    return selected, receipts
