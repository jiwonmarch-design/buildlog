from collections.abc import Generator
import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# Automated tests explicitly use isolated SQLite databases. Application runtime
# never falls back to SQLite when DATABASE_URL is missing or invalid.
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"

from app import models  # noqa: F401
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.services.material_storage import MaterialStorage, get_material_storage


@pytest.fixture
def material_upload_root(tmp_path: Path) -> Path:
    return tmp_path / "uploads"


@pytest.fixture
def test_database(
    tmp_path: Path,
    material_upload_root: Path,
) -> Generator[sessionmaker[Session], None, None]:
    database_path = tmp_path / "test.sqlite3"
    engine = create_engine(
        f"sqlite+pysqlite:///{database_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    testing_session = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )
    Base.metadata.create_all(engine)

    def override_get_db() -> Generator[Session, None, None]:
        with testing_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_material_storage] = lambda: MaterialStorage(material_upload_root)

    yield testing_session

    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()
