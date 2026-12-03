-- Run after the shared fixtures/import.sql. All mutations below roll back.
-- Tests are synthetic software verification, never MMMSL engineering approval.
BEGIN;
DO $guard$
BEGIN
 IF current_database() <> 'mmmsl_test' OR current_setting('mmmsl.sandbox',true) IS DISTINCT FROM 'on' THEN
   RAISE EXCEPTION 'MMMSL_SANDBOX_REQUIRED';
 END IF;
END $guard$;

CREATE FUNCTION pg_temp.assert_true(ok boolean, label text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN IF ok IS DISTINCT FROM true THEN RAISE EXCEPTION 'ASSERTION_FAILED: %',label; END IF; END $$;

CREATE FUNCTION pg_temp.expect_error(statement text, expected_fragment text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE actual_message text; actual_state text;
BEGIN
 BEGIN
   EXECUTE statement;
 EXCEPTION WHEN OTHERS THEN
   GET STACKED DIAGNOSTICS actual_message = MESSAGE_TEXT, actual_state = RETURNED_SQLSTATE;
   IF position(expected_fragment IN actual_message) > 0 OR expected_fragment = actual_state THEN RETURN; END IF;
   RAISE EXCEPTION 'WRONG_ERROR: wanted %, got %: %',expected_fragment,actual_state,actual_message;
 END;
 RAISE EXCEPTION 'EXPECTED_ERROR_NOT_RAISED: %',expected_fragment;
END $$;

CREATE FUNCTION pg_temp.add_inspection(test_id text, test_time timestamptz) RETURNS void
LANGUAGE sql AS $$
 INSERT INTO mmmsl.inspections
 SELECT test_id,formation_id,train_id,odometer_epoch_id,test_time,test_time,data_kind,source_ref
 FROM mmmsl.inspections WHERE inspection_id='SIM-I002'
$$;

CREATE FUNCTION pg_temp.add_measurement(overrides jsonb, base_id text DEFAULT 'SIM-REC-002-C01-A1-R') RETURNS void
LANGUAGE plpgsql AS $$
DECLARE new_row mmmsl.measurements%ROWTYPE;
BEGIN
 SELECT (jsonb_populate_record(NULL::mmmsl.measurements,to_jsonb(m) || overrides)).*
 INTO STRICT new_row FROM mmmsl.measurements m WHERE record_id=base_id;
 INSERT INTO mmmsl.measurements SELECT new_row.*;
END $$;

SELECT pg_temp.assert_true((SELECT count(*)=192 FROM mmmsl.measurements),'192 shared fixture observations');
SELECT pg_temp.assert_true((SELECT count(*)=96 FROM mmmsl.v_interval_rates WHERE rate_status='VALID'),'96 valid intervals');
SELECT pg_temp.assert_true((SELECT bool_and(diameter_rate_mm_per_10000km=1.2 AND flange_rate_mm_per_10000km=1.0)
  FROM mmmsl.v_interval_rates WHERE rate_status='VALID'),'1.2 diameter and 1.0 flange mm per 10000 km');
SELECT pg_temp.assert_true((SELECT min(diameter_mm)=798.8 AND min(flange_thickness_mm)=29.5
  FROM mmmsl.v_latest_by_segment),'minimums use single-wheel values');
SELECT pg_temp.assert_true((SELECT count(*)=48 AND avg(flange_thickness_mm)=29.5
  FROM mmmsl.v_latest_by_segment WHERE side='R'),'whole-formation right-side fixture count and mean');

SELECT pg_temp.assert_true((SELECT row_hash FROM public.sandbox_legacy_fingerprint WHERE table_name='vehicles') =
  (SELECT md5(jsonb_agg(to_jsonb(t) ORDER BY id)::text) FROM public.vehicles t),'legacy vehicles unchanged');
SELECT pg_temp.assert_true((SELECT row_hash FROM public.sandbox_legacy_fingerprint WHERE table_name='components') =
  (SELECT md5(jsonb_agg(to_jsonb(t) ORDER BY id)::text) FROM public.components t),'legacy components unchanged');
SELECT pg_temp.assert_true((SELECT row_hash FROM public.sandbox_legacy_fingerprint WHERE table_name='wear_records') =
  (SELECT md5(jsonb_agg(to_jsonb(t) ORDER BY id)::text) FROM public.wear_records t),'legacy generic wear value unchanged');
SELECT pg_temp.assert_true((SELECT wear_value=35.1234 FROM public.wear_records),'legacy wear_value was not converted');

SELECT pg_temp.expect_error($q$UPDATE mmmsl.measurements SET diameter_mm=800 WHERE record_id='SIM-REC-002-C01-A1-R'$q$,'55000');
SELECT pg_temp.expect_error($q$DELETE FROM mmmsl.measurements WHERE record_id='SIM-REC-002-C01-A1-R'$q$,'55000');
SELECT pg_temp.expect_error($q$TRUNCATE mmmsl.measurements$q$,'55000');
SELECT pg_temp.expect_error($q$UPDATE mmmsl.formations SET side_reference='changed' WHERE formation_id='SIM-F01'$q$,'USED_CONTEXT_IMMUTABLE');
SELECT pg_temp.expect_error($q$UPDATE mmmsl.segments SET profile_code='OTHER' WHERE segment_id='SIM-SEG-C01-A1-R-01'$q$,'USED_SEGMENT_CONTEXT_IMMUTABLE');

SAVEPOINT field_validation;
SELECT pg_temp.add_inspection('SIM-TEST-I3','2026-11-02T09:00:00+03:00');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-NAN","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","diameter_mm":"NaN"}')$q$,'23514');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-INF","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","diameter_mm":"Infinity"}')$q$,'23514');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-ZERO","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","flange_thickness_mm":0}')$q$,'23514');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"NO-SIM-PREFIX","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00"}')$q$,'23514');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-NULL","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","cumulative_mileage_km":null}')$q$,'23502');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-SIDE","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","side":"L"}')$q$,'23503');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-PROFILE","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","profile_code":"UNKNOWN"}')$q$,'23503');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-TIME","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-03T09:00:00+03:00"}')$q$,'MEASUREMENT_OUTSIDE_INSPECTION_TIME');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-MILE","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","cumulative_mileage_km":199999}')$q$,'MEASUREMENT_OUTSIDE_SEGMENT_MILEAGE');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-DUPLICATE"}')$q$,'23505');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-BAD-BASELINE","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","measurement_phase":"BASELINE"}')$q$,'BASELINE_MUST_MATCH_SEGMENT_START');
INSERT INTO mmmsl.batches VALUES('SIM-OBS-BATCH','OBSERVED','synthetic mismatch test',NULL);
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-KIND","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","batch_id":"SIM-OBS-BATCH"}')$q$,'23503');
ROLLBACK TO SAVEPOINT field_validation;

