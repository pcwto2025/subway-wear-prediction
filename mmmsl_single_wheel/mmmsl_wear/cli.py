"""File-only CLI. There is intentionally no DSN, HTTP client, or DB connector."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .backtest import evaluate_backtest
from .importer import export_sandbox_sql, load_json, load_measurements
from .model import (Controls, ValidationError, analyze_wheel_history, decimal_value,
                    evaluate_snapshot, evaluate_strategy_distances, json_safe, segment_histories)
from .validation import validate_dataset


def build_report(records, manifest, controls, inspection_id, horizon_km=None):
    snapshot = evaluate_snapshot(records, manifest, inspection_id, controls)
    selected = [row for row in records if row.inspection_id == inspection_id]
    groups = segment_histories(records)
    histories = []
    for latest in sorted(selected, key=lambda row: (row.car_id, row.axle_no, row.side)):
        history = [row for row in groups[latest.segment_id] if row.measured_at <= latest.measured_at]
        histories.append(analyze_wheel_history(history, controls, horizon_km=horizon_km))
    return {
        'software_version': __version__, 'data_kind': manifest['data_kind'],
        'dataset_id': manifest['dataset_id'], 'inspection_id': inspection_id,
        'result_scope': 'SIMULATED_ALGORITHM_CHECK' if manifest['data_kind'] == 'SIMULATED' else 'OBSERVED_DATA_ANALYSIS_REQUIRES_ENGINEERING_REVIEW',
        'parameter_profile_id': controls.profile_id, 'parameter_status': controls.parameter_status,
        'parameter_source': controls.source_ref, 'horizon_km_requested': horizon_km,
        'production_database_connected': False, 'remote_repository_modified': False,
        'engineering_release_allowed': False, 'snapshot': snapshot,
        'strategy_distances': evaluate_strategy_distances(records, manifest, inspection_id, controls),
        'wheels': histories,
        'limitations': [
            'Synthetic success validates implementation, not real fleet performance or the chosen engineering limits.',
            'Last consecutive interval only; two points are not an independently validated wear model.',
            'No fabricated confidence probability, calendar replacement date, default machining cut or approved maintenance cycle.',
            'Threshold comparisons use original decimals; equality means zero margin at the stated boundary.',
        ],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='MMMSL offline measurement validation and simulated forecasting')
    parser.add_argument('command', choices=('validate', 'analyze', 'backtest', 'export-sql'))
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--kind', required=True, choices=('SIMULATED', 'OBSERVED'))
    parser.add_argument('--sheet', default='Import', help='Import by default; use SIM_Example explicitly for the demonstration sheet')
    parser.add_argument('--controls', type=Path, default=Path(__file__).resolve().parents[1] / 'config/control_profile.json')
    parser.add_argument('--inspection', help='Required for analyze; prevents silently choosing a different snapshot')
    parser.add_argument('--horizon-km', help='Explicit illustrative forecast distance; no default cycle')
    parser.add_argument('--output', type=Path, help='Optional output file; default writes stdout')
    args = parser.parse_args(argv)
    try:
        manifest = load_json(args.manifest)
        records, receipt = load_measurements(args.input, args.kind, sheet=args.sheet)
        validation = validate_dataset(records, manifest, args.kind)
        if args.command == 'validate':
            result = {'validation': validation, 'import_receipt': receipt}
        elif args.command == 'backtest':
            if args.horizon_km is not None or args.inspection is not None:
                raise ValidationError('backtest evaluates consecutive inspections at their recorded mileage')
            controls = Controls.from_dict(load_json(args.controls))
            result = evaluate_backtest(records, manifest, controls)
            result['import_receipt'] = receipt
        elif args.command == 'export-sql':
            result = export_sandbox_sql(records, manifest)
        else:
            if not args.inspection:
                raise ValidationError('--inspection is required for analysis')
            controls = Controls.from_dict(load_json(args.controls))
            horizon = decimal_value(args.horizon_km, 'horizon_km') if args.horizon_km is not None else None
            result = build_report(records, manifest, controls, args.inspection, horizon)
            result['import_receipt'] = receipt
        text = result if isinstance(result, str) else json.dumps(json_safe(result), ensure_ascii=False, indent=2) + '\n'
        if args.output:
            inputs = {args.input.resolve(), args.manifest.resolve(), args.controls.resolve()}
            if args.output.resolve() in inputs:
                raise ValidationError('output cannot overwrite an input, manifest or control file')
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text, encoding='utf-8')
            print(json.dumps({'saved': str(args.output), 'kind': args.kind, 'command': args.command}))
        else:
            print(text, end='')
        return 0
    except (ValidationError, OSError) as exc:
        print(json.dumps({'status': 'REJECTED', 'error': str(exc), 'database_connected': False}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
