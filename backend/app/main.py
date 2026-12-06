import ipaddress

import anyio
from fastapi import Depends, FastAPI, Request
from redis import Redis
from sqlalchemy.orm import Session
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import LOCAL_HOSTS, get_settings
from app.core.errors import DomainError, RateLimited
from app.core.redis import get_redis
from app.db.session import get_db
from app.services import monitoring
from app.core import log_privacy, rate_limit

log_privacy.install()  # no GPS / phone numbers / search words in access logs (audit P6-02)

_s = get_settings()
_dev_docs = _s.env in ("dev", "test")  # no public API explorer on a reachable server (staging/prod)
app = FastAPI(title="SHOWCASE API", version="0.1.0", docs_url="/docs" if _dev_docs else None,
              redoc_url="/redoc" if _dev_docs else None, openapi_url="/openapi.json" if _dev_docs else None)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",  # API answers carry tokens and personal data
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
}


class SecurityHeadersMiddleware:
    """Adds SECURITY_HEADERS to every answer. Plain ASGI (not @app.middleware), so bodies pass through in one
    piece and the gzip size threshold below works."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                have = {k.lower() for k, _ in message.get("headers", [])}
                extra = [(k.lower().encode(), v.encode()) for k, v in SECURITY_HEADERS.items()
                         if k.lower().encode() not in have]  # keep an explicit cache policy (e.g. the QR image)
                message = {**message, "headers": [*message.get("headers", []), *extra]}
            await send(message)

        await self.app(scope, receive, send_with_headers)


class _TooLarge(Exception):
    pass


class BodyLimitMiddleware:
    """Caps request bodies at max_body_bytes, counting the bytes as they arrive — so a chunked upload without
    Content-Length is stopped too (security audit), not buffered into memory."""

    def __init__(self, app, max_bytes: int):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        length = headers.get(b"content-length", b"")
        if length.isdigit() and int(length) > self.max_bytes:
            return await self._reject(send)
        seen = 0
        started = rejected = False

        async def limited_receive():
            nonlocal seen, started, rejected
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_bytes:
                    if not started:  # answer now: the app may turn the exception below into a generic 400
                        started = rejected = True
                        await self._reject(send)
                    raise _TooLarge
            return message

        async def tracking_send(message):
            nonlocal started
            if rejected:
                return  # we already answered 413
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _TooLarge:
            if not started:
                await self._reject(send)

    @staticmethod
    async def _reject(send):
        body = b'{"error":"too_large","message":"Request is too large"}'
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_s.cors_origins,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type"],
)


class GZipExceptAuth:
    """Compress JSON over 1 KB (QA: answers were sent uncompressed), but never login/refresh answers: they carry
    tokens next to text the caller sent, which compression could leak through the response size (BREACH)."""

    def __init__(self, app):
        self.app, self.gzip = app, GZipMiddleware(app, minimum_size=1000)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not scope.get("path", "").startswith("/api/v1/auth/"):
            return await self.gzip(scope, receive, send)
        return await self.app(scope, receive, send)


app.add_middleware(GZipExceptAuth)
app.add_middleware(BodyLimitMiddleware, max_bytes=_s.max_body_bytes)
class IpRateLimitMiddleware:
    """Audit P5-01: one IP may make at most `ip_requests_per_minute` API calls per minute (429 above that), so a
    single machine cannot flood every endpoint. Health checks are exempt. If Redis is down the request goes through
    (the readiness check reports Redis) rather than taking the whole site down."""

    EXEMPT = ("/health",)

    def __init__(self, app, per_minute: int):
        self.app, self.per_minute = app, per_minute

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or self.per_minute <= 0 or scope.get("method") == "OPTIONS"
                or scope.get("path", "").startswith(self.EXEMPT)):
            return await self.app(scope, receive, send)
        ip = (scope.get("client") or ("unknown", 0))[0]
        if _internal(ip):  # the web server's own page rendering, Docker network, this machine
            return await self.app(scope, receive, send)
        redis = app.dependency_overrides.get(get_redis, get_redis)()
        try:
            await anyio.to_thread.run_sync(rate_limit.hit, redis, "ip_min", ip, self.per_minute, 60)
        except RateLimited:
            body = b'{"error":"rate_limited","message":"Too many requests, please try again later"}'
            return await send_json(send, 429, body, [(b"retry-after", b"60")])
        except Exception:  # noqa: BLE001 - Redis trouble must not block every request
            pass
        await self.app(scope, receive, send)


def _internal(ip: str) -> bool:
    """Private and loopback addresses are our own containers (the web app renders shop pages through the API for
    every visitor, so it must not share one counter). Visitors arrive through the proxy with their real IP
    (uvicorn --proxy-headers), so they are always counted."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return addr.is_private or addr.is_loopback


async def send_json(send, status: int, body: bytes, extra=()):
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                            *[(k.lower().encode(), v.encode()) for k, v in SECURITY_HEADERS.items()], *extra]})
    await send({"type": "http.response.body", "body": body})


app.add_middleware(IpRateLimitMiddleware, per_minute=_s.ip_requests_per_minute)
# Outermost: answer only to known Host names (QA: "Host: evil.example" used to get 200).
_hosts = [*LOCAL_HOSTS, *_s.allowed_hosts] + (["testserver"] if _s.env == "test" else [])
app.add_middleware(TrustedHostMiddleware, allowed_hosts=_hosts)


@app.exception_handler(DomainError)
def domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"error": exc.code, "message": exc.message})


@app.get("/health", tags=["meta"])
def health() -> dict:
    """Liveness: the process answers. Cheap, for load balancers."""
    return {"status": "ok"}


@app.get("/health/ready", tags=["meta"])
def health_ready(db: Session = Depends(get_db), redis: Redis = Depends(get_redis)) -> JSONResponse:
    """Readiness (audit P12-02): the API can really serve, i.e. Postgres and Redis both answer. 503 otherwise.
    Used by Docker's healthcheck, so it must not depend on the worker (which waits for the API to be healthy)."""
    return _health({"db": monitoring.db_status(db), "redis": monitoring.redis_status(redis)})


@app.get("/health/full", tags=["meta"])
def health_full(db: Session = Depends(get_db), redis: Redis = Depends(get_redis)) -> JSONResponse:
    """For an outside uptime monitor (docs/MONITORING.md): also background jobs (heartbeat every 5 min) and the
    daily backup (LAST_OK under 26 h, when BACKUP_DIR is mounted). 503 if any part is not ok."""
    return _health({"db": monitoring.db_status(db), "redis": monitoring.redis_status(redis),
                    "jobs": monitoring.jobs_status(redis), "backup": monitoring.backup_status(_s.backup_dir)},
                   allowed={"off"})


def _health(checks: dict[str, str], allowed: set[str] = frozenset()) -> JSONResponse:
    ok = all(v == "ok" or v in allowed for v in checks.values())
    return JSONResponse(status_code=200 if ok else 503, content={"status": "ok" if ok else "down", **checks})


@app.get("/api/v1/app-info", tags=["meta"])
def app_info() -> dict:
    """Public: lets the app show a TEST MODE banner on a staging server."""
    return {"test_mode": _s.env != "prod" and _s.sms_provider == "test"}


app.include_router(api_router)
