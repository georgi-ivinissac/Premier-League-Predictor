"""Temporal boundaries and supported contextual evidence."""
import unittest
from tests import test_features
from backend.contextual import build_context_features, tactical_matchup, travel_distance


class ContextTests(unittest.TestCase):
    def test_retrospective_cache_matches_canonical_results_and_gap_flags(self):
        from backend.context_dataset import RetrospectiveView
        self.game('past','2023-09-01','a','c',1,0)
        self.put('fixture',id='missing',competition_id='league',season_id='league:2023',home_club_id='a',
                 away_club_id='c',scheduled_date='2023-09-03',actual_date='2023-09-03',status='completed')
        expected=self.context(retrospective=True)
        view=RetrospectiveView(self.store,'2023-08-01','2023-10-01')
        actual=build_context_features(view,'target','2023-09-15T10:00:00Z',retrospective=True)
        self.assertEqual(actual,expected)

    def test_date_only_targets_do_not_use_forecast_time_as_weather_time(self):
        self.put('condition_observation',id='w',fixture_id='target',category='weather',
                 valid_from='2023-09-15T00:00:00Z',valid_until='2023-09-16T00:00:00Z',reliability='reviewed',
                 definition_version='weather-si-v1',metrics_json=dict(temperature_c=20,wind_mps=0,rain_mm=0))
        self.put('fixture',id='target',scheduled_time=None)
        self.assertIsNone(self.context()['environment']['weather']['values']['temperature_c'])

    def test_local_previous_day_future_utc_game_does_not_supply_rest(self):
        self.game('utc-future','2023-09-14','a','c',1,0,actual_time='23:30',source_timezone='America/Los_Angeles')
        result=build_context_features(self.store,'target','2023-09-15T00:00:00Z')
        self.assertIsNone(result['clubs']['home']['rest']['calendar_days'])

    setUp = test_features.FeatureTests.setUp
    put = test_features.FeatureTests.put
    game = test_features.FeatureTests.game
    # Reuse the canonical fixture helpers, not the results-feature assertions.
    def context(self, **options):
        return build_context_features(self.store, 'target', '2023-09-15T10:00:00Z', **options)

    def test_styles_require_comparable_definitions(self):
        a = dict(attributes={'pressing': dict(value=12, definition_version='v1')}, confidence=.8)
        b = dict(attributes={'buildup': dict(value=3, definition_version='v1')}, confidence=.7)
        self.assertEqual(tactical_matchup(a, b)['values']['home_pressing_vs_buildup'], 3)
        b['attributes']['buildup']['definition_version'] = 'v2'
        self.assertIsNone(tactical_matchup(a, b)['values']['home_pressing_vs_buildup'])
        self.assertTrue(all(v is None for v in self.context()['tactical']['values'].values()))

    def test_ratings_preserve_unavailable_full_squad(self):
        rating = self.context()['clubs']['home']['ratings']
        self.assertIsNone(rating['full_squad']['value'])
        self.assertIn('squad_coverage_incomplete', rating['full_squad']['flags'])

    def test_absence_count_does_not_claim_zero_with_missing_coverage(self):
        availability = self.context()['clubs']['home']['availability']
        self.assertIsNone(availability['absence_count'])
        self.assertEqual(availability['known_absences'], 0)

    def test_later_confirmed_lineup_cannot_replace_likely(self):
        self.put('player', id='p', name='Player', position='ST')
        self.put('lineup', id='xi', fixture_id='target', club_id='a', effective_date='2023-09-15',
                 status='likely', player_ids_json=['p'])
        early = self.context()['clubs']['home']['lineup']
        self.known = '2023-09-15T14:00:00Z'
        self.put('lineup', id='xi', status='confirmed')
        self.assertEqual(self.context()['clubs']['home']['lineup'], early)
        self.assertEqual(early['status'], 'likely')
        self.assertFalse(early['valid'])

    def test_rotation_without_consecutive_lineups_is_unavailable(self):
        self.assertIsNone(self.context()['clubs']['home']['rotation']['changes'])

    def test_missing_positions_do_not_create_zero_balance(self):
        self.assertIsNone(self.context()['clubs']['home']['balance']['counts'])

    def test_rest_excludes_same_day_and_future_games(self):
        self.game('prior', '2023-09-10', 'a', 'c', 1, 0, league='lower')
        self.game('same', '2023-09-15', 'a', 'c', 9, 0)
        self.game('future', '2023-09-16', 'a', 'c', 9, 0)
        self.assertEqual(self.context()['clubs']['home']['rest']['calendar_days'], 5)

    def test_congestion_window_boundaries(self):
        self.game('inside', '2023-09-08', 'a', 'c', 1, 0)
        self.game('outside', '2023-09-07', 'a', 'c', 1, 0)
        result = self.context()['clubs']['home']['congestion']
        self.assertEqual(result['7']['count'], 1)
        self.assertEqual(result['14']['count'], 2)

    def test_travel_requires_reviewed_eligible_coordinates(self):
        coords = dict(origin_lat=0, origin_lon=0, destination_lat=0, destination_lon=1)
        self.assertAlmostEqual(travel_distance(coords), 111.195, places=3)
        self.assertIsNone(travel_distance(dict(origin_lat=91)))
        self.put('condition_observation', id='travel', fixture_id='target', club_id='a', category='travel',
                 valid_from='2023-09-14T00:00:00Z', valid_until='2023-09-16T00:00:00Z',
                 reliability='reviewed', metrics_json=coords, definition_version='coordinates-v1')
        self.assertAlmostEqual(self.context()['clubs']['home']['travel']['distance_km'], 111.195, places=3)

    def test_neutral_ground_is_distinct_from_unknown(self):
        self.assertIsNone(self.context()['venue']['neutral'])
        self.put('fixture', id='target', neutral_site=True)
        self.assertEqual(self.context()['venue']['neutral'], 1)

    def test_local_kickoff_requires_venue_zone_and_timestamp(self):
        self.assertIsNone(self.context()['kickoff']['local_hour'])
        self.put('fixture', id='target', venue_timezone='Europe/London')
        self.assertEqual(self.context()['kickoff']['local_hour'], 16)
        self.put('fixture', id='target', scheduled_time=None)
        self.assertIsNone(self.context()['kickoff']['local_hour'])

    def test_phase_does_not_infer_end_from_future_results(self):
        self.assertIsNone(self.context()['season_phase']['fraction'])
        self.put('season', id='league:2023', effective_from='2023-09-01', effective_to='2024-09-01', boundary_precision='exact')
        self.assertAlmostEqual(self.context()['season_phase']['fraction'], 14 / 366)

    def test_weather_is_reviewed_known_and_valid_for_kickoff(self):
        self.put('condition_observation', id='weather', fixture_id='target', category='weather',
                 valid_from='2023-09-15T12:00:00Z', valid_until='2023-09-15T18:00:00Z',
                 reliability='reviewed', definition_version='weather-si-v1',
                 metrics_json=dict(temperature_c=18, wind_mps=4, rain_mm=0))
        early = self.context()['environment']['weather']
        self.assertEqual(early['values']['temperature_c'], 18)
        self.known = '2023-09-15T11:00:00Z'
        self.put('condition_observation', id='weather', metrics_json=dict(temperature_c=40))
        self.assertEqual(self.context()['environment']['weather'], early)

    def test_supported_squad_lineup_and_balance_are_used(self):
        from backend.ratings import METHODOLOGY
        positions=['GK','CB','CB','FB','FB','CM','CM','CM','W','W','ST']
        players=[]
        for i,position in enumerate(positions):
            player=f'p{i}'
            players.append(player)
            self.put('player',id=player,name=player,position=position)
            self.put('squad_membership',id='reg'+player,player_id=player,club_id='a',
                     kind='registration',first_team=True,effective_from='2023-08-01')
            self.put('rating',id='rate'+player,subject_kind='player',subject_id=player,
                     effective_date='2023-09-15',data_cutoff=self.known,methodology_version=METHODOLOGY,
                     value=50+i,confidence=.9,components_json={})
        for kind in ('squads','availability'):
            self.put('personnel_coverage',id=kind,competition_id='league',club_id='a',data_type=kind,
                     effective_from='2023-08-01',effective_to='2024-01-01',status='available',complete=1,fields_json=[])
        self.put('lineup',id='xi',fixture_id='target',club_id='a',effective_date='2023-09-15',
                 status='likely',player_ids_json=players)
        block=self.context()['clubs']['home']
        self.assertEqual(block['ratings']['full_squad']['value'],55)
        self.assertEqual(block['ratings']['starting_xi']['value'],55)
        self.assertEqual(block['availability']['absence_count'],0)
        self.assertEqual(block['balance']['counts']['GK'],1)

    def test_day_before_forecast_can_use_dated_likely_lineup(self):
        self.put('player', id='p', name='Player', position='ST')
        self.put('lineup', id='xi', fixture_id='target', club_id='a', effective_date='2023-09-15',
                 status='likely', player_ids_json=['p'])
        result=build_context_features(self.store,'target','2023-09-14T10:00:00Z')
        self.assertEqual(result['clubs']['home']['lineup']['status'],'likely')

    def test_missing_indicators_and_group_ablation(self):
        from backend.feature_matrix import numeric_features
        features = numeric_features(self.context())
        self.assertEqual(features['rating.home.full_squad.missing'], 1)
        self.assertIsNone(features['rating.home.full_squad'])
        self.assertTrue(all(k.startswith('results.') for k in numeric_features(self.context(), ('results',))))

    def test_results_fallback_survives_missing_personnel(self):
        self.game('prior', '2023-09-10', 'a', 'c', 2, 0)
        context = self.context()
        self.assertEqual(context['results']['clubs']['home']['goals']['goals_for_per_game'], 2)
        self.assertIsNone(context['clubs']['home']['ratings']['full_squad']['value'])

    def test_lower_division_context_and_membership_are_explicit(self):
        self.put('competition', id='lower', division=2)
        self.put('fixture', id='target', competition_id='lower', season_id='lower:2023')
        self.assertEqual(self.context()['competition_context']['division'], 2)
        self.assertEqual(self.context()['competition_id'], 'lower')

    def test_friendly_context_is_not_pooled_with_leagues(self):
        self.put('competition', id='league', competition_type='friendly', division=None)
        self.assertEqual(self.context()['competition_context']['type'], 'friendly')
        self.assertIn('no unvalidated', self.context()['competition_context']['pooling_policy'])

    def test_continental_context_is_explicit(self):
        self.put('competition', id='league', competition_type='continental', division=None)
        self.assertEqual(self.context()['competition_context']['type'], 'continental')

    def test_domestic_cup_regular_time_context(self):
        self.put('competition', id='league', competition_type='domestic_cup', division=None)
        self.assertEqual(self.context()['competition_context']['type'], 'domestic_cup')
        self.game('cup', '2023-09-10', 'a', 'c', 1, 1, round='Final')
        self.put('result', id='cup:result', extra_home_goals=2, extra_away_goals=0)
        from backend.baselines import result_rows
        rows = result_rows(self.store, 'league', include_context=True)
        self.assertEqual(rows[0]['home_goals'], 1)
