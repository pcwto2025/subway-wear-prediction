"""Exact-decimal geometry checks. No databases, network, or operating approvals.

The algorithm is a transparent last-consecutive-interval baseline, not a
calibrated statistical model. A service segment terminates at reprofiling,
replacement, relocation, profile changes or an odometer reset.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
from functools import wraps
from typing import Any, Iterable
import re


HEADERS = (
    'record_id', 'batch_id', 'inspection_id', 'formation_id', 'train_id',
    'car_id', 'axle_no', 'side', 'wheelset_id', 'wheel_id', 'segment_id',
    'odometer_epoch_id', 'measured_at', 'cumulative_mileage_km', 'diameter_mm',
    'flange_thickness_mm', 'measurement_phase', 'data_kind', 'quality_status',
    'profile_code', 'source_ref', 'inspector', 'notes',
)
KINDS = {'SIMULATED', 'OBSERVED'}
PHASES = {'BASELINE', 'IN_SERVICE', 'PRE_REPROFILE'}
QUALITY = {'ACCEPTED', 'QUARANTINED'}
REASONS = {'INSTALLATION', 'REPROFILE', 'REPLACEMENT', 'RELOCATION',
           'ODOMETER_RESET', 'PROFILE_CHANGE'}
IDS = ('record_id', 'batch_id', 'inspection_id', 'formation_id', 'train_id',
       'car_id', 'wheelset_id', 'wheel_id', 'segment_id', 'odometer_epoch_id')
ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}$')
NUMBER_RE = re.compile(r'^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$')
DECIMAL_FIELDS = ('cumulative_mileage_km', 'diameter_mm', 'flange_thickness_mm')


class ValidationError(ValueError):
    """Input cannot support an unambiguous measurement or calculation."""


def exact_math(function):
    """Isolate arithmetic from caller Decimal settings; retain all input digits."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        with localcontext() as context:
            context.prec = 80
            return function(*args, **kwargs)
    return wrapped


def decimal_value(value: Any, name: str, *, positive: bool = False) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValidationError(f'{name}: a finite decimal value is required')
    text = (format(value, 'f') if isinstance(value, Decimal) else str(value)).strip()
    if len(text) > 80 or not NUMBER_RE.fullmatch(text):
        raise ValidationError(f'{name}: use a plain finite decimal, without separators or units')
    try:
        parsed = Decimal(text)
    except InvalidOperation as exc:
        raise ValidationError(f'{name}: invalid decimal') from exc
    if not parsed.is_finite() or parsed < 0 or (positive and parsed <= 0):
        raise ValidationError(f'{name}: must be {"positive" if positive else "non-negative"} and finite')
    # Precision is retained; the bound is a storage/abuse limit, not an engineering threshold.
    if len(parsed.as_tuple().digits) > 40 or abs(parsed.as_tuple().exponent) > 20:
        raise ValidationError(f'{name}: exceeds supported 40 digits / 20 decimal places')
    return parsed


def instant(value: Any, name: str = 'timestamp') -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f'{name}: ISO 8601 text with a timezone is required')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError as exc:
        raise ValidationError(f'{name}: invalid ISO 8601 timestamp') from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValidationError(f'{name}: a timezone offset is mandatory')
    return parsed.astimezone(timezone.utc)


def identifier(value: Any, name: str, kind: str) -> str:
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        raise ValidationError(f'{name}: invalid identifier')
    if kind == 'SIMULATED' and not value.startswith('SIM-'):
        raise ValidationError(f'{name}: simulated identifiers must start with SIM-')
    if kind == 'OBSERVED' and value.startswith('SIM-'):
        raise ValidationError(f'{name}: observed records cannot reuse a SIM- identifier')
    return value


def integer(value: Any, name: str) -> int:
    if isinstance(value, bool) or not re.fullmatch(r'[1-9]\d*', str(value)):
        raise ValidationError(f'{name}: positive integer required')
    return int(value)


def data_kind(value: Any) -> str:
    if value not in KINDS:
        raise ValidationError('data_kind must be SIMULATED or OBSERVED')
    return str(value)


