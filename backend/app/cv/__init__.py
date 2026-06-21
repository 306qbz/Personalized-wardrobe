"""CV provider abstraction.

A real provider (Google Vision, 阿里云视觉智能, custom model, etc.) will
be plugged in here later. For MVP, the MockCVProvider returns plausible
guesses based on the filename and a hash of the image bytes — enough to
drive the E2E seam and demo the full pending → confirmed flow.
"""
from .base import CVFailure, CVProvider, CVResult  # noqa: F401
from .mock import MockCVProvider, get_default_provider  # noqa: F401
