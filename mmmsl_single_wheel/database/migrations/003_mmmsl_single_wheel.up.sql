-- 003: MMMSL single-wheel model. PostgreSQL 15+, sandbox only.
-- Baseline: pcwto2025/subway-wear-prediction @ be68ae3a714ed1bbca8197b91f115e6f9303c1fe.
-- Additive: never rewrites public.wear_records or invents measurements from wear_value.
-- Run only through scripts/run_postgres_sandbox.*; no production deployment claim.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '120s';

DO $guard$
BEGIN
  IF current_database() <> 'mmmsl_test'
     OR current_setting('mmmsl.sandbox', true) IS DISTINCT FROM 'on' THEN
    RAISE EXCEPTION 'MMMSL_SANDBOX_REQUIRED: database=mmmsl_test and mmmsl.sandbox=on required';
  END IF;
  IF current_setting('server_version_num')::integer < 150000 THEN
    RAISE EXCEPTION 'PostgreSQL 15 or later is required';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'mmmsl') THEN
    RAISE EXCEPTION 'MMMSL_ALREADY_INSTALLED: repeated migration refused without mutation';
  END IF;
END
$guard$;

CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE SCHEMA mmmsl;
COMMENT ON SCHEMA mmmsl IS 'Sandbox single-wheel model. SIMULATED results are not engineering release.';

CREATE FUNCTION mmmsl.finite_numeric(v numeric) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
AS $$ SELECT v NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric) $$;

CREATE TABLE mmmsl.migration_history (
  version text PRIMARY KEY,
  upstream_commit text NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  scope text NOT NULL CHECK (scope = 'SANDBOX_ONLY')
);

CREATE TABLE mmmsl.formations (
  formation_id text PRIMARY KEY CHECK (btrim(formation_id) <> ''),
  train_id text NOT NULL CHECK (btrim(train_id) <> ''),
  expected_car_count integer NOT NULL CHECK (expected_car_count > 0),
  side_reference text NOT NULL CHECK (btrim(side_reference) <> ''),
  effective_from timestamptz NOT NULL CHECK (isfinite(effective_from)),
  effective_to timestamptz CHECK (isfinite(effective_to)),
  data_kind text NOT NULL CHECK (data_kind IN ('SIMULATED','OBSERVED')),
  source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
  UNIQUE (formation_id, train_id, data_kind),
  UNIQUE (formation_id, data_kind),
  CHECK (effective_to IS NULL OR effective_to > effective_from),
  CHECK (data_kind <> 'SIMULATED' OR (formation_id LIKE 'SIM-%' AND train_id LIKE 'SIM-%')),
  EXCLUDE USING gist (train_id WITH =, tstzrange(effective_from,effective_to,'[)') WITH &&)
);

CREATE TABLE mmmsl.cars (
  formation_id text NOT NULL,
  car_id text NOT NULL CHECK (btrim(car_id) <> ''),
  car_no integer NOT NULL CHECK (car_no > 0),
  axle_count integer NOT NULL CHECK (axle_count > 0),
  data_kind text NOT NULL CHECK (data_kind IN ('SIMULATED','OBSERVED')),
  PRIMARY KEY (formation_id, car_id),
  UNIQUE (formation_id, car_no),
  UNIQUE (formation_id, car_id, data_kind),
  FOREIGN KEY (formation_id, data_kind) REFERENCES mmmsl.formations(formation_id, data_kind),
  CHECK (data_kind <> 'SIMULATED' OR (formation_id LIKE 'SIM-%' AND car_id LIKE 'SIM-%'))
);

CREATE TABLE mmmsl.wheelsets (
  wheelset_id text PRIMARY KEY CHECK (btrim(wheelset_id) <> ''),
  data_kind text NOT NULL CHECK (data_kind IN ('SIMULATED','OBSERVED')),
  source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
  UNIQUE (wheelset_id, data_kind),
  CHECK (data_kind <> 'SIMULATED' OR wheelset_id LIKE 'SIM-%')
);

CREATE TABLE mmmsl.wheels (
  wheel_id text PRIMARY KEY CHECK (btrim(wheel_id) <> ''),
  data_kind text NOT NULL CHECK (data_kind IN ('SIMULATED','OBSERVED')),
  source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
  UNIQUE (wheel_id, data_kind),
  CHECK (data_kind <> 'SIMULATED' OR wheel_id LIKE 'SIM-%')
);

