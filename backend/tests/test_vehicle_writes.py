"""Vehicle write contract through real HTTP handlers and an isolated ORM database."""
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import get_db
from app.main import app
from app.models.vehicle import Vehicle
from app.services.vehicle_service import VehicleService


class VehicleWrites(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.run_sync(Vehicle.__table__.create)
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        async def isolated_db():
            async with sessions() as session:
                yield session

        self.enterContext(patch.dict(app.dependency_overrides, {get_db: isolated_db}))
        self.client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test/api/v1/vehicles/"))
        self.vehicle = dict(vehicle_code="SIM-A", model="SIM", line_number="L1",
                            manufacture_date="2020-01-01", commissioning_date="2020-02-01",
                            total_mileage=0, status="active")
        response = await self.client.post("", json=self.vehicle)
        self.assertEqual(response.status_code, 200, response.text)
        self.identifier = response.json()["id"]

    async def test_invalid_and_conflicting_writes(self):
        for payload in ({"line_number": None}, {"status": "invalid"},
                        {"vehicle_code": "A", "vehicle_number": "B"}):
            with self.subTest(payload=payload):
                self.assertEqual((await self.client.put(self.identifier, json=payload)).status_code, 422)
        result = await self.client.post("", json={**self.vehicle, "status": "invalid"})
        self.assertEqual(result.status_code, 422)
        self.assertNotIn("INSERT INTO", result.text)
        stored = (await self.client.get(self.identifier)).json()
        for field, value in self.vehicle.items():
            self.assertEqual(stored[field], value)

    async def test_duplicate_and_followup_write(self):
        self.assertEqual((await self.client.post("", json=self.vehicle)).status_code, 409)
        other = await self.client.post("", json={**self.vehicle, "vehicle_code": "SIM-B"})
        other_id = other.json()["id"]
        duplicate = await self.client.put(other_id, json={"vehicle_number": "SIM-A"})
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual((await self.client.get(other_id)).json()["vehicle_code"], "SIM-B")
        updated = await self.client.put(other_id, json={"line": "L2"})
        self.assertEqual(updated.json()["line_number"], "L2")

    async def test_unexpected_exception_stays_server_side(self):
        with patch.object(VehicleService, "create_vehicle", side_effect=RuntimeError("private SQL detail")):
            result = await self.client.post("", json=self.vehicle)
        self.assertEqual(result.status_code, 500)
        self.assertNotIn("private SQL detail", result.text)
