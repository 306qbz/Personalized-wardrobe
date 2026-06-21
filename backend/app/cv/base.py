"""CV provider protocol + result dataclass."""
from dataclasses import dataclass, field
from typing import List, Optional, Protocol

from ..models.enums import ClothingCategory, Season


class CVFailure(Exception):
    """Raised by a CVProvider when it cannot produce a result.

    Caught by the orchestrator and persisted as `cv_raw_response={"error": ...}`
    so the user can still see the item with `status=pending` and complete
    it manually.
    """


@dataclass
class CVResult:
    category: Optional[ClothingCategory]
    color_primary: Optional[str]
    color_secondary: Optional[str]
    seasons: List[Season] = field(default_factory=list)
    thickness: int = 2
    # Per-field confidence in [0, 1] — surfaced in the confirm UI later.
    confidence: dict = field(default_factory=dict)
    # The original provider response. Persisted to ClothingItem.cv_raw_response.
    raw: dict = field(default_factory=dict)


class CVProvider(Protocol):
    async def analyze(self, image_bytes: bytes, filename: str) -> CVResult: ...
