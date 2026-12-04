-- One-time upgrade of the original PostgreSQL 15 public.vehicles layout.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
SET LOCAL lock_timeout = '5s';
LOCK TABLE public.vehicles IN ACCESS EXCLUSIVE MODE;
DO $check$
BEGIN
    IF EXISTS (SELECT FROM pg_attribute WHERE attrelid = 'public.vehicles'::regclass
               AND attname = 'vehicle_code' AND NOT attisdropped) THEN
        RAISE EXCEPTION '005_ALREADY_UPGRADED_OR_CUSTOM_LAYOUT';
    END IF;
    IF NOT EXISTS (SELECT FROM pg_attribute WHERE attrelid = 'public.vehicles'::regclass
                   AND attname = 'status' AND atttypid = 'public.vehicle_status'::regtype) THEN
        RAISE EXCEPTION '005_UNEXPECTED_STATUS_TYPE';
    END IF;
    IF NOT EXISTS (SELECT FROM pg_trigger WHERE tgrelid = 'public.vehicles'::regclass
                   AND tgname = 'update_vehicles_updated_at' AND tgenabled = 'O') THEN
        RAISE EXCEPTION '005_UNEXPECTED_TIMESTAMP_TRIGGER';
    END IF;
END $check$;

-- Preserve audit timestamps while populating API aliases.
ALTER TABLE public.vehicles DISABLE TRIGGER update_vehicles_updated_at;
ALTER TABLE public.vehicles
    ADD COLUMN vehicle_code varchar(50) UNIQUE,
    ADD COLUMN line_number varchar(50),
    ADD COLUMN commissioning_date date,
    ADD COLUMN current_wear_values text,
    ADD COLUMN last_inspection_date date;
UPDATE public.vehicles SET vehicle_code = vehicle_number, line_number = line,
                    commissioning_date = commission_date;
ALTER TABLE public.vehicles ALTER COLUMN vehicle_code SET NOT NULL,
                     ALTER COLUMN line_number SET NOT NULL;

CREATE OR REPLACE FUNCTION public.sync_vehicle_api_columns() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.vehicle_number IS NOT NULL AND NEW.vehicle_code IS NOT NULL AND NEW.vehicle_number <> NEW.vehicle_code THEN
            RAISE EXCEPTION 'Conflicting vehicle_number and vehicle_code' USING ERRCODE = '23514';
        END IF;
        IF NEW.line IS NOT NULL AND NEW.line_number IS NOT NULL AND NEW.line <> NEW.line_number THEN
            RAISE EXCEPTION 'Conflicting line and line_number' USING ERRCODE = '23514';
        END IF;
        IF NEW.commission_date IS NOT NULL AND NEW.commissioning_date IS NOT NULL AND NEW.commission_date <> NEW.commissioning_date THEN
            RAISE EXCEPTION 'Conflicting commission_date and commissioning_date' USING ERRCODE = '23514';
        END IF;
        NEW.vehicle_code := coalesce(NEW.vehicle_code, NEW.vehicle_number);
        NEW.line_number := coalesce(NEW.line_number, NEW.line);
        NEW.commissioning_date := coalesce(NEW.commissioning_date, NEW.commission_date);
    ELSE
        IF NEW.vehicle_code IS NOT DISTINCT FROM OLD.vehicle_code THEN NEW.vehicle_code := NEW.vehicle_number; END IF;
        IF NEW.line_number IS NOT DISTINCT FROM OLD.line_number THEN NEW.line_number := NEW.line; END IF;
        IF NEW.commissioning_date IS NOT DISTINCT FROM OLD.commissioning_date THEN NEW.commissioning_date := NEW.commission_date; END IF;
    END IF;
    NEW.vehicle_number := NEW.vehicle_code;
    NEW.line := NEW.line_number;
    NEW.commission_date := NEW.commissioning_date;
    RETURN NEW;
END $$;
-- UPDATE OF checks the columns named by the writer, including explicit old values.
-- The guard triggers run alphabetically before sync_vehicle_api_columns.
CREATE OR REPLACE FUNCTION public.reject_vehicle_alias_conflict() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Conflicting vehicle fields: % and %', TG_ARGV[0], TG_ARGV[1] USING ERRCODE = '23514';
END $$;

CREATE OR REPLACE TRIGGER guard_vehicle_alias_vehicle_number
BEFORE UPDATE OF vehicle_number ON public.vehicles FOR EACH ROW
WHEN (NEW.vehicle_code IS DISTINCT FROM OLD.vehicle_code AND NEW.vehicle_number IS DISTINCT FROM NEW.vehicle_code)
EXECUTE FUNCTION public.reject_vehicle_alias_conflict('vehicle_number', 'vehicle_code');

CREATE OR REPLACE TRIGGER guard_vehicle_alias_vehicle_code
BEFORE UPDATE OF vehicle_code ON public.vehicles FOR EACH ROW
WHEN (NEW.vehicle_number IS DISTINCT FROM OLD.vehicle_number AND NEW.vehicle_code IS DISTINCT FROM NEW.vehicle_number)
EXECUTE FUNCTION public.reject_vehicle_alias_conflict('vehicle_number', 'vehicle_code');

CREATE OR REPLACE TRIGGER guard_vehicle_alias_line
BEFORE UPDATE OF line ON public.vehicles FOR EACH ROW
WHEN (NEW.line_number IS DISTINCT FROM OLD.line_number AND NEW.line IS DISTINCT FROM NEW.line_number)
EXECUTE FUNCTION public.reject_vehicle_alias_conflict('line', 'line_number');

CREATE OR REPLACE TRIGGER guard_vehicle_alias_line_number
BEFORE UPDATE OF line_number ON public.vehicles FOR EACH ROW
WHEN (NEW.line IS DISTINCT FROM OLD.line AND NEW.line_number IS DISTINCT FROM NEW.line)
EXECUTE FUNCTION public.reject_vehicle_alias_conflict('line', 'line_number');

CREATE OR REPLACE TRIGGER guard_vehicle_alias_commission_date
BEFORE UPDATE OF commission_date ON public.vehicles FOR EACH ROW
WHEN (NEW.commissioning_date IS DISTINCT FROM OLD.commissioning_date AND NEW.commission_date IS DISTINCT FROM NEW.commissioning_date)
EXECUTE FUNCTION public.reject_vehicle_alias_conflict('commission_date', 'commissioning_date');

CREATE OR REPLACE TRIGGER guard_vehicle_alias_commissioning_date
BEFORE UPDATE OF commissioning_date ON public.vehicles FOR EACH ROW
WHEN (NEW.commission_date IS DISTINCT FROM OLD.commission_date AND NEW.commissioning_date IS DISTINCT FROM NEW.commission_date)
EXECUTE FUNCTION public.reject_vehicle_alias_conflict('commission_date', 'commissioning_date');
CREATE TRIGGER sync_vehicle_api_columns BEFORE INSERT OR UPDATE ON vehicles
FOR EACH ROW EXECUTE FUNCTION sync_vehicle_api_columns();
ALTER TABLE public.vehicles ENABLE TRIGGER update_vehicles_updated_at;

-- asyncpg binds the API status as varchar. Let the existing enum validate that
-- assignment while retaining its OID, values, dependent views and permissions.
CREATE CAST (varchar AS public.vehicle_status) WITH INOUT AS ASSIGNMENT;
COMMIT;
