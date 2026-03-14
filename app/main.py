"""
PLP User Dashboard Backend — FastAPI Application Entry Point.

This is a read-only data service that serves user dashboard information,
course listings, and library data from an existing PostgreSQL database.
Authentication tokens are validated against the `user_sessions` table
(tokens are managed by a separate auth microservice).
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.database import create_pool, close_pool
from app.routes import dashboard, courses, library

# ── Logging ──
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("plp_backend")


# ── Lifespan (startup / shutdown) ───────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifecycle — DB pool creation and teardown."""
    logger.info("Starting PLP User Backend...")
    logger.info(f"Connecting to PostgreSQL at {settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}")
    pool = await create_pool()
    logger.info(
        f"Database pool created (min={settings.DB_POOL_MIN}, max={settings.DB_POOL_MAX})"
    )
    yield
    logger.info("Shutting down — closing database pool...")
    await close_pool()
    logger.info("Database pool closed. Goodbye.")


# ── FastAPI App ─────────────────────────────────────────────────────────────

app = FastAPI(
    title="PLP User Dashboard API",
    description=(
        "Backend API for the PLP platform user dashboard. "
        "Serves user profiles, course listings, library, and dashboard data. "
        "All endpoints require a valid session token via `Authorization: Bearer <token>` header."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── CORS ────────────────────────────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Global Exception Handlers ──────────────────────────────────────────────

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Catch unhandled exceptions and return a safe error response."""
    logger.exception(f"Unhandled exception on {request.method} {request.url.path}")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "success": False,
            "message": "An internal server error occurred.",
            "data": None,
        },
    )


# ── Routes ──────────────────────────────────────────────────────────────────

API_PREFIX = "/api/v1"

app.include_router(dashboard.router, prefix=API_PREFIX)
app.include_router(courses.router, prefix=API_PREFIX)
app.include_router(library.router, prefix=API_PREFIX)


# ── Health Check ────────────────────────────────────────────────────────────

@app.get(
    "/api/v1/health",
    tags=["Health"],
    summary="Health check",
    description="Returns service health status and database connectivity.",
)
async def health_check():
    """Quick health check — verifies DB pool is alive."""
    from app.database import get_pool

    try:
        pool = get_pool()
        async with pool.acquire() as conn:
            await conn.fetchval("SELECT 1")
        db_status = "connected"
    except Exception as e:
        db_status = f"error: {str(e)}"

    return {
        "success": True,
        "service": "plp-user-backend",
        "version": "1.0.0",
        "database": db_status,
    }