def require_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f'{name}: a nonempty source or reference is mandatory')
    if '\x00' in value or len(value) > 8000:
        raise ValidationError(f'{name}: invalid or excessive text')
    return value


@dataclass(frozen=True)
class Measurement:
    record_id: str
    batch_id: str
    inspection_id: str
    formation_id: str
    train_id: str
    car_id: str
    axle_no: int
    side: str
    wheelset_id: str
    wheel_id: str
    segment_id: str
    odometer_epoch_id: str
    measured_at: datetime
    cumulative_mileage_km: Decimal
    diameter_mm: Decimal
    flange_thickness_mm: Decimal
    measurement_phase: str
    data_kind: str
    quality_status: str
    profile_code: str
    source_ref: str
    inspector: str = ''
    notes: str = ''

    def __post_init__(self) -> None:
        kind = data_kind(self.data_kind)
        for name in IDS:
            identifier(getattr(self, name), name, kind)
        if type(self.axle_no) is not int or self.axle_no < 1:
            raise ValidationError('axle_no: a positive integer is required')
        if self.side not in {'L', 'R'} or self.measurement_phase not in PHASES or self.quality_status not in QUALITY:
            raise ValidationError('invalid side, phase, or quality status')
        if not isinstance(self.measured_at, datetime) or self.measured_at.tzinfo is None or self.measured_at.utcoffset() is None:
            raise ValidationError('measured_at must be an aware datetime')
        for name in DECIMAL_FIELDS:
            value = getattr(self, name)
            if not isinstance(value, Decimal):
                raise ValidationError(f'{name}: Decimal required; binary float values are forbidden')
            decimal_value(value, name, positive=name != 'cumulative_mileage_km')
        require_text(self.profile_code, 'profile_code')
        require_text(self.source_ref, 'source_ref')

    @property
    def position(self) -> tuple[str, int, str]:
        return self.car_id, self.axle_no, self.side

    @classmethod
    def from_row(cls, row: dict[str, Any], expected_kind: str) -> 'Measurement':
        if set(row) != set(HEADERS):
            missing, extra = set(HEADERS) - set(row), set(row) - set(HEADERS)
            raise ValidationError(f'header mismatch; missing={sorted(missing)}, unexpected={sorted(extra)}')
        values = dict(row)
        kind = data_kind(values['data_kind'])
        if kind != expected_kind:
            raise ValidationError(f'dataset is {expected_kind}; row is {kind}; mixing is forbidden')
        for name in IDS:
            values[name] = identifier(values[name], name, kind)
        values['axle_no'] = integer(values['axle_no'], 'axle_no')
        if values['side'] not in {'L', 'R'}:
            raise ValidationError('side: L or R is mandatory; direction-of-travel is not a side reference')
        if values['measurement_phase'] not in PHASES:
            raise ValidationError('measurement_phase is invalid')
        if values['quality_status'] not in QUALITY:
            raise ValidationError('quality_status is invalid')
        values['measured_at'] = instant(values['measured_at'], 'measured_at')
        for name in DECIMAL_FIELDS:
            values[name] = decimal_value(values[name], name, positive=name != 'cumulative_mileage_km')
        for name in ('profile_code', 'source_ref'):
            values[name] = require_text(values[name], name)
        for name in ('inspector', 'notes'):
            values[name] = '' if values[name] is None else str(values[name])
            if '\x00' in values[name] or len(values[name]) > 8000:
                raise ValidationError(f'{name}: invalid text')
        return cls(**values)


