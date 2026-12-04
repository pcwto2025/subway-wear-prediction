"""Run against a new disposable PostgreSQL 15 database populated with the original init.sql."""
import asyncio
import os
from pathlib import Path

import asyncpg

ROOT = Path(__file__).resolve().parents[1]


async def snapshot(db):
    # Compare every original vehicle column and every row in these dependent tables.
    result = {}
    for table in ('vehicles', 'components', 'wear_records', 'maintenance_records', 'vehicle_overview'):
        rows = await db.fetch(f'SELECT * FROM public.{table}')
        result[table] = {row['id' if table != 'vehicle_overview' else 'vehicle_number']: dict(row) for row in rows}
    return result


async def main():
    db = await asyncpg.connect(os.environ['TEST_DATABASE_URL'])
    try:
        if await db.fetchval('SELECT current_database()') != 'mmmsl_upgrade_test':
            raise RuntimeError('Use a disposable database named mmmsl_upgrade_test')
        before = await snapshot(db)
        assert before['vehicles'] and before['wear_records']
        migration = (ROOT / 'migrations/005_legacy_vehicle_api.sql').read_text()
        await db.execute(migration)
        after = await snapshot(db)
        for table, rows in before.items():
            assert rows.keys() == after[table].keys()
            for key, record in rows.items():
                assert all(after[table][key][name] == value for name, value in record.items())
        try:
            await db.execute(migration)
        except asyncpg.RaiseError as exc:
            assert '005_ALREADY_UPGRADED_OR_CUSTOM_LAYOUT' in str(exc)
            await db.execute('ROLLBACK')
        else:
            raise AssertionError('duplicate migration was accepted')
        async with db.transaction():
            key = await db.fetchval("""INSERT INTO vehicles(vehicle_code,line_number,commissioning_date,status)
                                       VALUES('SIM-UPGRADE','L1',date '2020-02-01',$1::varchar) RETURNING id""", 'active')
            await db.execute("UPDATE vehicles SET line='L2' WHERE id=$1", key)
            assert await db.fetchval('SELECT line_number FROM vehicles WHERE id=$1', key) == 'L2'
            await db.execute("UPDATE vehicles SET vehicle_code='SIM-RENAMED' WHERE id=$1", key)
            assert await db.fetchval('SELECT vehicle_number FROM vehicles WHERE id=$1', key) == 'SIM-RENAMED'
            try:
                async with db.transaction():
                    await db.execute('UPDATE vehicles SET status=$1::varchar WHERE id=$2', 'invalid', key)
            except asyncpg.InvalidTextRepresentationError:
                pass
            else:
                raise AssertionError('invalid status was accepted')
        print('PASS original column values, row identities, timestamps, view, replay refusal, alias writes and enum validation')
        print({table: len(rows) for table, rows in before.items()})
    finally:
        await db.close()


if __name__ == '__main__':
    asyncio.run(main())
