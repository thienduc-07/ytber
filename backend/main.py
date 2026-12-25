"""YTBER — Dual Studio API Gateway (2.5D Story Studio V2 + Threads Reader Studio)."""

import time
import traceback
from contextlib import asynccontextmanager
from typing import Dict

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from backend.core.config import settings
from backend.core.database import init_db
from backend.routers.dashboard import router as dashboard_router
from backend.routers.director import router as director_router
from backend.routers.director_v7 import blueprint_router, router as director_v7_router, v7_short_router
from backend.routers.studio import router as studio_router, v6_compat_router
from backend.routers.threads import router as threads_router
from backend.routers.voice import router as voice_router
from backend.threads_studio.paths import STATIC_DIR, ensure_threads_directories
from backend.threads_studio.stickers_manager import ensure_default_starter_assets

_RATE_LIMIT_BUCKET: Dict[str, list] = {}
RATE_LIMIT_MAX_REQUESTS = 1200
RATE_LIMIT_WINDOW_SECONDS = 60


class SecurityHeadersAndRateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        client_ip = request.client.host if request.client else "unknown"
        now = time.time()

        path = request.url.path
        is_exempt = (
            client_ip in ("testclient", "127.0.0.1", "localhost", "::1")
            or getattr(settings, "ENVIRONMENT", "") in ("test", "development", "local")
            or path.startswith("/healthz")
            or path == "/health"
            or path.startswith("/static")
            or path.startswith("/api/v1/threads/")
            or path.startswith("/api/v1/director/")
            or path.startswith("/api/v7/")
            or path.startswith("/api/studio/")
            or path.startswith("/api/v6/")
            or path.startswith("/api/prompt-blueprint")
            or path.startswith("/api/v1/voice/")
            or path.startswith("/api/v1/dashboard/")
        )
        if is_exempt:
            try:
                response = await call_next(request)
            except Exception as exc:
                traceback.print_exc()
                if path.startswith("/api/"):
                    return JSONResponse(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        content={
                            "detail": f"Lỗi máy chủ: {type(exc).__name__}: {exc}",
                            "errorType": type(exc).__name__,
                        },
                    )
                raise
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
            response.headers["X-RateLimit-Limit"] = str(RATE_LIMIT_MAX_REQUESTS)
            response.headers["X-RateLimit-Remaining"] = str(RATE_LIMIT_MAX_REQUESTS)
            return response

        history = _RATE_LIMIT_BUCKET.get(client_ip, [])
        history = [ts for ts in history if now - ts < RATE_LIMIT_WINDOW_SECONDS]
        if len(history) >= RATE_LIMIT_MAX_REQUESTS:
            return Response(
                content='{"detail": "Tần suất yêu cầu vượt quá giới hạn (Rate limit exceeded)."}',
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                media_type="application/json",
                headers={
                    "Retry-After": str(RATE_LIMIT_WINDOW_SECONDS),
                    "X-RateLimit-Limit": str(RATE_LIMIT_MAX_REQUESTS),
                    "X-RateLimit-Remaining": "0",
                },
            )

        history.append(now)
        _RATE_LIMIT_BUCKET[client_ip] = history
        remaining = max(0, RATE_LIMIT_MAX_REQUESTS - len(history))

        try:
            response = await call_next(request)
        except Exception as exc:
            traceback.print_exc()
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "detail": f"Lỗi máy chủ: {type(exc).__name__}: {exc}",
                    "errorType": type(exc).__name__,
                },
            )

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["X-RateLimit-Limit"] = str(RATE_LIMIT_MAX_REQUESTS)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    ensure_threads_directories()
    ensure_default_starter_assets()
    yield


app = FastAPI(
    title="YTBER — 2.5D Story & Threads Reader Studio API",
    description="Dual-Studio AI Video Creation API (2.5D Story Studio V2 + Threads Reader Studio)",
    version="2.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(SecurityHeadersAndRateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "HEAD"],
    allow_headers=["*"],
    expose_headers=[
        "X-RateLimit-Limit",
        "X-RateLimit-Remaining",
        "Content-Disposition",
        "Content-Range",
        "Accept-Ranges",
        "Content-Length",
    ],
)

app.include_router(director_router)
app.include_router(director_v7_router)
app.include_router(v7_short_router)
app.include_router(studio_router)
app.include_router(v6_compat_router)
app.include_router(blueprint_router)
app.include_router(threads_router)
app.include_router(voice_router)
app.include_router(dashboard_router)


@app.exception_handler(Exception)
async def global_api_exception_handler(request: Request, exc: Exception):
    """Guarantee `/api/*` NEVER returns plain-text `Internal Server Error`."""
    traceback.print_exc()
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": f"Lỗi máy chủ: {type(exc).__name__}: {exc}",
            "errorType": type(exc).__name__,
            "path": request.url.path,
        },
    )

ensure_threads_directories()
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/health", tags=["Health & Diagnostics"])
@app.get("/healthz", tags=["Health & Diagnostics"])
async def health_check():
    return {
        "status": "healthy",
        "service": "ytber-dual-studio-api",
        "timestamp": time.time(),
        "studios": ["2.5D Story Studio (Engine V2)", "Threads Reader Studio"],
        "cost_per_render": "$0.00",
    }


@app.get("/api/v1/status", tags=["Health & Diagnostics"])
async def system_status():
    return {
        "system": "YTBER Dual Creator Hub",
        "version": "2.0.0",
        "environment": settings.ENVIRONMENT,
        "studios": ["story_25d", "threads"],
        "video_specs": {
            "resolution": "1080x1920",
            "aspect_ratio": "9:16",
            "fps": 30,
            "codec": "H.264 + AAC",
        },
        "tts_voices": [
            {"id": "vi-VN-HoaiMyNeural", "gender": "Female", "region": "Northern"},
            {"id": "vi-VN-NamMinhNeural", "gender": "Male", "region": "Northern"},
        ],
        "zero_cost_verified": True,
    }
