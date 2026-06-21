"""CSRF protection: synchronizer-token pattern.

Flow:
1. The client calls GET /auth/csrf, which sets a non-HttpOnly `csrf_token`
   cookie and returns the same value in the JSON body. The client stores it
   (e.g. in memory, NOT localStorage).
2. For state-changing requests (POST/PUT/DELETE), the client reads the cookie
   and sends the value in the `X-CSRF-Token` header.
3. The CSRF middleware compares cookie value vs header value. Mismatch -> 403.
"""
import secrets

from fastapi import Request, Response

CSRF_HEADER = "X-CSRF-Token"


def issue_csrf_token(response: Response, cookie_name: str) -> str:
    token = secrets.token_urlsafe(32)
    # NOTE: NOT HttpOnly — must be readable by JavaScript to put in header.
    response.set_cookie(
        key=cookie_name,
        value=token,
        httponly=False,
        samesite="lax",
        secure=False,  # set True behind HTTPS in production
        path="/",
    )
    return token


async def verify_csrf(request: Request, cookie_name: str) -> bool:
    # Skip CSRF for safe methods; the router only attaches this dependency to
    # mutating endpoints, but we double-check here.
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return True
    cookie_value = request.cookies.get(cookie_name)
    header_value = request.headers.get(CSRF_HEADER)
    if not cookie_value or not header_value:
        return False
    # Constant-time compare to avoid timing leaks.
    return secrets.compare_digest(cookie_value, header_value)
