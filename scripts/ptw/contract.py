"""A market's bucket ladder as exact temperature intervals (PolyTherm port, ArbDesk4 adapter).

The venue settles on the whole-degree reading in the contract's own unit, so
the bucket "a-b" (or "a to b") wins for a true high in [a-0.5, b+0.5), the
single bucket "k" for [k-0.5, k+0.5), "v or below" for (-inf, v+0.5) and
"v or higher" for [v-0.5, inf). Fahrenheit boundaries are converted to C as
boundaries, (F-32)/1.8, never as bucket midpoints.

Two readings of every bucket must agree before a ladder is used:

- the label text, parsed here (both the old "52-53°F" and the new
  "52°F to 53°F" form, unicode minus, en dash, every tail wording); and
- ArbDesk4's stored bounds (`v_canonical_bands`: band_lo = a, band_hi = b+1,
  open_low / open_high), in the label's unit.

Any disagreement, gap, overlap, missing tail or mixed unit refuses the whole
ladder with a reason. Identity is the venue's band_id and token ids; the
parsed text is never used as identity.
"""
import math
import re

DASHES = {'\u2212': '-', '\u2013': '-', '\u2014': '-', '\u2012': '-'}
LOW_TAIL = ('below', 'lower', 'less')
HIGH_TAIL = ('higher', 'above', 'more')
_NUM = r'(-?\d+)'
_UNIT = r'\s*°?\s*([FC])?'
RANGE = re.compile(rf'^{_NUM}{_UNIT}\s*(?:-|to)\s*{_NUM}{_UNIT}$', re.I)
TAIL = re.compile(rf'^{_NUM}{_UNIT}\s+or\s+(\w+)$', re.I)
SINGLE = re.compile(rf'^{_NUM}{_UNIT}$', re.I)


class LadderRefused(ValueError):
    """The ladder cannot be read as exact, exhaustive intervals."""


def normalise(label):
    text = str(label or '')
    for k, v in DASHES.items():
        text = text.replace(k, v)
    text = text.replace('℉', '°F').replace('℃', '°C')
    return ' '.join(text.split())


def parse_label(label):
    """(lo, hi, open_low, open_high, unit) on the integer settlement scale.

    lo/hi are the inclusive whole-degree ends of the bucket; a tail has None
    on its open side. unit is 'F', 'C' or None when the label names none.
    """
    text = normalise(label)
    m = RANGE.match(text)
    if m:
        a, ua, b, ub = int(m[1]), m[2], int(m[3]), m[4]
        units = {u.upper() for u in (ua, ub) if u}
        if len(units) > 1 or b < a:
            raise LadderRefused(f'Unreadable bucket label {label!r}')
        return a, b, False, False, (units.pop() if units else None)
    m = TAIL.match(text)
    if m:
        v, unit, word = int(m[1]), (m[2] or '').upper() or None, m[3].lower()
        if word in LOW_TAIL:
            return None, v, True, False, unit
        if word in HIGH_TAIL:
            return v, None, False, True, unit
        raise LadderRefused(f'Unreadable bucket tail {label!r}')
    m = SINGLE.match(text)
    if m:
        v = int(m[1])
        return v, v, False, False, (m[2] or '').upper() or None
    raise LadderRefused(f'Unreadable bucket label {label!r}')


def _num(x):
    if x is None or x == '':
        return None
    v = float(x)
    return v if math.isfinite(v) else None


def _bool(x):
    if isinstance(x, bool):
        return x
    return str(x).strip().lower() in ('true', 't', '1')


def stored_agrees(parsed, band):
    """The stored bounds say the same bucket as the label (band_hi is the exclusive end)."""
    lo, hi, open_low, open_high, _ = parsed
    blo, bhi = _num(band.get('band_lo')), _num(band.get('band_hi'))
    if _bool(band.get('open_low')) != open_low or _bool(band.get('open_high')) != open_high:
        return False
    if open_low:
        return bhi == hi + 1
    if open_high:
        return blo == lo
    return blo == lo and bhi == hi + 1


def to_c(v, unit):
    return (v - 32) / 1.8 if unit == 'F' else float(v)


def ladder(bands, market_unit):
    """Verified buckets in temperature order: [{band_id, bucket, lowerC, upperC, ...}].

    bands: v_canonical_bands rows of one market; market_unit: v_canonical_markets.unit.
    """
    if not bands:
        raise LadderRefused('Market has no bands')
    market_unit = (market_unit or '').upper() or None
    out = []
    units = set()
    for band in bands:
        parsed = parse_label(band.get('band_label'))
        lo, hi, open_low, open_high, unit = parsed
        if unit:
            units.add(unit)
        if not stored_agrees(parsed, band):
            raise LadderRefused(f"Stored bounds disagree with label {band.get('band_label')!r}")
        out.append((parsed, band))
    if len(units) > 1:
        raise LadderRefused('Mixed contract units')
    unit = units.pop() if units else market_unit
    if unit not in ('F', 'C') or (market_unit and unit != market_unit):
        raise LadderRefused('Contract unit is missing or disagrees with the market')
    buckets = []
    for (lo, hi, open_low, open_high, _), band in out:
        lower = -math.inf if open_low else to_c(lo - .5, unit)
        upper = math.inf if open_high else to_c(hi + .5, unit)
        buckets.append({'band_id': band['band_id'], 'bucket': normalise(band['band_label']),
                        'lowerC': lower, 'upperC': upper, 'unit': unit,
                        'token_yes': band.get('token_yes'), 'token_no': band.get('token_no'),
                        'condition_id': band.get('condition_id')})
    buckets.sort(key=lambda b: (b['lowerC'], b['upperC']))
    if len({b['band_id'] for b in buckets}) != len(buckets):
        raise LadderRefused('Duplicate band identity')
    if not math.isinf(buckets[0]['lowerC']) or buckets[0]['lowerC'] > 0:
        raise LadderRefused('Ladder has no low tail')
    if not math.isinf(buckets[-1]['upperC']) or buckets[-1]['upperC'] < 0:
        raise LadderRefused('Ladder has no high tail')
    for a, b in zip(buckets, buckets[1:]):
        if not math.isclose(a['upperC'], b['lowerC'], abs_tol=1e-9):
            raise LadderRefused('Ladder has a gap or an overlap')
    return buckets


def winner_interval(buckets, winning_band_id):
    found = [b for b in buckets if b['band_id'] == winning_band_id]
    if len(found) != 1:
        raise LadderRefused('Winning band is not on the verified ladder')
    return found[0]['lowerC'], found[0]['upperC']