SAVEPOINT precision_boundary;
SELECT pg_temp.add_inspection('SIM-TEST-I3','2026-11-02T09:00:00+03:00');
SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-PRECISION","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","cumulative_mileage_km":211000,"diameter_mm":769.9999,"flange_thickness_mm":22.9999}');
SELECT pg_temp.assert_true((SELECT diameter_mm=769.9999 AND diameter_mm<770 AND flange_thickness_mm<23
 FROM mmmsl.measurements WHERE record_id='SIM-TEST-PRECISION'),'sub-limit raw readings retained without rounding');
ROLLBACK TO SAVEPOINT precision_boundary;

SAVEPOINT zero_distance;
SELECT pg_temp.add_inspection('SIM-TEST-I3','2026-11-02T09:00:00+03:00');
SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-ZERO-DISTANCE","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","cumulative_mileage_km":210000,"diameter_mm":798.7}');
SELECT pg_temp.assert_true((SELECT rate_status='INVALID_DISTANCE' AND diameter_rate_mm_per_10000km IS NULL
 FROM mmmsl.v_interval_rates WHERE record_id='SIM-TEST-ZERO-DISTANCE'),'zero distance produces no rate');
ROLLBACK TO SAVEPOINT zero_distance;

SAVEPOINT reversed_distance;
SELECT pg_temp.add_inspection('SIM-TEST-I3','2026-11-02T09:00:00+03:00');
SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-REVERSED-DISTANCE","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","cumulative_mileage_km":209000,"diameter_mm":798.7}');
SELECT pg_temp.assert_true((SELECT rate_status='INVALID_DISTANCE' AND flange_rate_mm_per_10000km IS NULL
 FROM mmmsl.v_interval_rates WHERE record_id='SIM-TEST-REVERSED-DISTANCE'),'reversed mileage retained but invalid');
