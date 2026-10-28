import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models.material import Material
from app.models.user import User
from app.schemas.materials import MaterialCounts, MaterialListResponse, MaterialResponse
from app.services.material_storage import (
    MaterialStorage,
    MaterialValidationError,
    get_material_storage,
)
from app.services.material_analysis_runner import material_analysis_runner

router = APIRouter(prefix="/api/materials", tags=["materials"])
logger = logging.getLogger(__name__)


def normalize_form_fields(title: str, memo: str | None) -> tuple[str, str | None]:
    normalized_title = title.strip()
    if not 1 <= len(normalized_title) <= 100:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"field": "title", "message": "제목은 공백 제거 후 1자 이상 100자 이하여야 합니다."},
        )
    if memo is not None and len(memo) > 1000:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"field": "memo", "message": "메모는 1,000자 이하여야 합니다."},
        )
    return normalized_title, memo if memo else None


@router.post("", response_model=MaterialResponse, status_code=status.HTTP_201_CREATED)
async def create_material(
    title: Annotated[str, Form()],
    file: Annotated[list[UploadFile], File()],
    memo: Annotated[str | None, Form()] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: MaterialStorage = Depends(get_material_storage),
) -> MaterialResponse:
    normalized_title, normalized_memo = normalize_form_fields(title, memo)
    if len(file) != 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"field": "file", "message": "자료당 파일을 한 개만 선택해야 합니다."},
        )

    try:
        stored = await storage.save_upload(file[0], current_user.id)
    except MaterialValidationError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail={"field": error.field, "message": error.message},
        ) from error

    material = Material(
        user_id=current_user.id,
        title=normalized_title,
        memo=normalized_memo,
        original_filename=stored.original_filename,
        stored_path=stored.stored_path,
        media_type=stored.media_type,
        size_bytes=stored.size_bytes,
        analysis_status="pending",
    )
    db.add(material)
    try:
        db.commit()
        db.refresh(material)
    except Exception:
        db.rollback()
        storage.remove_file(stored.absolute_path)
        raise

    material_analysis_runner.enqueue_nowait(material.id)

    return MaterialResponse.from_material(material)


@router.get("", response_model=MaterialListResponse)
def list_materials(
    kind: Annotated[Literal["all", "image", "video"], Query()] = "all",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MaterialListResponse:
    owner_filter = Material.user_id == current_user.id
    query = select(Material).where(owner_filter)
    if kind == "image":
        query = query.where(Material.media_type.in_(("image/png", "image/jpeg")))
    elif kind == "video":
        query = query.where(Material.media_type == "video/mp4")

    materials = list(
        db.scalars(query.order_by(Material.created_at.desc(), Material.id.desc())).all()
    )
    all_count = db.scalar(select(func.count(Material.id)).where(owner_filter)) or 0
    image_count = db.scalar(
        select(func.count(Material.id)).where(
            owner_filter,
            Material.media_type.in_(("image/png", "image/jpeg")),
        )
    ) or 0
    video_count = db.scalar(
        select(func.count(Material.id)).where(
            owner_filter,
            Material.media_type == "video/mp4",
        )
    ) or 0

    return MaterialListResponse(
        items=[MaterialResponse.from_material(material) for material in materials],
        counts=MaterialCounts(all=all_count, image=image_count, video=video_count),
    )


def owned_material(db: Session, material_id: int, user_id: int) -> Material:
    material = db.scalar(
        select(Material).where(
            Material.id == material_id,
            Material.user_id == user_id,
        )
    )
    if material is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"message": "자료를 찾을 수 없습니다."},
        )
    return material


@router.get("/{material_id}/analysis", response_model=MaterialResponse)
def get_material_analysis(
    material_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MaterialResponse:
    return MaterialResponse.from_material(owned_material(db, material_id, current_user.id))


@router.post("/{material_id}/analysis", response_model=MaterialResponse)
def request_material_analysis(
    material_id: int,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MaterialResponse:
    material = owned_material(db, material_id, current_user.id)
    if material.analysis_status == "succeeded":
        response.status_code = status.HTTP_200_OK
        return MaterialResponse.from_material(material)
    if material.analysis_status in {"pending", "processing"}:
        response.status_code = status.HTTP_202_ACCEPTED
        return MaterialResponse.from_material(material)

    material.analysis_status = "pending"
    material.analysis_attempts = 0
    material.analysis_error_code = None
    material.analysis_started_at = None
    material.analysis_completed_at = None
    material.analysis_next_retry_at = None
    material.analysis_lease_token = None
    material.analysis_lease_expires_at = None
    db.commit()
    db.refresh(material)
    material_analysis_runner.enqueue_nowait(material.id)
    response.status_code = status.HTTP_202_ACCEPTED
    return MaterialResponse.from_material(material)


@router.get("/{material_id}/file", response_class=FileResponse)
def get_material_file(
    material_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: MaterialStorage = Depends(get_material_storage),
) -> FileResponse:
    material = owned_material(db, material_id, current_user.id)
    try:
        path = storage.resolve_stored_path(material.stored_path)
    except Exception as error:
        logger.error("Unsafe stored material path material_id=%s", material.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"message": "원본 파일을 불러오지 못했습니다."},
        ) from error

    if not path.is_file():
        logger.error("Stored material file missing material_id=%s", material.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"message": "원본 파일을 불러오지 못했습니다."},
        )

    return FileResponse(
        path,
        media_type=material.media_type,
        filename=material.original_filename,
        content_disposition_type="inline",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{material_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_material(
    material_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: MaterialStorage = Depends(get_material_storage),
) -> None:
    material = owned_material(db, material_id, current_user.id)
    try:
        original_path = storage.resolve_stored_path(material.stored_path)
        trash_path = storage.stage_for_deletion(original_path)
    except Exception as error:
        logger.exception("Failed to stage material deletion material_id=%s", material.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"message": "자료를 삭제하지 못했습니다."},
        ) from error

    db.delete(material)
    try:
        db.commit()
    except Exception:
        db.rollback()
        if trash_path is not None:
            storage.restore_staged_file(trash_path, original_path)
        raise

    if trash_path is not None:
        try:
            storage.finalize_deletion(trash_path)
        except Exception as error:
            logger.exception("Failed to finalize material deletion material_id=%s", material.id)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={"message": "자료 파일 정리를 완료하지 못했습니다."},
            ) from error
