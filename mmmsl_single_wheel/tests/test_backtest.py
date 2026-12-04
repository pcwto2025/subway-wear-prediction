from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import unittest

from mmmsl_wear.backtest import evaluate_backtest
from mmmsl_wear.importer import load_json, load_measurements
from mmmsl_wear.model import Controls, ValidationError

ROOT = Path(__file__).resolve().parents[1]


class BacktestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, _ = load_measurements(ROOT / 'fixtures/backtest_example.csv', 'SIMULATED')
        cls.manifest = load_json(ROOT / 'fixtures/backtest_manifest.json')
        cls.controls = Controls.from_dict(load_json(ROOT / 'config/control_profile.json'))

    def run_rows(self, rows):
        return evaluate_backtest(rows, self.manifest, self.controls)

    def test_rolling_errors_in_mm(self):
        report = self.run_rows(list(reversed(self.rows)))
        self.assertEqual(report['scored_folds'], 2)
        self.assertEqual(report['mae_mm']['diameter_mm'], {
            'last_interval': Decimal('0.15'), 'last_value': Decimal('0.60')})
        self.assertEqual(report['mae_mm']['flange_thickness_mm'], {
            'last_interval': Decimal('0.10'), 'last_value': Decimal('0.45')})

    def test_future_geometry_never_enters_prediction(self):
        a, b, c = self.rows[:3]
        def first_forecast(target):
            return self.run_rows([a, b, target])['folds'][0]['measurements']['diameter_mm']
        self.assertEqual(first_forecast(c)['last_interval'],
                         first_forecast(replace(c, diameter_mm=Decimal(799)))['last_interval'])

    def test_intervention_splits_history(self):
        a, b, c, d = self.rows
        result = self.run_rows([a, b, replace(c, segment_id='SIM-NEW'), replace(d, segment_id='SIM-NEW')])
        self.assertEqual(len(result['short_segments']), 2)
        self.assertEqual(result['candidate_folds'], 0)
        self.assertIsNone(result['mae_mm']['diameter_mm']['last_interval'])

    def test_quarantine_blocks_adjacent_folds(self):
        a, b, c, d = self.rows
        result = self.run_rows([a, b, replace(c, quality_status='QUARANTINED'), d])
        self.assertEqual([f['status'] for f in result['folds']], ['QUARANTINED_TARGET', 'NOT_ESTIMABLE'])
        self.assertEqual(result['scored_folds'], 0)

    def test_zero_target_distance(self):
        a, b, c = self.rows[:3]
        report = self.run_rows([a, b, replace(c, cumulative_mileage_km=b.cumulative_mileage_km)])
        self.assertEqual(report['folds'][0]['status'], 'NON_POSITIVE_TEST_DISTANCE')

    def test_configured_horizon(self):
        controls = replace(self.controls, max_forecast_horizon_km=Decimal(4000))
        report = evaluate_backtest(self.rows, self.manifest, controls)
        self.assertEqual(report['folds'][0]['status'], 'BEYOND_CONFIGURED_HORIZON')

    def test_observed_data_control_guard(self):
        with self.assertRaises(ValidationError):
            evaluate_backtest([], {'data_kind': 'OBSERVED'}, self.controls)