CREATE TABLE mmmsl.odometer_epochs (
  odometer_epoch_id text PRIMARY KEY CHECK (btrim(odometer_epoch_id) <> ''),
  train_id text NOT NULL CHECK (btrim(train_id) <> ''),
  started_at timestamptz NOT NULL CHECK (isfinite(started_at)),
  ended_at timestamptz CHECK (isfinite(ended_at)),
  data_kind text NOT NULL CHECK (data_kind IN ('SIMULATED','OBSERVED')),
  source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
  UNIQUE (odometer_epoch_id, train_id, data_kind),
  CHECK (ended_at IS NULL OR ended_at > started_at),
  CHECK (data_kind <> 'SIMULATED' OR (odometer_epoch_id LIKE 'SIM-%' AND train_id LIKE 'SIM-%')),
  EXCLUDE USING gist (train_id WITH =, tstzrange(started_at,ended_at,'[)') WITH &&)
);

CREATE TABLE mmmsl.segments (
  segment_id text PRIMARY KEY CHECK (btrim(segment_id) <> ''),
  wheel_id text NOT NULL,
  wheelset_id text NOT NULL,
  formation_id text NOT NULL,
  train_id text NOT NULL,
  car_id text NOT NULL,
  axle_no integer NOT NULL CHECK (axle_no > 0),
  side text NOT NULL CHECK (side IN ('L','R')),
  odometer_epoch_id text NOT NULL,
  start_at timestamptz NOT NULL CHECK (isfinite(start_at)),
  end_at timestamptz CHECK (isfinite(end_at)),
  start_mileage_km numeric NOT NULL CHECK (mmmsl.finite_numeric(start_mileage_km) AND start_mileage_km >= 0),
  end_mileage_km numeric CHECK (mmmsl.finite_numeric(end_mileage_km) AND end_mileage_km >= 0),
  start_reason text NOT NULL CHECK (start_reason IN ('INSTALLATION','REPROFILE','REPLACEMENT','RELOCATION','ODOMETER_RESET','PROFILE_CHANGE')),
  profile_code text NOT NULL CHECK (btrim(profile_code) <> ''),
  data_kind text NOT NULL CHECK (data_kind IN ('SIMULATED','OBSERVED')),
  source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
  FOREIGN KEY (wheel_id, data_kind) REFERENCES mmmsl.wheels(wheel_id, data_kind),
  FOREIGN KEY (wheelset_id, data_kind) REFERENCES mmmsl.wheelsets(wheelset_id, data_kind),
  FOREIGN KEY (formation_id, train_id, data_kind) REFERENCES mmmsl.formations(formation_id, train_id, data_kind),
  FOREIGN KEY (formation_id, car_id, data_kind) REFERENCES mmmsl.cars(formation_id, car_id, data_kind),
  FOREIGN KEY (odometer_epoch_id, train_id, data_kind) REFERENCES mmmsl.odometer_epochs(odometer_epoch_id, train_id, data_kind),
  UNIQUE (segment_id, wheel_id, wheelset_id, formation_id, train_id, car_id, axle_no, side, odometer_epoch_id, profile_code, data_kind),
  CHECK (end_at IS NULL OR end_at > start_at),
  CHECK ((end_at IS NULL) = (end_mileage_km IS NULL)),
  CHECK (end_mileage_km IS NULL OR end_mileage_km >= start_mileage_km),
  CHECK (data_kind <> 'SIMULATED' OR
    (segment_id LIKE 'SIM-%' AND wheel_id LIKE 'SIM-%' AND wheelset_id LIKE 'SIM-%'
     AND formation_id LIKE 'SIM-%' AND train_id LIKE 'SIM-%' AND car_id LIKE 'SIM-%'
     AND odometer_epoch_id LIKE 'SIM-%')),
  EXCLUDE USING gist (wheel_id WITH =, tstzrange(start_at,end_at,'[)') WITH &&),
  EXCLUDE USING gist (formation_id WITH =, car_id WITH =, axle_no WITH =, side WITH =, tstzrange(start_at,end_at,'[)') WITH &&),
  EXCLUDE USING gist (wheelset_id WITH =, side WITH =, tstzrange(start_at,end_at,'[)') WITH &&),
  -- A simultaneous left/right pair at one axle must name the same physical wheelset.
  EXCLUDE USING gist (formation_id WITH =, car_id WITH =, axle_no WITH =,
    wheelset_id WITH <>, tstzrange(start_at,end_at,'[)') WITH &&)
);

