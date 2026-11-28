"""One error shape for the whole API.

Every error response looks like:
    {"detail": "An account named 'Cash' already exists.", "code": "duplicate_name", "field": "name_en"}

`detail` is a sentence the UI may show. `code` is stable text the frontend can
switch on. `field` names the input that caused it, when there is one, so the
form can highlight it (the prototype's error message names the missing field).
"""

from __future__ import annotations

from fastapi import HTTPException


class ApiError(HTTPException):
    def __init__(self, status_code: int, detail: str, code: str, field: str | None = None, **extra) -> None:
        body: dict = {"detail": detail, "code": code}
        if field:
            body["field"] = field
        body.update(extra)
        super().__init__(status_code=status_code, detail=body)


def not_found(what: str, item_id: int) -> ApiError:
    return ApiError(404, f"{what} {item_id} was not found.", "not_found")


# --- handlers (registered in main.py) ----------------------------------------


def install_error_handlers(app) -> None:
    from fastapi import Request
    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import JSONResponse

    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        # Return our body as-is instead of FastAPI's {"detail": {...}} wrapper.
        return JSONResponse(status_code=exc.status_code, content=exc.detail)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # Same shape for bad input. `field` is the first offending body field,
        # so a form can say "Amount is required" instead of a generic error.
        # pydantic puts the raising exception object in ctx; make every value JSON-safe.
        errors = [
            {k: ({ck: str(cv) for ck, cv in v.items()} if k == "ctx" else v) for k, v in e.items() if k != "url"}
            for e in exc.errors()
        ]
        first = errors[0] if errors else {}
        loc = [str(p) for p in first.get("loc", []) if p not in ("body", "query", "path")]
        field = ".".join(loc) or None
        msg = first.get("msg", "Invalid input.")
        detail = f"{field}: {msg}" if field else msg
        return JSONResponse(
            status_code=422,
            content={"detail": detail, "code": "validation_error", "field": field, "errors": errors},
        )
