-- Exercise the installed trigger on a disposable PostgreSQL fixture; undo all test writes.
BEGIN;
DO $test$
DECLARE
    pair text[];
    v uuid;
    legacy text;
    api text;
    a text;
    b text;
    old_value text;
    command text;
BEGIN
    INSERT INTO vehicles(vehicle_code, line_number, commissioning_date)
        VALUES ('SIM-CONFLICT-TEST', 'L1', '2020-01-01') RETURNING id INTO v;
    FOREACH pair SLICE 1 IN ARRAY ARRAY[
        ['vehicle_number','vehicle_code','SIM-A','SIM-B'],
        ['line','line_number','L2','L3'],
        ['commission_date','commissioning_date','2021-01-01','2022-01-01']
    ] LOOP
        legacy := pair[1]; api := pair[2]; a := pair[3]; b := pair[4];
        EXECUTE format('SELECT %I::text FROM vehicles WHERE id=$1', api) INTO old_value USING v;
        FOREACH command IN ARRAY ARRAY[
            format('UPDATE vehicles SET %I=%L,%I=%L WHERE id=%L',legacy,a,api,b,v),
            format('UPDATE vehicles SET %I=%L,%I=%L WHERE id=%L',legacy,old_value,api,b,v),
            format('UPDATE vehicles SET %I=%L,%I=%L WHERE id=%L',legacy,a,api,old_value,v),
            format('INSERT INTO vehicles(%I,%I) VALUES (%L,%L)',legacy,api,a,b)
        ] LOOP
            BEGIN
                EXECUTE command;
                RAISE EXCEPTION 'conflict accepted: %', command;
            EXCEPTION WHEN check_violation THEN
                IF SQLERRM NOT LIKE 'Conflicting %' THEN RAISE; END IF;
            END;
        END LOOP;
        EXECUTE format('UPDATE vehicles SET %I=%L WHERE id=%L',legacy,a,v);
        EXECUTE format('SELECT %I::text FROM vehicles WHERE id=$1',api) INTO old_value USING v;
        IF old_value IS DISTINCT FROM a THEN RAISE EXCEPTION 'legacy write lost'; END IF;
        EXECUTE format('UPDATE vehicles SET %I=%L,%I=%L WHERE id=%L',legacy,b,api,b,v);
        EXECUTE format('SELECT %I::text FROM vehicles WHERE id=$1',legacy) INTO old_value USING v;
        IF old_value IS DISTINCT FROM b THEN RAISE EXCEPTION 'matched write lost'; END IF;
    END LOOP;
END $test$;
ROLLBACK;