CREATE TABLE mmmsl.batches (
  batch_id text PRIMARY KEY CHECK (btrim(batch_id) <> ''),
  data_kind text NOT NULL CHECK (data_kind IN ('SIMULATED','OBSERVED')),
  source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
  file_sha256 text CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
  UNIQUE (batch_id, data_kind),
  CHECK (data_kind <> 'SIMULATED' OR batch_id LIKE 'SIM-%')
);

CREATE TABLE mmmsl.inspections (
  inspection_id text PRIMARY KEY CHECK (btrim(inspection_id) <> ''),
  formation_id text NOT NULL,
  train_id text NOT NULL,
  odometer_epoch_id text NOT NULL,
  started_at timestamptz NOT NULL CHECK (isfinite(started_at)),
  ended_at timestamptz NOT NULL CHECK (isfinite(ended_at)),
  data_kind text NOT NULL CHECK (data_kind IN ('SIMULATED','OBSERVED')),
  source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
  FOREIGN KEY (formation_id, train_id, data_kind) REFERENCES mmmsl.formations(formation_id, train_id, data_kind),
  FOREIGN KEY (odometer_epoch_id, train_id, data_kind) REFERENCES mmmsl.odometer_epochs(odometer_epoch_id, train_id, data_kind),
  UNIQUE (inspection_id, formation_id, train_id, odometer_epoch_id, data_kind),
  CHECK (ended_at >= started_at),
  CHECK (data_kind <> 'SIMULATED' OR
    (inspection_id LIKE 'SIM-%' AND formation_id LIKE 'SIM-%' AND train_id LIKE 'SIM-%' AND odometer_epoch_id LIKE 'SIM-%'))
);

CREATE TABLE mmmsl.measurements (
  record_id text PRIMARY KEY CHECK (btrim(record_id) <> ''),
  batch_id text NOT NULL,
  inspection_id text NOT NULL,
  formation_id text NOT NULL,
  train_id text NOT NULL,
  car_id text NOT NULL,
  axle_no integer NOT NULL CHECK (axle_no > 0),
  side text NOT NULL CHECK (side IN ('L','R')),
  wheelset_id text NOT NULL,
  wheel_id text NOT NULL,
  segment_id text NOT NULL,
  odometer_epoch_id text NOT NULL,
  measured_at timestamptz NOT NULL CHECK (isfinite(measured_at)),
  cumulative_mileage_km numeric NOT NULL CHECK (mmmsl.finite_numeric(cumulative_mileage_km) AND cumulative_mileage_km >= 0),
  diameter_mm numeric NOT NULL CHECK (mmmsl.finite_numeric(diameter_mm) AND diameter_mm > 0),
  flange_thickness_mm numeric NOT NULL CHECK (mmmsl.finite_numeric(flange_thickness_mm) AND flange_thickness_mm > 0),
  measurement_phase text NOT NULL CHECK (measurement_phase IN ('BASELINE','IN_SERVICE','PRE_REPROFILE')),
  data_kind text NOT NULL CHECK (data_kind IN ('SIMULATED','OBSERVED')),
  quality_status text NOT NULL CHECK (quality_status IN ('ACCEPTED','QUARANTINED')),
  profile_code text NOT NULL CHECK (btrim(profile_code) <> ''),
  source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
  inspector text,
  notes text,
  FOREIGN KEY (batch_id, data_kind) REFERENCES mmmsl.batches(batch_id, data_kind),
  FOREIGN KEY (inspection_id, formation_id, train_id, odometer_epoch_id, data_kind)
    REFERENCES mmmsl.inspections(inspection_id, formation_id, train_id, odometer_epoch_id, data_kind),
  FOREIGN KEY (segment_id, wheel_id, wheelset_id, formation_id, train_id, car_id, axle_no, side, odometer_epoch_id, profile_code, data_kind)
    REFERENCES mmmsl.segments(segment_id, wheel_id, wheelset_id, formation_id, train_id, car_id, axle_no, side, odometer_epoch_id, profile_code, data_kind),
  UNIQUE (segment_id, measured_at),
  UNIQUE (inspection_id, car_id, axle_no, side),
  UNIQUE (inspection_id, wheel_id),
  CHECK (data_kind <> 'SIMULATED' OR
    (record_id LIKE 'SIM-%' AND batch_id LIKE 'SIM-%' AND inspection_id LIKE 'SIM-%'
     AND formation_id LIKE 'SIM-%' AND train_id LIKE 'SIM-%' AND car_id LIKE 'SIM-%'
     AND wheelset_id LIKE 'SIM-%' AND wheel_id LIKE 'SIM-%' AND segment_id LIKE 'SIM-%'
     AND odometer_epoch_id LIKE 'SIM-%'))
);
COMMENT ON COLUMN mmmsl.measurements.diameter_mm IS 'Raw diameter in mm, unlimited NUMERIC scale. Values below 770 remain recordable; never round before limit comparison.';
COMMENT ON COLUMN mmmsl.measurements.flange_thickness_mm IS 'Raw flange thickness in mm. Values below 23 remain recordable and must be assessed separately.';
COMMENT ON COLUMN mmmsl.measurements.cumulative_mileage_km IS 'Odometer reading at this measurement, within the specified epoch; never backfilled from current vehicle mileage.';

