-- Minimal synthetic legacy contract, deliberately not upstream init.sql.
-- This does not claim to reproduce the complete deployed legacy schema.
BEGIN;
DO $guard$
BEGIN
 IF current_database() <> 'mmmsl_test' OR current_setting('mmmsl.sandbox',true) IS DISTINCT FROM 'on' THEN
   RAISE EXCEPTION 'MMMSL_SANDBOX_REQUIRED';
 END IF;
 IF to_regclass('public.vehicles') IS NOT NULL OR to_regclass('public.components') IS NOT NULL
    OR to_regclass('public.wear_records') IS NOT NULL THEN
   RAISE EXCEPTION 'FRESH_SANDBOX_REQUIRED';
 END IF;
END $guard$;
CREATE TABLE public.vehicles(id uuid PRIMARY KEY,vehicle_number text NOT NULL UNIQUE,total_mileage numeric);
CREATE TABLE public.components(id uuid PRIMARY KEY,vehicle_id uuid REFERENCES public.vehicles(id),component_type text NOT NULL,component_name text NOT NULL);
CREATE TABLE public.wear_records(id uuid PRIMARY KEY,component_id uuid REFERENCES public.components(id),measurement_date timestamptz NOT NULL,wear_value numeric(10,4) NOT NULL,notes text);
INSERT INTO public.vehicles VALUES('00000000-0000-0000-0000-000000000001','SIM-LEGACY-TRAIN',123456.78);
INSERT INTO public.components VALUES('00000000-0000-0000-0000-000000000002','00000000-0000-0000-0000-000000000001','wheel','SIM generic legacy wheelset');
INSERT INTO public.wear_records VALUES('00000000-0000-0000-0000-000000000003','00000000-0000-0000-0000-000000000002','2026-01-01T00:00:00+03:00',35.1234,'SIMULATED legacy value: unknown physical meaning; do not convert.');
CREATE TABLE public.sandbox_legacy_fingerprint(table_name text PRIMARY KEY,row_hash text NOT NULL);
INSERT INTO public.sandbox_legacy_fingerprint
 SELECT 'vehicles',md5(jsonb_agg(to_jsonb(t) ORDER BY id)::text) FROM public.vehicles t
 UNION ALL SELECT 'components',md5(jsonb_agg(to_jsonb(t) ORDER BY id)::text) FROM public.components t
 UNION ALL SELECT 'wear_records',md5(jsonb_agg(to_jsonb(t) ORDER BY id)::text) FROM public.wear_records t;
COMMIT;

