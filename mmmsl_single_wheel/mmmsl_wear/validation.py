"""Reference integrity for file imports; does not contact a database."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from .model import (Measurement, ValidationError, data_kind, decimal_value,
                    expected_positions, identifier, instant, integer, require_text, REASONS)


TABLE_COLUMNS = {
    'formations': ('formation_id', 'train_id', 'expected_car_count', 'side_reference',
                   'effective_from', 'effective_to', 'data_kind', 'source_ref'),
    'cars': ('formation_id', 'car_id', 'car_no', 'axle_count', 'data_kind'),
    'wheelsets': ('wheelset_id', 'data_kind', 'source_ref'),
    'wheels': ('wheel_id', 'data_kind', 'source_ref'),
    'odometer_epochs': ('odometer_epoch_id', 'train_id', 'started_at', 'ended_at', 'data_kind', 'source_ref'),
    'segments': ('segment_id', 'wheel_id', 'wheelset_id', 'formation_id', 'train_id',
                 'car_id', 'axle_no', 'side', 'odometer_epoch_id', 'start_at', 'end_at',
                 'start_mileage_km', 'end_mileage_km', 'start_reason', 'profile_code',
                 'data_kind', 'source_ref'),
    'batches': ('batch_id', 'data_kind', 'source_ref', 'file_sha256'),
    'inspections': ('inspection_id', 'formation_id', 'train_id', 'odometer_epoch_id',
                    'started_at', 'ended_at', 'data_kind', 'source_ref'),
}
PRIMARY_KEYS = {table: (columns[0],) for table, columns in TABLE_COLUMNS.items()}
PRIMARY_KEYS['cars'] = ('formation_id', 'car_id')


def indexed(rows: list[dict[str, Any]], keys: tuple[str, ...], table: str) -> dict:
    result = {}
    for row in rows:
        key = tuple(row[key] for key in keys)
        if key in result:
            raise ValidationError(f'{table}: duplicate primary key {key}')
        result[key] = row
    return result


def window(row: dict[str, Any], start: str, end: str, *, allow_equal: bool = False) -> tuple[datetime, datetime | None]:
    begin = instant(row[start], start)
    finish = instant(row[end], end) if row[end] is not None else None
    if finish is not None and (finish < begin or (finish == begin and not allow_equal)):
        raise ValidationError(f'{start}/{end}: invalid time window')
    return begin, finish


def contains(moment: datetime, begin: datetime, end: datetime | None, *, inclusive_end: bool = False) -> bool:
    return moment >= begin and (end is None or moment < end or (inclusive_end and moment == end))


def overlaps(first: tuple[datetime, datetime | None], second: tuple[datetime, datetime | None]) -> bool:
    a, b = first
    c, d = second
    return (d is None or a < d) and (b is None or c < b)


def validate_manifest(manifest: dict[str, Any], expected_kind: str) -> dict[str, dict]:
    if manifest.get('schema_version') != '1.0':
        raise ValidationError('manifest schema_version must be 1.0')
    if data_kind(manifest.get('data_kind')) != data_kind(expected_kind):
        raise ValidationError('manifest and requested data kinds differ')
    identifier(manifest.get('dataset_id'), 'dataset_id', expected_kind)
    indexes = {}
    for table, columns in TABLE_COLUMNS.items():
        rows = manifest.get(table)
        if not isinstance(rows, list):
            raise ValidationError(f'manifest requires {table} list')
        if len(rows) > 100000:
            raise ValidationError(f'{table}: excessive row count')
        for row in rows:
            if not isinstance(row, dict) or set(row) != set(columns):
                raise ValidationError(f'{table}: missing or unexpected fields')
            if row['data_kind'] != expected_kind:
                raise ValidationError(f'{table}: mixed data kinds')
            for name in columns:
                if name.endswith('_id'):
                    identifier(row[name], name, expected_kind)
            if 'source_ref' in row:
                require_text(row['source_ref'], 'source_ref')
        indexes[table] = indexed(rows, PRIMARY_KEYS[table], table)
    formations = indexes['formations']
    epochs = indexes['odometer_epochs']
    by_train = defaultdict(list)
    for row in manifest['formations']:
        row_count = integer(row['expected_car_count'], 'expected_car_count')
        if type(row['expected_car_count']) is not int or row_count > 1000:
            raise ValidationError('expected_car_count must be a JSON integer <=1000')
        require_text(row['side_reference'], 'side_reference')
        w = window(row, 'effective_from', 'effective_to')
        for other in by_train[row['train_id']]:
            if overlaps(w, other):
                raise ValidationError('overlapping formations for the same train')
        by_train[row['train_id']].append(w)
    car_numbers = set()
    for car in manifest['cars']:
        if (car['formation_id'],) not in formations:
            raise ValidationError('car references an unknown formation')
        for name in ('car_no', 'axle_count'):
            if type(car[name]) is not int or integer(car[name], name) > 1000:
                raise ValidationError(f'{name}: JSON integer <=1000 required')
        key = car['formation_id'], car['car_no']
        if key in car_numbers:
            raise ValidationError('duplicate car position in formation')
        car_numbers.add(key)
    for formation in manifest['formations']:
        positions = expected_positions(manifest, formation['formation_id'])
        if not positions or len(positions) > 100000:
            raise ValidationError('empty or excessive formation roster')
    by_train = defaultdict(list)
    for epoch in manifest['odometer_epochs']:
        w = window(epoch, 'started_at', 'ended_at')
        for other in by_train[epoch['train_id']]:
            if overlaps(w, other):
                raise ValidationError('overlapping odometer epochs')
        by_train[epoch['train_id']].append(w)
    wheel_windows, position_windows, axle_windows, axle_assignments = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    for seg in manifest['segments']:
        if seg['start_reason'] not in REASONS or seg['side'] not in {'L', 'R'}:
            raise ValidationError('invalid segment reason or side')
        require_text(seg['profile_code'], 'profile_code')
        for table, field in [('formations', 'formation_id'), ('wheels', 'wheel_id'),
                             ('wheelsets', 'wheelset_id'), ('odometer_epochs', 'odometer_epoch_id')]:
            if (seg[field],) not in indexes[table]:
                raise ValidationError(f'segment references unknown {field}')
        car = indexes['cars'].get((seg['formation_id'], seg['car_id']))
        if car is None or type(seg['axle_no']) is not int or not 1 <= seg['axle_no'] <= car['axle_count']:
            raise ValidationError('segment car/axle is not in the formation roster')
        form, epoch = formations[(seg['formation_id'],)], epochs[(seg['odometer_epoch_id'],)]
        if seg['train_id'] != form['train_id'] or seg['train_id'] != epoch['train_id']:
            raise ValidationError('segment train/formation/odometer mismatch')
        w = window(seg, 'start_at', 'end_at')
        begin_km = decimal_value(seg['start_mileage_km'], 'start_mileage_km')
        if (seg['end_at'] is None) != (seg['end_mileage_km'] is None):
            raise ValidationError('segment end time and mileage must both be supplied or both null')
        if seg['end_mileage_km'] is not None and decimal_value(seg['end_mileage_km'], 'end_mileage_km') < begin_km:
            raise ValidationError('segment end mileage precedes its start mileage')
        for owner, start, end in [(form, 'effective_from', 'effective_to'), (epoch, 'started_at', 'ended_at')]:
            outer_begin, outer_end = window(owner, start, end)
            if not contains(w[0], outer_begin, outer_end) or (outer_end is not None and (w[1] is None or w[1] > outer_end)):
                raise ValidationError('segment exceeds its formation or odometer validity')
        position = seg['formation_id'], seg['car_id'], seg['axle_no'], seg['side']
        for other in wheel_windows[seg['wheel_id']] + position_windows[position]:
            if overlaps(w, other):
                raise ValidationError('overlapping wheel or position service segments')
        wheel_windows[seg['wheel_id']].append(w)
        position_windows[position].append(w)
        axle = seg['formation_id'], seg['car_id'], seg['axle_no']
        for other_window, other_axle in axle_windows[seg['wheelset_id']]:
            if other_axle != axle and overlaps(w, other_window):
                raise ValidationError('one wheelset cannot occupy different axles at the same time')
        axle_windows[seg['wheelset_id']].append((w, axle))
        for other_window, other_wheelset in axle_assignments[axle]:
            if other_wheelset != seg['wheelset_id'] and overlaps(w, other_window):
                raise ValidationError('left and right wheels at the same axle must reference the same wheelset')
        axle_assignments[axle].append((w, seg['wheelset_id']))
    for batch in manifest['batches']:
        digest = batch['file_sha256']
        if digest is not None and (not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest)):
            raise ValidationError('file_sha256 must be 64 lowercase hex characters or null')
    for inspection in manifest['inspections']:
        form = formations.get((inspection['formation_id'],))
        epoch = epochs.get((inspection['odometer_epoch_id'],))
        if form is None or epoch is None or inspection['train_id'] != form['train_id'] or inspection['train_id'] != epoch['train_id']:
            raise ValidationError('inspection formation/epoch/train mismatch')
        w = window(inspection, 'started_at', 'ended_at', allow_equal=True)
        if w[1] is None:
            raise ValidationError('inspection must have a declared end time')
        for owner, start, end in [(form, 'effective_from', 'effective_to'), (epoch, 'started_at', 'ended_at')]:
            a, b = window(owner, start, end)
            # A zero-duration inspection exactly at the parent end may hold
            # the old segment's PRE_REPROFILE point. Other phases still fail
            # the measurement-level half-open segment check.
            if not contains(w[0], a, b, inclusive_end=True) or (b is not None and w[1] > b):
                raise ValidationError('inspection exceeds formation/epoch validity')
    return indexes


def validate_dataset(records: list[Measurement], manifest: dict[str, Any], expected_kind: str) -> dict[str, Any]:
    indexes = validate_manifest(manifest, expected_kind)
    by_id, by_instant, by_position, by_wheel = {}, {}, {}, {}
    by_segment = defaultdict(list)
    for row in records:
        if row.data_kind != expected_kind:
            raise ValidationError('measurements contain a different data kind')
        if row.record_id in by_id:
            raise ValidationError('duplicate record_id: deduplicate exact repeats before dataset validation')
        by_id[row.record_id] = row
        seg = indexes['segments'].get((row.segment_id,))
        inspection = indexes['inspections'].get((row.inspection_id,))
        batch = indexes['batches'].get((row.batch_id,))
        if seg is None or inspection is None or batch is None:
            raise ValidationError('measurement references an unknown segment, inspection, or batch')
        for name in ('wheel_id', 'wheelset_id', 'formation_id', 'train_id', 'car_id', 'axle_no',
                     'side', 'odometer_epoch_id', 'profile_code', 'data_kind'):
            if getattr(row, name) != seg[name]:
                raise ValidationError(f'measurement {row.record_id}: {name} differs from registered service segment')
        for name in ('formation_id', 'train_id', 'odometer_epoch_id', 'data_kind'):
            if getattr(row, name) != inspection[name]:
                raise ValidationError(f'measurement {row.record_id}: {name} differs from inspection')
        if batch['data_kind'] != row.data_kind:
            raise ValidationError('measurement and batch data kinds differ')
        begin, end = window(seg, 'start_at', 'end_at')
        pre = row.measurement_phase == 'PRE_REPROFILE'
        if not contains(row.measured_at, begin, end, inclusive_end=pre):
            raise ValidationError('measurement time outside its service segment')
        if pre and end is None:
            raise ValidationError('PRE_REPROFILE requires a closed service segment with event evidence')
        start_km = decimal_value(seg['start_mileage_km'], 'start_mileage_km')
        if row.cumulative_mileage_km < start_km or (seg['end_mileage_km'] is not None and row.cumulative_mileage_km > decimal_value(seg['end_mileage_km'], 'end_mileage_km')):
            raise ValidationError('measurement mileage outside registered service segment')
        if row.measurement_phase == 'BASELINE' and (row.measured_at != begin or row.cumulative_mileage_km != start_km):
            raise ValidationError('BASELINE must match the service segment start time and mileage')
        i_begin, i_end = window(inspection, 'started_at', 'ended_at', allow_equal=True)
        if not contains(row.measured_at, i_begin, i_end, inclusive_end=True):
            raise ValidationError('measurement outside inspection window')
        for key, registry, label in [
            ((row.segment_id, row.measured_at), by_instant, 'segment/timestamp'),
            ((row.inspection_id, *row.position), by_position, 'inspection/position'),
            ((row.inspection_id, row.wheel_id), by_wheel, 'inspection/wheel'),
        ]:
            if key in registry:
                raise ValidationError(f'duplicate {label}')
            registry[key] = row.record_id
        by_segment[row.segment_id].append(row)
    for rows in by_segment.values():
        ordered = sorted(rows, key=lambda item: item.measured_at)
        if sum(row.measurement_phase == 'BASELINE' for row in ordered) > 1:
            raise ValidationError('multiple baseline records in a service segment')
        if any(row.measurement_phase == 'PRE_REPROFILE' for row in ordered[:-1]):
            raise ValidationError('measurement after a PRE_REPROFILE point requires a new service segment')
    return {'valid': True, 'data_kind': expected_kind, 'measurement_count': len(records),
            'formation_count': len(indexes['formations']), 'segment_count': len(indexes['segments']),
            'preserves_raw_decimals': True, 'production_connection': False}