ROLLBACK TO SAVEPOINT reversed_distance;

SAVEPOINT increased_dimension;
SELECT pg_temp.add_inspection('SIM-TEST-I3','2026-11-02T09:00:00+03:00');
SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-NEGATIVE-WEAR","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","cumulative_mileage_km":211000,"diameter_mm":799}');
SELECT pg_temp.assert_true((SELECT rate_status='INVALID_NEGATIVE_WEAR' AND diameter_loss_mm<0
 AND diameter_rate_mm_per_10000km IS NULL FROM mmmsl.v_interval_rates WHERE record_id='SIM-TEST-NEGATIVE-WEAR'),
 'negative wear is invalid and never clamped to zero');
ROLLBACK TO SAVEPOINT increased_dimension;

SAVEPOINT quarantine_barrier;
SELECT pg_temp.add_inspection('SIM-TEST-I3','2026-11-02T09:00:00+03:00');
SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-QUARANTINE","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","cumulative_mileage_km":211000,"diameter_mm":798.68,"flange_thickness_mm":29.4,"quality_status":"QUARANTINED"}');
SELECT pg_temp.assert_true((SELECT record_id='SIM-TEST-QUARANTINE' AND quality_status='QUARANTINED'
 FROM mmmsl.v_current_measurements WHERE segment_id='SIM-SEG-C01-A1-R-01'),'current view retains latest quarantine');
SELECT pg_temp.add_inspection('SIM-TEST-I4','2026-11-03T09:00:00+03:00');
SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-AFTER-QUARANTINE","inspection_id":"SIM-TEST-I4","measured_at":"2026-11-03T09:00:00+03:00","cumulative_mileage_km":212000,"diameter_mm":798.56,"flange_thickness_mm":29.3}');
SELECT pg_temp.assert_true((SELECT previous_record_id='SIM-TEST-QUARANTINE' AND rate_status='INVALID_PREVIOUS_QUALITY'
 AND diameter_rate_mm_per_10000km IS NULL FROM mmmsl.v_interval_rates WHERE record_id='SIM-TEST-AFTER-QUARANTINE'),
 'LAG does not bridge quarantined points');
ROLLBACK TO SAVEPOINT quarantine_barrier;

SAVEPOINT future_observation;
CREATE TEMP TABLE current_before_future AS
 SELECT record_id FROM mmmsl.v_current_measurements WHERE segment_id='SIM-SEG-C01-A1-R-01';
SELECT pg_temp.add_inspection('SIM-TEST-FUTURE-I',
 greatest(CURRENT_TIMESTAMP,(SELECT max(measured_at) FROM mmmsl.measurements))+interval '1 day');
SELECT pg_temp.add_measurement(jsonb_build_object('record_id','SIM-TEST-FUTURE-REC',
 'inspection_id','SIM-TEST-FUTURE-I','measured_at',
 (SELECT started_at FROM mmmsl.inspections WHERE inspection_id='SIM-TEST-FUTURE-I'),
 'cumulative_mileage_km',220000,'diameter_mm',797.6,'flange_thickness_mm',28.5));