@dataclass(frozen=True)
class Controls:
    profile_id: str
    parameter_status: str
    simulation_only: bool
    diameter_min_mm: Decimal
    flange_min_mm: Decimal
    s1_control_mm: Decimal
    s2_right_mean_mm: Decimal
    max_snapshot_span_hours: Decimal
    max_snapshot_mileage_spread_km: Decimal
    max_forecast_horizon_km: Decimal | None
    source_ref: str

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> 'Controls':
        names = cls.__dataclass_fields__
        if any(name not in raw for name in names):
            raise ValidationError('control profile is incomplete; do not invent required limits')
        values = {name: raw[name] for name in names}
        for name in ('diameter_min_mm', 'flange_min_mm', 's1_control_mm', 's2_right_mean_mm'):
            values[name] = decimal_value(values[name], name, positive=True)
        for name in ('max_snapshot_span_hours', 'max_snapshot_mileage_spread_km'):
            values[name] = decimal_value(values[name], name)
        if values['max_forecast_horizon_km'] is not None:
            values['max_forecast_horizon_km'] = decimal_value(values['max_forecast_horizon_km'], 'max_forecast_horizon_km', positive=True)
        if values['parameter_status'] not in {'UNVERIFIED', 'APPROVED'}:
            raise ValidationError('unknown parameter approval status')
        if type(values['simulation_only']) is not bool:
            raise ValidationError('simulation_only must be a Boolean')
        for name in ('profile_id', 'source_ref'):
            require_text(values[name], name)
        if not values['flange_min_mm'] < values['s1_control_mm'] < values['s2_right_mean_mm']:
            raise ValidationError('control order must be flange minimum < S1 < S2')
        return cls(**values)


def bound_status(value: Decimal, bound: Decimal) -> str:
    return 'BELOW_LIMIT' if value < bound else ('AT_LIMIT' if value == bound else 'ABOVE_LIMIT')


def guard_analysis(kind: str, controls: Controls) -> None:
    data_kind(kind)
    if kind == 'OBSERVED' and (controls.simulation_only or controls.parameter_status != 'APPROVED'):
        raise ValidationError('OBSERVED strategy/forecast analysis requires an approved non-simulation control profile; default MMMSL parameters are unverified')


@exact_math
def geometry_status(record: Measurement, controls: Controls) -> dict[str, Any]:
    guard_analysis(record.data_kind, controls)
    thickness = record.flange_thickness_mm
    s1 = 'BELOW_CONTROL' if thickness < controls.s1_control_mm else (
        'AT_CONTROL' if thickness == controls.s1_control_mm else 'ABOVE_CONTROL')
    return {
        'diameter_status': bound_status(record.diameter_mm, controls.diameter_min_mm),
        'flange_status': bound_status(thickness, controls.flange_min_mm),
        's1_status': s1,
        'diameter_margin_mm': record.diameter_mm - controls.diameter_min_mm,
        'flange_margin_mm': thickness - controls.flange_min_mm,
        's1_margin_mm': thickness - controls.s1_control_mm,
        'engineering_release_allowed': False,
    }


@exact_math
def interval_rate(before: Measurement, after: Measurement) -> dict[str, Any]:
    context = ('segment_id', 'wheel_id', 'wheelset_id', 'formation_id', 'train_id',
               'car_id', 'axle_no', 'side', 'odometer_epoch_id', 'profile_code', 'data_kind')
    problems = []
    if any(getattr(before, name) != getattr(after, name) for name in context):
        problems.append('CONTEXT_OR_SERVICE_SEGMENT_CHANGED')
    if before.quality_status != 'ACCEPTED' or after.quality_status != 'ACCEPTED':
        problems.append('QUARANTINED_ENDPOINT')
    if after.measured_at <= before.measured_at:
        problems.append('NON_INCREASING_TIME')
    delta_km = after.cumulative_mileage_km - before.cumulative_mileage_km
    if delta_km <= 0:
        problems.append('NON_POSITIVE_MILEAGE_INTERVAL')
    if before.measurement_phase == 'PRE_REPROFILE' or after.measurement_phase == 'BASELINE':
        problems.append('SERVICE_BOUNDARY')
    diameter_loss = before.diameter_mm - after.diameter_mm
    flange_loss = before.flange_thickness_mm - after.flange_thickness_mm
    if diameter_loss < 0 or flange_loss < 0:
        problems.append('NEGATIVE_WEAR_REVIEW_MEASUREMENT_OR_EVENT')
    with localcontext() as ctx:
        ctx.prec = 80
        d_rate = diameter_loss * Decimal(10000) / delta_km if not problems else None
        f_rate = flange_loss * Decimal(10000) / delta_km if not problems else None
    return {
        'before_record_id': before.record_id, 'after_record_id': after.record_id,
        'segment_id': after.segment_id, 'delta_mileage_km': delta_km,
        'diameter_loss_mm': diameter_loss, 'flange_loss_mm': flange_loss,
        'diameter_rate_mm_per_10000km': d_rate,
        'flange_rate_mm_per_10000km': f_rate,
        'status': 'INVALID_INTERVAL' if problems else ('ZERO_RATE_REVIEW' if d_rate == 0 or f_rate == 0 else 'VALID_INTERVAL'),
        'issues': problems, 'data_kind': after.data_kind,
    }


