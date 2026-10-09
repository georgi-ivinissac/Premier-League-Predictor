"""Multiclass regular-time forecast metrics; Brier uses the unhalved sum."""

import math

from backend.baselines import OUTCOMES, outcome
from backend.temporal import DataError


def validate_probabilities(probabilities):
    if set(probabilities) != set(OUTCOMES):
        raise DataError('Require exactly home/draw/away probabilities')
    if any(not isinstance(p, (int, float)) or not math.isfinite(p) or not 0 <= p <= 1
           for p in probabilities.values()) or abs(sum(probabilities.values()) - 1) > 1e-9:
        raise DataError('Probabilities must be finite, bounded, and sum to one')


def probability_metrics(forecasts):
    if not forecasts:
        return {'sample_size': 0, 'log_loss': None, 'brier_score': None, 'flags': ['empty_evaluation']}
    losses, briers = [], []
    for f in forecasts:
        p = f['prediction']['probabilities']
        validate_probabilities(p)
        actual = outcome(f['actual']['home'], f['actual']['away'])
        losses.append(-math.log(max(1e-15, p[actual])))
        briers.append(sum((p[k] - int(k == actual)) ** 2 for k in OUTCOMES))
    return {'sample_size': len(forecasts), 'log_loss': sum(losses) / len(losses),
            'brier_score': sum(briers) / len(briers), 'log_loss_floor': 1e-15,
            'brier_convention': 'multiclass_sum_range_0_2', 'flags': []}


def summarize_backtest(run):
    return {part: {model: probability_metrics([f for f in run['forecasts']
                if f['partition'] == part and f['prediction']['model_version'] == model])
                for model in sorted({f['prediction']['model_version'] for f in run['forecasts']})}
            for part in ('validation', 'test')}


def calibration(forecasts, bins=10):
    """One-vs-rest reliability bins and weighted absolute calibration error."""
    if type(bins) is not int or not 1 <= bins <= 100:
        raise DataError('Calibration bin count must be an integer from 1 to 100')
    classes = {}
    for key in OUTCOMES:
        groups = [[] for _ in range(bins)]
        for f in forecasts:
            p = f['prediction']['probabilities']
            validate_probabilities(p)
            actual = outcome(f['actual']['home'], f['actual']['away'])
            groups[min(bins - 1, int(p[key] * bins))].append((p[key], int(actual == key)))
        reliability, error = [], 0.0
        for index, values in enumerate(groups):
            mean = sum(v[0] for v in values) / len(values) if values else None
            rate = sum(v[1] for v in values) / len(values) if values else None
            if values:
                error += len(values) * abs(mean - rate)
            reliability.append({'lower': index / bins, 'upper': (index + 1) / bins,
                                'sample_size': len(values), 'mean_probability': mean, 'observed_rate': rate})
        classes[key] = {'bins': reliability, 'ece': error / len(forecasts) if forecasts else None}
    return {'sample_size': len(forecasts), 'method': 'one_vs_rest_equal_width', 'classes': classes,
            'flags': ['sparse_calibration'] if len(forecasts) < 100 else []}
