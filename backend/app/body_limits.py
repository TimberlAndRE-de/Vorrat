import re

from starlette.responses import JSONResponse

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_JSON_BYTES = 64 * 1024


class BodyTooLarge(Exception):
    pass


class BodyLimits:
    """Count actual streamed bytes before JSON/multipart parsing; never spool
    an unbounded upload first. Authentication runs outside this middleware."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in {"GET", "HEAD", "OPTIONS"}:
            return await self.app(scope, receive, send)
        path = scope["path"]
        limit = MAX_JSON_BYTES
        if path in {'/api/auth/preferences','/api/auth/notification-preferences'}:
            limit = 1024
        elif path.startswith("/api/auth/"):
            limit = 8192
        elif path == '/api/ocr/expiry-label' or re.fullmatch(r"/api/(?:products/[1-9][0-9]*/image|stock/[1-9][0-9]*/(?:photos|ocr))", path):
            limit = MAX_IMAGE_BYTES + 65536  # multipart envelope, independent of file cap
        elif path == "/api/stock/import.csv":
            limit = 10 * 1024 * 1024
        headers = dict(scope["headers"])
        try:
            size = int(headers.get(b"content-length", b"0"))
            if size < 0:
                raise ValueError()
        except ValueError:
            return await JSONResponse({"detail": "invalid_content_length"}, 400)(scope, receive, send)
        if size > limit:
            return await JSONResponse({"detail": "request_too_large"}, 413)(scope, receive, send)
        total, exceeded = 0, False

        async def counted_receive():
            nonlocal total, exceeded
            message = await receive()
            total += len(message.get("body", b""))
            if total > limit:
                exceeded = True
                raise BodyTooLarge()
            return message

        async def guarded_send(message):
            if not exceeded:
                await send(message)

        try:
            await self.app(scope, counted_receive, guarded_send)
        except Exception:
            if not exceeded:
                raise
        if exceeded:
            await JSONResponse({"detail": "request_too_large"}, 413)(scope, receive, send)