CREATE INDEX measurements_wheel_time_idx ON mmmsl.measurements(wheel_id, measured_at DESC);
CREATE INDEX measurements_inspection_idx ON mmmsl.measurements(inspection_id);
CREATE UNIQUE INDEX measurements_one_baseline_per_segment ON mmmsl.measurements(segment_id)
WHERE measurement_phase = 'BASELINE';
CREATE INDEX segments_location_idx ON mmmsl.segments(formation_id, car_id, axle_no, side);

CREATE TABLE mmmsl.control_profiles (
  profile_id text PRIMARY KEY CHECK (btrim(profile_id) <> ''),
  parameter_status text NOT NULL DEFAULT 'UNVERIFIED' CHECK (parameter_status IN ('UNVERIFIED','APPROVED')),
  diameter_min_mm numeric NOT NULL DEFAULT 770 CHECK (mmmsl.finite_numeric(diameter_min_mm) AND diameter_min_mm > 0),
  flange_min_mm numeric NOT NULL DEFAULT 23 CHECK (mmmsl.finite_numeric(flange_min_mm) AND flange_min_mm > 0),
  s1_control_mm numeric NOT NULL DEFAULT 24 CHECK (mmmsl.finite_numeric(s1_control_mm) AND s1_control_mm > 0),
  s2_right_mean_mm numeric NOT NULL DEFAULT 28 CHECK (mmmsl.finite_numeric(s2_right_mean_mm) AND s2_right_mean_mm > 0),
  source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
  simulation_only boolean NOT NULL DEFAULT true,
  CHECK (flange_min_mm < s1_control_mm AND s1_control_mm < s2_right_mean_mm),
  CHECK (parameter_status = 'APPROVED' OR simulation_only)
);
COMMENT ON TABLE mmmsl.control_profiles IS 'User-history defaults only, no seed approval. No default 9/27 mm cut, 16000 km cycle, or 70 mm replacement rule.';

CREATE FUNCTION mmmsl.validate_master_context() RETURNS trigger
LANGUAGE plpgsql AS $body$
DECLARE
  f mmmsl.formations%ROWTYPE;
  e mmmsl.odometer_epochs%ROWTYPE;
  c mmmsl.cars%ROWTYPE;