@exact_math
def distance_to_boundary(value: Decimal, limit: Decimal, rate: Decimal | None) -> Decimal | None:
    """Distance to equality, not an approved travel allowance or next exam interval."""
    if value <= limit:
        return Decimal(0)
    if rate is None or rate <= 0:
        return None  # Never convert zero/negative rate into infinite service life.
    with localcontext() as ctx:
        ctx.prec = 80
        return (value - limit) / rate * Decimal(10000)


def segment_histories(records: Iterable[Measurement]) -> dict[str, list[Measurement]]:
    groups: dict[str, list[Measurement]] = defaultdict(list)
    for record in records:
        groups[record.segment_id].append(record)
    for group in groups.values():
        group.sort(key=lambda item: (item.measured_at, item.record_id))
    return dict(groups)


@exact_math
def analyze_wheel_history(records: list[Measurement], controls: Controls,
                          *, horizon_km: Decimal | None = None) -> dict[str, Any]:
    if not records:
        raise ValidationError('no wheel records')
    ordered = sorted(records, key=lambda row: (row.measured_at, row.record_id))
    if len({row.segment_id for row in ordered}) != 1:
        raise ValidationError('wheel history must contain exactly one service segment')
    context = ('wheel_id', 'wheelset_id', 'formation_id', 'train_id', 'car_id',
               'axle_no', 'side', 'odometer_epoch_id', 'profile_code', 'data_kind')
    if len({tuple(getattr(row, name) for name in context) for row in ordered}) != 1:
        raise ValidationError('wheel identity, mounting, profile and odometer must be constant throughout a service segment')
    latest = ordered[-1]
    guard_analysis(latest.data_kind, controls)
    intervals = [interval_rate(a, b) for a, b in zip(ordered, ordered[1:])]
    rate = intervals[-1] if intervals else None
    d_rate = rate['diameter_rate_mm_per_10000km'] if rate else None
    f_rate = rate['flange_rate_mm_per_10000km'] if rate else None
    result = {
        'wheel_id': latest.wheel_id, 'segment_id': latest.segment_id,
        'last_record_id': latest.record_id, 'data_kind': latest.data_kind,
        'point_count': len(ordered), 'last_measured_at': latest.measured_at,
        'diameter_mm': latest.diameter_mm, 'flange_thickness_mm': latest.flange_thickness_mm,
        **geometry_status(latest, controls),
        'rate_status': rate['status'] if rate else 'INSUFFICIENT_POINTS',
        'diameter_rate_mm_per_10000km': d_rate,
        'flange_rate_mm_per_10000km': f_rate,
        'km_to_diameter_boundary': distance_to_boundary(latest.diameter_mm, controls.diameter_min_mm, d_rate),
        'km_to_flange_boundary': distance_to_boundary(latest.flange_thickness_mm, controls.flange_min_mm, f_rate),
        'km_to_s1_boundary': distance_to_boundary(latest.flange_thickness_mm, controls.s1_control_mm, f_rate),
        'method': 'LAST_CONSECUTIVE_INTERVAL_LINEAR_BASELINE',
        'confidence_probability': None, 'remaining_days': None, 'replacement_date': None,
        'intervals': intervals, 'forecast': None,
        'parameter_status': controls.parameter_status,
        'engineering_release_allowed': False,
    }
    if horizon_km is not None:
        horizon = decimal_value(horizon_km, 'horizon_km')
        if controls.max_forecast_horizon_km is not None and horizon > controls.max_forecast_horizon_km:
            result['forecast'] = {'status': 'BEYOND_CONFIGURED_HORIZON', 'horizon_km': horizon}
        elif rate is None or rate['status'] != 'VALID_INTERVAL' or latest.quality_status != 'ACCEPTED':
            result['forecast'] = {'status': 'NOT_ESTIMABLE', 'horizon_km': horizon}
        else:
            with localcontext() as ctx:
                ctx.prec = 80
                d = latest.diameter_mm - d_rate * horizon / Decimal(10000)
                f = latest.flange_thickness_mm - f_rate * horizon / Decimal(10000)
            result['forecast'] = {
                'status': 'ILLUSTRATIVE_LINEAR_EXTRAPOLATION', 'horizon_km': horizon,
                'diameter_mm': d, 'flange_thickness_mm': f,
                'diameter_status': bound_status(d, controls.diameter_min_mm),
                'flange_status': bound_status(f, controls.flange_min_mm),
                'validated_for_future_operations': False,
            }
    return result


