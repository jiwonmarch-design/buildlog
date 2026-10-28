import asyncio
from datetime import timedelta
import os
from pathlib import Path

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models.material import Material
from app.models.user import User
from app.main import app
from app.services.material_storage import MaterialStorage, UnsafeStoragePathError


PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"buildlog"
JPEG_BYTES = b"\xff\xd8\xff\xe0buildlog\xff\xd9"
MP4_BYTES = b"\x00\x00\x00\x18ftypisom" + b"buildlog"


async def authenticate(
    client: AsyncClient,
    *,
    email: str = "material-owner@example.com",
    nickname: str = "자료주인",
) -> None:
    signup = await client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "password123",
            "nickname": nickname,
        },
    )
    assert signup.status_code == 201
    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": "password123"},
    )
    assert login.status_code == 200


def create_user(db: Session) -> User:
    user = User(
        email="material-owner@example.com",
        password_hash="not-a-real-password-hash",
        nickname="자료주인",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_material_model_persists_metadata(
    test_database: sessionmaker[Session],
) -> None:
    with test_database() as db:
        user = create_user(db)
        material = Material(
            user_id=user.id,
            title="API 정리",
            memo=None,
            original_filename="api.png",
            stored_path=f"materials/{user.id}/file.png",
            media_type="image/png",
            size_bytes=8,
        )
        db.add(material)
        db.commit()

        saved = db.scalar(select(Material))
        assert saved is not None
        assert saved.user_id == user.id
        assert saved.title == "API 정리"


@pytest.mark.parametrize(
    ("media_type", "size_bytes"),
    [("text/plain", 8), ("image/png", 0)],
)
def test_material_model_constraints(
    test_database: sessionmaker[Session],
    media_type: str,
    size_bytes: int,
) -> None:
    with test_database() as db:
        user = create_user(db)
        db.add(
            Material(
                user_id=user.id,
                title="잘못된 자료",
                original_filename="invalid.bin",
                stored_path=f"materials/{user.id}/{media_type.replace('/', '-')}-{size_bytes}.bin",
                media_type=media_type,
                size_bytes=size_bytes,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()


def test_material_storage_keeps_paths_inside_root(tmp_path: Path) -> None:
    storage = MaterialStorage(tmp_path / "uploads")
    storage.ensure_directories()

    relative = storage.new_relative_path(7, ".jpeg")
    assert relative.parts[:2] == ("materials", "7")
    assert relative.suffix == ".jpg"
    assert storage.resolve_stored_path(relative).is_relative_to(storage.root)

    with pytest.raises(UnsafeStoragePathError):
        storage.resolve_stored_path("../outside.png")


def test_material_storage_cleans_only_stale_temporary_files(tmp_path: Path) -> None:
    storage = MaterialStorage(tmp_path / "uploads")
    storage.ensure_directories()
    stale = storage.temp_dir / "stale.part"
    fresh = storage.trash_dir / "fresh"
    stale.write_bytes(b"old")
    fresh.write_bytes(b"new")
    old_time = stale.stat().st_mtime - 7200
    os.utime(stale, (old_time, old_time))

    assert storage.cleanup_stale_files(timedelta(hours=1)) == 1
    assert not stale.exists()
    assert fresh.exists()


def test_upload_material_stores_file_and_trimmed_metadata(
    test_database: sessionmaker[Session],
    material_upload_root: Path,
) -> None:
    async def scenario() -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await authenticate(client)
            response = await client.post(
                "/api/materials",
                data={"title": "  API 캡처  ", "memo": "복습 메모"},
                files={"file": ("capture.png", PNG_BYTES, "image/png")},
            )

        assert response.status_code == 201
        body = response.json()
        assert body["title"] == "API 캡처"
        assert body["memo"] == "복습 메모"
        assert body["media_type"] == "image/png"
        assert body["media_kind"] == "image"
        assert body["size_bytes"] == len(PNG_BYTES)
        assert body["file_url"].endswith("/file")
        assert body["created_at"].endswith("Z")
        assert body["analysis_status"] == "pending"
        assert body["ai_summary"] is None
        assert "stored_path" not in body
        assert "analysis_lease_token" not in body

    asyncio.run(scenario())

    with test_database() as db:
        material = db.scalar(select(Material))
        assert material is not None
        stored_file = material_upload_root / material.stored_path
        assert stored_file.read_bytes() == PNG_BYTES


def test_upload_material_requires_authentication(
    test_database: sessionmaker[Session],
) -> None:
    async def scenario() -> None:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.post(
                "/api/materials",
                data={"title": "로그인 필요"},
                files={"file": ("capture.png", PNG_BYTES, "image/png")},
            )
        assert response.status_code == 401

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("data", "files", "expected_status"),
    [
        ({"title": "   "}, [("file", ("capture.png", PNG_BYTES, "image/png"))], 422),
        ({"title": "x" * 101}, [("file", ("capture.png", PNG_BYTES, "image/png"))], 422),
        (
            {"title": "복수 파일"},
            [
                ("file", ("first.png", PNG_BYTES, "image/png")),
                ("file", ("second.png", PNG_BYTES, "image/png")),
            ],
            422,
        ),
        ({"title": "위조 파일"}, [("file", ("fake.png", b"not-png", "image/png"))], 422),
        ({"title": "MIME 불일치"}, [("file", ("fake.png", PNG_BYTES, "image/jpeg"))], 422),
        (
            {"title": "크기 초과"},
            [("file", ("large.png", b"\x89PNG\r\n\x1a\n" + b"x" * (5 * 1024 * 1024), "image/png"))],
            413,
        ),
    ],
)
def test_upload_material_rejects_invalid_input_without_artifacts(
    test_database: sessionmaker[Session],
    material_upload_root: Path,
    data: dict[str, str],
    files: list[tuple[str, tuple[str, bytes, str]]],
    expected_status: int,
) -> None:
    async def scenario() -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await authenticate(client)
            response = await client.post("/api/materials", data=data, files=files)
        assert response.status_code == expected_status

    asyncio.run(scenario())

    with test_database() as db:
        assert db.scalar(select(Material)) is None
    stored_files = [path for path in material_upload_root.rglob("*") if path.is_file()]
    assert stored_files == []


def test_list_original_and_delete_are_private_to_owner(
    test_database: sessionmaker[Session],
    material_upload_root: Path,
) -> None:
    async def scenario() -> tuple[int, Path]:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as owner:
            await authenticate(owner)
            image = await owner.post(
                "/api/materials",
                data={"title": "이미지 자료"},
                files={"file": ("diagram.jpg", JPEG_BYTES, "image/jpeg")},
            )
            video = await owner.post(
                "/api/materials",
                data={"title": "영상 자료"},
                files={"file": ("practice.mp4", MP4_BYTES, "video/mp4")},
            )
            assert image.status_code == 201
            assert video.status_code == 201
            image_id = image.json()["id"]
            assert image.json()["analysis_status"] == "pending"

            image_list = await owner.get("/api/materials", params={"kind": "image"})
            assert image_list.status_code == 200
            assert [item["title"] for item in image_list.json()["items"]] == ["이미지 자료"]
            assert image_list.json()["counts"] == {"all": 2, "image": 1, "video": 1}

            video_list = await owner.get("/api/materials", params={"kind": "video"})
            assert [item["title"] for item in video_list.json()["items"]] == ["영상 자료"]
            assert (await owner.get("/api/materials", params={"kind": "audio"})).status_code == 422

            original = await owner.get(f"/api/materials/{image_id}/file")
            assert original.status_code == 200
            assert original.content == JPEG_BYTES
            assert original.headers["content-type"] == "image/jpeg"
            assert original.headers["cache-control"] == "private, no-store"
            assert original.headers["x-content-type-options"] == "nosniff"
            assert original.headers["content-disposition"].startswith("inline")

            with test_database() as db:
                stored_path = db.get(Material, image_id).stored_path
            absolute_path = material_upload_root / stored_path
            assert absolute_path.exists()

            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as other:
                await authenticate(other, email="other@example.com", nickname="다른사용자")
                assert (await other.get("/api/materials")).json()["counts"]["all"] == 0
                assert (await other.get(f"/api/materials/{image_id}/file")).status_code == 404
                assert (await other.get(f"/api/materials/{image_id}/analysis")).status_code == 404
                assert (await other.post(f"/api/materials/{image_id}/analysis")).status_code == 404
                assert (await other.delete(f"/api/materials/{image_id}")).status_code == 404

            deleted = await owner.delete(f"/api/materials/{image_id}")
            assert deleted.status_code == 204
            assert not absolute_path.exists()
            assert (await owner.get(f"/api/materials/{image_id}/file")).status_code == 404
            return image_id, absolute_path

    image_id, absolute_path = asyncio.run(scenario())
    with test_database() as db:
        assert db.get(Material, image_id) is None
    assert not absolute_path.exists()


def test_missing_material_file_is_not_returned_and_can_be_deleted(
    test_database: sessionmaker[Session],
    material_upload_root: Path,
) -> None:
    async def scenario() -> int:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await authenticate(client)
            created = await client.post(
                "/api/materials",
                data={"title": "유실 파일"},
                files={"file": ("missing.png", PNG_BYTES, "image/png")},
            )
            material_id = created.json()["id"]
            with test_database() as db:
                stored_path = db.get(Material, material_id).stored_path
            (material_upload_root / stored_path).unlink()

            assert (await client.get(f"/api/materials/{material_id}/file")).status_code == 500
            assert (await client.delete(f"/api/materials/{material_id}")).status_code == 204
            return material_id

    material_id = asyncio.run(scenario())
    with test_database() as db:
        assert db.get(Material, material_id) is None


def test_owner_can_retry_failed_analysis(
    test_database: sessionmaker[Session],
) -> None:
    async def scenario() -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await authenticate(client)
            created = await client.post(
                "/api/materials",
                data={"title": "재시도 자료"},
                files={"file": ("retry.png", PNG_BYTES, "image/png")},
            )
            material_id = created.json()["id"]
            with test_database() as db:
                material = db.get(Material, material_id)
                material.analysis_status = "failed"
                material.analysis_attempts = 3
                material.analysis_error_code = "provider_error"
                db.commit()

            retry = await client.post(f"/api/materials/{material_id}/analysis")
            assert retry.status_code == 202
            assert retry.json()["analysis_status"] == "pending"
            assert "analysis_error_code" not in retry.json()

        with test_database() as db:
            material = db.get(Material, material_id)
            assert material.analysis_attempts == 0
            assert material.analysis_error_code is None

    asyncio.run(scenario())