BEGIN
  IF TG_TABLE_NAME = 'cars' THEN
    SELECT * INTO f FROM mmmsl.formations WHERE formation_id = NEW.formation_id FOR SHARE;
    IF NOT FOUND OR NEW.car_no > f.expected_car_count THEN
      RAISE EXCEPTION 'INVALID_CAR_POSITION: outside declared formation';
    END IF;
  ELSIF TG_TABLE_NAME = 'segments' THEN
    SELECT * INTO f FROM mmmsl.formations WHERE formation_id = NEW.formation_id FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'UNKNOWN_FORMATION'; END IF;
    SELECT * INTO e FROM mmmsl.odometer_epochs WHERE odometer_epoch_id = NEW.odometer_epoch_id FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'UNKNOWN_ODOMETER_EPOCH'; END IF;
    SELECT * INTO c FROM mmmsl.cars WHERE formation_id = NEW.formation_id AND car_id = NEW.car_id FOR UPDATE;
    IF NOT FOUND OR NEW.axle_no > c.axle_count THEN
      RAISE EXCEPTION 'INVALID_AXLE_POSITION: outside declared car';
    END IF;
    IF NEW.start_at < f.effective_from OR (f.effective_to IS NOT NULL AND
      (NEW.end_at IS NULL OR NEW.end_at > f.effective_to)) THEN
      RAISE EXCEPTION 'SEGMENT_OUTSIDE_FORMATION_INTERVAL';
    END IF;
    IF NEW.start_at < e.started_at OR (e.ended_at IS NOT NULL AND
      (NEW.end_at IS NULL OR NEW.end_at > e.ended_at)) THEN
      RAISE EXCEPTION 'SEGMENT_OUTSIDE_ODOMETER_INTERVAL';
    END IF;
    -- Serialize overlapping assignments for a physical axle, including opposite sides.
    PERFORM 1 FROM mmmsl.wheelsets WHERE wheelset_id = NEW.wheelset_id FOR UPDATE;
    IF EXISTS (
      SELECT 1 FROM mmmsl.segments s
      WHERE s.wheelset_id = NEW.wheelset_id AND s.segment_id <> NEW.segment_id
        AND tstzrange(s.start_at,s.end_at,'[)') && tstzrange(NEW.start_at,NEW.end_at,'[)')
        AND (s.formation_id,s.train_id,s.car_id,s.axle_no) IS DISTINCT FROM
            (NEW.formation_id,NEW.train_id,NEW.car_id,NEW.axle_no)
    ) THEN RAISE EXCEPTION 'WHEELSET_LOCATION_CONFLICT'; END IF;
  ELSIF TG_TABLE_NAME = 'inspections' THEN
    SELECT * INTO f FROM mmmsl.formations WHERE formation_id = NEW.formation_id FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'UNKNOWN_FORMATION'; END IF;
    SELECT * INTO e FROM mmmsl.odometer_epochs WHERE odometer_epoch_id = NEW.odometer_epoch_id FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'UNKNOWN_ODOMETER_EPOCH'; END IF;
    IF NEW.started_at < f.effective_from OR (f.effective_to IS NOT NULL AND NEW.ended_at > f.effective_to)
      OR NEW.started_at < e.started_at OR (e.ended_at IS NOT NULL AND NEW.ended_at > e.ended_at) THEN
      RAISE EXCEPTION 'INSPECTION_OUTSIDE_FORMATION_OR_ODOMETER_INTERVAL';
    END IF;
  END IF;
  RETURN NEW;
END
$body$;

CREATE TRIGGER cars_context BEFORE INSERT OR UPDATE ON mmmsl.cars
FOR EACH ROW EXECUTE FUNCTION mmmsl.validate_master_context();
CREATE TRIGGER segments_context BEFORE INSERT OR UPDATE ON mmmsl.segments
FOR EACH ROW EXECUTE FUNCTION mmmsl.validate_master_context();
CREATE TRIGGER inspections_context BEFORE INSERT OR UPDATE ON mmmsl.inspections
FOR EACH ROW EXECUTE FUNCTION mmmsl.validate_master_context();

CREATE FUNCTION mmmsl.validate_measurement_context() RETURNS trigger
LANGUAGE plpgsql AS $body$
DECLARE
  s mmmsl.segments%ROWTYPE;
  i mmmsl.inspections%ROWTYPE;
  f mmmsl.formations%ROWTYPE;
  e mmmsl.odometer_epochs%ROWTYPE;
  pre_at_segment_end boolean;
