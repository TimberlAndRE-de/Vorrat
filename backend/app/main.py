from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles

from app import __version__, off_client, auth
from app.auth_boundary import AuthenticationBoundary
from app.request_security import RequestSecurity
from app.body_limits import BodyLimits
from app import media
from app.routers import integration_tokens, expiry
from app.routers import authentication
from app.routers import activity, personal_preferences
from app.routers import batch_photos
from app.routers import smart_inventory, notifications
from app.config import settings as app_settings
from app.routers import (
    barcode,
    categories,
    consumption_log,
    locations,
    products,
    settings,
    shopping_list,
    stats,
    stock,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Shared OFF HTTP client, reused across all Open Food Facts lookups (and
    # their retries) for connection pooling instead of a new connection per
    # request -- see off_client.py.
    auth.initialize()
    off_client.init_client()
    try:
        yield
    finally:
        await off_client.close_client()


app = FastAPI(title="Vorrat", version=__version__, lifespan=lifespan, redirect_slashes=False)


@app.exception_handler(RequestValidationError)
async def validation_error(request, error):
    # Pydantic's default errors include input values, including passwords.
    if request.url.path.startswith("/api/auth/"):
        code = "invalid_input"
        for item in error.errors():
            if item["loc"][-1] in {"password", "new_password"} and item["type"] in {"string_too_short", "string_too_long"}:
                code = "password_length"
        return JSONResponse({"detail": code}, status_code=422)
    from fastapi.exception_handlers import request_validation_exception_handler
    return await request_validation_exception_handler(request, error)
print(f"Vorrat backend v{__version__} starting", flush=True)

# CORS is opt-in. The authentication boundary remains inside CORS so allowed
# preflights are answered without a session, without authorizing the request.
app.add_middleware(BodyLimits)
app.add_middleware(AuthenticationBoundary)
app.add_middleware(
    CORSMiddleware,
    allow_origins=app_settings.auth_allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token", "Authorization", "X-Vorrat-Account", "X-Vorrat-Batch", "X-Vorrat-Draft", "X-Vorrat-Objects", "X-Vorrat-Operation"],
)
app.add_middleware(RequestSecurity)
app.include_router(authentication.router)
app.include_router(activity.router)
app.include_router(batch_photos.router)
app.include_router(smart_inventory.router)
app.include_router(notifications.router)
app.include_router(personal_preferences.router)
app.include_router(integration_tokens.router)
app.include_router(expiry.router)
app.include_router(media.router)


app.include_router(locations.router)
app.include_router(categories.router)
app.include_router(products.router)
app.include_router(stock.router)
app.include_router(barcode.router)
app.include_router(settings.router)
app.include_router(consumption_log.router)
app.include_router(stats.router)
app.include_router(shopping_list.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "version": __version__}


# Uploaded product photos (#210), served back out the same way the Flutter
# web build below is. Mounted (and thus route-matched) before the "/"
# catch-all mount further down -- Starlette matches mounts in registration
# order, so this must come first or every /uploads/* request would be
# swallowed by that catch-all instead. Created eagerly (unlike STATIC_DIR
# below) since, unlike the Flutter build, this isn't optional -- local dev
# without a prior upload just gets an empty directory.
UPLOADS_DIR = Path(app_settings.uploads_dir)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)



# The Flutter web build only exists once the Docker image copies it in (see
# vorrat/Dockerfile) — plain local backend dev runs API-only.
STATIC_DIR = Path(__file__).parent / "static"

if STATIC_DIR.exists():

    @app.get("/", include_in_schema=False)
    def index():
        page_html = (STATIC_DIR / "index.html").read_text()
        # no-cache (not no-store): still lets the browser send a conditional
        # request and reuse the body on a 304, but forces revalidation every
        # load instead of serving a stale post-update index.html from the
        # heuristic cache.
        return HTMLResponse(page_html, headers={"Cache-Control": "no-cache"})

    class NoCacheStaticFiles(StaticFiles):
        # Flutter web's build output isn't content-hashed (main.dart.js,
        # flutter_service_worker.js etc keep fixed names across builds), so
        # without this every asset is as cache-stale-prone as index.html
        # above after an update.
        def file_response(self, *args, **kwargs):
            response = super().file_response(*args, **kwargs)
            response.headers["Cache-Control"] = "no-cache"
            return response

    app.mount("/", NoCacheStaticFiles(directory=STATIC_DIR), name="static")
