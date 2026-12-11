import base64
import binascii
import logging
import secrets

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import core, delivery, interviews
from .config import ALLOWED_HOSTS, AUTH_PASSWORD, AUTH_USER, MAIL_MODE, MODEL_MODE, ROOT
from .documents import DocumentError
from .generation import ModelError


app = FastAPI(title="伯乐求职工作台", version="1.0.0")
app.include_router(core.router, prefix="/api/v1")
app.include_router(delivery.router, prefix="/api/v1")
app.include_router(interviews.router, prefix="/api/v1")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)


@app.middleware("http")
async def authenticate(request: Request, call_next):
    if AUTH_PASSWORD and request.url.path != "/api/v1/health":
        scheme, _, encoded = request.headers.get("authorization", "").partition(" ")
        try:
            credentials = base64.b64decode(encoded, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            credentials = ""
        username, _, password = credentials.partition(":")
        valid_user = secrets.compare_digest(username.encode(), AUTH_USER.encode())
        valid_password = secrets.compare_digest(password.encode(), AUTH_PASSWORD.encode())
        if scheme.lower() != "basic" or not (valid_user and valid_password):
            return JSONResponse(
                {"detail": "请登录求职工作台。"}, status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="Bole", charset="UTF-8"', "Cache-Control": "no-store"},
            )
    return await call_next(request)


@app.middleware("http")
async def protect_local_api(request: Request, call_next):
    if request.url.path.startswith("/api/"):
        origin = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin:
            if origin != f"{request.url.scheme}://{request.url.netloc}":
                return JSONResponse({"detail": "请求来源与本地工作台不一致。"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response
    return await call_next(request)


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "model_mode": MODEL_MODE, "mail_mode": MAIL_MODE}


logger = logging.getLogger("uvicorn.error")


@app.exception_handler(DocumentError)
def document_error(request: Request, error: DocumentError):
    logger.warning("DocumentError %s %s: %s", request.method, request.url.path, error)
    return JSONResponse({"code": "document_error", "detail": str(error)}, status_code=422)


@app.exception_handler(ModelError)
def model_error(request: Request, error: ModelError):
    logger.error("ModelError %s %s: %s (cause=%r)", request.method, request.url.path, error, error.__cause__)
    return JSONResponse({"code": "model_error", "detail": str(error)}, status_code=502)


@app.exception_handler(RequestValidationError)
def validation_error(request: Request, error: RequestValidationError):
    detail = [{"loc": item["loc"], "msg": item["msg"]} for item in error.errors()]
    logger.warning("ValidationError %s %s: %s", request.method, request.url.path, detail)
    return JSONResponse({"code": "invalid_input", "detail": detail}, status_code=422)


dist = ROOT / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