SELECT pg_temp.assert_true((SELECT record_id='SIM-TEST-FUTURE-REC' FROM mmmsl.v_latest_by_segment
 WHERE segment_id='SIM-SEG-C01-A1-R-01'),'future raw observation retained in all-time history');
SELECT pg_temp.assert_true((SELECT record_id FROM mmmsl.v_current_measurements
 WHERE segment_id='SIM-SEG-C01-A1-R-01') IS NOT DISTINCT FROM
 (SELECT record_id FROM current_before_future),'future observation cannot leak into current view');
ROLLBACK TO SAVEPOINT future_observation;

SAVEPOINT pre_reprofile_order;
UPDATE mmmsl.segments SET end_at='2026-11-04T09:00:00+03:00',end_mileage_km=213000
 WHERE segment_id='SIM-SEG-C01-A1-R-01';
SELECT pg_temp.add_inspection('SIM-TEST-I3','2026-11-02T09:00:00+03:00');
SELECT pg_temp.add_inspection('SIM-TEST-I4','2026-11-03T09:00:00+03:00');
SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-PRE","inspection_id":"SIM-TEST-I3","measured_at":"2026-11-02T09:00:00+03:00","cumulative_mileage_km":211000,"measurement_phase":"PRE_REPROFILE"}');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-AFTER-PRE","inspection_id":"SIM-TEST-I4","measured_at":"2026-11-03T09:00:00+03:00","cumulative_mileage_km":212000}')$q$,'MEASUREMENT_AFTER_PRE_REPROFILE');
ROLLBACK TO SAVEPOINT pre_reprofile_order;

SAVEPOINT late_arriving_pre;
UPDATE mmmsl.segments SET end_at='2026-11-04T09:00:00+03:00',end_mileage_km=213000
 WHERE segment_id='SIM-SEG-C01-A1-R-01';
SELECT pg_temp.add_inspection('SIM-TEST-I-EARLY','2026-10-15T09:00:00+03:00');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-EARLY-PRE","inspection_id":"SIM-TEST-I-EARLY","measured_at":"2026-10-15T09:00:00+03:00","cumulative_mileage_km":205000,"measurement_phase":"PRE_REPROFILE"}')$q$,'PRE_REPROFILE_BEFORE_EXISTING_LATER_MEASUREMENT');
ROLLBACK TO SAVEPOINT late_arriving_pre;

SAVEPOINT reprofile_boundary;
UPDATE mmmsl.segments SET end_at='2026-11-02T09:00:00+03:00',end_mileage_km=211000
 WHERE segment_id='SIM-SEG-C01-A1-R-01';
SELECT pg_temp.add_inspection('SIM-TEST-I-PRE','2026-11-02T09:00:00+03:00');
SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-AT-END-PRE","inspection_id":"SIM-TEST-I-PRE","measured_at":"2026-11-02T09:00:00+03:00","cumulative_mileage_km":211000,"diameter_mm":798.68,"flange_thickness_mm":29.4,"measurement_phase":"PRE_REPROFILE"}');
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-AT-END-NORMAL","inspection_id":"SIM-TEST-I-PRE","measured_at":"2026-11-02T09:00:00+03:00","cumulative_mileage_km":211000}')$q$,'MEASUREMENT_OUTSIDE_SEGMENT_TIME');
INSERT INTO mmmsl.segments
 SELECT 'SIM-TEST-SEG-POST',wheel_id,wheelset_id,formation_id,train_id,car_id,axle_no,side,odometer_epoch_id,
 '2026-11-02T09:00:00+03:00',NULL,211000,NULL,'REPROFILE',profile_code,data_kind,source_ref
 FROM mmmsl.segments WHERE segment_id='SIM-SEG-C01-A1-R-01';
SELECT pg_temp.assert_true((SELECT record_id IS NULL FROM mmmsl.v_current_measurements WHERE segment_id='SIM-TEST-SEG-POST'),
 'new empty segment does not fall back to old segment');
