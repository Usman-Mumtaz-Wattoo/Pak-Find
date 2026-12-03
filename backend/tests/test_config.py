from app.core.config import Settings


def test_postgres_sslmode_is_normalized_for_asyncpg():
    url = "postgresql://db-user:test-password@db.example:5432/pakfind?sslmode=require&application_name=pakfind"

    assert Settings._normalize_async_uri(url) == (
        "postgresql+asyncpg://db-user:test-password@db.example:5432/pakfind?ssl=require&application_name=pakfind"
    )
