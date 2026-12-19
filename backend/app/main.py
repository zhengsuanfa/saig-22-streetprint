"""FastAPI application: /api/v1 product + judge APIs, request ids, uniform errors, redacted access log."""
from __future__ import annotations

import logging
import re
import time
import uuid

from fastapi.encoders import jsonable_encoder
from sqlalchemy.exc import IntegrityError
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import APP_VERSION, settings
from .api.deps import ApiError, client_ip
from .api import public_mode
from .api.routes import router as product_router
from .api.judge_routes import router as judge_router
from .api.ai_routes import router as ai_router

log = logging.getLogger("streetprint")
if settings.public_judge:
    log.warning("公开评委模式：只开放评委演示会话；管理令牌%s；限流 %s", "已设置但一律不认" if settings.admin_token else "未设置",
                {k: v for k, v in (public_mode.describe()["limits"] or {}).items()})
if not log.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    log.addHandler(h)
    log.setLevel(logging.INFO)

SECRET_RE = re.compile(r"(sp_[A-Za-z0-9_\-]{8})[A-Za-z0-9_\-]+|(Bearer\s+)\S+|(sig=)[0-9a-f]+|(sk-[A-Za-z0-9]{3})[A-Za-z0-9_\-]{8,}", re.I)


def redact(s: str) -> str:
    return SECRET_RE.sub(lambda m: (m.group(1) + "…") if m.group(1) else ((m.group(2) or m.group(3) or m.group(4)) + "***"), s)


app = FastAPI(
    title="街印 StreetPrint API",
    version=APP_VERSION,
    description="老街文创图案设计助手：三套图案 → 三类商品套用 → 印刷预检 → 来源凭证 → 九件打样包。所有接口前缀 /api/v1。错误统一为 {error:{code,message,details,requestId}}。",
    openapi_url="/api/v1/openapi.json",
    docs_url="/api/v1/docs",
    redoc_url=None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "X-Content-SHA256", "Content-Disposition", "Retry-After"],
)


def _rid(request: Request) -> str:
    return getattr(request.state, "request_id", "") or uuid.uuid4().hex[:16]


def _err(request: Request, status: int, code: str, message: str, details=None, headers=None) -> JSONResponse:
    rid = _rid(request)
    h = {"X-Request-ID": rid, **(headers or {})}
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "details": jsonable_encoder(details), "requestId": rid}}, headers=h)


@app.middleware("http")
async def public_judge_guard(request: Request, call_next):
    # Inner to request_context (added before it), so refusals still carry the request id.
    try:
        public_mode.check(request.method, request.url.path, client_ip(request))
    except ApiError as e:
        return _err(request, e.status, e.code, e.message, e.details, e.headers)
    return await call_next(request)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
    rid = re.sub(r"[^A-Za-z0-9_\-]", "", rid)[:40] or uuid.uuid4().hex[:16]
    request.state.request_id = rid
    t0 = time.time()
    try:
        response = await call_next(request)
    except Exception as e:  # pragma: no cover - last resort, logged without secrets
        log.exception("unhandled %s", redact(str(e)))
        response = _err(request, 500, "INTERNAL", "服务器内部错误（已记录，可凭 requestId 追查）")
    response.headers["X-Request-ID"] = rid
    if request.url.path.startswith("/api/"):
        log.info("%s %s -> %s %.0fms rid=%s", request.method, redact(str(request.url.path) + ("?" + request.url.query if request.url.query else "")), response.status_code, (time.time() - t0) * 1000, rid)
    return response


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError):
    return _err(request, exc.status, exc.code, exc.message, exc.details, exc.headers)


@app.exception_handler(IntegrityError)
async def integrity_handler(request: Request, exc: IntegrityError):
    # A concurrent writer won the race on a unique constraint: report a conflict, never a 500.
    log.warning("integrity conflict on %s: %s", request.url.path, redact(str(exc.orig))[:200])
    return _err(request, 409, "CONFLICT", "并发提交冲突：同一资源已被另一请求修改或创建，请刷新后重试")


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    details = []
    for e in exc.errors():
        msg = str(e.get("msg", ""))
        msg = msg.replace("Value error, ", "")
        details.append({"field": ".".join(str(x) for x in e.get("loc", []) if x != "body"), "message": msg, "type": e.get("type")})
    first = details[0]["message"] if details else "请求参数不合法"
    return _err(request, 422, "VALIDATION_ERROR", first, details)


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "HTTP_ERROR")
    return _err(request, exc.status_code, code, str(exc.detail) if exc.detail else code)


app.include_router(product_router)
app.include_router(judge_router)
app.include_router(ai_router)


@app.get("/", include_in_schema=False)
def root():
    return {"app": "街印 StreetPrint API", "docs": "/api/v1/docs", "openapi": "/api/v1/openapi.json", "health": "/api/v1/health", "ready": "/api/v1/ready"}
