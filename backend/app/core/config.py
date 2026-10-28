from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "BuildLog API"
    environment: str = "development"
    frontend_origin: str = "http://localhost:5173"
    database_url: SecretStr | None = None
    session_cookie_name: str = "buildlog_session"
    session_lifetime_days: int = 7
    cookie_secure: bool = False
    openai_api_key: SecretStr | None = None
    openai_analysis_model: str = "gpt-6-luna"
    openai_transcription_model: str = "gpt-transcribe"
    openai_timeout_seconds: float = 90.0
    material_analysis_workers: int = 1
    material_analysis_lease_seconds: int = 300
    material_analysis_sweep_seconds: int = 15
    material_analysis_max_attempts: int = 3
    material_analysis_frame_count: int = 6
    material_analysis_max_output_tokens: int = 1200

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def sqlalchemy_database_url(self) -> str:
        if self.database_url is None:
            raise RuntimeError(
                "DATABASE_URL이 없습니다. backend/.env 파일과 Supabase Session "
                "pooler 연결 정보를 확인하세요."
            )

        raw_url = self.database_url.get_secret_value().strip()
        if not raw_url:
            raise RuntimeError(
                "DATABASE_URL이 비어 있습니다. backend/.env의 Supabase Session "
                "pooler 연결 정보를 확인하세요."
            )

        try:
            url = make_url(raw_url)
        except ArgumentError as error:
            raise RuntimeError(
                "DATABASE_URL 형식이 올바르지 않습니다. Supabase Session pooler의 "
                "URI 연결 문자열을 확인하세요."
            ) from error

        if self.environment.lower() == "test" and url.get_backend_name() == "sqlite":
            return raw_url

        if url.get_backend_name() not in {"postgres", "postgresql"}:
            raise RuntimeError(
                "DATABASE_URL은 PostgreSQL 연결이어야 합니다. 실제 서버는 SQLite로 "
                "자동 연결되지 않습니다."
            )

        if url.drivername in {"postgres", "postgresql"}:
            url = url.set(drivername="postgresql+psycopg")
        elif url.drivername != "postgresql+psycopg":
            raise RuntimeError(
                "DATABASE_URL 드라이버는 postgresql 또는 postgresql+psycopg 형식이어야 "
                "합니다."
            )

        if not all((url.username, url.host, url.database)):
            raise RuntimeError(
                "DATABASE_URL에 사용자 이름, 호스트와 데이터베이스 이름이 모두 있는지 "
                "확인하세요."
            )

        return url.render_as_string(hide_password=False)

    def openai_key_value(self) -> str | None:
        if self.openai_api_key is None:
            return None
        value = self.openai_api_key.get_secret_value().strip()
        return value or None


@lru_cache
def get_settings() -> Settings:
    return Settings()
