import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_root(client: AsyncClient):
    response = await client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["project"] == "PakFind API"
    assert data["version"] == "1.0.0"
    assert data["status"] == "running"
    assert "environment" not in data


@pytest.mark.asyncio
async def test_health_check(client: AsyncClient):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data == {
        "status": "healthy",
        "project": "PakFind API",
        "version": "1.0.0",
    }


@pytest.mark.asyncio
async def test_api_v1_health_check(client: AsyncClient):
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data == {
        "status": "healthy",
        "project": "PakFind API",
        "version": "1.0.0",
    }
