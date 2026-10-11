"""Evidence-limited, dated comparable-transfer market-value ranges."""

from datetime import date

from backend.canonical import stable_id, currency_code
from backend.historical import snapshots, relations_as_of
from backend.ratings import METHODOLOGY as RATING_METHOD
from backend.profiles import POSITION_WEIGHTS
from backend.recruitment import bounds, evidence, dated_value
from backend.temporal import DataError, iso_date, utc_timestamp

METHODOLOGY = 'comparable-market-value-v1'


def valuation_features(store, player_id, day, cutoff, recorded_at=None):
    player = store.get('player', player_id, known_at=cutoff, recorded_at=recorded_at)
    flags, refs = [], []
    data = player['data'] if player else {}
    if player:
        refs.append(evidence(player))
    birth = data.get('birth_date')
    age = (date.fromisoformat(day) - date.fromisoformat(birth)).days / 365.2425 if birth and birth <= day else None
    if age is None:
        flags.append('age_unavailable')
    position = data.get('position')
    if position not in POSITION_WEIGHTS:
        flags.append('position_unavailable')
    ratings = [row for row in snapshots(store, 'rating', cutoff, recorded_at,
               subject_kind='player', subject_id=player_id, methodology_version=RATING_METHOD)
               if row['data']['value'] is not None and row['data']['data_cutoff']
               and row['data']['data_cutoff'] <= cutoff
               and 0 <= (date.fromisoformat(day) - date.fromisoformat(row['data']['effective_date'])).days <= 180]
    latest = max((row['data']['effective_date'] for row in ratings), default=None)
    ratings = [row for row in ratings if row['data']['effective_date'] == latest]
    rating = ratings[0] if len(ratings) == 1 else None
    if rating:
        refs.append(evidence(rating))
        if (rating['data']['confidence'] or 0) < 0.2:
            flags.append('performance_evidence_low_confidence')
    else:
        flags.append('performance_rating_unavailable_or_ambiguous')
    contracts = relations_as_of(store, 'contract', day, cutoff, recorded_at, player_id=player_id)
    contract = contracts[0] if len(contracts) == 1 and contracts[0]['data']['effective_to'] else None
    duration = (date.fromisoformat(contract['data']['effective_to']) - date.fromisoformat(day)).days / 365.2425 if contract else None
    if contract:
        refs.append(evidence(contract))
    else:
        flags.append('contract_duration_unavailable_or_ambiguous')
    availability = relations_as_of(store, 'availability', day, cutoff, recorded_at, player_id=player_id)
    injury = int(any(row['data']['reason'] == 'injury' for row in availability)) if availability else None
    if injury is None:
        flags.append('injury_status_unavailable')
    refs.extend(evidence(row) for row in availability)
    return dict(position=position, age=age, rating=rating['data']['value'] if rating else None,
                rating_confidence=rating['data']['confidence'] or 0 if rating else 0,
                contract_years=duration, injury=injury, evidence=refs, flags=flags)


def estimate_market_value(store, player_id, day, known_at, currency='EUR', recorded_at=None):
    day, cutoff = bounds(day, known_at)
    currency_code(currency)
    target = valuation_features(store, player_id, day, cutoff, recorded_at)
    flags = list(target['flags'])
    comparables, exclusions = [], []
    for row in snapshots(store, 'transfer', cutoff, recorded_at):
        data = row['data']
        age_days = (date.fromisoformat(day) - date.fromisoformat(data['effective_date'])).days
        if (data['status'] != 'completed' or data['move_type'] != 'permanent'
                or not 0 < age_days <= 1095 or data['player_id'] == player_id):
            continue
        if data['fee_amount'] is None:
            exclusions.append(dict(id=row['entity_id'], reason='undisclosed_fee'))
            continue
        if data['currency'] != currency:
            exclusions.append(dict(id=row['entity_id'], reason='currency_mismatch'))
            continue
        # Features must have been known at the move, never reconstructed with later ratings.
        transfer_cutoff = min(cutoff, utc_timestamp(data['effective_date'] + 'T00:00:00Z'))
        features = valuation_features(store, data['player_id'], data['effective_date'], transfer_cutoff, recorded_at)
        if features['flags'] or target['flags'] or features['position'] != target['position']:
            exclusions.append(dict(id=row['entity_id'], reason='unsupported_or_incompatible_features'))
            continue
        if abs(features['age'] - target['age']) > 5:
            continue
        distance = (abs(features['rating'] - target['rating']) / 100
                    + abs(features['age'] - target['age']) / 5
                    + abs(features['contract_years'] - target['contract_years']) / 5
                    + abs(features['injury'] - target['injury']))
        comparables.append(dict(transfer=evidence(row), player_id=data['player_id'],
                               fee=data['fee_amount'], distance=distance, features=features))
    # Multiple moves by one player do not count as independent comparables.
    comparables.sort(key=lambda row: (row['distance'], row['transfer']['id']))
    selected, seen = [], set()
    for row in comparables:
        if row['player_id'] not in seen:
            selected.append(row)
            seen.add(row['player_id'])
        if len(selected) == 10:
            break
    if len(selected) < 3:
        flags.append('fewer_than_three_independent_comparable_transfers')
    supported = not flags
    amounts = [row['fee'] for row in selected]
    weights = [1 / (1 + row['distance']) for row in selected]
    return dict(player_id=player_id, effective_date=day, kind='estimated_market',
                status='available' if supported else 'unavailable', currency=currency,
                low_amount=min(amounts) if supported else None, high_amount=max(amounts) if supported else None,
                confidence=min(target['rating_confidence'], len(selected) / 10) if supported else 0,
                methodology_version=METHODOLOGY, exchange_rate_date=None,
                drivers_json=dict(data_cutoff=cutoff, recorded_at=recorded_at, features=target,
                    comparables=selected, exclusions=exclusions, flags=flags,
                    central_estimate=sum(value * weight for value, weight in zip(amounts, weights)) / sum(weights) if supported else None,
                    range_semantics='empirical comparable fee span; not a calibrated prediction interval',
                    confidence_semantics='evidence heuristic; not a probability'))


