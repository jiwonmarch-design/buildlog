from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
import logging
from pathlib import Path
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import SessionLocal
from app.models.material import Material
from app.models.user import utc_now
from app.services.material_analysis import MaterialAnalyzer
from app.services.material_storage import MaterialStorage, material_storage
from app.services.media_preprocessor import MediaPreprocessingError, MediaPreprocessor
from app.services.openai_analysis import (
    AnalysisProvider,
    AnalysisProviderError,
    OpenAIAnalysisProvider,
    PROMPT_VERSION,
)


logger = logging.getLogger(__name__)
RETRY_DELAYS = (5, 30)


@dataclass(frozen=True)
class ClaimedMaterial:
    id: int
    title: str
    memo: str | None
    media_type: str
    stored_path: str
    attempts: int
    lease_token: str


class MaterialAnalysisRunner:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        storage: MaterialStorage,
        settings: Settings,
        provider_factory: Callable[[], AnalysisProvider] | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.storage = storage
        self.settings = settings
        self.provider_factory = provider_factory or (lambda: OpenAIAnalysisProvider(settings))
        self.queue: asyncio.Queue[int] = asyncio.Queue()
        self.tasks: list[asyncio.Task[None]] = []
        self.running = False

    async def start(self) -> None:
        if self.running:
            return
        self.running = True
        for index in range(max(1, self.settings.material_analysis_workers)):
            self.tasks.append(asyncio.create_task(self._worker(), name=f"material-analysis-{index}"))
        self.tasks.append(asyncio.create_task(self._sweeper(), name="material-analysis-sweeper"))
        await self.scan_ready()

    async def stop(self) -> None:
        self.running = False
        for task in self.tasks:
            task.cancel()
        if self.tasks:
            await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()

    def enqueue_nowait(self, material_id: int) -> None:
        if self.running:
            self.queue.put_nowait(material_id)

    async def scan_ready(self) -> None:
        material_ids = await asyncio.to_thread(self._ready_material_ids)
        for material_id in material_ids:
            self.queue.put_nowait(material_id)

    def _ready_material_ids(self) -> list[int]:
        now = utc_now()
        with self.session_factory() as db:
            return list(
                db.scalars(
                    select(Material.id)
                    .where(
                        or_(
                            (
                                (Material.analysis_status == "pending")
                                & or_(
                                    Material.analysis_next_retry_at.is_(None),
                                    Material.analysis_next_retry_at <= now,
                                )
                            ),
                            (
                                (Material.analysis_status == "processing")
                                & (Material.analysis_lease_expires_at <= now)
                            ),
                        )
                    )
                    .order_by(Material.id)
                ).all()
            )

    async def _sweeper(self) -> None:
        while self.running:
            try:
                await asyncio.sleep(max(1, self.settings.material_analysis_sweep_seconds))
                await self.scan_ready()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Material analysis sweep failed")

    async def _worker(self) -> None:
        while self.running:
            try:
                material_id = await self.queue.get()
                try:
                    await self.process_material(material_id)
                finally:
                    self.queue.task_done()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Material analysis worker failed")

    async def process_material(self, material_id: int) -> None:
        claimed = await asyncio.to_thread(self._claim, material_id)
        if claimed is None:
            return
        provider: AnalysisProvider | None = None
        try:
            source = self.storage.resolve_stored_path(claimed.stored_path)
            if not source.is_file():
                raise MediaPreprocessingError("source_missing")
            provider = self.provider_factory()
            analyzer = MaterialAnalyzer(
                provider,
                MediaPreprocessor(self.storage.root / ".analysis"),
            )
            result = await analyzer.analyze_file(
                source=source,
                media_type=claimed.media_type,
                title=claimed.title,
                memo=claimed.memo,
            )
            await asyncio.to_thread(
                self._complete,
                claimed,
                provider.model,
                result.summary,
                {
                    "details": result.details,
                    "key_points": result.key_points,
                    "limitations": result.limitations,
                },
            )
        except AnalysisProviderError as error:
            await asyncio.to_thread(self._fail, claimed, error.code, error.retryable)
        except MediaPreprocessingError as error:
            await asyncio.to_thread(self._fail, claimed, str(error), False)
        except Exception:
            logger.exception("Unexpected material analysis failure material_id=%s", material_id)
            await asyncio.to_thread(self._fail, claimed, "internal_error", True)
        finally:
            close = getattr(provider, "aclose", None)
            if close is not None:
                try:
                    await close()
                except Exception:
                    logger.warning("Failed to close analysis provider material_id=%s", material_id)

    def _claim(self, material_id: int) -> ClaimedMaterial | None:
        now = utc_now()
        lease_token = str(uuid4())
        lease_expires_at = now + timedelta(seconds=self.settings.material_analysis_lease_seconds)
        claimable = or_(
            (
                (Material.analysis_status == "pending")
                & or_(
                    Material.analysis_next_retry_at.is_(None),
                    Material.analysis_next_retry_at <= now,
                )
            ),
            (
                (Material.analysis_status == "processing")
                & (Material.analysis_lease_expires_at <= now)
            ),
        )
        with self.session_factory() as db:
            result = db.execute(
                update(Material)
                .where(Material.id == material_id, claimable)
                .values(
                    analysis_status="processing",
                    analysis_started_at=now,
                    analysis_completed_at=None,
                    analysis_next_retry_at=None,
                    analysis_lease_token=lease_token,
                    analysis_lease_expires_at=lease_expires_at,
                    analysis_error_code=None,
                    analysis_attempts=Material.analysis_attempts + 1,
                )
            )
            if result.rowcount != 1:
                db.rollback()
                return None
            db.commit()
            material = db.get(Material, material_id)
            if material is None:
                return None
            return ClaimedMaterial(
                id=material.id,
                title=material.title,
                memo=material.memo,
                media_type=material.media_type,
                stored_path=material.stored_path,
                attempts=material.analysis_attempts,
                lease_token=lease_token,
            )

    def _complete(
        self,
        claimed: ClaimedMaterial,
        model: str,
        summary: str,
        details: dict[str, object],
    ) -> None:
        with self.session_factory() as db:
            db.execute(
                update(Material)
                .where(
                    Material.id == claimed.id,
                    Material.analysis_status == "processing",
                    Material.analysis_lease_token == claimed.lease_token,
                )
                .values(
                    analysis_status="succeeded",
                    ai_summary=summary,
                    ai_details=details,
                    analysis_model=model,
                    analysis_prompt_version=PROMPT_VERSION,
                    analysis_error_code=None,
                    analysis_completed_at=utc_now(),
                    analysis_lease_token=None,
                    analysis_lease_expires_at=None,
                )
            )
            db.commit()

    def _fail(self, claimed: ClaimedMaterial, code: str, retryable: bool) -> None:
        should_retry = retryable and claimed.attempts < self.settings.material_analysis_max_attempts
        delay_index = min(max(claimed.attempts - 1, 0), len(RETRY_DELAYS) - 1)
        values: dict[str, object] = {
            "analysis_status": "pending" if should_retry else "failed",
            "analysis_error_code": code[:64],
            "analysis_completed_at": None if should_retry else utc_now(),
            "analysis_next_retry_at": (
                utc_now() + timedelta(seconds=RETRY_DELAYS[delay_index])
                if should_retry
                else None
            ),
            "analysis_lease_token": None,
            "analysis_lease_expires_at": None,
        }
        with self.session_factory() as db:
            db.execute(
                update(Material)
                .where(
                    Material.id == claimed.id,
                    Material.analysis_status == "processing",
                    Material.analysis_lease_token == claimed.lease_token,
                )
                .values(**values)
            )
            db.commit()
        logger.warning("Material analysis ended material_id=%s code=%s", claimed.id, code)


material_analysis_runner = MaterialAnalysisRunner(
    SessionLocal,
    material_storage,
    get_settings(),
)
