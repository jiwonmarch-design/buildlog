import pytest

from app.core.config import Settings


def test_database_url_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    settings = Settings(_env_file=None)

    with pytest.raises(RuntimeError, match="DATABASE_URL이 없습니다"):
        settings.sqlalchemy_database_url()


def test_development_does_not_fall_back_to_sqlite() -> None:
    settings = Settings(
        environment="development",
        database_url="sqlite+pysqlite:///local.sqlite3",
        _env_file=None,
    )

    with pytest.raises(RuntimeError, match="SQLite로 자동 연결되지 않습니다"):
        settings.sqlalchemy_database_url()


def test_plain_postgresql_url_uses_psycopg_driver() -> None:
    settings = Settings(
        environment="development",
        database_url=(
            "postgresql://session-user:not-a-real-password@"
            "session-pooler.example.invalid:5432/postgres?sslmode=require"
        ),
        _env_file=None,
    )

    database_url = settings.sqlalchemy_database_url()

    assert database_url.startswith("postgresql+psycopg://")
    assert "sslmode=require" in database_url
    assert "not-a-real-password" not in repr(settings)


def test_openai_key_is_optional_and_secret() -> None:
    without_key = Settings(_env_file=None)
    assert without_key.openai_key_value() is None

    with_key = Settings(openai_api_key="  test-secret-value  ", _env_file=None)
    assert with_key.openai_key_value() == "test-secret-value"
    assert "test-secret-value" not in repr(with_key)
    assert with_key.openai_analysis_model == "gpt-6-luna"
