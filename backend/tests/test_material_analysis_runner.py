import asyncio
from pathlib import Path

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models.material import Material
from app.models.user import User
from app.services.material_analysis_runner import MaterialAnalysisRunner
from app.services.material_storage import MaterialStorage
from app.services.openai_analysis import FakeAnalysisProvider


def create_pending_material(
    session_factory: sessionmaker[Session],
    storage: MaterialStorage,
) -> int:
    with session_factory() as db:
        user = User(
            email="analysis-owner@example.com",
            password_hash="not-real",
            nickname="분석주인",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        relative_path = storage.new_relative_path(user.id, ".png")
        absolute_path = storage.resolve_stored_path(relative_path)
        storage.ensure_parent(absolute_path)
        Image.new("RGB", (200, 100), (49, 130, 246)).save(absolute_path, format="PNG")
        material = Material(
            user_id=user.id,
            title="분석 자료",
            memo=None,
            original_filename="analysis.png",
            stored_path=relative_path.as_posix(),
            media_type="image/png",
            size_bytes=absolute_path.stat().st_size,
            analysis_status="pending",
        )
        db.add(material)
        db.commit()
        db.refresh(material)
        return material.id


def runner_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "environment": "test",
        "database_url": "sqlite+pysqlite:///:memory:",
        "material_analysis_sweep_seconds": 1,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_runner_claims_once_and_saves_structured_result(
    test_database: sessionmaker[Session],
    material_upload_root: Path,
) -> None:
    storage = MaterialStorage(material_upload_root)
    material_id = create_pending_material(test_database, storage)
    provider = FakeAnalysisProvider()
    runner = MaterialAnalysisRunner(
        test_database,
        storage,
        runner_settings(),
        provider_factory=lambda: provider,
    )

    async def process_twice() -> None:
        await asyncio.gather(
            runner.process_material(material_id),
            runner.process_material(material_id),
        )

    asyncio.run(process_twice())

    with test_database() as db:
        material = db.get(Material, material_id)
        assert material is not None
        assert material.analysis_status == "succeeded"
        assert material.ai_summary == "테스트 요약"
        assert material.ai_details == {
            "details": "테스트 상세 설명",
            "key_points": ["핵심 항목"],
            "limitations": [],
        }
        assert material.analysis_model == "fake-analysis-model"
        assert material.analysis_attempts == 1
        assert material.analysis_lease_token is None
    assert provider.calls == 1


def test_runner_without_key_fails_only_analysis(
    test_database: sessionmaker[Session],
    material_upload_root: Path,
) -> None:
    storage = MaterialStorage(material_upload_root)
    material_id = create_pending_material(test_database, storage)
    runner = MaterialAnalysisRunner(test_database, storage, runner_settings())

    asyncio.run(runner.process_material(material_id))

    with test_database() as db:
        material = db.scalar(select(Material).where(Material.id == material_id))
        assert material is not None
        assert material.analysis_status == "failed"
        assert material.analysis_error_code == "config_error"
        assert storage.resolve_stored_path(material.stored_path).is_file()
