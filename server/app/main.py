from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.config import get_settings
from app.database import db_manager
from app.rate_limit import limiter
from app.routes import batch, extraction, reports, upload, verification

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def _cleanup_expired_uploads_loop():
    settings = get_settings()
    while True:
        try:
            now_iso = datetime.now(timezone.utc).isoformat()
            records = db_manager.collection("offer_letters").find()
            for rec in records:
                exp = rec.get("expires_at")
                if exp and str(exp) < now_iso and not rec.get("file_deleted"):
                    stored = rec.get("stored_filename")
                    if stored:
                        path = settings.UPLOAD_DIR / os.path.basename(stored)
                        if path.exists():
                            path.unlink(missing_ok=True)
                    db_manager.collection("offer_letters").update_one(
                        {"scan_id": rec["scan_id"]},
                        {"$set": {"file_deleted": True}},
                    )
        except Exception as exc:
            logger.debug("Upload cleanup loop warning: %s", exc)
        await asyncio.sleep(300)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db_manager.connect()
    cleanup_task = asyncio.create_task(_cleanup_expired_uploads_loop())
    try:
        yield
    finally:
        cleanup_task.cancel()
        db_manager.close()


settings = get_settings()

app = FastAPI(
    title="VeritasOffer API",
    description="Real-Time Fake Offer Letter Detection & Verification System",
    version="1.0.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    if "Content-Security-Policy" not in response.headers:
        response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


app.include_router(upload.router)
app.include_router(extraction.router)
app.include_router(verification.router)
app.include_router(reports.router)
app.include_router(batch.router)


@app.get("/health")
@limiter.exempt
async def health_check(request: Request):
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "database": db_manager.health(),
    }


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal error occurred while processing your verification request."},
    )
