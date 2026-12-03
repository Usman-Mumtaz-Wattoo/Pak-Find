import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import settings
from app.core.database import engine, get_db
from app.models.base import Base, TimestampMixin


@pytest.mark.asyncio
async def test_async_engine_initialization():
    """Verify that the async engine is configured properly with asyncpg."""
    assert isinstance(engine, AsyncEngine)
    assert engine.url.get_backend_name() == "postgresql"
    assert engine.url.get_driver_name() == "asyncpg"
    assert engine.url.database == settings.POSTGRES_DB


@pytest.mark.asyncio
async def test_get_db_dependency():
    """Verify that the get_db generator yields an AsyncSession instance."""
    generator = get_db()
    session = await anext(generator)
    try:
        assert isinstance(session, AsyncSession)
    finally:
        # Complete the generator teardown
        try:
            await anext(generator)
        except StopAsyncIteration:
            pass


@pytest.mark.integration
@pytest.mark.asyncio
async def test_database_select_one(db_session: AsyncSession):
    """Verify execution of baseline SQL query over async connection."""
    result = await db_session.execute(text("SELECT 1"))
    value = result.scalar()
    assert value == 1


def test_base_and_timestamp_mixin():
    """Verify that Base and TimestampMixin are correctly defined with mapped columns."""
    assert hasattr(Base, "metadata")
    assert hasattr(TimestampMixin, "created_at")
    assert hasattr(TimestampMixin, "updated_at")
    assert TimestampMixin.created_at.column.type.timezone is True
    assert TimestampMixin.updated_at.column.type.timezone is True
