import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient


@pytest.fixture(scope="session")
def test_db(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    path = tmp_path_factory.mktemp("db") / "test.sqlite"
    with pytest.MonkeyPatch.context() as env:
        env.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{path}")
        env.setenv("JWT_SECRET", secrets.token_hex(32))
        env.setenv("API_PASSWORD", secrets.token_hex(16))
        yield path


@pytest.fixture
def client(test_db: Path) -> Iterator[TestClient]:
    from app.db import engine
    from app.main import app

    assert engine.url.database == str(test_db)
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as client:
        yield client
    test_db.unlink()
