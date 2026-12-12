# Running Novel OS in Docker

## Compose (two services)

```bash
cp .env.example .env              # add keys, or add connections in the studio later
docker compose up --build         # studio: http://localhost:3000, API: http://localhost:8000
```

- `api` runs uvicorn; `web` runs the Next standalone server and proxies `/api` to `http://api:8000`.
- The `novel-data` volume holds `/app/data` (SQLite database and media). Back it up, or use
  the studio's `.novelos.zip` export.
- Ports: `NOVEL_OS_WEB_PORT` and `NOVEL_OS_API_PORT` change the host side.
- Healthchecks: `GET /api/health` (api) and `GET /healthz` (web, answers without the API); `web` waits for a healthy `api`.
- Both services run as non-root users (uid 10001 for the API, 1000 for the web).

### Postgres

```bash
NOVEL_OS_DATABASE_URL=postgresql+psycopg://novel:novel@postgres:5432/novel_os \
  docker compose --profile postgres up --build
```

`psycopg[binary]` is installed in the image. Migrations run on API startup. Start the `postgres`
service first (or rerun `up`) if the API starts before the database accepts connections.

### Optional cloud providers

The base image has no AWS, Google Cloud or Azure SDKs. They are imported only when a connection
uses that provider, so add the ones you need at build time:

```bash
EXTRA_PIP="boto3 google-genai azure-identity" docker compose build api
# same packages as the pyproject extras: pip install "novel-os[aws,gcp,azure]"
```

### Research browser

```bash
WITH_BROWSER=1 docker compose build api     # installs Playwright + headless Chromium (~400 MB)
```

## One container

Each release is published as `ghcr.io/mrigankad/novelos:<version>` for amd64 and arm64:

```bash
docker run -p 127.0.0.1:3000:3000 -v novel-data:/app/data \
  -e NOVEL_OS_PASSWORD=choose-one ghcr.io/mrigankad/novelos:0.0.1
```

The password is required: inside a container the server can't tell who is calling, so it won't start
without one. To update, pull the new version and run it with the same volume, after a backup.

To build the image yourself:

```bash
docker build -t novel-os .                  # target "all": uvicorn + node under scripts/supervise.py
docker build --target api -t novel-os-api . # API only, with the same non-root, slim runtime
docker run -p 127.0.0.1:3000:3000 -v novel-data:/app/data -e NOVEL_OS_PASSWORD=choose-one novel-os
```

## Notes

- The API URL the studio proxies to is fixed when the web image is built (Next resolves rewrites
  at build time); compose passes `NOVEL_OS_API_URL=http://api:8000` as a build arg.
- If you open the studio on a host other than `localhost:3000`, set `NOVEL_OS_CORS_ORIGINS`
  (only needed for direct browser calls to the API; the proxy is same-origin).
- The containers have no auth. Don't expose them to the internet without a reverse proxy that adds it.

## Access

The studio has no accounts. By default compose publishes both ports on `127.0.0.1`, so only this
computer can reach it. To write from another device, set a password and bind to all interfaces:

```
NOVEL_OS_PASSWORD=choose-one NOVEL_OS_BIND=0.0.0.0 docker compose up
```

Beta-reader links (`/read/...`) never need the password.

Three variables control where the server listens and which names it answers to:

| Variable | Where it is read | What it does |
|---|---|---|
| `NOVEL_OS_PUBLISH_ADDRESS` | API startup (`auth.check_bind`) | The host address the port is published on. Compose sets it from `NOVEL_OS_BIND`. When it is set, it decides whether the server may start without a password: a loopback address is fine, any other address needs `NOVEL_OS_PASSWORD`. |
| `NOVEL_OS_BIND_HOST` | API startup, when `NOVEL_OS_PUBLISH_ADDRESS` is not set | The address the server itself was started on (`0.0.0.0` inside the image, `127.0.0.1` by default). Used by the same check. |
| `NOVEL_OS_ALLOWED_HOSTS` | The studio API in local-only mode, and MCP HTTP mode (`python -m server.mcp_server --http`) | A comma-separated list of extra host names or addresses to accept in the `Host` and `Origin` headers, for example `studio.lan,192.168.1.20`. |

For the MCP HTTP server, loopback names are always accepted, and so is the bind address when it is
a concrete address. A wildcard bind (`0.0.0.0` or `::`) also accepts this machine's own host name
and its interface addresses, so a client on the LAN that types the machine's name or IP gets in.
A name that only resolves to the machine (for example a DNS rebinding target) is refused unless it
is listed in `NOVEL_OS_ALLOWED_HOSTS`. The MCP server still requires `NOVEL_OS_MCP_TOKEN` on every
request.
