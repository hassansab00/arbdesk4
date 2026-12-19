"""A stand-in with the private engine's interface, for testing ArbDesk4's runner in public CI.

It is NOT the PolyTherm model (that stays private): a plain mean of the three
family maxima with a fixed spread, enough to exercise every path of
scripts/ptw/runner.py. The real engine is tested in the private archive
(engines/polytherm_weather/tests) and, when mounted, by test_ptw.py's
integration test.
"""
import datetime as dt
import hashlib
import json
import math
from dataclasses import dataclass

VERSION = 'polytherm-weather-v1.1-station-weights'
SUBSET_VERSION = 'available-sources-temperature-only'
INTERFACE = 1
FAMILIES = ('ecmwf_ifs025', 'gfs_global', 'icon_global')
CYCLES = {'ecmwf_ifs025': (12, 6, 0), 'gfs_global': (6, 0), 'icon_global': (12, 6, 0)}
ENDPOINT = 'https://single-runs-api.open-meteo.com/v1/forecast'


@dataclass(frozen=True)
class WeatherInput:
    city: str
    target_date: str
    family_maxima_c: tuple
    physical_features: tuple
    peak_at: float
    source_hashes: tuple


@dataclass(frozen=True)
class TemperatureLabel:
    city: str
    target_date: str
    lower_c: float
    upper_c: float
    available_at: float
    source_hash: str


@dataclass(frozen=True)
class TrainingRow:
    weather: WeatherInput
    label: TemperatureLabel


def variables(family):
    return ('temperature_2m',)


def run_string(day, hour):
    return f'{day - dt.timedelta(days=1)}T{hour:02d}:00'


def usable_packet(packet, lat, lon, zone, day, needed):
    return bool(packet.get('ok'))


def packet_sha256(packet):
    return hashlib.sha256(json.dumps(packet, sort_keys=True).encode()).hexdigest()


def family_maxima(day, zone, packets):
    return {f: float(p['max']) for f, p in packets.items()}


def weather_input(city, day, zone, packets):
    if set(packets) != set(FAMILIES):
        raise ValueError('All three initialized families are required for the full model')
    return WeatherInput(city, str(day), tuple(float(packets[f]['max']) for f in FAMILIES), (0.0,) * 11,
                        1.0, tuple(packet_sha256(packets[f]) for f in FAMILIES))


def _cdf(x):
    return 0.5 * math.erfc(-x / math.sqrt(2)) if math.isfinite(x) else (1.0 if x > 0 else 0.0)


def _mass(bounds, mu, sigma):
    q = [_cdf((hi - mu) / sigma) - _cdf((lo - mu) / sigma) for lo, hi in bounds]
    total = sum(q)
    return [x / total for x in q]


class WeatherForecaster:
    version = VERSION

    def __init__(self, cities):
        self.cities = tuple(cities)

    def fit(self, rows, cutoff):
        rows = [r for r in rows if r.label.available_at < cutoff]
        if len(rows) < 60 or len({r.weather.target_date for r in rows}) < 7:
            raise ValueError('Insufficient verified weather training history')
        self.training_rows = rows
        self.fit_cutoff = cutoff
        self.bias = sum((r.label.lower_c + r.label.upper_c) / 2 - sum(r.weather.family_maxima_c) / 3
                        for r in rows) / len(rows)
        return self

    def weights_for(self, city):
        return [1 / 3] * 3

    def state(self):
        return {'modelVersion': VERSION, 'cities': list(self.cities), 'bias': self.bias, 'fitCutoff': self.fit_cutoff,
                'trainingKeys': [r.weather.city + '/' + r.weather.target_date for r in self.training_rows],
                'maxLabelAvailableAt': max(r.label.available_at for r in self.training_rows)}

    @classmethod
    def from_state(cls, state):
        m = cls(state['cities'])
        m.bias = state['bias']
        m.fit_cutoff = state['fitCutoff']
        return m

    def distribution(self, weather, bounds, observed_max_c=None):
        mu = sum(weather.family_maxima_c) / 3 + self.bias
        return _mass(bounds, mu, 1.0), mu, 1.0


def select_forecast(model, weather, buckets, observed_max_c=None, unit=None):
    q, mu, sigma = model.distribution(weather, [(b['lowerC'], b['upperC']) for b in buckets])
    modal = max(range(len(q)), key=lambda i: (q[i], -i))
    return {'buckets': [{'bucket': b['bucket'], 'probability': p} for b, p in zip(buckets, q)],
            'predictionBucket': buckets[modal]['bucket'], 'predictionIndex': modal, 'probability': q[modal],
            'raw08Index': modal, 'raw08Probability': q[modal], 'unroundedMeanC': mu, 'sigmaC': sigma,
            'rawWeightedMeanC': mu, 'selectionInputTemperature': mu, 'roundedRawTemperature': round(mu),
            'selectionPolicySha256': 'fake'}


def temperature_only(rows, cities, maxima, city, bounds, floor):
    mu = sum(maxima.values()) / len(maxima)
    q = _mass([tuple(b) for b in bounds], mu, 1.5)
    return q, mu, 1.5, {'weights': {f: 1 / len(maxima) for f in maxima}, 'basis': 'fake'}
