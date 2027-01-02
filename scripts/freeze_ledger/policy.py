"""The fixed rules of freeze-ledger-v1. Paper only: nothing here places an order.

Every number below is a rule Hassan set (19 Dec) or a bound this policy states;
none is learned. The one learned quantity, the conservative probability, is in
calibration.py with its prior, bounds, minimum sample and version.
"""
import datetime as dt
from decimal import Decimal

VERSION = 'freeze-ledger-v2'
# v2 (20 Dec, Hassan: "yes build the price aware v2"): every rule below is v1's;
# only the conservative probability changes, to calibration.VERSION_V2, which counts
# only calls the market priced alike. v1 makes no new decision, its open entries
# still settle, and its record stays readable. A city-day either version decided is
# not decided again.
VERSIONS = ('freeze-ledger-v2', 'freeze-ledger-v1')
CHECKPOINT = 'd1_eve'
FREEZE_LOCAL = (-1, 18, 0)          # 18:00 city-local on D-1, the tick's d1_eve clock
WINDOW_MINUTES = 75                 # the d1_eve freeze window; later is too late

EDGE_MIN = Decimal('0.06')          # per share, after fees, after slippage
# From this trade date the qualified ledger takes NO only (Hassan, 2 Jan: "Yes, stop only the cheap YES bets"). On the
# archive its YES picks won 10 of 29 at a mean ask of 0.49 (scripts/freeze_ledger_replay.py, yes_picks_at_the_recorded_ask
# v2, run 2 Jan); the replay has no NO asks, so NO is untested there and stays as it was.
NO_CHEAP_YES_FROM = dt.date(2027, 1, 3)
WHY_NO_CHEAP_YES = 'a cheap YES is no longer taken'
SLIPPAGE = Decimal('0.01')          # per share
BOOK_AGE_SECONDS = 120              # a quote older than this at the batch instant is expired

SLOT_STAKE = Decimal('2.50')
SINGLE_MAX = Decimal('5.00')        # one entry only, when the venue minimum needs more than a slot
DAILY_CAP = Decimal('5.00')
BANKROLL = Decimal('30.00')         # per ledger, including funds awaiting settlement
LEDGERS = ('qualified', 'fallback')

MIN_MATCHED = 12                    # matched settled calls before ArbDesk4 vs PolyTherm is chosen on record

# Two entries on one trade date must be independent: forecast-error correlation
# below RHO_MAX over at least RHO_MIN_DAYS shared days; without that record, a
# different ICAO nationality prefix and more than MIN_KM apart.
RHO_MAX = 0.3
RHO_MIN_DAYS = 30
MIN_KM = 500.0

# Research-only cities never enter selection (Hassan: "Wellington is not automatic").
RESEARCH_ONLY = frozenset({'wellington'})

REPORT_ZONE = 'Asia/Beirut'
REPORTS = {'asia_2300': (23, 0), 'recap_0800': (8, 0)}

MODELS = ('ad4-d1_eve', 'ptw-fitted')
DEFAULT_MODEL = 'ad4-d1_eve'        # the incumbent until the record says otherwise

STATUSES = ('Qualified', 'Fallback', 'Unpriced', 'Blocked')
