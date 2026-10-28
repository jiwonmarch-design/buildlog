import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
import re
from uuid import uuid4

from fastapi import UploadFile

from app.core.config import BACKEND_DIR


DEFAULT_UPLOAD_ROOT = BACKEND_DIR / "uploads"
CHUNK_SIZE = 64 * 1024
IMAGE_MAX_BYTES = 5 * 1024 * 1024
VIDEO_MAX_BYTES = 30 * 1024 * 1024
ALLOWED_FILES = {
    ".png": ("image/png", IMAGE_MAX_BYTES, "png"),
    ".jpg": ("image/jpeg", IMAGE_MAX_BYTES, "jpg"),
    ".jpeg": ("image/jpeg", IMAGE_MAX_BYTES, "jpg"),
    ".mp4": ("video/mp4", VIDEO_MAX_BYTES, "mp4"),
}


class UnsafeStoragePathError(ValueError):
    pass


class MaterialValidationError(ValueError):
    def __init__(self, message: str, *, status_code: int = 422, field: str = "file") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.field = field


@dataclass(frozen=True)
class StoredMaterialFile:
    original_filename: str
    stored_path: str
    absolute_path: Path
    media_type: str
    size_bytes: int


class MaterialStorage:
    def __init__(self, root: Path = DEFAULT_UPLOAD_ROOT) -> None:
        self.root = root.resolve()
        self.temp_dir = self.root / ".tmp"
        self.trash_dir = self.root / ".trash"
        self.materials_dir = self.root / "materials"

    def ensure_directories(self) -> None:
        for directory in (self.temp_dir, self.trash_dir, self.materials_dir):
            directory.mkdir(parents=True, exist_ok=True)

    def new_temp_path(self) -> Path:
        self.ensure_directories()
        return self.temp_dir / f"{uuid4().hex}.part"

    def new_relative_path(self, user_id: int, extension: str) -> Path:
        safe_extension = extension.lower().lstrip(".")
        if safe_extension == "jpeg":
            safe_extension = "jpg"
        if safe_extension not in {"png", "jpg", "mp4"}:
            raise ValueError("허용되지 않은 저장 확장자입니다.")
        return Path("materials") / str(user_id) / f"{uuid4().hex}.{safe_extension}"

    def resolve_stored_path(self, stored_path: str | Path) -> Path:
        candidate = (self.root / stored_path).resolve()
        if not candidate.is_relative_to(self.root):
            raise UnsafeStoragePathError("업로드 폴더 밖의 경로에는 접근할 수 없습니다.")
        return candidate

    def ensure_parent(self, path: Path) -> None:
        resolved = path.resolve()
        if not resolved.is_relative_to(self.root):
            raise UnsafeStoragePathError("업로드 폴더 밖의 경로에는 접근할 수 없습니다.")
        resolved.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def safe_original_filename(filename: str | None, media_type: str) -> str:
        normalized = (filename or "").replace("\\", "/")
        basename = Path(normalized).name
        basename = re.sub(r"[\x00-\x1f\x7f]", "", basename).strip()
        if not basename:
            fallback = {"image/png": "image.png", "image/jpeg": "image.jpg", "video/mp4": "video.mp4"}
            return fallback[media_type]
        if len(basename) <= 255:
            return basename
        suffix = Path(basename).suffix[:20]
        return f"{Path(basename).stem[: 255 - len(suffix)]}{suffix}"

    @staticmethod
    def validate_signature(path: Path, media_type: str) -> bool:
        with path.open("rb") as uploaded:
            header = uploaded.read(16)
            if media_type == "image/png":
                return header.startswith(b"\x89PNG\r\n\x1a\n")
            if media_type == "image/jpeg":
                if not header.startswith(b"\xff\xd8\xff"):
                    return False
                uploaded.seek(-2, os.SEEK_END)
                return uploaded.read(2) == b"\xff\xd9"
            if media_type == "video/mp4":
                return len(header) >= 12 and header[4:8] == b"ftyp"
        return False

    async def save_upload(self, upload: UploadFile, user_id: int) -> StoredMaterialFile:
        original_name = upload.filename or ""
        extension = Path(original_name.replace("\\", "/")).suffix.lower()
        file_rule = ALLOWED_FILES.get(extension)
        if file_rule is None:
            raise MaterialValidationError("PNG, JPG 또는 MP4 파일만 업로드할 수 있습니다.")

        expected_type, max_bytes, stored_extension = file_rule
        if upload.content_type != expected_type:
            raise MaterialValidationError("파일 확장자와 MIME 형식이 일치하지 않습니다.")

        temp_path = self.new_temp_path()
        size_bytes = 0
        final_path: Path | None = None

        try:
            with temp_path.open("wb") as destination:
                while chunk := await upload.read(CHUNK_SIZE):
                    size_bytes += len(chunk)
                    if size_bytes > max_bytes:
                        raise MaterialValidationError(
                            "허용된 파일 크기를 초과했습니다.",
                            status_code=413,
                        )
                    destination.write(chunk)

            if size_bytes == 0:
                raise MaterialValidationError("빈 파일은 업로드할 수 없습니다.")
            if not self.validate_signature(temp_path, expected_type):
                raise MaterialValidationError("파일의 실제 형식을 확인할 수 없습니다.")

            relative_path = self.new_relative_path(user_id, stored_extension)
            final_path = self.resolve_stored_path(relative_path)
            self.ensure_parent(final_path)
            temp_path.replace(final_path)

            return StoredMaterialFile(
                original_filename=self.safe_original_filename(original_name, expected_type),
                stored_path=relative_path.as_posix(),
                absolute_path=final_path,
                media_type=expected_type,
                size_bytes=size_bytes,
            )
        except Exception:
            temp_path.unlink(missing_ok=True)
            if final_path is not None:
                final_path.unlink(missing_ok=True)
            raise
        finally:
            await upload.close()

    @staticmethod
    def remove_file(path: Path) -> None:
        path.unlink(missing_ok=True)

    def stage_for_deletion(self, original_path: Path) -> Path | None:
        resolved = original_path.resolve()
        if not resolved.is_relative_to(self.root):
            raise UnsafeStoragePathError("업로드 폴더 밖의 경로에는 접근할 수 없습니다.")
        if not resolved.exists():
            return None
        if not resolved.is_file():
            raise UnsafeStoragePathError("저장 경로가 파일이 아닙니다.")

        self.ensure_directories()
        trash_path = self.trash_dir / uuid4().hex
        resolved.replace(trash_path)
        return trash_path

    def restore_staged_file(self, trash_path: Path, original_path: Path) -> None:
        resolved_trash = trash_path.resolve()
        resolved_original = original_path.resolve()
        if not resolved_trash.is_relative_to(self.trash_dir.resolve()):
            raise UnsafeStoragePathError("격리 폴더 밖의 경로에는 접근할 수 없습니다.")
        if not resolved_original.is_relative_to(self.root):
            raise UnsafeStoragePathError("업로드 폴더 밖의 경로에는 접근할 수 없습니다.")
        self.ensure_parent(resolved_original)
        resolved_trash.replace(resolved_original)

    def finalize_deletion(self, trash_path: Path) -> None:
        resolved = trash_path.resolve()
        if not resolved.is_relative_to(self.trash_dir.resolve()):
            raise UnsafeStoragePathError("격리 폴더 밖의 경로에는 접근할 수 없습니다.")
        resolved.unlink(missing_ok=True)

    def cleanup_stale_files(self, max_age: timedelta = timedelta(hours=1)) -> int:
        self.ensure_directories()
        cutoff = datetime.now(UTC).timestamp() - max_age.total_seconds()
        removed = 0
        for directory in (self.temp_dir, self.trash_dir):
            for candidate in directory.iterdir():
                resolved = candidate.resolve()
                if resolved.parent != directory.resolve() or not resolved.is_file():
                    continue
                if resolved.stat().st_mtime < cutoff:
                    resolved.unlink()
                    removed += 1
        return removed


material_storage = MaterialStorage()


def get_material_storage() -> MaterialStorage:
    return material_storage