BEGIN
  -- Serialize time/phase validation so concurrent imports cannot insert across a PRE boundary.
  SELECT * INTO s FROM mmmsl.segments WHERE segment_id = NEW.segment_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'UNKNOWN_SEGMENT'; END IF;
  SELECT * INTO i FROM mmmsl.inspections WHERE inspection_id = NEW.inspection_id FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'UNKNOWN_INSPECTION'; END IF;
  SELECT * INTO f FROM mmmsl.formations WHERE formation_id = NEW.formation_id FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'UNKNOWN_FORMATION'; END IF;
  SELECT * INTO e FROM mmmsl.odometer_epochs WHERE odometer_epoch_id = NEW.odometer_epoch_id FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'UNKNOWN_ODOMETER_EPOCH'; END IF;
  pre_at_segment_end := COALESCE(NEW.measurement_phase = 'PRE_REPROFILE' AND NEW.measured_at = s.end_at, false);
  IF NEW.measurement_phase = 'PRE_REPROFILE' AND s.end_at IS NULL THEN
    RAISE EXCEPTION 'PRE_REPROFILE_REQUIRES_CLOSED_SEGMENT';
  END IF;
  IF NEW.measured_at < s.start_at OR
     (s.end_at IS NOT NULL AND (NEW.measured_at > s.end_at OR
      (NEW.measured_at = s.end_at AND NEW.measurement_phase <> 'PRE_REPROFILE'))) THEN
    RAISE EXCEPTION 'MEASUREMENT_OUTSIDE_SEGMENT_TIME';
  END IF;
  IF NEW.cumulative_mileage_km < s.start_mileage_km OR
     (s.end_mileage_km IS NOT NULL AND NEW.cumulative_mileage_km > s.end_mileage_km) THEN
    RAISE EXCEPTION 'MEASUREMENT_OUTSIDE_SEGMENT_MILEAGE';
  END IF;
  IF NEW.measured_at < i.started_at OR NEW.measured_at > i.ended_at THEN
    RAISE EXCEPTION 'MEASUREMENT_OUTSIDE_INSPECTION_TIME';
  END IF;
  IF NEW.measured_at < f.effective_from OR
     (f.effective_to IS NOT NULL AND (NEW.measured_at > f.effective_to OR
       (NEW.measured_at = f.effective_to AND NOT pre_at_segment_end))) OR
     NEW.measured_at < e.started_at OR
     (e.ended_at IS NOT NULL AND (NEW.measured_at > e.ended_at OR
       (NEW.measured_at = e.ended_at AND NOT pre_at_segment_end))) THEN
    RAISE EXCEPTION 'MEASUREMENT_OUTSIDE_FORMATION_OR_ODOMETER_TIME';
  END IF;
  IF NEW.measurement_phase = 'BASELINE' AND
     (NEW.measured_at <> s.start_at OR NEW.cumulative_mileage_km <> s.start_mileage_km) THEN
    RAISE EXCEPTION 'BASELINE_MUST_MATCH_SEGMENT_START';
  END IF;
  IF EXISTS (SELECT 1 FROM mmmsl.measurements m WHERE m.segment_id = NEW.segment_id
    AND m.measurement_phase = 'PRE_REPROFILE' AND m.measured_at < NEW.measured_at) THEN
    RAISE EXCEPTION 'MEASUREMENT_AFTER_PRE_REPROFILE';
  END IF;
  IF NEW.measurement_phase = 'PRE_REPROFILE' AND EXISTS (
    SELECT 1 FROM mmmsl.measurements m WHERE m.segment_id = NEW.segment_id AND m.measured_at > NEW.measured_at
  ) THEN RAISE EXCEPTION 'PRE_REPROFILE_BEFORE_EXISTING_LATER_MEASUREMENT'; END IF;
  RETURN NEW;
END
$body$;

CREATE TRIGGER measurements_context BEFORE INSERT ON mmmsl.measurements
FOR EACH ROW EXECUTE FUNCTION mmmsl.validate_measurement_context();

CREATE FUNCTION mmmsl.refuse_measurement_mutation() RETURNS trigger
LANGUAGE plpgsql AS $body$
BEGIN
  RAISE EXCEPTION 'IMMUTABLE_MEASUREMENT: % is refused; corrections require a reviewed supersession workflow', TG_OP
    USING ERRCODE = '55000';
END
$body$;
CREATE TRIGGER measurements_immutable BEFORE UPDATE OR DELETE ON mmmsl.measurements
FOR EACH ROW EXECUTE FUNCTION mmmsl.refuse_measurement_mutation();
CREATE TRIGGER measurements_no_truncate BEFORE TRUNCATE ON mmmsl.measurements
FOR EACH STATEMENT EXECUTE FUNCTION mmmsl.refuse_measurement_mutation();

