import unittest

from backend.ratings import METHODOLOGY as RATING_METHOD
from backend.valuations import estimate_market_value, save_valuation, player_values
from tests import test_personnel as fixtures
from backend.temporal import DataError


class ValuationTests(unittest.TestCase):
    setUp = fixtures.PersonnelTests.setUp
    put = fixtures.PersonnelTests.put

    def setup_values(self):
        self.known = '2021-01-01T00:00:00Z'
        for player in ['p1', 'c1', 'c2', 'c3']:
            self.put('player', id=player, name=player, position='CM', birth_date='2000-01-01')
            self.put('contract', id='contract-' + player, player_id=player, club_id='club',
                     effective_from='2021-01-01', effective_to='2025-01-01')
            self.put('availability', id='available-' + player, player_id=player, club_id='club',
                     reason='available', effective_from='2021-01-01')
            self.put('rating', id='rating-' + player, subject_kind='player', subject_id=player,
                     effective_date='2023-01-01' if player == 'p1' else '2022-12-01', value=70,
                     confidence=0.8, methodology_version=RATING_METHOD,
                     data_cutoff='2021-01-01T00:00:00Z')
        for n in range(1, 4):
            self.put('transfer', id=f'move-{n}', player_id=f'c{n}', from_club_id='club',
                     to_club_id='borrower', effective_date='2022-12-15', status='completed',
                     move_type='permanent', fee_amount=n * 1_000_000, currency='EUR')

    def test_comparable_market_range_is_dated_and_reproducible(self):
        self.setup_values()
        args = (self.store, 'p1', '2023-02-01', '2023-02-01T00:00:00Z')
        result = estimate_market_value(*args)
        self.assertEqual(result['status'], 'available')
        self.assertEqual((result['low_amount'], result['high_amount']), (1_000_000, 3_000_000))
        self.assertAlmostEqual(result['drivers_json']['central_estimate'], 2_000_000)
        self.assertEqual(save_valuation(self.store, result), save_valuation(self.store, result))
        self.known = '2023-03-01T00:00:00Z'
        self.put('transfer', id='move-1', fee_amount=90_000_000)
        self.assertEqual(result, estimate_market_value(*args))

    def test_later_moves_and_post_transfer_ratings_are_excluded(self):
        self.setup_values()
        self.put('transfer', id='move-3', effective_date='2023-03-01')
        result = estimate_market_value(self.store, 'p1', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual(result['status'], 'unavailable')
        self.put('transfer', id='move-3', effective_date='2022-12-15')
        self.known = '2023-01-01T00:00:00Z'
        self.put('rating', id='rating-c3', value=100)
        self.assertEqual(estimate_market_value(self.store, 'p1', '2023-02-01',
                         '2023-02-01T00:00:00Z')['status'], 'available')  # eligible old revision

    def test_published_market_estimate_and_expected_fee_are_separate(self):
        self.setup_values()
        for kind, amount in [('published', 10), ('estimated_market', 20), ('expected_fee', 30)]:
            self.put('valuation', id=kind, player_id='p1', effective_date='2023-01-01',
                     kind=kind, status='available', low_amount=amount, high_amount=amount, currency='EUR')
        result = player_values(self.store, 'p1', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual([result[kind]['data']['low_amount'] for kind in
                          ['published', 'estimated_market', 'expected_fee']], [10, 20, 30])
        self.assertEqual(player_values(self.store, 'p2', '2023-02-01',
                         '2023-02-01T00:00:00Z')['expected_fee']['data']['status'], 'unavailable')

    def test_currency_is_explicit_and_different_currencies_are_not_pooled(self):
        self.setup_values()
        with self.assertRaises(DataError):
            estimate_market_value(self.store, 'p1', '2023-02-01', '2023-02-01T00:00:00Z', 'eur')
        with self.assertRaises(DataError):
            self.put('transfer', id='move-1', currency='Euro')
        self.put('transfer', id='move-1', currency='GBP')
        result = estimate_market_value(self.store, 'p1', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('currency_mismatch', [row['reason'] for row in result['drivers_json']['exclusions']])
