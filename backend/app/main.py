import uvicorn
import os
import logging
from pathlib import Path
from fastapi import FastAPI
from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from backend.app.core.config import settings
from backend.app.api.routes_files import router as files_router
from backend.app.api.routes_evidence import router as evidence_router
from backend.app.core.logging import setup_logging
from backend.app.api.routes_parse import router as parse_router
from backend.app.api.routes_extract import router as extract_router
from backend.app.api.routes_task import router as task_router
from backend.app.api.routes_open import router as open_router
from fastapi.middleware.cors import CORSMiddleware

logger = logging.getLogger("main")


def _default_root() -> Path:
    env_root = os.getenv("NOTICE_EXTRACT_ROOT")
    if env_root:
        return Path(env_root)
    return Path(__file__).resolve().parents[2]


def _frontend_dist_dir() -> Path:
    root = _default_root()
    candidates = [
        os.getenv("FRONTEND_DIST_DIR"),
        str(root / "frontend" / "dist"),
        str(Path(__file__).resolve().parents[2] / "frontend" / "dist"),
    ]
    for p in candidates:
        if not p:
            continue
        pp = Path(p)
        if pp.exists():
            return pp
    return root / "frontend" / "dist"


def create_app() -> FastAPI:
    setup_logging()
    app = FastAPI(title="notice-extract", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],        # 开发阶段直接全开
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
)


    app.include_router(parse_router, prefix="/api")
    app.include_router(extract_router, prefix="/api")
    app.include_router(task_router, prefix="/api")
    app.include_router(files_router, prefix="/api")
    app.include_router(evidence_router, prefix="/api")
    app.include_router(open_router)

    dist_dir = _frontend_dist_dir()
    assets_dir = dist_dir / "assets"

    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/", include_in_schema=False)
    async def frontend_index():
        index_html = dist_dir / "index.html"
        if index_html.exists():
            return FileResponse(index_html)
        return {
            "status": "ok",
            "message": "Frontend dist not found. Run `npm run build` in frontend first.",
            "dist_dir": str(dist_dir),
        }

    @app.get("/{full_path:path}", include_in_schema=False)
    async def frontend_spa(full_path: str):
        if full_path.startswith("api"):
            raise HTTPException(status_code=404, detail="Not Found")

        candidate = dist_dir / full_path
        if candidate.exists() and candidate.is_file():
            return FileResponse(candidate)

        index_html = dist_dir / "index.html"
        if index_html.exists():
            return FileResponse(index_html)

        raise HTTPException(status_code=404, detail="Frontend dist not found")

    logger.info("frontend dist dir: %s", dist_dir)

    return app

app = create_app()

if __name__ == "__main__":
    uvicorn.run("backend.app.main:app", host=settings.app.host, port=settings.app.port, reload=False)
