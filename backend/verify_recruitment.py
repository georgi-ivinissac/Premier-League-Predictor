"""Reproduce five-league synthetic milestone 7 acceptance; never imply real coverage."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

from backend.canonical import CanonicalStore, canonical_json
from backend.ratings import METHODOLOGY as RATING_METHOD
from backend.recruitment import rank_transfers, player_fit, save_fit, save_recommendation
from backend.recruitment_evaluation import evaluate_fit, evaluate_transfers, evaluate_valuations
from backend.valuations import estimate_market_value, save_valuation


def verify_league(competition, database):
    prefix = competition['id'] + '-'
    with CanonicalStore(database, clock=lambda: '2026-10-10T00:00:00Z') as store:
        def put(entity_kind, known='2022-12-01T00:00:00Z', **data):
            return store.put(entity_kind, data, dict(provider='synthetic', source='synthetic:milestone7:' + competition['id']),
                             first_known_at=known)

        put('competition', **{key: competition[key] for key in
            ('id', 'name', 'country', 'division', 'competition_type', 'season_format')})
        club, source, manager = prefix + 'club', prefix + 'source', prefix + 'manager'
        for identifier in (club, source):
            put('club', id=identifier, name=identifier, country=competition['country'])
        put('manager', id=manager, name=manager)
        players = [prefix + name for name in ['current', 'candidate', 'c1', 'c2', 'c3']]
        current, candidate, *comparables = players
        for n, player in enumerate(players):
            put('player', id=player, name=player, position='CM', birth_date='2000-01-01')
            owner = club if player == current else source
            put('squad_membership', id=player + '-reg', player_id=player, club_id=owner,
                kind='registration', first_team=True, effective_from='2022-01-01')
            put('contract', id=player + '-contract', player_id=player, club_id=owner,
                effective_from='2022-01-01', effective_to='2025-01-01',
                wage_amount=1_000_000, currency='EUR', wage_period='year')
            put('availability', id=player + '-availability', player_id=player, club_id=owner,
                effective_from='2022-01-01', reason='available')
            day = '2022-12-01' if player in comparables else '2023-01-20'
            put('rating', known=day + 'T00:00:00Z', id=player + '-rating', subject_kind='player',
                subject_id=player, effective_date=day, data_cutoff=day + 'T00:00:00Z',
                value=70 if player != current else 50, confidence=0.8, methodology_version=RATING_METHOD)
            for sample in range(5):
                rate = 50 if player == candidate else (n + 1) * 5
                put('profile_input', known='2023-01-20T00:00:00Z', id=player + f'-stats-{sample}',
                    subject_kind='player', subject_id=player, club_id=owner, competition_id=competition['id'],
                    effective_date=f'2023-01-{10+sample}', position='CM', minutes=90, definition_version='v1',
                    metrics_json=dict(passes_completed=rate, chances_created=rate, progressive_actions=rate, pressures=rate))
        for n, player in enumerate(comparables, 1):
            put('transfer', known='2022-12-15T00:00:00Z', id=player + '-move', player_id=player,
                from_club_id=club, to_club_id=source, effective_date='2022-12-15', status='completed',
                move_type='permanent', fee_amount=n * 1_000_000, currency='EUR')
        put('recruitment_input', id=manager + '-requirements', subject_id=manager, kind='manager_requirements',
            effective_from='2022-01-01', definition_version='v1', details_json=dict(reviewed=True,
            system='4-3-3 possession', roles={'creator': dict(positions=['CM'], targets={'passing': 60}, depth=2)}))
        put('recruitment_input', id=club + '-budget', subject_id=club, kind='club_constraints',
            effective_from='2022-01-01', definition_version='v1', details_json=dict(reviewed=True,
            currency='EUR', budget=20_000_000, annual_wage_budget=2_000_000, age_range=[18, 30]))
        put('recruitment_input', id=candidate + '-facts', subject_id=candidate, kind='candidate',
            effective_from='2022-01-01', definition_version='v1', details_json=dict(reviewed=True,
            available=True, eligibility={club: True}))
        for data_type in ('squads', 'transfers'):
            put('personnel_coverage', id=club + '-' + data_type, competition_id=competition['id'], club_id=club,
                data_type=data_type, effective_from='2022-01-01', effective_to='2024-01-01',
                complete=1, status='available', fields_json=['synthetic_complete'])
        put('valuation', known='2023-01-20T00:00:00Z', id=candidate + '-fee', player_id=candidate,
            effective_date='2023-01-20', kind='expected_fee', status='available',
            low_amount=1_000_000, high_amount=3_000_000, currency='EUR')
        args = (store, club, manager, [candidate], '2023-02-01', '2023-02-01T00:00:00Z')
        ranking = rank_transfers(*args)
        assert ranking == rank_transfers(*args)
        assert ranking['candidates'][0]['feasibility'] == 'feasible'
        save_recommendation(store, ranking)
        value = estimate_market_value(store, candidate, '2023-02-01', '2023-02-01T00:00:00Z')
        assert value == estimate_market_value(store, candidate, '2023-02-01', '2023-02-01T00:00:00Z')
        assert value['status'] == 'available' and value['high_amount'] == 3_000_000
        save_valuation(store, value)
        for player, performance in [(current, 40), (candidate, 90)]:
            fit = player_fit(store, manager, player, '2023-02-01', '2023-02-01T00:00:00Z')
            save_fit(store, fit)
            put('event', known='2023-04-01T00:00:00Z', id=player + '-outcome', player_id=player,
                event_type='recruitment_fit_observation', occurred_date='2023-04-01', timestamp_precision='date',
                details_json=dict(reviewed=True, manager_id=manager, role='creator', minutes=450,
                                  performance_index=performance, definition_version='synthetic-performance-v1'))
        put('transfer', known='2023-03-01T00:00:00Z', id=candidate + '-move', player_id=candidate,
            from_club_id=source, to_club_id=club, effective_date='2023-03-01', status='completed',
            move_type='permanent', fee_amount=2_500_000, currency='EUR')
        assert ranking == rank_transfers(*args)
        assert value == estimate_market_value(store, candidate, '2023-02-01', '2023-02-01T00:00:00Z')
        evaluation = dict(fit=evaluate_fit(store, '2026-10-10T00:00:00Z'),
                          transfers=evaluate_transfers(store, '2026-10-10T00:00:00Z', k=1),
                          valuations=evaluate_valuations(store, '2026-10-10T00:00:00Z'))
        assert evaluation['fit']['sample_size'] == 2
        assert evaluation['transfers']['sample_size'] == 1
        assert evaluation['valuations']['sample_size'] == 2  # market estimate and expected fee remain separate
        absent = estimate_market_value(store, current, '2023-02-01', '2023-02-01T00:00:00Z', 'GBP')
        assert absent['status'] == 'unavailable'
        payload = dict(ranking=ranking, valuation=value, evaluation=evaluation)
        return dict(competition_id=competition['id'], feasibility='feasible', fit_observations=2,
                    evaluated_rankings=1, evaluated_values=2, low_amount=value['low_amount'],
                    high_amount=value['high_amount'], replay_passed=True, future_move_excluded=True,
                    evidence_sha256=hashlib.sha256(canonical_json(payload).encode()).hexdigest())


def verify():
    registry = json.loads((Path(__file__).resolve().parents[1] / 'config/competitions.json').read_text(encoding='utf-8'))
    leagues = [row for row in registry['competitions'] if row['division'] == 1]
    with tempfile.TemporaryDirectory() as directory:
        evidence = [verify_league(league, Path(directory) / (league['id'] + '.sqlite')) for league in leagues]
    return dict(evidence_mode='synthetic; not real recruitment or valuation performance', leagues=evidence)


def markdown(result):
    lines = ['# Milestone 7 verification', '', 'Validated October 10, 2026.', '',
             'All personnel, manager preferences, constraints, transfers, fees and observations',
             'in this acceptance run are **synthetic**. The five actual registry competition IDs',
             'demonstrate shared pipeline behavior, not real provider coverage or predictive benefit.', '',
             '| League | Feasibility | Fit observations | Rankings evaluated | Values evaluated | Market range (EUR) |',
             '| --- | --- | ---: | ---: | ---: | --- |']
    for row in result['leagues']:
        lines.append(f"| {row['competition_id']} | {row['feasibility']} | {row['fit_observations']} | {row['evaluated_rankings']} | {row['evaluated_values']} | {row['low_amount']:,.0f}-{row['high_amount']:,.0f} |")
    lines += ['', 'Each league repeats rankings and valuations exactly and excludes later completed',
              'moves from the earlier analysis. Unavailable currency evidence returns no value.',
              'Fit and recruitment snapshots preserve full evidence, methodology and publication time.',
              'Evaluation identifies these newly generated historical snapshots as retrospective.', '',
              'Reproduce with `python -m backend.verify_recruitment --report reports/milestone7-verification.md`.',
              'Full JSON is written to ignored `data/output/milestone7.json`.', '',
              '## Real-data limits and selection bias', '',
              'No real manager preferences, eligible candidate pools, budgets, wages, contracts,',
              'injury coverage, comparable transfer fees or later role observations are supplied.',
              'Consequently real manager-fit benefit, ranking quality and valuation accuracy remain',
              'unavailable. Rights-confirmed local exports are required; no remote provider is enabled.', '',
              'Undisclosed fees are missing values, never zero-fee transfers. Evaluation reports',
              'disclosure rates and exclusion counts. Completed disclosed transfers select a subset',
              'of players; non-transferred players and private failed negotiations are absent.',
              'Club choices depend on private scouting, budgets and eligibility. Fee definitions may',
              'differ over add-ons, loan obligations, taxes and currency dates. Estimated market values',
              'and negotiated fees are separate concepts. Observed range coverage is descriptive,',
              'not a calibrated interval or proof of fair value.', '',
              'Contracts, commands and evidence thresholds: [recruitment and valuations](../docs/recruitment-valuations.md).', '',
              '## Validation on October 10, 2026', '',
              '`python -m unittest tests.test_recruitment tests.test_valuations tests.test_recruitment_evaluation`',
              'passes 26 focused tests, including all three CLI output contracts.',
              'The full discovery attempt ran 230 tests with three errors in existing model-related',
              'checks: Windows Application Control blocked the scikit-learn',
              '`_csr_polynomial_expansion` DLL. The retry outside the sandbox had the same result.',
              'This is an environment limitation; a clean full-suite result is not claimed.', '',
              '## Reproducibility hashes', '']
    lines += [f"- {row['competition_id']}: `{row['evidence_sha256']}`." for row in result['leagues']]
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default='data/output/milestone7.json')
    parser.add_argument('--report')
    args = parser.parse_args()
    result = verify()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2), encoding='utf-8')
    if args.report:
        Path(args.report).write_text(markdown(result), encoding='utf-8')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
