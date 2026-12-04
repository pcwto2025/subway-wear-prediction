"""Prediction routes exercised through the ASGI app with isolated SQLite tables."""
import unittest
from datetime import date
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base, get_db
from app.main import app
from app.models.prediction import PredictionResult, WearPrediction, WheelsetStatistics
from app.models.vehicle import Vehicle
from app.services.prediction_service import PredictionService


class PredictionRoutes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        self.sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with engine.begin() as connection:
            tables = [m.__table__ for m in (Vehicle, WheelsetStatistics, WearPrediction, PredictionResult)]
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=tables))
        async with self.sessions.begin() as session:
            for code in ("SIM-A", "SIM-B"):
                vehicle = Vehicle(vehicle_code=code, model="SIM", line_number="SIM",
                                  manufacture_date=date.today(), commissioning_date=date.today(),
                                  total_mileage=0)
                session.add(vehicle)
                await session.flush()
                if code == "SIM-A":
                    self.vehicle_id = str(vehicle.id)
                    session.add(WheelsetStatistics(vehicle_id=vehicle.id, wheelset_position="A1",
                                                   current_diameter=842, inspection_date=date.today()))

        async def isolated_db():
            async with self.sessions() as session:
                yield session

        self.enterContext(patch.dict(app.dependency_overrides, {get_db: isolated_db}))
        self.client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test/api/v1/predictions/"))

    async def test_dimension_units_and_uuid(self):
        for identifier in (self.vehicle_id, "SIM-A"):
            response = await self.client.post("single", json={"vehicle_id": identifier,
                                              "daily_mileage_km": 200, "prediction_horizon_days": 100})
            self.assertEqual(response.status_code, 200, response.text)
            result = response.json()
            wheel, brake, _ = result["predictions"]
            self.assertEqual(wheel["remaining_life_mileage"], 400000)
            self.assertEqual(wheel["remaining_life_days"], 2000)
            self.assertEqual(wheel["predicted_wear"], 841.9)
            self.assertEqual(wheel["component_position"], "A1")
            self.assertGreater(brake["remaining_life_days"], 1)
            self.assertEqual(result["risk_level"], "low")
            self.assertIsNone(result["overall_confidence"])

    async def test_mixed_batch(self):
        result = (await self.client.post("batch", json={"vehicle_ids": ["missing", "SIM-B", "SIM-A"]})).json()
        self.assertEqual((result["requested"], result["total"], result["failed"]), (3, 1, 2))
        self.assertEqual([(f["vehicle_id"], f["status_code"]) for f in result["failures"]],
                         [("missing", 404), ("SIM-B", 422)])

    async def test_exact_limit_has_zero_margin(self):
        async with self.sessions.begin() as session:
            stats = (await session.scalars(select(WheelsetStatistics))).one()
            stats.current_diameter = 840
        response = await self.client.post("single", json={"vehicle_id": "SIM-A"})
        self.assertEqual(response.status_code, 200)
        wheel = response.json()["predictions"][0]
        self.assertEqual((wheel["remaining_life_days"], wheel["remaining_life_mileage"]), (0, 0))

    async def test_all_failed_batch(self):
        response = await self.client.post("batch", json={"vehicle_ids": ["SIM-B", "missing"]})
        report = response.json()
        self.assertEqual((report["requested"], report["total"], report["failed"]), (2, 0, 2))

    async def test_failed_summary_rolls_back_details(self):
        with patch.object(PredictionService, "create_prediction_result", side_effect=RuntimeError("simulated")):
            result = await self.client.post("batch", json={"vehicle_ids": ["SIM-A"]})
        self.assertEqual(result.json()["failures"][0]["status_code"], 500)
        async with self.sessions() as session:
            self.assertEqual(await session.scalar(select(func.count()).select_from(WearPrediction)), 0)
