"""Signed-cookie session manager.

We deliberately do not use a server-side session store for MVP. The session
cookie itself is the proof of authentication — it's signed with a secret
(itsdangerous URLSafeTimedSerializer) so the server can detect tampering.
Trade-off: can't force-revoke a session before the cookie expires. That's
fine for MVP; add a server-side session table later if needed.
"""
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import get_settings

_settings = get_settings()
_MAX_AGE = 60 * 60 * 24 * 30  # 30 days


class SessionManager:
    def __init__(self, secret: str, max_age: int = _MAX_AGE) -> None:
        self._serializer = URLSafeTimedSerializer(secret, salt="session")
        self._max_age = max_age

    def encode(self, user_id: str) -> str:
        return self._serializer.dumps({"user_id": user_id})

    def decode(self, token: str) -> str | None:
        try:
            data = self._serializer.loads(token, max_age=self._max_age)
        except (BadSignature, SignatureExpired):
            return None
        user_id = data.get("user_id")
        return user_id if isinstance(user_id, str) else None


session_manager = SessionManager(_settings.session_secret)
