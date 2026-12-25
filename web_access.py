"""Short-lived browser sessions and bounded authentication throttling for one worker."""

from collections import OrderedDict
from dataclasses import dataclass
import secrets
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request, Response

COOKIE = "ps_session"
LIFETIME = 8 * 3600


@dataclass(frozen=True)
class Session:
    tab: str
    guest_digest: str | None
    expires: float


class Sessions:
    def __init__(self):
        self.active = OrderedDict()
        self.lock = Lock()

    def start(self, request: Request, response: Response, guest_digest, *, secure):
        now = monotonic()
        session = Session(secrets.token_urlsafe(24), guest_digest, now + LIFETIME)
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.active.pop(request.cookies.get(COOKIE), None)
            while self.active and (len(self.active) >= 512 or
                                   next(iter(self.active.values())).expires <= now):
                self.active.popitem(last=False)
            self.active[token] = session
        response.set_cookie(COOKIE, token, httponly=True, secure=secure,
                            samesite="strict", path="/api", max_age=LIFETIME)
        return {"tab": session.tab, "guest": guest_digest is not None}

    def get(self, request: Request):
        token = request.cookies.get(COOKIE)
        with self.lock:
            session = self.active.get(token)
            if session and session.expires <= monotonic():
                self.active.pop(token)
                session = None
        tab = request.headers.get("x-farm-tab", "")
        if not session or not secrets.compare_digest(tab.encode(), session.tab.encode()):
            raise HTTPException(401, "Sign in again")
        return session

    def end(self, request: Request, response: Response):
        self.get(request)
        with self.lock:
            self.active.pop(request.cookies.get(COOKIE), None)
        response.delete_cookie(COOKIE, path="/api", httponly=True, samesite="strict")


class Attempts:
    """Bound recent credential failures and in-flight attempts per client and channel."""
    def __init__(self):
        self.recent = OrderedDict()

    async def check(self, request, call_next):
        from fastapi.responses import JSONResponse
        path = request.url.path
        if "authorization" not in request.headers:
            return await call_next(request)
        channel = ("share" if path == "/upload" or path.startswith("/training/")
                   else "device" if path in ("/api/events", "/api/readings", "/api/device/intake")
                   else "farm")
        key = (request.client.host if request.client else "unknown", channel)
        now = monotonic()
        bucket = self.recent.setdefault(key, {})
        self.recent.move_to_end(key)
        if len(self.recent) > 4096:
            self.recent.popitem(last=False)
        for entry, at in list(bucket.items()):
            if now - at >= 60:
                del bucket[entry]
        if len(bucket) >= 12:
            return JSONResponse({"detail": "Too many attempts. Try again in a minute."},
                                status_code=429, headers={"Retry-After": "60"})
        attempt = object()
        bucket[attempt] = now
        response = await call_next(request)
        if response.status_code != 401:
            bucket.pop(attempt, None)
        return response
