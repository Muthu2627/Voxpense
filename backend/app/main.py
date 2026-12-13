"""Voxpense API.

One FastAPI app that serves the JSON API under /api and the built React app
for every other path, so `docker compose up` gives a single site on port 3000.

Startup (the `lifespan` function): create the tables if they do not exist. People
sign in with a code sent to their mobile or email (routers/auth.py); each gets their own book, created
with a Cash account and the standard categories when they sign up (books.py).
Sample entries are never loaded by themselves; POST /api/admin/reset loads them
into the current book on demand. A background job adds loan interest that fell due,
at startup and then every night (app/scheduler.py).
"""

import asyncio
import os
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import text

from . import db as database
from .ai.engine import get_understander
from .config import settings
from .errors import install_error_handlers
from .scheduler import daily_interest
from .routers import accounts, admin, ai, ai_requests, auth, books, loans, meta, statement, stt, summary, transactions, transfers, tts

log = logging.getLogger("voxpense")
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    database.create_tables()
    # loan interest: now, then every night (VOXPENSE_JOBS=0 turns it off, as the tests do)
    job = asyncio.create_task(daily_interest()) if os.environ.get("VOXPENSE_JOBS", "1") != "0" else None
    if settings.otp_on_screen:
        log.warning(
            "Neither SMS (MC_CUSTOMER_ID, MC_PASSWORD) nor email (SMTP_HOST, SMTP_USER, SMTP_PASSWORD) is set "
            "up: login codes are shown on the login screen, so anyone can sign in as anyone. Set one before "
            "putting this server online."
        )
    yield
    if job is not None:
        job.cancel()


app = FastAPI(title="Voxpense API", version="0.2.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")

install_error_handlers(app)
app.include_router(auth.router)
app.include_router(books.router)
app.include_router(meta.router)
app.include_router(accounts.router)
app.include_router(statement.router)
app.include_router(transactions.router)
app.include_router(transfers.router)
app.include_router(loans.router)
app.include_router(summary.router)
app.include_router(ai.router)
app.include_router(ai_requests.router)
app.include_router(stt.router)
app.include_router(tts.router)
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
        "sms": settings.sms_enabled,
        "email": settings.email_enabled,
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