SELECT pg_temp.add_inspection('SIM-TEST-I-BASE','2026-11-02T09:00:00+03:00');
SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-POST-BASE","inspection_id":"SIM-TEST-I-BASE","segment_id":"SIM-TEST-SEG-POST","measured_at":"2026-11-02T09:00:00+03:00","cumulative_mileage_km":211000,"diameter_mm":790,"flange_thickness_mm":32,"measurement_phase":"BASELINE"}');
SELECT pg_temp.assert_true((SELECT rate_status='NO_PREVIOUS' FROM mmmsl.v_interval_rates WHERE record_id='SIM-TEST-POST-BASE'),
 'reprofile diameter cut and flange restoration excluded from natural wear');
SELECT pg_temp.add_inspection('SIM-TEST-I-POST','2026-11-03T09:00:00+03:00');
SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-POST-RUN","inspection_id":"SIM-TEST-I-POST","segment_id":"SIM-TEST-SEG-POST","measured_at":"2026-11-03T09:00:00+03:00","cumulative_mileage_km":212000,"diameter_mm":789.9,"flange_thickness_mm":31.9}');
SELECT pg_temp.assert_true((SELECT rate_status='VALID' AND diameter_rate_mm_per_10000km=1
 AND flange_rate_mm_per_10000km=1 FROM mmmsl.v_interval_rates WHERE record_id='SIM-TEST-POST-RUN'),'post-reprofile independent rates');
ROLLBACK TO SAVEPOINT reprofile_boundary;

SAVEPOINT overlap_rules;
SELECT pg_temp.expect_error($q$INSERT INTO mmmsl.formations
 SELECT 'SIM-TEST-OVERLAP-F',train_id,expected_car_count,side_reference,effective_from,effective_to,data_kind,source_ref
 FROM mmmsl.formations WHERE formation_id='SIM-F01'$q$,'23P01');
SELECT pg_temp.expect_error($q$INSERT INTO mmmsl.odometer_epochs
 SELECT 'SIM-TEST-OVERLAP-E',train_id,started_at,ended_at,data_kind,source_ref
 FROM mmmsl.odometer_epochs WHERE odometer_epoch_id='SIM-ODO01'$q$,'23P01');
SELECT pg_temp.expect_error($q$INSERT INTO mmmsl.segments
 SELECT 'SIM-TEST-OVERLAP-S',wheel_id,wheelset_id,formation_id,train_id,car_id,axle_no,side,odometer_epoch_id,
 start_at,end_at,start_mileage_km,end_mileage_km,start_reason,profile_code,data_kind,source_ref
 FROM mmmsl.segments WHERE segment_id='SIM-SEG-C01-A1-R-01'$q$,'23P01');
INSERT INTO mmmsl.wheels VALUES('SIM-TEST-OTHER-WHEEL','SIMULATED','overlap test');
SELECT pg_temp.expect_error($q$INSERT INTO mmmsl.segments
 SELECT 'SIM-TEST-OCCUPIED-S','SIM-TEST-OTHER-WHEEL',wheelset_id,formation_id,train_id,car_id,axle_no,side,odometer_epoch_id,
 start_at,end_at,start_mileage_km,end_mileage_km,start_reason,profile_code,data_kind,source_ref
 FROM mmmsl.segments WHERE segment_id='SIM-SEG-C01-A1-R-01'$q$,'23P01');
SELECT pg_temp.expect_error($q$INSERT INTO mmmsl.segments
 SELECT 'SIM-TEST-CROSS-CAR','SIM-TEST-OTHER-WHEEL',wheelset_id,formation_id,train_id,'SIM-C02',axle_no,side,odometer_epoch_id,
 start_at,end_at,start_mileage_km,end_mileage_km,start_reason,profile_code,data_kind,source_ref
 FROM mmmsl.segments WHERE segment_id='SIM-SEG-C01-A1-R-01'$q$,'WHEELSET_LOCATION_CONFLICT');
