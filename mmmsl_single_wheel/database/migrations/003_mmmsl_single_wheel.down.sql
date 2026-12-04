-- Empty-schema rollback only. No CASCADE and no shared-extension removal.
BEGIN;
SET LOCAL lock_timeout = '5s';
DO $guard$
DECLARE t text; has_rows boolean;
BEGIN
  IF current_database() <> 'mmmsl_test'
     OR current_setting('mmmsl.sandbox', true) IS DISTINCT FROM 'on' THEN
    RAISE EXCEPTION 'MMMSL_SANDBOX_REQUIRED';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM pg_namespace WHERE nspname = 'mmmsl') THEN
    RAISE EXCEPTION 'MMMSL_NOT_INSTALLED';
  END IF;
  FOREACH t IN ARRAY ARRAY['formations','cars','wheelsets','wheels','odometer_epochs','segments','batches','inspections','measurements','control_profiles']
  LOOP
    EXECUTE format('LOCK TABLE mmmsl.%I IN ACCESS EXCLUSIVE MODE',t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['formations','cars','wheelsets','wheels','odometer_epochs','segments','batches','inspections','measurements','control_profiles']
  LOOP
    EXECUTE format('SELECT EXISTS(SELECT 1 FROM mmmsl.%I)',t) INTO has_rows;
    IF has_rows THEN
      RAISE EXCEPTION 'MMMSL_NONEMPTY_ROLLBACK_REFUSED: % contains business data',t;
    END IF;
  END LOOP;
END
$guard$;
DROP VIEW mmmsl.v_current_measurements;
DROP VIEW mmmsl.v_latest_by_segment;
DROP VIEW mmmsl.v_interval_rates;
DROP TABLE mmmsl.measurements;
DROP TABLE mmmsl.inspections;
DROP TABLE mmmsl.batches;
DROP TABLE mmmsl.segments;
DROP TABLE mmmsl.cars;
DROP TABLE mmmsl.wheels;
DROP TABLE mmmsl.wheelsets;
DROP TABLE mmmsl.odometer_epochs;
DROP TABLE mmmsl.formations;
DROP TABLE mmmsl.control_profiles;
DROP TABLE mmmsl.migration_history;
DROP FUNCTION mmmsl.protect_used_context();
DROP FUNCTION mmmsl.refuse_measurement_mutation();
DROP FUNCTION mmmsl.validate_measurement_context();
DROP FUNCTION mmmsl.validate_master_context();
DROP FUNCTION mmmsl.finite_numeric(numeric);
DROP SCHEMA mmmsl;
COMMIT;

