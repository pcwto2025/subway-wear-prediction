"""Integration tests exercise independent file data, identity and import failures."""
from __future__ import annotations

import copy
import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from xml.etree import ElementTree as ET

from mmmsl_wear.cli import build_report
from mmmsl_wear.importer import export_sandbox_sql, load_json, load_measurements, read_rows, read_xlsx, sql_literal
from mmmsl_wear.model import HEADERS, Controls, Measurement, ValidationError, interval_rate
from mmmsl_wear.validation import validate_dataset, validate_manifest


ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / 'fixtures/simulated_measurements.csv'
MANIFEST = ROOT / 'fixtures/simulation_manifest.json'
WORKBOOK = ROOT / 'templates/MMMSL_Single_Wheel_Import_Template.xlsx'


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = load_json(MANIFEST)
        cls.rows, cls.receipt = load_measurements(CSV, 'SIMULATED')
        cls.controls = Controls.from_dict(load_json(ROOT / 'config/control_profile.json'))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name)

    def write_csv(self, rows, headers=HEADERS):
        path = self.out / 'import.csv'
        with path.open('w', encoding='utf-8', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)
        return path

    def test_complete_sample_manifest_and_two_inspections(self):
        receipt = validate_dataset(self.rows, self.manifest, 'SIMULATED')
        self.assertEqual(receipt['measurement_count'], 192)
        self.assertEqual(receipt['segment_count'], 96)

    def test_exact_duplicate_import_is_idempotent(self):
        raw = read_rows(CSV)
        path = self.write_csv([raw[0], raw[0]])
        rows, receipt = load_measurements(path, 'SIMULATED')
        self.assertEqual(len(rows), 1)
        self.assertEqual(receipt['exact_duplicates_skipped'], 1)

    def test_conflicting_record_identifier_is_rejected(self):
        raw = read_rows(CSV)[0]
        changed = dict(raw, diameter_mm='777.0000')
        with self.assertRaisesRegex(ValidationError, 'conflicts'):
            load_measurements(self.write_csv([raw, changed]), 'SIMULATED')

    def test_legacy_wear_value_is_not_inferred_as_geometry(self):
        bad_headers = tuple('wear_value' if key == 'diameter_mm' else key for key in HEADERS)
        with self.assertRaisesRegex(ValidationError, 'headers'):
            read_rows(self.write_csv([], bad_headers))

    def test_text_mileage_does_not_read_current_vehicle_mileage(self):
        raw = read_rows(CSV)[0]
        raw['cumulative_mileage_km'] = ''
        with self.assertRaises(ValidationError):
            load_measurements(self.write_csv([raw]), 'SIMULATED')

    def test_nan_infinity_separators_and_units_rejected(self):
        for value in ('NaN', 'Infinity', '-Inf', '798,8', '798.8 mm', '=770+2', '1e3'):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                row = dict(read_rows(CSV)[0], diameter_mm=value)
                load_measurements(self.write_csv([row]), 'SIMULATED')

    def test_missing_timezone_rejected(self):
        row = dict(read_rows(CSV)[0], measured_at='2026-10-01T09:00:00')
        with self.assertRaisesRegex(ValidationError, 'timezone'):
            load_measurements(self.write_csv([row]), 'SIMULATED')

    def test_binary_float_object_is_not_an_exact_measurement(self):
        with self.assertRaisesRegex(ValidationError, 'Decimal'):
            replace(self.rows[0], diameter_mm=769.9999)

    def test_observed_data_cannot_reuse_sim_identifiers(self):
        row = dict(read_rows(CSV)[0], data_kind='OBSERVED')
        with self.assertRaisesRegex(ValidationError, 'SIM-'):
            load_measurements(self.write_csv([row]), 'OBSERVED')

    def test_unknown_segment_and_wrong_left_right_rejected(self):
        for item in (replace(self.rows[0], segment_id='SIM-UNKNOWN'), replace(self.rows[0], side='R')):
            with self.subTest(item=item.record_id), self.assertRaises(ValidationError):
                validate_dataset([item] + self.rows[1:], self.manifest, 'SIMULATED')

    def test_same_instant_after_timezone_conversion_is_duplicate(self):
        extra = replace(self.rows[0], record_id='SIM-EXTRA', measured_at=self.rows[0].measured_at.astimezone())
        with self.assertRaisesRegex(ValidationError, 'duplicate'):
            validate_dataset(self.rows + [extra], self.manifest, 'SIMULATED')

    def test_partial_manifest_does_not_redefine_train_size(self):
        manifest = copy.deepcopy(self.manifest)
        manifest['cars'].pop()
        with self.assertRaisesRegex(ValidationError, 'roster incomplete'):
            validate_manifest(manifest, 'SIMULATED')

    def test_overlapping_installations_of_same_wheel_rejected(self):
        manifest = copy.deepcopy(self.manifest)
        new = dict(manifest['segments'][0], segment_id='SIM-DUP-SEG')
        manifest['segments'].append(new)
        with self.assertRaisesRegex(ValidationError, 'overlapping'):
            validate_manifest(manifest, 'SIMULATED')

    def test_segment_cannot_outlive_its_odometer_epoch(self):
        manifest = copy.deepcopy(self.manifest)
        manifest['odometer_epochs'][0]['ended_at'] = '2026-12-01T00:00:00+03:00'
        with self.assertRaisesRegex(ValidationError, 'validity'):
            validate_manifest(manifest, 'SIMULATED')

    def test_pre_boundary_at_parent_closure_can_revalidate_history(self):
        manifest = copy.deepcopy(self.manifest)
        end = '2026-11-02T09:00:00+03:00'
        manifest['formations'][0]['effective_to'] = end
        manifest['odometer_epochs'][0]['ended_at'] = end
        for segment in manifest['segments']:
            segment['end_at'] = end
            segment['end_mileage_km'] = '211000'
        inspection = dict(manifest['inspections'][-1], inspection_id='SIM-I-PRE-END', started_at=end, ended_at=end)
        manifest['inspections'].append(inspection)
        latest = self.rows[96]
        pre = replace(latest, record_id='SIM-PRE-AT-PARENT-END', inspection_id='SIM-I-PRE-END',
                      measured_at=latest.measured_at + timedelta(days=1), cumulative_mileage_km=Decimal('211000'),
                      measurement_phase='PRE_REPROFILE')
        self.assertTrue(validate_dataset(self.rows + [pre], manifest, 'SIMULATED')['valid'])
        with self.assertRaisesRegex(ValidationError, 'outside its service segment'):
            validate_dataset(self.rows + [replace(pre, measurement_phase='IN_SERVICE')], manifest, 'SIMULATED')

    def test_measurement_mileage_outside_segment_rejected(self):
        first = replace(self.rows[0], cumulative_mileage_km=Decimal('199999'))
        with self.assertRaisesRegex(ValidationError, 'mileage outside'):
            validate_dataset([first] + self.rows[1:], self.manifest, 'SIMULATED')

    def test_baseline_cannot_be_added_at_a_different_mileage(self):
        first = replace(self.rows[0], cumulative_mileage_km=Decimal('200001'))
        with self.assertRaisesRegex(ValidationError, 'BASELINE'):
            validate_dataset([first] + self.rows[1:], self.manifest, 'SIMULATED')

    def test_quarantine_is_not_skipped_when_calculating_next_interval(self):
        before = self.rows[0]
        after = self.rows[96]
        middle = replace(before, record_id='SIM-MIDDLE', measured_at=before.measured_at + timedelta(days=1),
                         cumulative_mileage_km=Decimal('205000'), measurement_phase='IN_SERVICE', quality_status='QUARANTINED')
        result = interval_rate(middle, after)
        self.assertIsNone(result['diameter_rate_mm_per_10000km'])
        self.assertIn('QUARANTINED_ENDPOINT', result['issues'])

    def test_two_distinct_rates_and_correct_10000_factor(self):
        result = build_report(self.rows, self.manifest, self.controls, 'SIM-I002', Decimal('16000'))
        wheel = result['wheels'][0]
        self.assertEqual(wheel['diameter_rate_mm_per_10000km'], Decimal('1.2'))
        self.assertEqual(wheel['flange_rate_mm_per_10000km'], Decimal('1'))
        self.assertEqual(wheel['km_to_diameter_boundary'], Decimal('240000'))
        self.assertEqual(wheel['km_to_flange_boundary'], Decimal('65000'))
        self.assertEqual(wheel['forecast']['diameter_mm'], Decimal('796.88'))
        self.assertEqual(wheel['forecast']['flange_thickness_mm'], Decimal('27.9'))
        self.assertEqual(result['strategy_distances']['s2_distance_to_mean_boundary_km'], Decimal('15000'))
        self.assertIsNone(result['strategy_distances']['approved_cycle_km'])

    def test_model_does_not_fabricate_dates_probabilities_or_operating_release(self):
        report = build_report(self.rows, self.manifest, self.controls, 'SIM-I002')
        self.assertFalse(report['engineering_release_allowed'])
        for wheel in report['wheels']:
            self.assertIsNone(wheel['remaining_days'])
            self.assertIsNone(wheel['replacement_date'])
            self.assertIsNone(wheel['confidence_probability'])
            self.assertIsNone(wheel['forecast'])

    def test_xlsx_sample_matches_csv_and_template_import_is_empty(self):
        self.assertTrue(WORKBOOK.is_file(), 'delivered workbook is required for the round-trip test')
        sample, _ = load_measurements(WORKBOOK, 'SIMULATED', sheet='SIM_Example')
        self.assertEqual(sample, self.rows)
        empty, _ = load_measurements(WORKBOOK, 'SIMULATED', sheet='Import')
        self.assertEqual(empty, [])

    def test_xlsx_formula_in_import_cell_rejected_without_using_cached_value(self):
        target = self.out / 'formula.xlsx'
        with ZipFile(WORKBOOK) as source, ZipFile(target, 'w', ZIP_DEFLATED) as output:
            for item in source.infolist():
                payload = source.read(item.filename)
                if item.filename == 'xl/worksheets/sheet1.xml':
                    ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
                    root = ET.fromstring(payload)
                    data = root.find(ns + 'sheetData')
                    row = ET.SubElement(data, ns + 'row', {'r': '502'})
                    cell = ET.SubElement(row, ns + 'c', {'r': 'O502'})
                    ET.SubElement(cell, ns + 'f').text = '770-0.001'
                    ET.SubElement(cell, ns + 'v').text = '770'
                    payload = ET.tostring(root, encoding='utf-8')
                output.writestr(item.filename, payload)
        with self.assertRaisesRegex(ValidationError, 'formulas'):
            read_xlsx(target, 'Import')

    def test_xlsx_external_worksheet_target_rejected(self):
        target = self.out / 'external.xlsx'
        with ZipFile(WORKBOOK) as source, ZipFile(target, 'w', ZIP_DEFLATED) as output:
            for item in source.infolist():
                payload = source.read(item.filename)
                if item.filename == 'xl/_rels/workbook.xml.rels':
                    root = ET.fromstring(payload)
                    for relation in root:
                        if relation.attrib.get('Target', '').endswith('/sheet1.xml'):
                            relation.attrib['Target'] = 'https://example.invalid/data.xml'
                            relation.attrib['TargetMode'] = 'External'
                    payload = ET.tostring(root, encoding='utf-8')
                output.writestr(item.filename, payload)
        # The fixture builder may use an absolute OOXML target; ensure replacement occurred.
        with ZipFile(target) as check:
            if b'example.invalid' not in check.read('xl/_rels/workbook.xml.rels'):
                self.fail('test requires the expected workbook relationship format')
        with self.assertRaisesRegex(ValidationError, 'external worksheet'):
            read_xlsx(target, 'Import')

    def test_sql_has_guard_exact_values_conflict_detection_and_no_legacy_writes(self):
        sql = export_sandbox_sql(self.rows, self.manifest)
        self.assertIn("current_database() <> 'mmmsl_test'", sql)
        self.assertIn("'798.8000'::numeric", sql)
        self.assertIn('Conflicting measurements identifier', sql)
        self.assertIn('IS NOT DISTINCT FROM', sql)
        self.assertNotIn('INSERT INTO public.', sql)
        self.assertNotIn('wear_value', sql)
        self.assertTrue(sql.endswith('COMMIT;\n'))

    def test_sql_quote_and_dollar_tag_source_are_data(self):
        hostile = "O'Brien; $mmmsl_check$ END; DROP TABLE public.vehicles; --"
        row = replace(self.rows[0], source_ref=hostile)
        sql = export_sandbox_sql([row] + self.rows[1:], self.manifest)
        self.assertIn("O''Brien", sql)
        self.assertIn('DO $mmmsl_check_x$', sql)
        self.assertEqual(sql_literal("a\\b'c", 'notes'), "'a\\b''c'::text")

    def test_duplicate_json_keys_rejected(self):
        path = self.out / 'dup.json'
        path.write_text('{"schema_version":"1.0","schema_version":"bad"}', encoding='utf-8')
        with self.assertRaisesRegex(ValidationError, 'duplicate JSON'):
            load_json(path)

    def test_cli_does_not_accept_a_database_url(self):
        run = subprocess.run([sys.executable, '-m', 'mmmsl_wear.cli', '--database-url', 'postgresql://example.invalid/no'],
                             cwd=ROOT, text=True, capture_output=True)
        self.assertNotEqual(run.returncode, 0)


if __name__ == '__main__':
    unittest.main()