SELECT pg_temp.expect_error($q$INSERT INTO mmmsl.segments
 SELECT 'SIM-TEST-BAD-AXLE','SIM-TEST-OTHER-WHEEL',wheelset_id,formation_id,train_id,car_id,5,side,odometer_epoch_id,
 start_at,end_at,start_mileage_km,end_mileage_km,start_reason,profile_code,data_kind,source_ref
 FROM mmmsl.segments WHERE segment_id='SIM-SEG-C01-A1-R-01'$q$,'INVALID_AXLE_POSITION');
ROLLBACK TO SAVEPOINT overlap_rules;

SAVEPOINT left_right_wheelset_pair;
UPDATE mmmsl.segments SET end_at='2026-11-02T09:00:00+03:00',end_mileage_km=211000
 WHERE segment_id='SIM-SEG-C01-A1-L-01';
INSERT INTO mmmsl.wheels VALUES('SIM-PAIR-OTHER-WHEEL','SIMULATED','pair mismatch test');
INSERT INTO mmmsl.wheelsets VALUES('SIM-PAIR-OTHER-AXLE','SIMULATED','pair mismatch test');
SELECT pg_temp.expect_error($q$INSERT INTO mmmsl.segments
 SELECT 'SIM-PAIR-MISMATCH','SIM-PAIR-OTHER-WHEEL','SIM-PAIR-OTHER-AXLE',formation_id,train_id,car_id,axle_no,side,odometer_epoch_id,
 '2026-11-02T09:00:00+03:00',NULL,211000,NULL,'REPLACEMENT',profile_code,data_kind,source_ref
 FROM mmmsl.segments WHERE segment_id='SIM-SEG-C01-A1-L-01'$q$,'23P01');
ROLLBACK TO SAVEPOINT left_right_wheelset_pair;

SAVEPOINT same_wheel_in_one_inspection;
UPDATE mmmsl.segments SET end_at='2026-11-02T09:00:00+03:00',end_mileage_km=211000
 WHERE segment_id IN ('SIM-SEG-C01-A1-R-01','SIM-SEG-C02-A1-L-01','SIM-SEG-C02-A1-R-01');
INSERT INTO mmmsl.inspections
 SELECT 'SIM-TEST-LONG-I',formation_id,train_id,odometer_epoch_id,'2026-11-02T09:00:00+03:00',
 '2026-11-03T09:00:00+03:00',data_kind,source_ref FROM mmmsl.inspections WHERE inspection_id='SIM-I002';
SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-BEFORE-RELOCATION","inspection_id":"SIM-TEST-LONG-I","measured_at":"2026-11-02T09:00:00+03:00","cumulative_mileage_km":211000,"measurement_phase":"PRE_REPROFILE"}');
INSERT INTO mmmsl.wheelsets VALUES('SIM-TEST-RELOCATED-WS','SIMULATED','synthetic move to expose duplicate physical wheel');
INSERT INTO mmmsl.segments
 SELECT 'SIM-TEST-RELOCATED-SEG',wheel_id,'SIM-TEST-RELOCATED-WS',formation_id,train_id,'SIM-C02',1,'L',odometer_epoch_id,
 '2026-11-02T09:00:00+03:00',NULL,211000,NULL,'RELOCATION',profile_code,data_kind,source_ref
 FROM mmmsl.segments WHERE segment_id='SIM-SEG-C01-A1-R-01';
SELECT pg_temp.expect_error($q$SELECT pg_temp.add_measurement('{"record_id":"SIM-TEST-DUPLICATE-PHYSICAL","inspection_id":"SIM-TEST-LONG-I","measured_at":"2026-11-03T09:00:00+03:00","cumulative_mileage_km":212000,"segment_id":"SIM-TEST-RELOCATED-SEG","wheelset_id":"SIM-TEST-RELOCATED-WS","car_id":"SIM-C02","side":"L"}')$q$,'23505');
ROLLBACK TO SAVEPOINT same_wheel_in_one_inspection;

