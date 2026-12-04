"""One-inspection-ahead evaluation at the next inspection's recorded mileage."""
from decimal import Decimal

from .model import analyze_wheel_history, exact_math, guard_analysis, segment_histories


@exact_math
def evaluate_backtest(records, manifest, controls):
    guard_analysis(manifest['data_kind'], controls)
    groups = segment_histories(records)
    folds = []
    short_segments = []
    metrics = ('diameter_mm', 'flange_thickness_mm')
    totals = {metric: {'last_interval': Decimal(0), 'last_value': Decimal(0)}
              for metric in metrics}
    scored = 0
    for segment_id, rows in sorted(groups.items()):
        if len(rows) < 3:
            short_segments.append({'segment_id': segment_id, 'records': len(rows)})
        for first, origin, target in zip(rows, rows[1:], rows[2:]):
            distance = target.cumulative_mileage_km - origin.cumulative_mileage_km
            fold = {'segment_id': segment_id, 'wheel_id': target.wheel_id,
                    'train_id': target.train_id, 'history_ids': [first.record_id, origin.record_id],
                    'target_id': target.record_id, 'horizon_km': distance}
            folds.append(fold)
            if target.quality_status != 'ACCEPTED':
                fold['status'] = 'QUARANTINED_TARGET'
                continue
            if distance <= 0:
                fold['status'] = 'NON_POSITIVE_TEST_DISTANCE'
                continue
            result = analyze_wheel_history([first, origin], controls, horizon_km=distance)
            prediction = result['forecast']
            if prediction['status'] != 'ILLUSTRATIVE_LINEAR_EXTRAPOLATION':
                fold.update(status=prediction['status'], rate_status=result['rate_status'],
                            issues=result['intervals'][0]['issues'])
                continue
            fold.update(status='SCORED', measurements={})
            scored += 1
            for metric in metrics:
                actual = getattr(target, metric)
                previous = getattr(origin, metric)
                fold['measurements'][metric] = {'observed': actual, 'last_interval': prediction[metric],
                                               'last_value': previous}
                totals[metric]['last_interval'] += abs(prediction[metric] - actual)
                totals[metric]['last_value'] += abs(previous - actual)
    return {'data_kind': manifest['data_kind'], 'dataset_id': manifest['dataset_id'],
            'profile_id': controls.profile_id, 'engineering_release_allowed': False,
            'record_count': len(records), 'represented_segments': len(groups),
            'short_segments': short_segments, 'candidate_folds': len(folds), 'scored_folds': scored,
            'mae_mm': {metric: {method: total / scored if scored else None
                                for method, total in sums.items()} for metric, sums in totals.items()},
            'folds': folds}