def expected_positions(manifest: dict[str, Any], formation_id: str) -> set[tuple[str, int, str]]:
    formations = {row['formation_id']: row for row in manifest['formations']}
    if formation_id not in formations:
        raise ValidationError('unknown formation')
    cars = [row for row in manifest['cars'] if row['formation_id'] == formation_id]
    expected_count = formations[formation_id]['expected_car_count']
    if len(cars) != expected_count or {row['car_no'] for row in cars} != set(range(1, expected_count + 1)):
        raise ValidationError('formation roster incomplete: all declared car numbers are required')
    return {(car['car_id'], axle, side)
            for car in cars for axle in range(1, car['axle_count'] + 1) for side in ('L', 'R')}


@exact_math
def evaluate_snapshot(records: list[Measurement], manifest: dict[str, Any],
                      inspection_id: str, controls: Controls) -> dict[str, Any]:
    # Public entry points validate roster, identity, lineage and event boundaries.
    from .validation import validate_dataset
    validate_dataset(records, manifest, manifest.get('data_kind'))
    guard_analysis(manifest['data_kind'], controls)
    inspections = {row['inspection_id']: row for row in manifest['inspections']}
    if inspection_id not in inspections:
        raise ValidationError('inspection must be registered in the manifest')
    inspection = inspections[inspection_id]
    rows = [row for row in records if row.inspection_id == inspection_id]
    expected = expected_positions(manifest, inspection['formation_id'])
    if len({row.position for row in rows}) != len(rows):
        raise ValidationError('duplicate wheel position in inspection')
    if any(row.formation_id != inspection['formation_id'] or row.train_id != inspection['train_id']
           or row.odometer_epoch_id != inspection['odometer_epoch_id']
           or row.data_kind != inspection['data_kind'] for row in rows):
        raise ValidationError('inspection context mismatch')
    accepted = [row for row in rows if row.quality_status == 'ACCEPTED']
    actual = {row.position for row in accepted}
    missing, unexpected = expected - actual, actual - expected
    right_expected = {pos for pos in expected if pos[2] == 'R'}
    right = [row for row in accepted if row.side == 'R']
    issues = []
    if missing or unexpected:
        issues.append('INCOMPLETE_FORMATION_COVERAGE')
    if len(accepted) != len(rows):
        issues.append('QUARANTINED_MEASUREMENTS')
    if rows:
        span_seconds = Decimal(str((max(row.measured_at for row in rows) - min(row.measured_at for row in rows)).total_seconds()))
        mileage_spread = max(row.cumulative_mileage_km for row in rows) - min(row.cumulative_mileage_km for row in rows)
        if span_seconds > controls.max_snapshot_span_hours * Decimal(3600):
            issues.append('SNAPSHOT_TIME_SPREAD_EXCEEDED')
        if mileage_spread > controls.max_snapshot_mileage_spread_km:
            issues.append('SNAPSHOT_MILEAGE_SPREAD_EXCEEDED')
    else:
        span_seconds, mileage_spread = Decimal(0), Decimal(0)
    dmin = min((row.diameter_mm for row in accepted), default=None)
    fmin = min((row.flange_thickness_mm for row in accepted), default=None)
    right_complete = {row.position for row in right} == right_expected
    with localcontext() as ctx:
        ctx.prec = 80
        right_mean = sum((row.flange_thickness_mm for row in right), Decimal(0)) / len(right) if right and right_complete else None
    target = right_mean > controls.s2_right_mean_mm if right_mean is not None else None
    if issues:
        s1, s2 = 'NOT_EVALUABLE', 'NOT_EVALUABLE'
    elif dmin < controls.diameter_min_mm or fmin < controls.flange_min_mm:
        s1 = s2 = 'BLOCKED_SINGLE_WHEEL_LIMIT'
    elif dmin == controls.diameter_min_mm or fmin == controls.flange_min_mm:
        s1 = s2 = 'BLOCKED_AT_LIMIT_REVIEW'
    else:
        s1 = 'BELOW_CONTROL' if fmin < controls.s1_control_mm else (
            'AT_CONTROL' if fmin == controls.s1_control_mm else 'ABOVE_CONTROL')
        s2 = 'TARGET_MET' if target else 'TARGET_NOT_MET'
    wheelsets: dict[str, list[Measurement]] = defaultdict(list)
    for row in accepted:
        wheelsets[row.wheelset_id].append(row)
    pair_results = []
    for wheelset, pair in sorted(wheelsets.items()):
        same_axle = len({(row.car_id, row.axle_no) for row in pair}) == 1
        complete = len(pair) == 2 and {row.side for row in pair} == {'L', 'R'} and same_axle
        pair_results.append({
            'wheelset_id': wheelset, 'complete': complete,
            'min_wheel_diameter_mm': min(row.diameter_mm for row in pair),
            'diameter_difference_mm': max(row.diameter_mm for row in pair) - min(row.diameter_mm for row in pair) if complete else None,
            'diameter_difference_limit_mm': None,
        })
    return {
        'inspection_id': inspection_id, 'formation_id': inspection['formation_id'],
        'data_kind': inspection['data_kind'], 'expected_wheels': len(expected),
        'expected_right_wheels': len(right_expected), 'accepted_wheels': len(accepted),
        'accepted_right_wheels': len(right), 'coverage_complete': not issues,
        'missing_positions': sorted(missing), 'unexpected_positions': sorted(unexpected),
        'snapshot_span_seconds': span_seconds, 'snapshot_mileage_spread_km': mileage_spread,
        'issues': issues, 'minimum_single_wheel_diameter_mm': dmin,
        'minimum_single_wheel_flange_mm': fmin, 'right_mean_flange_mm': right_mean,
        'right_mean_target_met': target, 's1_status': s1, 's2_status': s2,
        'wheelset_summaries': pair_results,
        'parameter_profile_id': controls.profile_id, 'parameter_status': controls.parameter_status,
        'engineering_release_allowed': False,
    }


