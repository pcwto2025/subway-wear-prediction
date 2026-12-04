"""Independent control/identity regression tests; synthetic fixtures only.

These assertions verify software behavior, not MMMSL/OEM engineering limits.
Run: python -m unittest discover -s tests -p 'test_independent_controls.py' -v
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal, localcontext
import csv
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mmmsl_wear.model import (  # noqa: E402
    IDS, Controls, Measurement, ValidationError, analyze_wheel_history,
    bound_status, decimal_value, distance_to_boundary, evaluate_snapshot,
    evaluate_strategy_distances, geometry_status, interval_rate,
    json_safe, reprofile_scenario,
)
from mmmsl_wear.importer import load_json, read_xlsx, sql_literal, export_sandbox_sql

D = Decimal


class IndependentControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (ROOT / 'fixtures/simulated_measurements.csv').open(
                encoding='utf-8-sig', newline='') as stream:
            cls.raw_rows = list(csv.DictReader(stream))
        cls.records = [Measurement.from_row(row, 'SIMULATED') for row in cls.raw_rows]
        cls.manifest = json.loads((ROOT / 'fixtures/simulation_manifest.json').read_text(encoding='utf-8'))
        cls.controls = Controls.from_dict(json.loads((ROOT / 'config/control_profile.json').read_text(encoding='utf-8')))
        cls.before, cls.after = [r for r in cls.records if r.wheel_id == cls.records[0].wheel_id]

    def latest_with(self, **changes):
        return [replace(r, **changes) if r.inspection_id == 'SIM-I002' else r
                for r in self.records]

    def test_baseline_rate_and_lifetime_are_fixture_calculations(self):
        summary = analyze_wheel_history([self.before, self.after], self.controls, horizon_km=D('16000'))
        self.assertEqual(summary['diameter_rate_mm_per_10000km'], D('1.2'))
        self.assertEqual(summary['flange_rate_mm_per_10000km'], D('1.0'))
        self.assertEqual(summary['km_to_flange_boundary'], D('65000'))
        self.assertEqual(summary['forecast']['diameter_mm'], D('796.88'))
        self.assertEqual(summary['forecast']['flange_thickness_mm'], D('27.9'))
        self.assertFalse(summary['engineering_release_allowed'])
        self.assertIsNone(summary['replacement_date'])
        self.assertIsNone(summary['confidence_probability'])

    def test_unequal_distance_interval_keeps_units(self):
        after = replace(self.after, cumulative_mileage_km=D('205000'),
                        diameter_mm=self.before.diameter_mm-D('1'),
                        flange_thickness_mm=self.before.flange_thickness_mm-D('0.5'))
        summary = interval_rate(self.before, after)
        self.assertEqual(summary['diameter_rate_mm_per_10000km'], D('2'))
        self.assertEqual(summary['flange_rate_mm_per_10000km'], D('1'))

    def test_unrounded_diameter_boundary(self):
        for value, expected in [('769.999', 'BELOW_LIMIT'), ('770', 'AT_LIMIT'), ('770.001', 'ABOVE_LIMIT')]:
            with self.subTest(value=value):
                self.assertEqual(geometry_status(replace(self.after, diameter_mm=D(value)), self.controls)['diameter_status'], expected)

    def test_unrounded_flange_boundary_and_s1_are_distinct(self):
        expected = [('22.999', 'BELOW_LIMIT', 'BELOW_CONTROL'),
                    ('23', 'AT_LIMIT', 'BELOW_CONTROL'),
                    ('23.5', 'ABOVE_LIMIT', 'BELOW_CONTROL'),
                    ('24', 'ABOVE_LIMIT', 'AT_CONTROL'),
                    ('24.001', 'ABOVE_LIMIT', 'ABOVE_CONTROL')]
        for value, minimum, control in expected:
            with self.subTest(value=value):
                result = geometry_status(replace(self.after, flange_thickness_mm=D(value)), self.controls)
                self.assertEqual(result['flange_status'], minimum)
                self.assertEqual(result['s1_status'], control)

    def test_smallest_supported_boundary_difference_is_preserved(self):
        for value in ('769.99999999999999999999', '770.00000000000000000001'):
            result = decimal_value(value, 'diameter')
            self.assertEqual(str(result), value)
            self.assertNotEqual(bound_status(result, D('770')), 'AT_LIMIT')

    def test_plain_small_decimal_survives_typed_measurement_validation(self):
        row = dict(self.raw_rows[0])
        row['cumulative_mileage_km'] = '0.00000001'
        record = Measurement.from_row(row, 'SIMULATED')
        self.assertEqual(record.cumulative_mileage_km, D('0.00000001'))

    def test_supported_40_digit_input_is_not_rounded_in_interval_subtraction(self):
        before = replace(self.before, cumulative_mileage_km=D('0'))
        mileage = D('12345678901234567890.12345678901234567890')
        after = replace(self.after, cumulative_mileage_km=mileage)
        result = interval_rate(before, after)
        self.assertEqual(result['delta_mileage_km'], mileage)

    def test_boundary_comparison_does_not_depend_on_callers_decimal_context(self):
        # Another module's context settings must never turn <770 into =770.
        with localcontext() as context:
            context.prec = 6
            result = reprofile_scenario('778.9999', '9', '29', self.controls,
                data_kind='SIMULATED', assumption_source='Synthetic precision boundary')
        self.assertEqual(result['after_diameter_mm'], D('769.9999'))
        self.assertEqual(result['status'], 'BELOW_STATED_LIMIT')

    def test_nonpositive_distance_is_not_a_rate(self):
        for mileage in ('200000', '199999'):
            with self.subTest(mileage=mileage):
                result = interval_rate(self.before, replace(self.after, cumulative_mileage_km=D(mileage)))
                self.assertEqual(result['status'], 'INVALID_INTERVAL')
                self.assertIsNone(result['diameter_rate_mm_per_10000km'])

    def test_zero_rate_does_not_generate_infinite_lifetime(self):
        same_size = replace(self.after, diameter_mm=self.before.diameter_mm,
                            flange_thickness_mm=self.before.flange_thickness_mm)
        result = analyze_wheel_history([self.before, same_size], self.controls, horizon_km=D('16000'))
        self.assertEqual(result['rate_status'], 'ZERO_RATE_REVIEW')
        self.assertIsNone(result['km_to_diameter_boundary'])
        self.assertIsNone(result['km_to_flange_boundary'])
        self.assertEqual(result['forecast']['status'], 'NOT_ESTIMABLE')

    def test_dimension_increase_blocks_estimation(self):
        result = interval_rate(self.before, replace(self.after, flange_thickness_mm=D('31')))
        self.assertEqual(result['status'], 'INVALID_INTERVAL')
        self.assertIn('NEGATIVE_WEAR_REVIEW_MEASUREMENT_OR_EVENT', result['issues'])

    def test_reprofile_boundaries_cannot_form_natural_wear_interval(self):
        for before, after in [
            (replace(self.before, measurement_phase='PRE_REPROFILE'), self.after),
            (self.before, replace(self.after, measurement_phase='BASELINE')),
            (self.before, replace(self.after, segment_id='SIM-NEW-SEGMENT')),
        ]:
            with self.subTest(before=before.measurement_phase, after=after.measurement_phase, segment=after.segment_id):
                self.assertEqual(interval_rate(before, after)['status'], 'INVALID_INTERVAL')

    def test_mixed_context_cannot_be_claimed_as_single_wheel_history(self):
        # A falsely reused segment ID must not overrule a different physical wheel ID.
        mismatched = replace(self.after, wheel_id='SIM-DIFFERENT-PHYSICAL-WHEEL')
        with self.assertRaises(ValidationError):
            analyze_wheel_history([self.before, mismatched], self.controls)

    def test_earlier_bad_interval_does_not_license_wrong_identity_history(self):
        later = replace(self.after, record_id='SIM-LATER-ROW', measured_at=self.after.measured_at+timedelta(days=1),
                        cumulative_mileage_km=D('211000'), diameter_mm=D('798.68'), flange_thickness_mm=D('29.4'))
        wrong_earlier = replace(self.before, wheel_id='SIM-OTHER-EARLY-WHEEL')
        with self.assertRaises(ValidationError):
            analyze_wheel_history([wrong_earlier, self.after, later], self.controls)

    def test_pure_simulation_controls_reject_observed_predictions(self):
        observed = []
        for raw in self.raw_rows:
            if raw['wheel_id'] != self.before.wheel_id:
                continue
            row = dict(raw)
            for field in IDS:
                row[field] = row[field].replace('SIM-', 'OBS-', 1)
            row['data_kind'] = 'OBSERVED'
            row['profile_code'] = 'OBS-PROFILE'
            row['source_ref'] = 'Synthetic test of OBSERVED labeling; no real measurements supplied'
            observed.append(Measurement.from_row(row, 'OBSERVED'))
        with self.assertRaises(ValidationError):
            analyze_wheel_history(observed, self.controls, horizon_km=D('1000'))

    def test_unverified_controls_reject_observed_prediction_even_if_simulation_flag_removed(self):
        observed = []
        for raw in self.raw_rows:
            if raw['wheel_id'] != self.before.wheel_id:
                continue
            row = dict(raw)
            for field in IDS:
                row[field] = row[field].replace('SIM-', 'OBS-', 1)
            row['data_kind'] = 'OBSERVED'
            row['source_ref'] = 'Synthetic OBSERVED label test'
            observed.append(Measurement.from_row(row, 'OBSERVED'))
        with self.assertRaises(ValidationError):
            analyze_wheel_history(observed, replace(self.controls, simulation_only=False))

    def test_complete_fixture_counts_are_96_and_48(self):
        result = evaluate_snapshot(self.records, self.manifest, 'SIM-I002', self.controls)
        self.assertEqual(result['expected_wheels'], 96)
        self.assertEqual(result['accepted_wheels'], 96)
        self.assertEqual(result['accepted_right_wheels'], 48)
        self.assertTrue(result['coverage_complete'])
        self.assertFalse(result['engineering_release_allowed'])

    def test_s2_strict_mean_boundary(self):
        for value, expected in [('27.999', False), ('28', False), ('28.001', True)]:
            rows = [replace(r, flange_thickness_mm=D(value))
                    if r.inspection_id == 'SIM-I002' and r.side == 'R' else r for r in self.records]
            with self.subTest(value=value):
                result = evaluate_snapshot(rows, self.manifest, 'SIM-I002', self.controls)
                self.assertEqual(result['right_mean_target_met'], expected)

    def test_left_wheel_cannot_change_right_mean_but_can_block_strategy(self):
        rows = [replace(r, flange_thickness_mm=D('22.999')) if r.record_id == self.after.record_id else r
                for r in self.records]
        result = evaluate_snapshot(rows, self.manifest, 'SIM-I002', self.controls)
        self.assertEqual(result['right_mean_flange_mm'], D('29.5'))
        self.assertTrue(result['right_mean_target_met'])
        self.assertEqual(result['s2_status'], 'BLOCKED_SINGLE_WHEEL_LIMIT')

    def test_thin_right_wheel_is_not_hidden_by_high_right_mean(self):
        changed = False
        rows = []
        for row in self.records:
            if row.inspection_id == 'SIM-I002' and row.side == 'R' and not changed:
                row = replace(row, flange_thickness_mm=D('22.999'))
                changed = True
            rows.append(row)
        result = evaluate_snapshot(rows, self.manifest, 'SIM-I002', self.controls)
        self.assertGreater(result['right_mean_flange_mm'], D('28'))
        self.assertEqual(result['s2_status'], 'BLOCKED_SINGLE_WHEEL_LIMIT')

    def test_single_diameter_minimum_is_not_replaced_by_pair_average(self):
        rows = [replace(r, diameter_mm=D('769.999')) if r.record_id == self.after.record_id else r
                for r in self.records]
        result = evaluate_snapshot(rows, self.manifest, 'SIM-I002', self.controls)
        pair = next(item for item in result['wheelset_summaries'] if item['wheelset_id'] == self.after.wheelset_id)
        self.assertEqual(pair['min_wheel_diameter_mm'], D('769.999'))
        self.assertIsNone(pair['diameter_difference_limit_mm'])
        self.assertEqual(result['s2_status'], 'BLOCKED_SINGLE_WHEEL_LIMIT')

    def test_missing_left_or_right_wheel_prevents_whole_train_strategy(self):
        for side in ('L', 'R'):
            removed = next(r for r in self.records if r.inspection_id == 'SIM-I002' and r.side == side)
            rows = [r for r in self.records if r.record_id != removed.record_id]
            with self.subTest(side=side):
                result = evaluate_snapshot(rows, self.manifest, 'SIM-I002', self.controls)
                self.assertFalse(result['coverage_complete'])
                self.assertEqual(result['s2_status'], 'NOT_EVALUABLE')

    def test_quarantined_current_measurement_cannot_be_replaced_by_old_good_value(self):
        rows = [replace(r, quality_status='QUARANTINED') if r.record_id == self.after.record_id else r
                for r in self.records]
        result = evaluate_snapshot(rows, self.manifest, 'SIM-I002', self.controls)
        self.assertEqual(result['accepted_wheels'], 95)
        self.assertFalse(result['coverage_complete'])
        self.assertEqual(result['s2_status'], 'NOT_EVALUABLE')

    def test_measurement_outside_declared_inspection_window_is_rejected(self):
        rows = self.latest_with(measured_at=self.after.measured_at+timedelta(days=10))
        with self.assertRaises(ValidationError):
            evaluate_snapshot(rows, self.manifest, 'SIM-I002', self.controls)

    def test_expired_formation_cannot_fill_current_snapshot(self):
        manifest = deepcopy(self.manifest)
        manifest['formations'][0]['effective_to'] = '2026-10-15T00:00:00+03:00'
        with self.assertRaises(ValidationError):
            evaluate_snapshot(self.records, manifest, 'SIM-I002', self.controls)

    def test_segment_identity_cannot_be_bypassed_by_full_position_coverage(self):
        rows = [replace(r, wheel_id='SIM-W-C01-A1-R') if r.record_id == self.after.record_id else r
                for r in self.records]
        with self.assertRaises(ValidationError):
            evaluate_snapshot(rows, self.manifest, 'SIM-I002', self.controls)

    def test_left_and_right_at_same_axle_cannot_use_different_wheelsets(self):
        manifest = deepcopy(self.manifest)
        wrong_set = 'SIM-WRONG-RIGHT-WHEELSET'
        right_wheel = 'SIM-W-C01-A1-R'
        manifest['wheelsets'].append({**manifest['wheelsets'][0], 'wheelset_id': wrong_set})
        for segment in manifest['segments']:
            if segment['wheel_id'] == right_wheel:
                segment['wheelset_id'] = wrong_set
        rows = [replace(row, wheelset_id=wrong_set) if row.wheel_id == right_wheel else row
                for row in self.records]
        with self.assertRaises(ValidationError):
            evaluate_snapshot(rows, manifest, 'SIM-I002', self.controls)

    def test_asof_analysis_ignores_later_valid_measurements(self):
        baseline = evaluate_strategy_distances(self.records, self.manifest, 'SIM-I002', self.controls)
        future_rows = []
        for row in self.records:
            if row.inspection_id == 'SIM-I002':
                future_rows.append(replace(row, record_id=row.record_id.replace('002', '003', 1),
                    inspection_id='SIM-I003', measured_at=row.measured_at+timedelta(days=30),
                    cumulative_mileage_km=D('220000'), diameter_mm=row.diameter_mm-D('0.8'),
                    flange_thickness_mm=row.flange_thickness_mm-D('0.8')))
        manifest = deepcopy(self.manifest)
        manifest['inspections'].append({**manifest['inspections'][1], 'inspection_id': 'SIM-I003',
            'started_at': future_rows[0].measured_at.isoformat(), 'ended_at': future_rows[0].measured_at.isoformat()})
        with_future = evaluate_strategy_distances(self.records+future_rows, manifest, 'SIM-I002', self.controls)
        self.assertEqual(with_future['s2_distance_to_mean_boundary_km'], baseline['s2_distance_to_mean_boundary_km'])
        self.assertEqual(with_future['s2_distance_to_mean_boundary_km'], D('15000'))
        self.assertIsNone(with_future['approved_cycle_km'])

    def test_reprofile_scenario_cut_is_explicit_diameter_loss(self):
        for before, loss, after, expected in [
            ('779', '9', '770', 'AT_LIMIT_REVIEW'),
            ('778.999', '9', '769.999', 'BELOW_STATED_LIMIT'),
            ('797', '27', '770', 'AT_LIMIT_REVIEW'),
            ('796.999', '27', '769.999', 'BELOW_STATED_LIMIT'),
        ]:
            with self.subTest(before=before, loss=loss):
                result = reprofile_scenario(before, loss, '29', self.controls,
                    data_kind='SIMULATED', assumption_source='Independent synthetic boundary test')
                self.assertEqual(result['after_diameter_mm'], D(after))
                self.assertEqual(result['status'], expected)
                self.assertFalse(result['engineering_release_allowed'])

    def test_post_turn_flange_is_never_inferred_from_cut(self):
        result = reprofile_scenario('810', '9', None, self.controls,
            data_kind='SIMULATED', assumption_source='Independent explicit hypothetical cut')
        self.assertIsNone(result['independent_after_flange_mm'])
        self.assertEqual(result['status'], 'MISSING_POST_REPROFILE_FLANGE_EVIDENCE')

    def test_boundary_distance_zero_is_not_a_travel_allowance(self):
        self.assertEqual(distance_to_boundary(D('770'), D('770'), None), D('0'))
        self.assertEqual(distance_to_boundary(D('769.999'), D('770'), D('1')), D('0'))
        self.assertIsNone(distance_to_boundary(D('800'), D('770'), D('0')))

    def test_json_retains_decimal_strings_without_float_roundtrip(self):
        raw = D('769.99999999999999999999')
        self.assertEqual(json_safe({'measurement': raw})['measurement'], str(raw))

    def test_json_numeric_input_does_not_first_round_to_binary_float(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'precise.json'
            path.write_text('{"limit":769.99999999999999999999}', encoding='utf-8')
            result = load_json(path)
        self.assertEqual(result['limit'], D('769.99999999999999999999'))

    def test_negative_xlsx_shared_string_reference_is_rejected(self):
        main = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
        rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
        package = 'http://schemas.openxmlformats.org/package/2006/relationships'
        wb = ET.Element(f'{{{main}}}workbook')
        sheets = ET.SubElement(wb, f'{{{main}}}sheets')
        ET.SubElement(sheets, f'{{{main}}}sheet', {'name': 'Import', f'{{{rel}}}id': 'rId1'})
        relationships = ET.Element(f'{{{package}}}Relationships')
        ET.SubElement(relationships, f'{{{package}}}Relationship', {'Id':'rId1', 'Target':'worksheets/sheet1.xml'})
        sheet = ET.Element(f'{{{main}}}worksheet')
        data = ET.SubElement(sheet, f'{{{main}}}sheetData')
        row = ET.SubElement(data, f'{{{main}}}row', {'r':'1'})
        cell = ET.SubElement(row, f'{{{main}}}c', {'r':'A1', 't':'s'})
        ET.SubElement(cell, f'{{{main}}}v').text = '-1'
        shared = ET.Element(f'{{{main}}}sst')
        item = ET.SubElement(shared, f'{{{main}}}si')
        ET.SubElement(item, f'{{{main}}}t').text = 'record_id'
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'negative_index.xlsx'
            with ZipFile(path, 'w') as archive:
                for name, element in [('xl/workbook.xml', wb), ('xl/_rels/workbook.xml.rels', relationships),
                                      ('xl/worksheets/sheet1.xml', sheet), ('xl/sharedStrings.xml', shared)]:
                    archive.writestr(name, ET.tostring(element, encoding='utf-8'))
            with self.assertRaises(ValidationError):
                read_xlsx(path)

    def test_sql_source_quotes_and_dollar_tags_remain_literal(self):
        text = "inspection's source $mmmsl_check$ \\ ; DROP TABLE measurements; --"
        self.assertEqual(sql_literal(text, 'source_ref'), "'inspection''s source $mmmsl_check$ \\ ; DROP TABLE measurements; --'::text")
        rows = [replace(row, source_ref=text) if row.record_id == self.after.record_id else row
                for row in self.records]
        sql = export_sandbox_sql(rows, self.manifest)
        self.assertIn('DO $mmmsl_check_x$', sql)
        self.assertIn('SET LOCAL standard_conforming_strings = on;', sql)
        self.assertIn("current_database() <> 'mmmsl_test'", sql)
        self.assertIn('IS NOT DISTINCT FROM', sql)
        self.assertTrue(sql.endswith('COMMIT;\n'))

    def test_control_configuration_does_not_activate_historic_cycle_or_70mm_rule(self):
        self.assertEqual(self.controls.parameter_status, 'UNVERIFIED')
        self.assertTrue(self.controls.simulation_only)
        self.assertIsNone(self.controls.max_forecast_horizon_km)
        result = evaluate_strategy_distances(self.records, self.manifest, 'SIM-I002', self.controls)
        self.assertEqual(result['s2_distance_governed_by_all_boundaries_km'], D('15000'))
        self.assertNotEqual(result['s2_distance_governed_by_all_boundaries_km'], D('16000'))
        self.assertIsNone(result['approved_cycle_km'])


if __name__ == '__main__':
    unittest.main()