-- Referenced master metadata cannot silently reinterpret old measurements.
-- A used open segment can only be closed once with time/mileage bounds retaining all old records.
CREATE FUNCTION mmmsl.protect_used_context() RETURNS trigger
LANGUAGE plpgsql AS $body$
DECLARE used boolean := false;
BEGIN
  CASE TG_TABLE_NAME
  WHEN 'segments' THEN
    SELECT EXISTS(SELECT 1 FROM mmmsl.measurements WHERE segment_id = OLD.segment_id) INTO used;
    IF used AND TG_OP = 'UPDATE' THEN
      IF (to_jsonb(NEW) - 'end_at' - 'end_mileage_km') IS DISTINCT FROM
         (to_jsonb(OLD) - 'end_at' - 'end_mileage_km')
         OR OLD.end_at IS NOT NULL OR NEW.end_at IS NULL OR NEW.end_mileage_km IS NULL THEN
        RAISE EXCEPTION 'USED_SEGMENT_CONTEXT_IMMUTABLE';
      END IF;
      IF EXISTS (SELECT 1 FROM mmmsl.measurements m WHERE m.segment_id = OLD.segment_id
        AND (m.measured_at > NEW.end_at
          OR (m.measured_at = NEW.end_at AND m.measurement_phase <> 'PRE_REPROFILE')
          OR m.cumulative_mileage_km > NEW.end_mileage_km)) THEN
        RAISE EXCEPTION 'SEGMENT_CLOSE_WOULD_EXCLUDE_MEASUREMENT';
      END IF;
      RETURN NEW;
    END IF;
  WHEN 'formations' THEN
    SELECT EXISTS(SELECT 1 FROM mmmsl.cars WHERE formation_id = OLD.formation_id)
        OR EXISTS(SELECT 1 FROM mmmsl.inspections WHERE formation_id = OLD.formation_id) INTO used;
    IF used AND TG_OP = 'UPDATE' THEN
      IF (to_jsonb(NEW) - 'effective_to') IS DISTINCT FROM (to_jsonb(OLD) - 'effective_to')
        OR OLD.effective_to IS NOT NULL OR NEW.effective_to IS NULL THEN
        RAISE EXCEPTION 'USED_CONTEXT_IMMUTABLE: formations';
      END IF;
      IF EXISTS(SELECT 1 FROM mmmsl.segments WHERE formation_id = OLD.formation_id
        AND (end_at IS NULL OR end_at > NEW.effective_to))
        OR EXISTS(SELECT 1 FROM mmmsl.inspections WHERE formation_id = OLD.formation_id AND ended_at > NEW.effective_to) THEN
        RAISE EXCEPTION 'FORMATION_CLOSE_REQUIRES_CLOSED_CONTAINED_CHILDREN';
      END IF;
      RETURN NEW;
    END IF;
  WHEN 'cars' THEN
    SELECT EXISTS(SELECT 1 FROM mmmsl.segments WHERE formation_id = OLD.formation_id AND car_id = OLD.car_id) INTO used;
  WHEN 'wheels' THEN
    SELECT EXISTS(SELECT 1 FROM mmmsl.segments WHERE wheel_id = OLD.wheel_id) INTO used;
  WHEN 'wheelsets' THEN
    SELECT EXISTS(SELECT 1 FROM mmmsl.segments WHERE wheelset_id = OLD.wheelset_id) INTO used;
  WHEN 'odometer_epochs' THEN
    SELECT EXISTS(SELECT 1 FROM mmmsl.segments WHERE odometer_epoch_id = OLD.odometer_epoch_id)
        OR EXISTS(SELECT 1 FROM mmmsl.inspections WHERE odometer_epoch_id = OLD.odometer_epoch_id) INTO used;
    IF used AND TG_OP = 'UPDATE' THEN
      IF (to_jsonb(NEW) - 'ended_at') IS DISTINCT FROM (to_jsonb(OLD) - 'ended_at')
        OR OLD.ended_at IS NOT NULL OR NEW.ended_at IS NULL THEN
        RAISE EXCEPTION 'USED_CONTEXT_IMMUTABLE: odometer_epochs';
      END IF;
      IF EXISTS(SELECT 1 FROM mmmsl.segments WHERE odometer_epoch_id = OLD.odometer_epoch_id
        AND (end_at IS NULL OR end_at > NEW.ended_at))
        OR EXISTS(SELECT 1 FROM mmmsl.inspections WHERE odometer_epoch_id = OLD.odometer_epoch_id AND ended_at > NEW.ended_at) THEN
        RAISE EXCEPTION 'ODOMETER_CLOSE_REQUIRES_CLOSED_CONTAINED_CHILDREN';
      END IF;
      RETURN NEW;
    END IF;
  WHEN 'batches' THEN
    SELECT EXISTS(SELECT 1 FROM mmmsl.measurements WHERE batch_id = OLD.batch_id) INTO used;
  WHEN 'inspections' THEN
    SELECT EXISTS(SELECT 1 FROM mmmsl.measurements WHERE inspection_id = OLD.inspection_id) INTO used;
  END CASE;
  IF used THEN RAISE EXCEPTION 'USED_CONTEXT_IMMUTABLE: %', TG_TABLE_NAME; END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END
$body$;

DO $triggers$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['formations','cars','wheels','wheelsets','odometer_epochs','segments','batches','inspections']
  LOOP
    EXECUTE format('CREATE TRIGGER protect_used_context BEFORE UPDATE OR DELETE ON mmmsl.%I FOR EACH ROW EXECUTE FUNCTION mmmsl.protect_used_context()', t);
  END LOOP;
END
$triggers$;

