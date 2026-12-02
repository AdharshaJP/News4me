import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import archive as archive_api
from app.api import auth as auth_api
from app.api import discussion as discussion_api
from app.api import reports as reports_api
from app.api import routes
from app.api import discover as discover_api
from app.api import social as social_api
from app.api import threads as threads_api
from app.core.config import get_settings
from app.core.logging import log_event, setup_logging
from app import demo_data
from app.db.session import dispose_engine, get_sessionmaker

logger = logging.getLogger("news4me.http")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    setup_logging(s.log_level)
    s.assert_production_safe()
    if s.is_production:
        async with get_sessionmaker()() as db:
            await demo_data.refuse_demo_accounts_in_production(db)
    log_event(logging.getLogger("news4me"), "startup", env=s.app_env, llm=s.llm_provider, embeddings=s.embedding_provider, mock_news=s.use_mock_news)
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="News4me API", version="1.0.0", lifespan=lifespan,
        docs_url=None if s.is_production else "/api/docs", redoc_url=None, openapi_url=None if s.is_production else "/api/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware, allow_origins=s.allowed_origins, allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def request_logging(request: Request, call_next):
        rid, start = uuid.uuid4().hex[:12], time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled error", extra={"ctx": {"event": "http_error", "request_id": rid, "path": request.url.path}})
            return JSONResponse({"detail": "Something went wrong on our side. Please try again."}, status_code=500)
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        log_event(logger, "http_request", method=request.method, path=request.url.path, status=response.status_code,
                  ms=round((time.perf_counter() - start) * 1000, 1), request_id=rid)
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        errors = [{"field": ".".join(str(p) for p in e["loc"] if p not in ("body", "query")), "message": str(e["msg"]).removeprefix("Value error, ")} for e in exc.errors()]
        message = errors[0]["message"] if errors else "Invalid request"
        return JSONResponse({"detail": message, "errors": errors}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_handler(request: Request, exc: StarletteHTTPException):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    app.include_router(routes.health)
    app.include_router(auth_api.router)
    app.include_router(routes.router)
    app.include_router(threads_api.router)
    app.include_router(archive_api.router)
    app.include_router(reports_api.router)
    app.include_router(discussion_api.router)
    app.include_router(discussion_api.admin)
    app.include_router(social_api.router)
    app.include_router(discover_api.router)
    return app


app = create_app()
