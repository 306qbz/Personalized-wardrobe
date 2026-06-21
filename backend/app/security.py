"""Password hashing helpers."""
import bcrypt

# bcrypt rounds=12 is a reasonable default for MVP. Raise to slow down brute
# force; lower if login latency becomes user-visible.
_ROUNDS = 12
_BCRYPT_MAX = 72  # bcrypt's hard byte limit; we truncate rather than 500


def hash_password(plain: str) -> str:
    # bcrypt hashes bytes; we truncate to the 72-byte limit. Anything past 72
    # bytes is silently discarded by bcrypt anyway — being explicit avoids a
    # ValueError on bcrypt 5.x.
    pw = plain.encode("utf-8")[:_BCRYPT_MAX]
    return bcrypt.hashpw(pw, bcrypt.gensalt(rounds=_ROUNDS)).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain.encode("utf-8")[:_BCRYPT_MAX],
            hashed.encode("utf-8"),
        )
    except (ValueError, TypeError):
        # Malformed hash in DB (e.g. legacy pbkdf2) — treat as failed login.
        return False