@exact_math
def evaluate_strategy_distances(records: list[Measurement], manifest: dict[str, Any],
                                inspection_id: str, controls: Controls) -> dict[str, Any]:
    snapshot = evaluate_snapshot(records, manifest, inspection_id, controls)
    base = {
        'status': 'NOT_ESTIMABLE', 's1_distance_to_control_boundary_km': None,
        's2_distance_to_mean_boundary_km': None, 'earliest_single_wheel_limit_km': None,
        's2_distance_governed_by_all_boundaries_km': None,
        'approved_cycle_km': None, 'engineering_release_allowed': False,
        'method': 'ILLUSTRATIVE_LINEAR_BOUNDARY_DISTANCE_NOT_A_MAINTENANCE_INTERVAL',
    }
    if not snapshot['coverage_complete']:
        return {**base, 'reason': 'INCOMPLETE_OR_MISALIGNED_SNAPSHOT'}
    selected = [row for row in records if row.inspection_id == inspection_id]
    # Only data at/before the selected snapshot may enter an as-of calculation.
    groups = segment_histories(records)
    histories = []
    for row in selected:
        history = [candidate for candidate in groups[row.segment_id] if candidate.measured_at <= row.measured_at]
        summary = analyze_wheel_history(history, controls)
        if summary['last_record_id'] != row.record_id or summary['rate_status'] != 'VALID_INTERVAL':
            return {**base, 'reason': 'MISSING_INVALID_OR_ZERO_WHEEL_RATE'}
        histories.append((row, summary))
    limits = [min(summary['km_to_diameter_boundary'], summary['km_to_flange_boundary']) for _, summary in histories]
    s1_limits = [min(summary['km_to_diameter_boundary'], summary['km_to_s1_boundary']) for _, summary in histories]
    right_rates = [summary['flange_rate_mm_per_10000km'] for row, summary in histories if row.side == 'R']
    with localcontext() as ctx:
        ctx.prec = 80
        mean_rate = sum(right_rates, Decimal(0)) / len(right_rates)
    mean_distance = distance_to_boundary(snapshot['right_mean_flange_mm'], controls.s2_right_mean_mm, mean_rate)
    first_limit = min(limits)
    return {
        **base, 'status': 'ILLUSTRATIVE_BOUNDARY_DISTANCES',
        's1_distance_to_control_boundary_km': min(s1_limits),
        's2_distance_to_mean_boundary_km': mean_distance,
        'earliest_single_wheel_limit_km': first_limit,
        's2_distance_governed_by_all_boundaries_km': min(mean_distance, first_limit),
        'mean_right_flange_rate_mm_per_10000km': mean_rate,
        'reason': 'No automatic reprofiling cut or fixed S2 cycle is implied.',
    }


