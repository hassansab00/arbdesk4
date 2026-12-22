"""All-City NO Price Filter: the fixed rules of the port. Paper only; nothing here places an order.

Source: the build handoff Hassan supplied on 20 Dec 2026 ("All-City NO Price Filter
· ArbDesk4 build handoff", strategy ALL_CITY_NO_PRICE_FILTER_PAPER). Every constant
below is quoted from it; none is fitted on this repository's tables. It is separate
from FreezeLedger, ThermEdge and Wellington Evening NO, and changes none of them.
"""
import datetime as dt
from decimal import Decimal

STRATEGY_ID = 'ALL_CITY_NO_PRICE_FILTER_PAPER'
RECORD_TYPE = 'all_city_no_price_filter_daily'
VERSION = 'acn-price-filter-v1'
CHECKPOINT = 'd1_eve'

# Activation, inclusive. No prospective position before it; 19 Dec was a partial first target.
ACTIVATED_AT = dt.datetime(2026, 12, 18, 15, 35, 21, tzinfo=dt.timezone.utc)

QUOTE_WINDOW_S = 120        # every receipt at most this long after the freeze
BOOK_AGE_S = 120            # every book at most this old at its receipt
NO_LEVELS = 3               # only the three cheapest direct NO asks are swept
COST_MIN = Decimal('4.97')  # all-in cost, inclusive both ends; no smaller fallback
COST_MAX = Decimal('5.00')
EDGE_MIN = Decimal('0.06')  # on unrounded values
BANKROLL = Decimal('30.00')
ENTRIES_PER_TARGET = 1

# Secondary and tertiary picks (Hassan, 22 Dec: "2-3 total picks IF they match the requirements ... mark
# as secondary or tertiary picks while keeping the main marked"). Not part of the handoff: the handoff's
# rule, ledger and $30 above are unchanged. Picks are recorded as cities qualify, under the same checks.
MAX_PICKS = 3
FIRST_PICK_TARGET = dt.date(2026, 12, 23)   # no pick is recorded for a date decided before this existed

# p(NO) = (eligible - hits + PRIOR_STRENGTH * POOLED) / (eligible + PRIOR_STRENGTH)
PRIOR_STRENGTH = 20
POOLED_NO_RATE = Decimal('0.6097359735973598')
PRIOR_COHORT = ('first original d1_eve per city/date, target dates 2026-09-01 to 2026-11-16, verified labels '
                'available before 2026-11-17 00:00 UTC, at least 25 eligible; counts pinned, not refitted')

# (hits, eligible): how often the city's first d1_eve bucket was the winner in the prior cohort.
PRIORS = {
    'buenos_aires': (11, 51), 'panama_city': (13, 51), 'sao_paulo': (13, 51), 'seattle': (13, 50),
    'busan': (14, 52), 'houston': (14, 51), 'mexico_city': (14, 50), 'tokyo': (15, 52), 'wuhan': (15, 52),
    'milan': (16, 51), 'denver': (16, 50), 'moscow': (17, 53), 'istanbul': (18, 53), 'beijing': (18, 52),
    'cape_town': (18, 52), 'kuala_lumpur': (18, 52), 'austin': (18, 51), 'chicago': (18, 51),
    'chongqing': (19, 52), 'singapore': (19, 52), 'toronto': (19, 51), 'madrid': (20, 52), 'qingdao': (20, 52),
    'warsaw': (20, 52), 'london': (20, 51), 'ankara': (21, 53), 'manila': (21, 52), 'shanghai': (21, 52),
    'jeddah': (22, 53), 'tel_aviv': (22, 53), 'los_angeles': (21, 50), 'munich': (22, 51),
    'san_francisco': (22, 50), 'chengdu': (23, 52), 'guangzhou': (24, 52), 'karachi': (24, 52),
    'atlanta': (24, 51), 'nyc': (24, 51), 'wellington': (24, 51), 'lucknow': (25, 52), 'paris': (25, 52),
    'shenzhen': (25, 52), 'dallas': (25, 51), 'seoul': (27, 52), 'helsinki': (29, 53), 'miami': (29, 51),
    'amsterdam': (30, 51),
}
# In the pooled constant, never selected.
EXCLUDED = frozenset({'seoul'})

REPORT_ZONE = 'Asia/Beirut'
REPORT_LOCAL = (8, 0)       # the daily card window, 08:00 Beirut in December
