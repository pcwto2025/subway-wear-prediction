"""Initialize the Compose application's ORM tables before serving requests."""
import asyncio
from sqlalchemy import text

from app import models  # Register the ORM tables before creation.
from app.core.database import Base, engine


async def main():
    async with engine.begin() as connection:
        await connection.execute(text("SELECT pg_advisory_xact_lock(64731650)"))
        await connection.run_sync(Base.metadata.create_all)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