@exact_math
def reprofile_scenario(before_diameter_mm: Any, assumed_diameter_loss_mm: Any,
                       independent_after_flange_mm: Any | None, controls: Controls,
                       *, data_kind: str, assumption_source: str) -> dict[str, Any]:
    """Explicit hypothetical DIAMETER loss. Never infer a flange from wheel diameter."""
    if data_kind != 'SIMULATED':
        raise ValidationError('this hypothetical reprofiling helper is restricted to SIMULATED data')
    require_text(assumption_source, 'assumption_source')
    before = decimal_value(before_diameter_mm, 'before_diameter_mm', positive=True)
    loss = decimal_value(assumed_diameter_loss_mm, 'assumed_diameter_loss_mm')
    after = before - loss
    flange = decimal_value(independent_after_flange_mm, 'independent_after_flange_mm', positive=True) if independent_after_flange_mm is not None else None
    status = 'MISSING_POST_REPROFILE_FLANGE_EVIDENCE' if flange is None else 'SIMULATED_GEOMETRY_ABOVE_STATED_LIMITS'
    if after < controls.diameter_min_mm or (flange is not None and flange < controls.flange_min_mm):
        status = 'BELOW_STATED_LIMIT'
    elif after == controls.diameter_min_mm or (flange is not None and flange == controls.flange_min_mm):
        status = 'AT_LIMIT_REVIEW'
    return {
        'data_kind': data_kind, 'assumption_source': assumption_source,
        'before_diameter_mm': before, 'assumed_diameter_loss_mm': loss,
        'loss_basis': 'DIAMETER_REDUCTION_NOT_RADIAL_CUT',
        'after_diameter_mm': after, 'independent_after_flange_mm': flange,
        'status': status, 'engineering_release_allowed': False,
        'not_a_strategy_default': True,
    }


def json_safe(value: Any) -> Any:
    """Persist exact numbers as decimal strings; no float round trips."""
    if isinstance(value, Decimal):
        return format(value, 'f')
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, '__dataclass_fields__'):
        return json_safe(asdict(value))
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    return value
