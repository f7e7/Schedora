import pytest
from pydantic import SecretStr

from schedora.config import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment="test",
        database_url=SecretStr("postgresql+psycopg://test@localhost/test"),
        redis_url=SecretStr("redis://localhost:6379/0"),
    )
