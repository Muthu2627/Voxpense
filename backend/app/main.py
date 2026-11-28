"""Voxpense API.

One FastAPI app that serves the JSON API under /api and the built React app
for every other path, so `docker compose up` gives a single site on port 3000.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from .config import settings

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="Voxpense API", version="0.1.0")


@app.get("/api/health")
def health() -> dict:
    """Liveness check, and which understanding engine is active."""
    return {
        "status": "ok",
        "ai_engine": "gemini" if settings.gemini_key_set else "parser",
        "gemini_key_set": settings.gemini_key_set,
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
