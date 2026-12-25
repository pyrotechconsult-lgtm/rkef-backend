from __future__ import annotations
import uuid
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

FIX = {"extra_forbidden": "Remove this field or check its spelling.", "missing": "Supply this field.", "less_than_equal": "Lower the value to the allowed range.", "greater_than_equal": "Raise the value to the allowed range.", "less_than": "Lower the value.", "greater_than": "Raise the value.", "literal_error": "Use one of the listed options.", "finite_number": "Send a finite number."}


class ApiError(Exception):
    def __init__(self, status, code, detail, field=None, remediation=""):
        self.status, self.code, self.detail, self.field, self.remediation = status, code, detail, field, remediation


def body(code, detail, cid, field=None, remediation="", errors=None):
    d = dict(code=code, detail=detail, field=field, correlation_id=cid, remediation=remediation)
    if errors:
        d["errors"] = errors
    return {"error": d}


def install(app):
    cid = lambda r: getattr(r.state, "cid", None) or uuid.uuid4().hex[:12]

    @app.exception_handler(ApiError)
    async def _a(r: Request, e: ApiError):
        return JSONResponse(body(e.code, e.detail, cid(r), e.field, e.remediation), e.status)

    @app.exception_handler(RequestValidationError)
    async def _v(r: Request, e: RequestValidationError):
        errs = [dict(field=".".join(str(x) for x in q["loc"] if x != "body"), code=q["type"].upper(), detail=q["msg"], remediation=FIX.get(q["type"], "Correct the value and send the request again.")) for q in e.errors()[:20]]
        return JSONResponse(body("VALIDATION", errs[0]["detail"] if errs else "invalid request", cid(r), errs[0]["field"] if errs else None, errs[0]["remediation"] if errs else "", errs), 422)

    @app.exception_handler(HTTPException)
    async def _h(r: Request, e: HTTPException):
        return JSONResponse(body({404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(e.status_code, "HTTP_ERROR"), str(e.detail), cid(r), remediation="Check the path. API routes start with /api/v1." if e.status_code == 404 else ""), e.status_code)

    @app.exception_handler(Exception)
    async def _x(r: Request, e: Exception):
        return JSONResponse(body("INTERNAL", "The service could not complete this request.", cid(r), remediation="Retry once. If it repeats, report the correlation ID."), 500)
