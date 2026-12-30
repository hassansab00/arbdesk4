"""one-side-v1: from trade date 1 Jan no two picks take opposite sides of one city's temperature. Pure. Paper only.

30 Dec: All-City NO held Manila NO 33°C and the night pick then took Manila YES 33°C, because no strategy looked at
the others. All-City NO keeps its own rules unchanged, so FreezeLedger gives way:

  1. All-City runs after FreezeLedger in the same hour and prices a city once, at its freeze. So FreezeLedger does not
     buy a YES that All-City could answer with a NO at these prices (may_take_no, read with SLACK to spare);
  2. FreezeLedger's own picks never oppose each other in a city;
  3. the night pick takes only a city no other pick has for that date, and none that froze in the last hour, which
     All-City has not looked at yet.
"""
import datetime as dt
from decimal import Decimal

import market_bar
from all_city_no import evaluate as acn, policy as acn_policy

VERSION = 'one-side-v1'
FIRST_TARGET = dt.date(2027, 1, 1)
SLACK = Decimal('0.02')             # the two strategies' books are read minutes apart
SETTLE = dt.timedelta(minutes=60)
WHY_NOT = 'All-City NO may take the other side of this temperature'
WHY_OPPOSITE = 'another FreezeLedger pick has the other side of this temperature'
WHY_TAKEN = 'another pick already has this city'
WHY_NEW = 'locked in the last hour: All-City NO has not looked at it yet'


def applies(target):
    return dt.date.fromisoformat(str(target)) >= FIRST_TARGET


def may_take_no(e, ranks):
    """Whether All-City NO could still take NO in this priced city. ranks: its picks already recorded for the date."""
    city, q = e['city_key'], e['quotes']['NO']
    if city not in acn_policy.PRIORS or city in acn_policy.EXCLUDED or len(ranks) >= acn_policy.MAX_PICKS:
        return False
    if q.get('cost_per_share') is None:
        return True                                     # no NO price here is not proof that All-City finds none
    cost = Decimal(str(q['cost_per_share']))
    if 1 not in ranks and acn.p_no(city) - cost >= acn_policy.EDGE_MIN - SLACK:
        return True
    p = market_bar.chance('NO', (e.get('call') or {}).get('ask'))
    return p is not None and p >= market_bar.MIN_P - float(SLACK) and float(cost) <= market_bar.MAX_COST + float(SLACK)


def open_to_night(cities, picks, now):
    """The night's cities split into the ones it may take and {city: why not}. picks: every pick of the date."""
    held, free, out = {p['city_key'] for p in picks}, [], {}
    for c in cities:
        locked = (c.get('call') or {}).get('decided_at')
        if c['city_key'] in held:
            out[c['city_key']] = WHY_TAKEN
        elif locked and dt.datetime.fromisoformat(str(locked).replace('Z', '+00:00')) > now - SETTLE:
            out[c['city_key']] = WHY_NEW
        else:
            free.append(c)
    return free, out
