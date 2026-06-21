"""Pytest fixtures shared across backend unit tests.

The repository's unit tests target the `app.*` modules in isolation
(no FastAPI client, no httpx). The only shared resource is a SQLAlchemy
session bound to an in-memory SQLite database — each test gets a fresh
schema, and the autouse `_reset_modules` fixture rebuilds the metadata
so module-level state (e.g. the cached weather provider) doesn't leak.

Why in-memory SQLite: matches the production DSN shape (single
file-style), exercises real SQLAlchemy 2.0 Mapped[] types, and the
test stays fast (no disk). The orchestrator code uses only
portable SQL features (no `JSON_TABLE`, no array operators, no
`SERIAL`/autoincrement quirks that differ between SQLite and
Postgres), so SQLite is a faithful substitute for the unit-level
checks we care about. The end-to-end seam is the Playwright suite.
"""
from typing import Iterator

import pytest
from sqlalchemy import StaticPool, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base
from app.weather.provider import reset_weather_provider_for_tests


@pytest.fixture
def db() -> Iterator[Session]:
    """Yield a SQLAlchemy session bound to a fresh in-memory DB.

    The schema is created from the live `Base.metadata` on every test
    so adding a new model in `app.models.*` doesn't require touching
    this conftest. The engine uses `StaticPool` so the in-memory
    connection survives across the lifetime of the test (without
    this, each `Session` call would open a fresh connection to a
    fresh empty DB).
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture(autouse=True)
def _reset_modules() -> Iterator[None]:
    """Reset module-level singletons between tests.

    The weather provider is cached at module level on first use
    (`weather_provider()`). Without this reset, a test that swaps
    the provider via `monkeypatch.setattr` doesn't affect later
    tests that go through the real `weather_provider()` factory.
    """
    reset_weather_provider_for_tests()
    yield
    reset_weather_provider_for_tests()
