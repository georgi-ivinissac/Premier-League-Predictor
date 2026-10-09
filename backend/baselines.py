"""Deterministic results-only, regular-time baselines."""

from collections import Counter
from datetime import date, timedelta
import math

from backend.historical import snapshots
from backend.standings import KNOCKOUT
from backend.temporal import DataError, utc_timestamp

OUTCOMES = ('home', 'draw', 'away')
VERSION = 'results-baselines-v1'


def outcome(home, away):
    return 'home' if home > away else 'away' if away > home else 'draw'


def result_rows(store, competition_id, *, known_at=None, recorded_at=None):
    """Materialize revision-aware eligible played league results once per run."""
    competition = store.get('competition', competition_id, known_at=known_at, recorded_at=recorded_at)
    if competition is None or competition['data']['competition_type'] != 'league':
        raise DataError('Baselines require an available league competition')
    results = {r['data']['fixture_id']: r for r in snapshots(store, 'result', known_at, recorded_at)}
    rows = []
    for fixture in snapshots(store, 'fixture', known_at, recorded_at, competition_id=competition_id):
        f = fixture['data']
        result = results.get(f['id'])
        if not result or f['status'] != 'completed' or not f['actual_date']:
            continue
        r = result['data']
        if (r['result_status'] != 'played' or KNOCKOUT.search(f['round'] or '')
                or r['extra_home_goals'] is not None or r['penalty_home_goals'] is not None):
            continue
        rows.append({'fixture_id': f['id'], 'competition_id': competition_id, 'season_id': f['season_id'],
                     'date': f['actual_date'], 'home': f['home_club_id'], 'away': f['away_club_id'],
                     'home_goals': r['regular_home_goals'], 'away_goals': r['regular_away_goals'],
                     'neutral': f['neutral_site'], 'fixture_version': fixture['version'],
                     'result_id': result['entity_id'], 'result_version': result['version'],
                     'known_at': max(fixture['first_known_at'] or fixture['observed_at'],
                                     result['first_known_at'] or result['observed_at']),
                     'recorded_at': max(fixture['recorded_at'], result['recorded_at'])})
    return sorted(rows, key=lambda r: (r['date'], r['fixture_id']))


def training_rows(rows, forecast_at, *, retrospective=False):
    cutoff = utc_timestamp(forecast_at)
    return [r for r in rows if r['date'] < cutoff[:10]
            and (retrospective or utc_timestamp(r['known_at']) <= cutoff)]


class FrequencyBaseline:
    """League-wide frequencies with fixed one-count Laplace smoothing."""
    version = VERSION + ':frequency'

    def fit(self, rows):
        if not rows:
            raise DataError('Frequency baseline needs training results')
        competitions = {r['competition_id'] for r in rows}
        if len(competitions) != 1:
            raise DataError('Fit each league independently')
        self.competition_id = next(iter(competitions))
        self.sample_size = len(rows)
        self.trained_through = max(r['date'] for r in rows)
        counts = Counter(outcome(r['home_goals'], r['away_goals']) for r in rows)
        self.probabilities = {k: (counts[k] + 1) / (len(rows) + 3) for k in OUTCOMES}
        return self

    def predict(self, fixture):
        if fixture['competition_id'] != self.competition_id:
            raise DataError('Model competition mismatch')
        return {'probabilities': dict(self.probabilities), 'expected_goals': None,
                'sample_size': self.sample_size, 'model_version': self.version,
                'flags': ['sparse_training'] if self.sample_size < 30 else [],
                'explanation': {'method': 'league_frequencies_laplace_1', 'trained_through': self.trained_through}}
