from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from app import auth, integrations
from app.authorization import policy, token_scope


def public_asset(path, method):
    if method not in {"GET", "HEAD"}:
        return False
    return path in {
        "/", "/index.html", "/flutter.js", "/flutter_bootstrap.js", "/main.dart.js",
        "/main.dart.wasm", "/main.dart.mjs", "/flutter_service_worker.js",
        "/manifest.json", "/version.json", "/favicon.png",
    } or path.startswith(("/assets/", "/canvaskit/", "/icons/"))


class AuthenticationBoundary(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        path, method = request.url.path, request.method
        access = policy(path, method)
        asset = public_asset(path, method)
        try:
            if request.headers.get("authorization") is not None:
                identity = await run_in_threadpool(integrations.authenticate, request, token_scope(path, method))
                request.state.identity = identity
            elif access != "public" and not asset:
                identity = await run_in_threadpool(auth.authenticate, request)
                request.state.identity = identity
                if access is None:
                    raise HTTPException(403, "route_not_authorized")
                if access == "admin" and not identity["user"]["is_admin"]:
                    raise HTTPException(403, "administrator_required")
            response = await call_next(request)
        except HTTPException as error:
            response = JSONResponse({"detail": error.detail}, status_code=error.status_code, headers=error.headers)
        if not asset or request.headers.get("authorization"):
            response.headers["Cache-Control"] = "private, no-store, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Vary"] = "Cookie, Origin, Authorization"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response
