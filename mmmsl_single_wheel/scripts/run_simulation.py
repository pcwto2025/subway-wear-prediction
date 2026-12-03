"""Reproduce offline tests and deterministic simulation outputs with Python 3.10+."""
from __future__ import annotations

import io
import json
import platform
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mmmsl_wear.cli import build_report
from mmmsl_wear.importer import export_sandbox_sql, load_json, load_measurements
from mmmsl_wear.model import Controls, json_safe, reprofile_scenario
from mmmsl_wear.validation import validate_dataset


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(json_safe(value), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main() -> int:
    reports = ROOT / 'reports'
    reports.mkdir(exist_ok=True)
    manifest = load_json(ROOT / 'fixtures/simulation_manifest.json')
    controls = Controls.from_dict(load_json(ROOT / 'config/control_profile.json'))
    records, receipt = load_measurements(ROOT / 'fixtures/simulated_measurements.csv', 'SIMULATED')
    validated = validate_dataset(records, manifest, 'SIMULATED')
    report = build_report(records, manifest, controls, 'SIM-I002', Decimal('16000'))
    report['import_receipt'] = receipt
    write_json(reports / 'simulation_results.json', report)
    write_json(reports / 'csv_import_validation.json', {'validation': validated, 'import_receipt': receipt})
    template = ROOT / 'templates/MMMSL_Single_Wheel_Import_Template.xlsx'
    xlsx_rows, xlsx_receipt = load_measurements(template, 'SIMULATED', sheet='SIM_Example')
    write_json(reports / 'xlsx_import_validation.json', {
        'validation': validate_dataset(xlsx_rows, manifest, 'SIMULATED'),
        'import_receipt': xlsx_receipt, 'exactly_matches_csv_measurements': xlsx_rows == records,
        'batch_file_sha256_meaning': 'Declared original source hash; separate from this imported XLSX file hash.',
    })
    (ROOT / 'fixtures/import_simulated.sql').write_text(export_sandbox_sql(records, manifest), encoding='utf-8')
    scenarios = [
        reprofile_scenario('794.9', '9', '30', controls, data_kind='SIMULATED',
                           assumption_source='SIM-A: explicit hypothetical DIAMETER loss and separately assumed flange; not an S1 prescription.'),
        reprofile_scenario('794.9', '27', '30', controls, data_kind='SIMULATED',
                           assumption_source='SIM-B: explicit hypothetical DIAMETER loss; not an S2 prescription.'),
        reprofile_scenario('778.9999', '9', '30', controls, data_kind='SIMULATED',
                           assumption_source='SIM-C: precision boundary regression, never round 769.9999 to 770.'),
        reprofile_scenario('797', '27', '30', controls, data_kind='SIMULATED',
                           assumption_source='SIM-D: equality boundary regression, zero diameter reserve.'),
        reprofile_scenario('794.9', '9', None, controls, data_kind='SIMULATED',
                           assumption_source='SIM-E: missing post-turn flange cannot be inferred from diameter loss.'),
    ]
    write_json(reports / 'reprofile_scenarios.json', scenarios)
    buffer = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern='test_*.py')
    test_result = unittest.TextTestRunner(stream=buffer, verbosity=2).run(suite)
    (reports / 'python_tests.log').write_text(buffer.getvalue(), encoding='utf-8')
    summary = {
        'status': 'PASS' if test_result.wasSuccessful() else 'FAIL',
        'python_version': platform.python_version(), 'tests_run': test_result.testsRun,
        'failures': len(test_result.failures), 'errors': len(test_result.errors),
        'skipped': len(test_result.skipped),
        'excel_formula_assertions': len(load_json(ROOT / 'templates/excel_validation.json')['assertions']),
        'excel_formula_engine': '@oai/artifact-tool',
        'native_microsoft_excel_execution_verified': False,
        'postgresql_execution_verified': False,
        'postgresql_reason': 'This offline runner does not execute PostgreSQL; consult results/postgres_execution.json from the separate isolated harness.',
        'data_scope': 'SIMULATED ONLY',
        'engineering_conclusion': 'No actual MMMSL wear rates, remaining service life or S1/S2 maintenance cycle established.',
        'remote_repository_modified': False, 'production_database_connected': False,
    }
    write_json(reports / 'verification_summary.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if test_result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
