from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from app import auth


class AuthenticationBoundary(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        path = request.url.path
        private = path == "/api" or path.startswith("/api/") or path == "/uploads" or path.startswith("/uploads/") or path in {"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}
        public = (request.method == "GET" and path == "/api/health") or (request.method == "POST" and path == "/api/auth/login")
        try:
            if private and not public:
                request.state.identity = await run_in_threadpool(auth.authenticate, request)
                if (path == "/api/backup" or path.startswith("/api/backup/") or path == "/api/auth/users" or path.startswith("/api/auth/users/") or path in {"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}) and not request.state.identity["user"]["is_admin"]:
                    raise HTTPException(403, "administrator_required")
            response = await call_next(request)
        except HTTPException as error:
            response = JSONResponse({"detail": error.detail}, status_code=error.status_code, headers=error.headers)
        if private:
            response.headers["Cache-Control"] = "private, no-store, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Vary"] = "Cookie, Origin"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response
