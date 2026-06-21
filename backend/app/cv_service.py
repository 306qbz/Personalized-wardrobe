"""Async CV pipeline (issue 03).

`schedule_cv(item_id, image_bytes, filename)` is the single entry point — it
fires a background task that calls the configured CV provider, then writes
the result back into the `ClothingItem` row:

    * on success:  fills `category` / `color_primary` / `color_secondary` /
                   `seasons` / `thickness` and stores the raw provider payload
                   in `cv_raw_response`. `status` stays `pending` until the
                   user confirms on the UI.
    * on failure:  writes `cv_raw_response = {"error": "<reason>"}` and
                   leaves the placeholder fields alone. The item is still
                   usable; the UI falls back to "fully manual" entry.

The background task uses a fresh `SessionLocal()` because the request-scoped
session is closed by the time the task runs.

Cross-user CV caching is intentionally not implemented here. Per-user image
dedupe (in the create endpoint) already prevents the same user from calling CV
twice with the same image; cross-user dedupe is a future optimisation.
"""
import asyncio
import logging
from typing import Optional

from sqlalchemy.orm import Session

from .cv import CVFailure, CVProvider, get_default_provider
from .database import SessionLocal
from .models.enums import ClothingCategory, Season
from .models.clothing_item import ClothingItem

logger = logging.getLogger(__name__)

# 5s upper bound on the CV call. Acceptance criterion: "CV 服务在 5s 内返回
# 结果(或超时)". Anything past this is recorded as a failure so the UI can
# drop the user onto the manual path.
CV_TIMEOUT_SECONDS = 5.0


class _CVUnavailable(Exception):
    """The CV provider failed in a way that means we should not retry."""


def _placeholder_category() -> str:
    """The DB column is NOT NULL but the CV pipeline hasn't run yet."""
    return ClothingCategory.TOP.value


def _placeholder_color() -> str:
    # Empty string is treated as "not yet provided" by the confirm UI, which
    # shows a color picker pre-selected on a default rather than letting the
    # user submit the empty string.
    return ""


def _apply_cv_result(item: ClothingItem, result) -> None:
    """Mutate `item` in place with the provider's suggestions."""
    if result.category is not None:
        item.category = result.category.value
    if result.color_primary:
        item.color_primary = result.color_primary
    if result.color_secondary:
        item.color_secondary = result.color_secondary
    if result.seasons:
        # Coerce: provider might emit strings instead of Season enum members.
        seasons: list[str] = []
        for s in result.seasons:
            seasons.append(s.value if isinstance(s, Season) else str(s))
        item.seasons = seasons
    if result.thickness is not None:
        item.thickness = int(result.thickness)
    item.cv_raw_response = {
        "raw": result.raw,
        "confidence": result.confidence,
    }


async def _run_cv(
    item_id: str,
    image_bytes: bytes,
    filename: str,
    provider: CVProvider,
) -> None:
    """Open a fresh DB session, run CV, write the result back. Never raises."""
    db: Session = SessionLocal()
    try:
        try:
            try:
                result = await asyncio.wait_for(
                    provider.analyze(image_bytes, filename),
                    timeout=CV_TIMEOUT_SECONDS,
                )
            except asyncio.TimeoutError:
                raise _CVUnavailable(f"cv timed out after {CV_TIMEOUT_SECONDS}s")
            except CVFailure as e:
                raise _CVUnavailable(str(e))

            item = db.get(ClothingItem, item_id)
            if item is None or item.deleted_at is not None:
                logger.info("cv result for %s ignored: item gone", item_id)
                return
            _apply_cv_result(item, result)
            db.add(item)
            db.commit()
        except _CVUnavailable as e:
            logger.warning("cv failed for %s: %s", item_id, e)
            item = db.get(ClothingItem, item_id)
            if item is None or item.deleted_at is not None:
                return
            item.cv_raw_response = {"error": str(e)}
            db.add(item)
            db.commit()
        except Exception as e:  # last-resort safety net for the background task
            logger.exception("unexpected error in cv task for %s", item_id)
            try:
                item = db.get(ClothingItem, item_id)
                if item is not None and item.deleted_at is None:
                    item.cv_raw_response = {"error": f"unexpected: {e!r}"}
                    db.add(item)
                    db.commit()
            except Exception:
                db.rollback()
    finally:
        db.close()


def schedule_cv(
    item_id: str,
    image_bytes: bytes,
    filename: str,
    provider: Optional[CVProvider] = None,
) -> asyncio.Task:
    """Fire-and-forget the CV task. Returns the Task so callers can `await`
    it in tests; production code should let it run in the background.
    """
    return asyncio.create_task(
        _run_cv(item_id, image_bytes, filename, provider or get_default_provider()),
        name=f"cv:{item_id}",
    )


# Exposed for tests that want to assert the in-memory shape of the helper.
__all__ = [
    "schedule_cv",
    "_apply_cv_result",
    "_placeholder_category",
    "_placeholder_color",
    "CV_TIMEOUT_SECONDS",
]