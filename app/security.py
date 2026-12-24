"""Shared protection for the API: staff sign-in, rate limits, input cleaning, size limits and security headers.

- Staff routes accept a Care Hub sign-in token, or the ADMIN_KEY in the X-Admin-Key header (for scripts).
  The key is never read from the web address, because addresses end up in logs and browser history.
- Anyone else gets the same plain 404 as for a page that does not exist. With nothing configured, staff routes stay closed.
"""
import hashlib, hmac, os, threading, time
from typing import Optional

from fastapi import Header, HTTPException, Request
from pydantic import BaseModel, model_validator

ADMIN_KEY = os.environ.get("ADMIN_KEY", "")
MAX_BODY = 256 * 1024
BIG_BODY = {"/benchmark": 8 * 1024 * 1024}          # staff-only CSV upload

_hits, _lock = {}, threading.Lock()


# ---------------- who is calling ----------------
def client_ip(req: Request) -> str:
    """Railway's proxy sets X-Real-IP itself. X-Forwarded-For can be typed in by the caller, so it is not used."""
    return req.headers.get("x-real-ip", "").strip() or (req.client.host if req.client else "?")


def not_found():
    return HTTPException(404, "Not Found")


# ---------------- rate limits ----------------
def _recent(key, window, now):
    return [t for t in _hits.get(key, (0, []))[1] if now - t < window]


def blocked(key: str, limit: int, window: int) -> bool:
    with _lock:
        return len(_recent(key, window, time.time())) >= limit


def record(key: str, window: int):
    now = time.time()
    with _lock:
        if len(_hits) > 20000:                          # keep memory bounded: drop everything that has expired
            for k in [k for k, (w, ts) in _hits.items() if not ts or now - ts[-1] > w]: _hits.pop(k, None)
        _hits[key] = (window, _recent(key, window, now) + [now])


def forget(key: str):
    with _lock: _hits.pop(key, None)


def throttle(key: str, limit: int, window: int, message="Too many requests. Please wait a while and try again."):
    if blocked(key, limit, window): raise HTTPException(429, message)
    record(key, window)


def limited(bucket: str, limit: int, window: int):
    """Route dependency: at most `limit` calls per visitor in `window` seconds."""
    def dep(request: Request): throttle(f"{bucket}:{client_ip(request)}", limit, window)
    return dep


# ---------------- staff sign-in ----------------
def same(a: str, b: str) -> bool:
    return hmac.compare_digest(hashlib.sha256(a.encode()).digest(), hashlib.sha256(b.encode()).digest())


def require_staff(request: Request, authorization: Optional[str] = Header(default=None), x_admin_key: Optional[str] = Header(default=None)):
    if authorization:
        from app import hub
        if hub.check_token(authorization.removeprefix("Bearer ").strip()): return True
    if x_admin_key:
        k = "adminkey:" + client_ip(request)
        if not blocked(k, 10, 600):
            if len(ADMIN_KEY) >= 8 and same(x_admin_key, ADMIN_KEY): return True
            record(k, 600)
    raise not_found()


# ---------------- form input ----------------
def clean(v, depth=0):
    """Remove control characters (they can break storage, logs and emails) and stop over-nested input."""
    if depth > 6: raise ValueError("Input is nested too deeply")
    if isinstance(v, str): return "".join(c for c in v if c in "\n\t" or (ord(c) >= 32 and not 127 <= ord(c) < 160))
    if isinstance(v, list): return [clean(x, depth + 1) for x in v]
    if isinstance(v, dict): return {clean(k, depth + 1): clean(x, depth + 1) for k, x in v.items()}
    return v


class SafeModel(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data):
        return clean(data)


def csv_safe(v):
    """A cell that starts like a formula would run when the file is opened in Excel, so it is turned into plain text."""
    return "'" + v if isinstance(v, str) and v.lstrip()[:1] in ("=", "+", "-", "@") else v


# ---------------- size limits and headers ----------------
HEADERS = [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"), (b"referrer-policy", b"no-referrer"),
           (b"strict-transport-security", b"max-age=31536000"), (b"cache-control", b"no-store"), (b"x-robots-tag", b"noindex, nofollow"),
           (b"content-security-policy", b"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")]


class Guard:
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http": return await self.app(scope, receive, send)

        async def send2(msg):
            if msg["type"] == "http.response.start":
                have = {k.lower() for k, _ in msg.get("headers", [])}
                msg["headers"] = list(msg.get("headers", [])) + [h for h in HEADERS if h[0] not in have]
            await send(msg)

        h = dict(scope["headers"])
        size, status = h.get(b"content-length"), None
        if size is None and b"transfer-encoding" in h: status = 411
        elif size is not None and (not size.isdigit() or int(size) > BIG_BODY.get(scope["path"], MAX_BODY)): status = 413
        if status:
            await send2({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json")]})
            return await send2({"type": "http.response.body", "body": b'{"detail":"That request is too large."}'})
        await self.app(scope, receive, send2)
