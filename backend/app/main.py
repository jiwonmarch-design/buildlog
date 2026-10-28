from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import router as auth_router
from app.api.materials import router as materials_router
from app.core.config import get_settings
from app.services.material_storage import material_storage
from app.services.material_analysis_runner import material_analysis_runner

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    material_storage.ensure_directories()
    material_storage.cleanup_stale_files()
    await material_analysis_runner.start()
    try:
        yield
    finally:
        await material_analysis_runner.stop()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(materials_router)


@app.get("/api/health", tags=["system"])
def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "buildlog-api",
    }
