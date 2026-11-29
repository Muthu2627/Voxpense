"""Voxpense API.

One FastAPI app that serves the JSON API under /api and the built React app
for every other path, so `docker compose up` gives a single site on port 3000.

Startup (the `lifespan` function): create the tables if they do not exist and
make sure a default Cash account and the standard categories exist. Sample
entries are never loaded at startup; POST /api/admin/reset loads them on demand.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import text

from . import db as database
from .ai.engine import get_understander
from .config import settings
from .errors import install_error_handlers
from .routers import accounts, admin, ai, ai_requests, meta, stt, summary, transactions
from .seed import ensure_baseline

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    database.create_tables()
    with database.SessionLocal() as session:
        ensure_baseline(session)  # a default Cash account + the categories, so the book is never empty
    yield


app = FastAPI(title="Voxpense API", version="0.2.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")

install_error_handlers(app)
app.include_router(meta.router)
app.include_router(accounts.router)
app.include_router(transactions.router)
app.include_router(summary.router)
app.include_router(ai.router)
app.include_router(ai_requests.router)
app.include_router(stt.router)
app.include_router(admin.router)


@app.get("/api/health")
def health() -> dict:
    """Liveness check: is the database reachable, and which engine understands speech."""
    try:
        with database.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:  # noqa: BLE001 - report any DB failure as a string, never crash health
        db_status = "error"
    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "db": db_status,
        "ai_engine": get_understander().name,
        "gemini_key_set": settings.gemini_key_set,
        "version": app.version,
    }


# --- React build (only present inside the Docker image or after `npm run build`) ---
@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not found")
    index = STATIC_DIR / "index.html"
    if not index.is_file():
        raise HTTPException(
            status_code=404,
            detail="Frontend not built. Run `docker compose up --build`, or `npm run dev` in frontend/.",
        )
    candidate = (STATIC_DIR / full_path).resolve()
    if full_path and candidate.is_file() and candidate.is_relative_to(STATIC_DIR.resolve()):
        return FileResponse(candidate)
    return FileResponse(index)
