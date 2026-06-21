"""FastAPI app entrypoint."""
import logging

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import models  # noqa: F401  (ensure models are registered)
from .config import get_settings
from .database import Base, engine, get_db
from .routers import auth, clothing, inbox, outfit, plaza, recommendation, wear_record
from .routers.test_seed import is_test_seed_enabled
from .schemas.auth import Message
from .storage import UPLOAD_ROOT

logger = logging.getLogger(__name__)

settings = get_settings()

# Create all tables on startup. Fine for MVP / dev; production should use
# Alembic migrations.
Base.metadata.create_all(bind=engine)


# ---------- Lightweight column adds for dev DBs ----------
#
# `create_all` only creates tables that don't exist; it doesn't add
# new columns to existing tables. We add them here so a developer
# pulling a new issue doesn't have to drop their test DB to get the
# new fields. SQLite doesn't support `ADD COLUMN IF NOT EXISTS`, so
# we run each ALTER and ignore the "duplicate column" error.
#
# This block is idempotent — it's safe to run on every boot.
def _ensure_column(conn, table: str, column: str, decl: str) -> None:
    try:
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {decl}"))
        logger.info("migrated: added %s.%s", table, column)
    except Exception as e:  # noqa: BLE001  — SQLite raises generic OperationalError
        msg = str(e).lower()
        if "duplicate column" in msg or "already exists" in msg:
            return  # already there — nothing to do
        raise


with engine.begin() as conn:
    # Issue 10: user preferences + last-known location.
    _ensure_column(conn, "users", "weather_alert_enabled", "BOOLEAN NOT NULL DEFAULT 1")
    _ensure_column(conn, "users", "last_known_lat", "FLOAT")
    _ensure_column(conn, "users", "last_known_lon", "FLOAT")
    # Issue 10.2: baseline temperature for the alert check.
    _ensure_column(conn, "users", "last_temp_baseline", "FLOAT")
    # Issue 12.1: when an outfit first went public. Nullable — only set
    # when the user explicitly publishes. Feeds the plaza sort order
    # (issue 13). Idempotent ALTER so existing dev DBs pick this up on
    # next boot.
    _ensure_column(conn, "outfits", "published_at", "DATETIME")

app = FastAPI(
    title="Personalized Wardrobe API",
    version="0.1.0",
    description="MVP API for the Personalized Wardrobe app.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-CSRF-Token"],
)

# Serve uploaded images at /uploads/<user_id>/<file> (issue 02).
# In production this would be a CDN / S3 public bucket.
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_ROOT)), name="uploads")


@app.get("/health", response_model=Message, tags=["meta"])
def health() -> Message:
    return Message(message="ok")


@app.get("/", response_model=Message, tags=["meta"])
def root(_: Session = Depends(get_db)) -> Message:
    """Trivial endpoint that touches the DB to confirm the connection works."""
    return Message(message="personalized-wardrobe api")


app.include_router(auth.router)
app.include_router(clothing.router)
app.include_router(outfit.router)
app.include_router(wear_record.router)
app.include_router(recommendation.router)
app.include_router(inbox.router)
# Plaza (issue 13.1): browse public outfits + copy to own wardrobe.
# Mounted after `/outfits` so FastAPI's path resolution still finds
# the owner-side routes (`/outfits/{id}/publish`, `/outfits/{id}/copy-count`,
# etc.) — they don't share a prefix with `/plaza` but having a stable
# order here makes startup logs easier to scan.
app.include_router(plaza.router)
# Test seed router — only mounted when ALLOW_TEST_SEED=1 is set.
# The E2E suite uses this to inject weather alerts (10.3) without
# needing a real temperature swing in the mock weather provider.
# Production / staging never see the endpoint.
if is_test_seed_enabled():
    from .routers import test_seed
    app.include_router(test_seed.router)
