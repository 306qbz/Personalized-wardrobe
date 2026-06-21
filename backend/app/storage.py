"""Local-filesystem image storage.

MVP choice: write under `backend/uploads/<user_id>/<uuid>.<ext>` and serve
via a `StaticFiles` mount at `/uploads`. Swap this module for an S3 client
when the project moves to real object storage (issue in PRD's Further Notes).
"""
import hashlib
import os
import uuid
from pathlib import Path
from typing import BinaryIO

from fastapi import UploadFile

# Resolve uploads dir relative to the package root so the path works the
# same whether you `uvicorn app.main:app` from `backend/` or the repo root.
UPLOAD_ROOT: Path = Path(__file__).resolve().parent.parent / "uploads"
UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)

ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_BYTES = 10 * 1024 * 1024  # 10 MB

_EXT_BY_CONTENT_TYPE = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


class StorageError(Exception):
    """Raised on invalid uploads (wrong type, too large, etc.)."""


def _ext_for(content_type: str | None) -> str:
    if not content_type:
        raise StorageError("missing content type")
    ext = _EXT_BY_CONTENT_TYPE.get(content_type)
    if not ext:
        raise StorageError(f"unsupported content type: {content_type}")
    return ext


async def save_user_image(
    user_id: str, upload: UploadFile, return_bytes: bool = False
) -> tuple[str, str, int] | tuple[str, str, int, bytes]:
    """Persist the upload to disk and return `(public_url, sha256_hex, size_bytes)`.

    With `return_bytes=True`, also returns the raw bytes — needed by the CV
    pipeline (issue 03) which would otherwise have to re-read the file from
    disk. Raises StorageError on validation failure.
    """
    ext = _ext_for(upload.content_type)
    body = await upload.read()
    if not body:
        raise StorageError("empty file")
    if len(body) > MAX_BYTES:
        raise StorageError(f"file too large: {len(body)} > {MAX_BYTES}")

    image_hash = hashlib.sha256(body).hexdigest()
    user_dir = UPLOAD_ROOT / user_id
    user_dir.mkdir(parents=True, exist_ok=True)
    file_name = f"{uuid.uuid4().hex}.{ext}"
    target = user_dir / file_name
    target.write_bytes(body)
    public_url = f"/uploads/{user_id}/{file_name}"
    if return_bytes:
        return public_url, image_hash, len(body), body
    return public_url, image_hash, len(body)


def delete_user_image(image_url: str) -> None:
    """Best-effort delete of a previously-saved file.

    `image_url` is the public form `/uploads/<user_id>/<file>`; we map it
    back onto `UPLOAD_ROOT` and unlink if present. Silent on missing-file:
    deleting twice should never error. Used by the image-swap endpoint
    (issue 04) to avoid orphan files when a user replaces an image.
    """
    if not image_url:
        return
    prefix = "/uploads/"
    if not image_url.startswith(prefix):
        return
    relative = image_url[len(prefix):]
    target = (UPLOAD_ROOT / relative).resolve()
    # Defence-in-depth: make sure we're still under UPLOAD_ROOT before unlinking.
    try:
        target.relative_to(UPLOAD_ROOT.resolve())
    except ValueError:
        return
    try:
        target.unlink(missing_ok=True)
    except OSError:
        # Read-only filesystem, permissions issue, etc. — not fatal for the
        # swap (the new image is already on disk). Log if we had a logger.
        pass


def copy_image_bytes(target_user_id: str, source_image_url: str) -> tuple[str, str, int]:
    """Read `source_image_url` from disk and write the bytes into the
    target user's uploads directory as a fresh file. Returns
    `(public_url, sha256_hex, size_bytes)`.

    Used by the plaza copy endpoint (issue 13.1) to materialise a
    caller-owned image for each item in a public source outfit. The
    copy is **byte-level** — original-author subsequent modifications
    do not affect the copied file. The new file is owned by the
    caller (`uploads/<target_user_id>/<uuid>.<ext>`), so deleting the
    source outfit / item has no impact on the copy.

    Same traversal-safety contract as `delete_user_image`: any URL
    whose resolved path escapes `UPLOAD_ROOT` raises `StorageError`
    rather than touching the filesystem. The URL must start with
    `/uploads/`; we don't accept bare local paths or absolute paths
    of any other shape.

    Raises `StorageError` when:
      - the source URL is missing or doesn't begin with `/uploads/`
      - the resolved source path escapes `UPLOAD_ROOT`
      - the source file doesn't exist on disk
      - the source file is empty
      - the source file exceeds `MAX_BYTES` (10 MB)
      - the destination directory cannot be created or written
    """
    prefix = "/uploads/"
    if not source_image_url or not source_image_url.startswith(prefix):
        raise StorageError(
            f"source image url must start with {prefix}: {source_image_url!r}"
        )
    relative = source_image_url[len(prefix):]
    src = (UPLOAD_ROOT / relative).resolve()
    # Defence-in-depth: keep the resolved path inside UPLOAD_ROOT
    # even if `relative` contains `..` segments or a symlink points
    # outside. Same pattern as `delete_user_image`.
    try:
        src.relative_to(UPLOAD_ROOT.resolve())
    except ValueError:
        raise StorageError(
            f"source image url escapes uploads root: {source_image_url!r}"
        )
    if not src.is_file():
        raise StorageError(f"source image not found: {source_image_url!r}")

    # Preserve the source filename's extension on the copy. Source URLs
    # are produced by `save_user_image`, whose extension is one of
    # {jpg, png, webp}; we don't re-validate the extension here because
    # the bytes came from the same trusted writer.
    ext = src.suffix.lstrip(".")
    if not ext:
        # Defensive fallback — should never happen for `save_user_image`-
        # generated URLs. Stays the same behaviour as `save_user_image`'s
        # "missing content type" path.
        ext = "jpg"

    body = src.read_bytes()
    if not body:
        raise StorageError(f"source image is empty: {source_image_url!r}")
    if len(body) > MAX_BYTES:
        raise StorageError(f"file too large: {len(body)} > {MAX_BYTES}")

    image_hash = hashlib.sha256(body).hexdigest()
    target_dir = UPLOAD_ROOT / target_user_id
    target_dir.mkdir(parents=True, exist_ok=True)
    file_name = f"{uuid.uuid4().hex}.{ext}"
    target = target_dir / file_name
    target.write_bytes(body)
    public_url = f"/uploads/{target_user_id}/{file_name}"
    return public_url, image_hash, len(body)