-- Every record participates in LAG. Quarantined records form a barrier;
-- they must never be filtered out before calculating the previous observation.
CREATE VIEW mmmsl.v_interval_rates AS
WITH lagged AS (
  SELECT m.*,
    lag(record_id) OVER w AS previous_record_id,
    lag(measured_at) OVER w AS previous_measured_at,
    lag(cumulative_mileage_km) OVER w AS previous_mileage_km,
    lag(diameter_mm) OVER w AS previous_diameter_mm,
    lag(flange_thickness_mm) OVER w AS previous_flange_thickness_mm,
    lag(quality_status) OVER w AS previous_quality_status,
    lag(profile_code) OVER w AS previous_profile_code,
    lag(odometer_epoch_id) OVER w AS previous_odometer_epoch_id,
    lag(data_kind) OVER w AS previous_data_kind,
    lag(measurement_phase) OVER w AS previous_phase
  FROM mmmsl.measurements m
  WINDOW w AS (PARTITION BY segment_id ORDER BY measured_at,record_id)
), differences AS (
  SELECT lagged.*,
    cumulative_mileage_km - previous_mileage_km AS delta_mileage_km,
    previous_diameter_mm - diameter_mm AS diameter_loss_mm,
    previous_flange_thickness_mm - flange_thickness_mm AS flange_loss_mm
  FROM lagged
), assessed AS (
  SELECT differences.*,
    CASE
      WHEN quality_status <> 'ACCEPTED' THEN 'INVALID_CURRENT_QUALITY'
      WHEN previous_record_id IS NULL THEN 'NO_PREVIOUS'
      WHEN previous_quality_status <> 'ACCEPTED' THEN 'INVALID_PREVIOUS_QUALITY'
      WHEN (profile_code,odometer_epoch_id,data_kind) IS DISTINCT FROM
           (previous_profile_code,previous_odometer_epoch_id,previous_data_kind) THEN 'INVALID_CONTEXT'
      WHEN delta_mileage_km <= 0 THEN 'INVALID_DISTANCE'
      WHEN measured_at <= previous_measured_at THEN 'INVALID_TIME'
      WHEN measurement_phase = 'BASELINE' OR previous_phase = 'PRE_REPROFILE' THEN 'INVALID_PHASE'
      WHEN diameter_loss_mm < 0 OR flange_loss_mm < 0 THEN 'INVALID_NEGATIVE_WEAR'
      ELSE 'VALID'
    END AS rate_status
  FROM differences
)
SELECT assessed.*,
  CASE WHEN rate_status = 'VALID' THEN diameter_loss_mm * 10000 / delta_mileage_km END AS diameter_rate_mm_per_10000km,
  CASE WHEN rate_status = 'VALID' THEN flange_loss_mm * 10000 / delta_mileage_km END AS flange_rate_mm_per_10000km
FROM assessed;

CREATE VIEW mmmsl.v_latest_by_segment AS
SELECT DISTINCT ON (segment_id) *
FROM mmmsl.v_interval_rates
ORDER BY segment_id, measured_at DESC, record_id DESC;

-- New active segments with no measurement remain visible with NULL results.
-- The latest quarantined point is retained, never replaced by an older accepted point.
CREATE VIEW mmmsl.v_current_measurements AS
SELECT s.segment_id, s.formation_id, s.train_id, s.car_id, s.axle_no, s.side,
       s.wheelset_id, s.wheel_id, s.odometer_epoch_id, s.profile_code, s.data_kind,
       r.record_id, r.inspection_id, r.measured_at, r.cumulative_mileage_km,
       r.diameter_mm, r.flange_thickness_mm, r.quality_status,
       r.rate_status, r.diameter_rate_mm_per_10000km, r.flange_rate_mm_per_10000km
FROM mmmsl.segments s
LEFT JOIN LATERAL (
  SELECT x.* FROM mmmsl.v_interval_rates x
  WHERE x.segment_id = s.segment_id AND x.measured_at <= CURRENT_TIMESTAMP
  ORDER BY x.measured_at DESC, x.record_id DESC LIMIT 1
) r ON true
WHERE s.start_at <= CURRENT_TIMESTAMP AND (s.end_at IS NULL OR CURRENT_TIMESTAMP < s.end_at);

INSERT INTO mmmsl.migration_history(version,upstream_commit,scope)
VALUES ('003','be68ae3a714ed1bbca8197b91f115e6f9303c1fe','SANDBOX_ONLY');
COMMIT;

