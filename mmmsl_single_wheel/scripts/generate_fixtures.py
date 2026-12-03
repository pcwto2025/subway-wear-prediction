"""Generate deterministic SYNTHETIC data only; no network or database access."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADERS = [
    'record_id', 'batch_id', 'inspection_id', 'formation_id', 'train_id',
    'car_id', 'axle_no', 'side', 'wheelset_id', 'wheel_id', 'segment_id',
    'odometer_epoch_id', 'measured_at', 'cumulative_mileage_km', 'diameter_mm',
    'flange_thickness_mm', 'measurement_phase', 'data_kind', 'quality_status',
    'profile_code', 'source_ref', 'inspector', 'notes',
]


def main() -> None:
    out = ROOT / 'fixtures'
    out.mkdir(parents=True, exist_ok=True)
    kind = 'SIMULATED'
    source = 'SIM-GENERATOR-v1; synthetic values, no actual MMMSL measurement'
    start = '2026-10-01T09:00:00+03:00'
    second = '2026-11-01T09:00:00+03:00'
    manifest = {
        'schema_version': '1.0', 'dataset_id': 'SIM-MMMSL-001',
        'data_kind': kind,
        'description': 'Synthetic 12-car x 4-axle x 2-side fixture; not a verified fleet roster.',
        'formations': [{
            'formation_id': 'SIM-F01', 'train_id': 'SIM-TR01',
            'expected_car_count': 12,
            'side_reference': 'SIM convention: L/R viewed from fixed car B end toward A end; never change with travel direction.',
            'effective_from': '2026-09-01T00:00:00+03:00', 'effective_to': None,
            'data_kind': kind, 'source_ref': source,
        }],
        'cars': [], 'wheelsets': [], 'wheels': [], 'segments': [],
        'odometer_epochs': [{
            'odometer_epoch_id': 'SIM-ODO01', 'train_id': 'SIM-TR01',
            'started_at': '2026-09-01T00:00:00+03:00', 'ended_at': None,
            'data_kind': kind, 'source_ref': source,
        }],
        'batches': [], 'inspections': [],
    }
    for car_no in range(1, 13):
        car_id = f'SIM-C{car_no:02d}'
        manifest['cars'].append({
            'formation_id': 'SIM-F01', 'car_id': car_id, 'car_no': car_no,
            'axle_count': 4, 'data_kind': kind,
        })
        for axle in range(1, 5):
            wheelset = f'SIM-WS-C{car_no:02d}-A{axle}'
            manifest['wheelsets'].append({
                'wheelset_id': wheelset, 'data_kind': kind, 'source_ref': source,
            })
            for side in ('L', 'R'):
                wheel = f'SIM-W-C{car_no:02d}-A{axle}-{side}'
                manifest['wheels'].append({
                    'wheel_id': wheel, 'data_kind': kind, 'source_ref': source,
                })
                manifest['segments'].append({
                    'segment_id': f'SIM-SEG-C{car_no:02d}-A{axle}-{side}-01',
                    'wheel_id': wheel, 'wheelset_id': wheelset,
                    'formation_id': 'SIM-F01', 'train_id': 'SIM-TR01',
                    'car_id': car_id, 'axle_no': axle, 'side': side,
                    'odometer_epoch_id': 'SIM-ODO01',
                    'start_at': start, 'end_at': None,
                    'start_mileage_km': '200000', 'end_mileage_km': None,
                    'start_reason': 'INSTALLATION', 'profile_code': 'SIM-UIC60',
                    'data_kind': kind, 'source_ref': source,
                })
    rows = []
    for index, measured_at, mileage, diameter, flange in [
        (1, start, '200000', '800.0000', '30.5000'),
        (2, second, '210000', '798.8000', '29.5000'),
    ]:
        inspection = f'SIM-I{index:03d}'
        batch = f'SIM-B{index:03d}'
        manifest['batches'].append({
            'batch_id': batch, 'data_kind': kind, 'source_ref': source, 'file_sha256': None,
        })
        manifest['inspections'].append({
            'inspection_id': inspection, 'formation_id': 'SIM-F01',
            'train_id': 'SIM-TR01', 'odometer_epoch_id': 'SIM-ODO01',
            'started_at': measured_at, 'ended_at': measured_at,
            'data_kind': kind, 'source_ref': source,
        })
        for seg in manifest['segments']:
            row = {key: seg[key] for key in (
                'formation_id', 'train_id', 'car_id', 'axle_no', 'side',
                'wheelset_id', 'wheel_id', 'segment_id', 'odometer_epoch_id',
                'data_kind', 'profile_code',
            )}
            row.update({
                'record_id': f"SIM-REC-{index:03d}-{seg['car_id'][4:]}-A{seg['axle_no']}-{seg['side']}",
                'batch_id': batch, 'inspection_id': inspection,
                'measured_at': measured_at, 'cumulative_mileage_km': mileage,
                'diameter_mm': diameter, 'flange_thickness_mm': flange,
                'measurement_phase': 'BASELINE' if index == 1 else 'IN_SERVICE',
                'quality_status': 'ACCEPTED', 'source_ref': source,
                'inspector': 'SIM-INSPECTOR',
                'notes': 'SIMULATED ONLY; not actual measurements or an engineering release.',
            })
            rows.append(row)
    csv_path = out / 'simulated_measurements.csv'
    with csv_path.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADERS)
        writer.writeheader()
        writer.writerows(rows)
    digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    for batch in manifest['batches']:
        batch['file_sha256'] = digest
    (out / 'simulation_manifest.json').write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (out / 'empty_import.csv').write_text(','.join(HEADERS) + '\n', encoding='utf-8-sig')
    print(json.dumps({'synthetic_rows': len(rows), 'wheel_count': 96, 'right_wheels': 48,
                      'csv_sha256': digest, 'output': str(out)}, indent=2))


if __name__ == '__main__':
    main()