SAVEPOINT close_parent_intervals;
SELECT pg_temp.expect_error($q$UPDATE mmmsl.formations SET effective_to='2026-11-02T09:00:00+03:00'
 WHERE formation_id='SIM-F01'$q$,'FORMATION_CLOSE_REQUIRES_CLOSED_CONTAINED_CHILDREN');
SELECT pg_temp.expect_error($q$UPDATE mmmsl.odometer_epochs SET ended_at='2026-11-02T09:00:00+03:00'
 WHERE odometer_epoch_id='SIM-ODO01'$q$,'ODOMETER_CLOSE_REQUIRES_CLOSED_CONTAINED_CHILDREN');
UPDATE mmmsl.segments SET end_at='2026-11-02T09:00:00+03:00',end_mileage_km=211000;
UPDATE mmmsl.formations SET effective_to='2026-11-02T09:00:00+03:00' WHERE formation_id='SIM-F01';
UPDATE mmmsl.odometer_epochs SET ended_at='2026-11-02T09:00:00+03:00' WHERE odometer_epoch_id='SIM-ODO01';
INSERT INTO mmmsl.formations
 SELECT 'SIM-TEST-NEXT-FORM',train_id,expected_car_count,side_reference,'2026-11-02T09:00:00+03:00',NULL,data_kind,source_ref
 FROM mmmsl.formations WHERE formation_id='SIM-F01';
INSERT INTO mmmsl.odometer_epochs
 SELECT 'SIM-TEST-NEXT-EPOCH',train_id,'2026-11-02T09:00:00+03:00',NULL,data_kind,source_ref
 FROM mmmsl.odometer_epochs WHERE odometer_epoch_id='SIM-ODO01';
SELECT pg_temp.assert_true((SELECT count(*)=2 FROM mmmsl.formations),'formation interval can close and a new one begin');
SELECT pg_temp.assert_true((SELECT count(*)=2 FROM mmmsl.odometer_epochs),'odometer interval can close and a new epoch begin');
SELECT pg_temp.expect_error($q$UPDATE mmmsl.formations SET effective_to='2026-11-03T09:00:00+03:00'
 WHERE formation_id='SIM-F01'$q$,'USED_CONTEXT_IMMUTABLE');
SELECT pg_temp.expect_error($q$UPDATE mmmsl.odometer_epochs SET ended_at=NULL
 WHERE odometer_epoch_id='SIM-ODO01'$q$,'USED_CONTEXT_IMMUTABLE');
ROLLBACK TO SAVEPOINT close_parent_intervals;

SAVEPOINT control_order;
SELECT pg_temp.expect_error($q$INSERT INTO mmmsl.control_profiles(profile_id,flange_min_mm,s1_control_mm,s2_right_mean_mm,source_ref)
 VALUES('SIM-BAD-CONTROL',23,23,28,'synthetic invalid ordering')$q$,'23514');
SELECT pg_temp.expect_error($q$INSERT INTO mmmsl.control_profiles(profile_id,flange_min_mm,s1_control_mm,s2_right_mean_mm,source_ref)
 VALUES('SIM-BAD-CONTROL',23,28,28,'synthetic invalid ordering')$q$,'23514');
SELECT pg_temp.expect_error($q$INSERT INTO mmmsl.control_profiles(profile_id,parameter_status,simulation_only,source_ref)
 VALUES('SIM-BAD-APPROVAL','UNVERIFIED',false,'synthetic invalid approval')$q$,'23514');
ROLLBACK TO SAVEPOINT control_order;

SELECT pg_temp.assert_true((SELECT count(*)=192 FROM mmmsl.measurements),'all test mutations rolled back');
ROLLBACK;
SELECT 'SQL_ASSERTIONS_COMPLETED_WITHOUT_ERROR' AS result;

