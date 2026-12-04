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

CREATE FUNCTION public.sync_vehicle_api_columns() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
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
CREATE TRIGGER sync_vehicle_api_columns BEFORE INSERT OR UPDATE ON vehicles
FOR EACH ROW EXECUTE FUNCTION sync_vehicle_api_columns();
ALTER TABLE public.vehicles ENABLE TRIGGER update_vehicles_updated_at;

-- asyncpg binds the API status as varchar. Let the existing enum validate that
-- assignment while retaining its OID, values, dependent views and permissions.
CREATE CAST (varchar AS public.vehicle_status) WITH INOUT AS ASSIGNMENT;
COMMIT;
