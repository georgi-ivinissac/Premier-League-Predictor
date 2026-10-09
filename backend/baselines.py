"""Deterministic results-only, regular-time baselines."""

from collections import Counter
import math

from backend.historical import snapshots
from backend.standings import KNOCKOUT
from backend.temporal import DataError, utc_timestamp

OUTCOMES = ('home', 'draw', 'away')
VERSION = 'results-baselines-v1'


def outcome(home, away):
    return 'home' if home > away else 'away' if away > home else 'draw'


def result_rows(store, competition_id, *, known_at=None, recorded_at=None, include_context=False):
    """Materialize revision-aware eligible played league results once per run."""
    competition = store.get('competition', competition_id, known_at=known_at, recorded_at=recorded_at)
    if competition is None or (not include_context and competition['data']['competition_type'] != 'league'):
        raise DataError('Baselines require an available league competition')
    results = {r['data']['fixture_id']: r for r in snapshots(store, 'result', known_at, recorded_at)}
    rows = []
    for fixture in snapshots(store, 'fixture', known_at, recorded_at, competition_id=competition_id):
        f = fixture['data']
        result = results.get(f['id'])
        if not result or f['status'] != 'completed' or not f['actual_date']:
            continue
        r = result['data']
        if (r['result_status'] != 'played' or (not include_context and (KNOCKOUT.search(f['round'] or '')
                or r['extra_home_goals'] is not None or r['penalty_home_goals'] is not None))):
            continue
        rows.append({'fixture_id': f['id'], 'competition_id': competition_id, 'season_id': f['season_id'],
                     'date': f['actual_date'], 'home': f['home_club_id'], 'away': f['away_club_id'],
                     'home_goals': r['regular_home_goals'], 'away_goals': r['regular_away_goals'],
                     'neutral': f['neutral_site'], 'fixture_version': fixture['version'],
                     **({'actual_utc': f['actual_utc']} if f['actual_utc'] else {}),
                     'result_id': result['entity_id'], 'result_version': result['version'],
                     'known_at': max(fixture['first_known_at'] or fixture['observed_at'],
                                     result['first_known_at'] or result['observed_at']),
                     'recorded_at': max(fixture['recorded_at'], result['recorded_at'])})
    return sorted(rows, key=lambda r: (r['date'], r['fixture_id']))


def training_rows(rows, forecast_at, *, retrospective=False):
    cutoff = utc_timestamp(forecast_at)
    return [r for r in rows if r['date'] < cutoff[:10]
            and (not r.get('actual_utc') or utc_timestamp(r['actual_utc']) < cutoff)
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


def poisson_probabilities(home_mean, away_mean):
    """Sum independent Poisson scores with less than 1e-12 marginal tail."""
    def mass(mean):
        if not math.isfinite(mean) or not 0 < mean <= 100:
            raise DataError('Poisson means must be finite in (0, 100]')
        values = [math.exp(-mean)]
        while sum(values) < 1 - 1e-12:
            values.append(values[-1] * mean / len(values))
        return values
    home, away = mass(home_mean), mass(away_mean)
    totals = dict.fromkeys(OUTCOMES, 0.0)
    for hg, hp in enumerate(home):
        for ag, ap in enumerate(away):
            totals[outcome(hg, ag)] += hp * ap
    normalizer = sum(totals.values())
    return {key: value / normalizer for key, value in totals.items()}


class PoissonBaseline(FrequencyBaseline):
    """Smoothed venue attack/defence ratios against league scoring means."""
    version = VERSION + ':poisson'

    def fit(self, rows):
        super().fit(rows)
        # Known neutral matches train pooled scoring, not venue-specific rates.
        self.means = {side: max(.05, sum(r[side + '_goals'] for r in rows) / len(rows))
                      for side in ('home', 'away')}
        self.stats = {}
        for r in rows:
            if r.get('neutral'):
                continue
            for side, other in (('home', 'away'), ('away', 'home')):
                stat = self.stats.setdefault((r[side], side), [0, 0, 0])
                stat[0] += 1
                stat[1] += r[side + '_goals']
                stat[2] += r[other + '_goals']
        return self

    def predict(self, fixture):
        prediction = super().predict(fixture)
        neutral = fixture.get('neutral') == 1
        estimates, counts = {}, {}
        for side, other in (('home', 'away'), ('away', 'home')):
            own = self.stats.get((fixture[side], side), [0, 0, 0])
            opposing = self.stats.get((fixture[other], other), [0, 0, 0])
            mean = self.means[side]
            # Five pseudo-matches shrink sparse/new clubs toward the league.
            attack = (own[1] + 5 * mean) / (own[0] + 5) / mean
            defence = (opposing[2] + 5 * mean) / (opposing[0] + 5) / mean
            estimates[side] = min(10.0, max(.05, mean * attack * defence))
            counts[side] = own[0]
        if neutral:
            pooled = sum(self.means.values()) / 2
            estimates = {'home': pooled, 'away': pooled}
            prediction['flags'].append('neutral_league_pool_fallback')
        elif fixture.get('neutral') is None:
            prediction['flags'].append('neutral_site_unverified')
        if min(counts.values()) < 5:
            prediction['flags'].append('sparse_club_history_pooled')
        prediction.update(probabilities=poisson_probabilities(estimates['home'], estimates['away']),
                          expected_goals=estimates,
                          explanation={'method': 'independent_poisson_venue_shrinkage_5',
                                       'trained_through': self.trained_through,
                                       'league_goal_means': self.means, 'club_venue_samples': counts,
                                       'goal_mean_bounds': [.05, 10.0], 'tail_tolerance': 1e-12})
        return prediction
