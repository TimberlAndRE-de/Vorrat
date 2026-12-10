FROM ghcr.io/cirruslabs/flutter:3.44.0@sha256:46691e311715845de03a3ba4753a475476936805b29431b1f00f1816981033f8 AS webbuilder
COPY frontend/ /src
RUN cd /src && flutter build web --base-href=/

# uv's official distroless image ships a statically-linked (musl-compatible)
# binary — copying just the executable out of it is the documented way to
# add uv to another base image.
FROM ghcr.io/astral-sh/uv:0.11.28@sha256:0f36cb9361a3346885ca3677e3767016687b5a170c1a6b88465ec14aefec90aa AS uv

# Resolve the locked backend dependency set into a venv. This stage is based
# on the *same* Alpine image as the runtime stage below so the venv's
# compiled extensions (pydantic-core, uvloop, ...) are ABI-compatible when
# copied across.
FROM alpine:3.23@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2 AS backend-builder
RUN apk add --no-cache python3
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock /app/
# --frozen installs exactly what's pinned in uv.lock and fails instead of
# silently re-resolving if pyproject.toml and uv.lock have drifted apart.
# --no-install-project skips installing vorrat-backend itself: the runtime
# stage below runs straight from the copied source tree, not an installed
# package.
RUN uv sync --frozen --no-install-project --no-dev

FROM backend-builder AS ocr-models
COPY backend/ocr-models.json /ocr-models.json
COPY backend/scripts/fetch_ocr_models.py /fetch-ocr-models.py
RUN python3 /fetch-ocr-models.py /ocr-models.json /ocr-data

FROM alpine:3.23@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2 AS runtime

# Upgrade first so patched Alpine packages (e.g. libssl3, libcurl security
# fixes released after this base tag) land in the final image instead
# of whatever was current when the base image was published.
RUN apk upgrade --no-cache && apk add --no-cache python3 tesseract-ocr

# Run straight from the source tree (no package install step) so that
# copying the Flutter web build into app/static below lands where main.py
# actually looks for it at runtime.
WORKDIR /app
COPY backend/ /app
COPY LICENSE /app/LICENSE
COPY --from=backend-builder /app/.venv /app/.venv
COPY --from=ocr-models /ocr-data /app/ocr-data
ENV PATH="/app/.venv/bin:${PATH}"
COPY --from=webbuilder /src/build/web /app/app/static
ENV DATABASE_URL=sqlite:////data/vorrat.db UPLOADS_DIR=/data/uploads AUTH_DATABASE_URL=sqlite:////data/auth.db
RUN mkdir -p /data
COPY vorrat/entrypoint.sh /usr/local/bin/vorrat-entrypoint
RUN chmod +x /usr/local/bin/vorrat-entrypoint
EXPOSE 8099
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import json,urllib.request; assert json.load(urllib.request.urlopen('http://127.0.0.1:8099/api/health',timeout=3))['status']=='ok'"
ARG APP_VERSION=2.0.0
ARG VCS_REF=unknown
ENTRYPOINT ["/usr/local/bin/vorrat-entrypoint"]

LABEL \
    org.opencontainers.image.version="$APP_VERSION" \
    org.opencontainers.image.revision="$VCS_REF" \
    org.opencontainers.image.title="Vorrat" \
    org.opencontainers.image.description="Self-hosted grocery & stock management" \
    org.opencontainers.image.source="https://github.com/TimberlAndRE-de/Vorrat" \
    org.opencontainers.image.licenses="MIT"