def save_valuation(store, result):
    identifier = stable_id('valuation', result)
    store.put('valuation', dict(id=identifier, **result),
              dict(provider='derived', source='backend.valuations:' + METHODOLOGY))
    return identifier


def player_values(store, player_id, day, known_at, recorded_at=None):
    day, cutoff = bounds(day, known_at)
    result = dict(player_id=player_id, effective_date=day, data_cutoff=cutoff)
    for kind in ('published', 'estimated_market', 'expected_fee'):
        row = dated_value(store, player_id, kind, day, cutoff, recorded_at)
        result[kind] = dict(data=row['data'], evidence=evidence(row)) if row else dict(
            data=dict(kind=kind, status='unavailable', low_amount=None, high_amount=None),
            flags=['value_unavailable_or_ambiguous'])
    return result


def convert_value(store, value, to_currency, known_at, recorded_at=None):
    """Explicit direct-pair conversion; retains original evidence and rate date."""
    currency_code(to_currency)
    currency_code(value['currency'])
    cutoff = utc_timestamp(known_at)
    day = iso_date(value['effective_date'])
    if value['currency'] == to_currency:
        return dict(value)
    if value['status'] != 'available':
        raise DataError('Cannot convert an unavailable value')
    rows = [row for row in snapshots(store, 'exchange_rate', cutoff, recorded_at,
            base_currency=value['currency'], quote_currency=to_currency)
            if row['data']['effective_date'] <= min(day, cutoff[:10])]
    latest = max((row['data']['effective_date'] for row in rows), default=None)
    rows = [row for row in rows if row['data']['effective_date'] == latest]
    if len(rows) != 1:
        raise DataError('Dated direct exchange rate unavailable or ambiguous')
    rate = rows[0]
    drivers = dict(value['drivers_json'])
    drivers.update(original_value=value, conversion=dict(rate=rate['data']['rate'],
                    base_currency=value['currency'], quote_currency=to_currency,
                    evidence=evidence(rate), exchange_rate_date=latest, conversion_known_at=cutoff))
    if drivers.get('central_estimate') is not None:
        drivers['central_estimate'] *= rate['data']['rate']
    return dict(value, low_amount=value['low_amount'] * rate['data']['rate'],
                high_amount=value['high_amount'] * rate['data']['rate'], currency=to_currency,
                exchange_rate_date=latest, drivers_json=drivers)


def main():
    import argparse
    import json
    from backend.canonical import CanonicalStore
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    subjects = parser.add_mutually_exclusive_group(required=True)
    subjects.add_argument('--player')
    subjects.add_argument('--all', action='store_true')
    parser.add_argument('--as-of', required=True)
    parser.add_argument('--known-at', required=True)
    parser.add_argument('--recorded-at')
    parser.add_argument('--currency', default='EUR')
    parser.add_argument('--save', action='store_true')
    args = parser.parse_args()
    with CanonicalStore(args.database) as store:
        players = [row['entity_id'] for row in snapshots(store, 'player', args.known_at, args.recorded_at)] if args.all else [args.player]
        results = [estimate_market_value(store, player, args.as_of, args.known_at,
                   args.currency, args.recorded_at) for player in players]
        if args.save:
            results = [dict(id=save_valuation(store, result), **result) for result in results]
        print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
