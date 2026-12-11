# syntax=docker/dockerfile:1.7
#
# Novel OS 2. Targets:
#   api   FastAPI server only            (docker-compose.yml service "api")
#   web   Next.js standalone studio only (docker-compose.yml service "web")
#   all   both in one container under scripts/supervise.py (the default)
#
#   docker build -t novel-os .                                    # all-in-one
#   docker build --target api --build-arg WITH_BROWSER=1 .         # + Chromium for research
#   docker build --target api --build-arg EXTRA_PIP="boto3 google-genai azure-identity" .
#
# Every runtime stage runs as a non-root user (uid 10001 for Python, 1000 for Node).
# No compilers or package managers end up in the final layers: Python dependencies are
# installed into a venv in the "deps" stage and only the venv is copied forward; the Node
# runtime keeps just the node binary (npm and corepack are removed).
#
# NOVEL_OS_API_URL is baked into the web build: Next resolves rewrites at build time.
# The all-in-one image talks to 127.0.0.1:8000; compose builds web with http://api:8000.

ARG PYTHON_VERSION=3.13
ARG NODE_VERSION=22

# ---------------------------------------------------------------- web build
FROM node:${NODE_VERSION}-bookworm-slim AS web-build
WORKDIR /src/web
ENV NEXT_TELEMETRY_DISABLED=1
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY web/ ./
ARG NOVEL_OS_API_URL=http://127.0.0.1:8000
ENV NOVEL_OS_API_URL=${NOVEL_OS_API_URL}
RUN npx next build \
 && mkdir -p /out \
 && cp -r .next-prod/standalone/. /out/ \
 && mkdir -p /out/.next-prod \
 && cp -r .next-prod/static /out/.next-prod/static \
 && cp -r public /out/public

# ---------------------------------------------------------------- python deps
# Build-only stage: wheels are installed here and the venv is copied into the runtime stage.
FROM python:${PYTHON_VERSION}-slim-bookworm AS deps
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
WORKDIR /build
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt "psycopg[binary]>=3.1"
# Optional provider SDKs, e.g. --build-arg EXTRA_PIP="boto3 google-genai azure-identity".
ARG EXTRA_PIP=""
RUN if [ -n "$EXTRA_PIP" ]; then pip install --no-cache-dir ${EXTRA_PIP}; fi

# ---------------------------------------------------------------- python runtime
FROM python:${PYTHON_VERSION}-slim-bookworm AS py
LABEL org.opencontainers.image.title="Novel OS" \
      org.opencontainers.image.description="AI novel-writing studio" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PATH=/opt/venv/bin:$PATH \
    NOVEL_OS_DATA_DIR=/app/data \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN groupadd --system --gid 10001 novel \
 && useradd --system --uid 10001 --gid novel --home-dir /app --shell /usr/sbin/nologin novel
COPY --from=deps /opt/venv /opt/venv
WORKDIR /app
# Optional headless Chromium for the research swarm (adds ~400 MB). Runs as root for apt,
# then the browsers sit in a path the non-root user can read.
ARG WITH_BROWSER=0
RUN if [ "$WITH_BROWSER" = "1" ]; then \
      pip install --no-cache-dir "playwright>=1.48" \
      && playwright install --with-deps chromium \
      && rm -rf /var/lib/apt/lists/*; \
    fi
COPY alembic.ini ./
COPY migrations/ migrations/
COPY server/ server/
COPY core/ core/
COPY agents/ agents/
COPY templates/ templates/
COPY novel_os/ novel_os/
COPY scripts/ scripts/
RUN mkdir -p /app/data && chown -R 10001:10001 /app/data
VOLUME ["/app/data"]

# ---------------------------------------------------------------- api
FROM py AS api
EXPOSE 8000
ENV NOVEL_OS_BIND_HOST=0.0.0.0
USER 10001:10001
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=4).status==200 else 1)"
CMD ["python", "-m", "uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]

# ---------------------------------------------------------------- web
FROM node:${NODE_VERSION}-bookworm-slim AS web
WORKDIR /app/web
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
LABEL org.opencontainers.image.licenses="AGPL-3.0-or-later"
# The standalone bundle needs only the node binary. Drop npm, npx and corepack from the image.
RUN rm -rf /usr/local/lib/node_modules /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
 && rm -rf /opt/yarn* /usr/local/bin/yarn /usr/local/bin/yarnpkg
COPY --from=web-build --chown=1000:1000 /out/ ./
USER 1000:1000
EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD node -e "fetch('http://127.0.0.1:3000/healthz').then(r=>process.exit(r.status===200?0:1)).catch(()=>process.exit(1))"
CMD ["node", "server.js"]

# ---------------------------------------------------------------- all-in-one
FROM py AS all
COPY --from=web-build /usr/local/bin/node /usr/local/bin/node
COPY --from=web-build --chown=10001:10001 /out/ /app/web/
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0 \
    NOVEL_OS_API_HOST=0.0.0.0 NOVEL_OS_WEB_HOST=0.0.0.0
USER 10001:10001
EXPOSE 3000 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health',timeout=4); u.urlopen('http://127.0.0.1:3000/healthz',timeout=4)"
CMD ["python", "scripts/supervise.py"]
