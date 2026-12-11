# Deployment

## 1. Single server with Docker Compose

Requirements: Docker 24+ with Compose v2, 2 vCPU / 4 GB RAM minimum (Chromium rendering and ffmpeg
benefit from more), disk for media.

```bash
git clone <your repo> ame && cd ame
cp .env.example .env
# edit .env: set alphanumeric POSTGRES_PASSWORD and strong S3_SECRET_KEY values, APP_PORT, optional AMAZON_API_* credentials
docker compose up -d --build
docker compose ps
```

For Windows PowerShell, use `Copy-Item .env.example .env` instead of `cp`. Compose builds the images on
the deployment machine, starts the database, Redis, storage, API, worker, scheduler and web UI, and keeps
their persistent data in named volumes. The host needs Docker Engine/Desktop with the Compose plugin and
enough disk space for media. No host Python, Node.js, PostgreSQL, Redis or FFmpeg installation is needed.
After the first successful build, use `docker compose up -d` to start the stack again.

The app is served on port **8080** by nginx (`/` → Next.js, `/api` → FastAPI). Put it behind your TLS
terminator (Caddy, Traefik, a cloud load balancer) or add a certificate to `deploy/nginx.conf`. The
anonymous app is intended for trusted/private access; protect it with authentication and TLS before
exposing it to the public internet. Keep `.env` private and replace the example passwords. Use an
alphanumeric `POSTGRES_PASSWORD` so it is safe to place in the database URL.

Services: `postgres`, `redis`, `s3` (S3Proxy on a volume), `backend` (API), `worker` (Celery, queues
`extract` and `exports`), `beat` (periodic resume of interrupted jobs), `frontend`, `nginx`.

Scale workers: `docker compose up -d --scale worker=3`. Every worker shares the per-domain rate limit
through Redis, so more workers do not mean more requests per second to Amazon; they help with media
downloads and exports.

Build without Chromium (smaller image, HTTP-only fetching):
`docker compose build --build-arg INSTALL_PLAYWRIGHT=false backend worker beat` and set `FETCH_MODE=http`.

### Storage options

- **S3-compatible (default, `STORAGE_BACKEND=s3`)**: the bundled `s3` service (S3Proxy on a Docker volume),
  or any managed S3 service (see below).
- **Self-hosted MinIO (`STORAGE_BACKEND=minio`)**: configure the same S3 endpoint, bucket, region and
  credentials to use a MinIO server. See the laptop setup below.
- **Folder on your computer (`STORAGE_BACKEND=local`)**: media is written to `MEDIA_DIR` (bind-mounted into the
  `backend`, `worker` and `beat` containers at `/data/media`). On Linux set `LOCAL_UID` / `LOCAL_GID` to your
  user's ids so you own the files; Docker Desktop on macOS/Windows needs no change. On Windows use forward
  slashes, e.g. `MEDIA_DIR=C:/Users/me/AmazonMedia`. Back this folder up together with the database.
  For local development without Docker, set `STORAGE_BACKEND=local STORAGE_LOCAL_ROOT=/path/to/folder`.

### Using managed services instead

- **Storage**: remove the `s3` service and set `S3_ENDPOINT_URL` (empty for AWS S3), `S3_REGION`,
  `S3_BUCKET`, keys. The bucket is created at start-up if missing; it should stay private.
- **Database**: point `DATABASE_URL` at RDS / Cloud SQL / Neon (`postgresql+psycopg://…`). Tables are created
  at start-up; `schema.sql` is provided for review or manual creation.
- **Redis**: Elasticache / Upstash / Memorystore via `REDIS_URL`.

### Using your laptop as S3-compatible storage

The app's S3 backend can talk to MinIO, which is an S3-compatible server and stores objects on the laptop's
disk; this does not create an AWS S3 account or AWS storage bill. The laptop must stay powered on and online.
The MinIO API is bound to localhost, its admin console is not published, and the bootstrap creates a
bucket-scoped app key for the backend.

1. Install and start Docker Desktop. Get MinIO AIStor's free single-node license from its official
   [pricing page](https://www.min.io/pricing), then save the downloaded license as
   `storage/minio.license`. The current official container requires this license.
2. Copy `.env.storage.example` to `.env.storage` and set unique strong values for all four credentials.
   Keep `S3_BUCKET=ame-media` to match the bucket-scoped policy. Keep `.env.storage` private; it is
   git-ignored.
3. Start the storage service from the repository root:
   `docker compose --env-file .env.storage -f docker-compose.storage.yml up -d`
   The actual object files are stored under `./media` on the laptop.
4. Sign in to Tailscale on the laptop, enable Funnel for the tailnet, then expose only the MinIO API port
   with `tailscale funnel --bg 9000`. Do not expose port `9001` (the MinIO admin console). The Funnel URL
   is public HTTPS; keep the app S3 key secret and use only that key in the deployed backend.
5. Configure the backend and worker's environment on the hosting provider:
   `STORAGE_BACKEND=minio`, `S3_ENDPOINT_URL=https://<your-funnel-hostname>`, `S3_REGION=us-east-1`,
   `S3_BUCKET=ame-media`, `S3_ACCESS_KEY`, and `S3_SECRET_KEY` from `.env.storage`.

This keeps media on the laptop, but Render must be able to reach the Funnel URL. Tailscale must remain
connected, Docker and MinIO must remain running, and the laptop must not sleep. If the current network
blocks Tailscale or Docker Desktop is unavailable, the endpoint will not work until connectivity is fixed.
The Funnel command and URL should be verified with `tailscale funnel status` after signing in.

### Backups

Back up the Postgres volume (`pg_dump`) and the storage bucket together, since asset rows reference
storage keys. Export ZIPs live under `exports/` in the bucket; a lifecycle rule (for example, delete after 7
days) keeps it tidy.

## 2. Local development

The backend loads the project-root `.env` regardless of its working directory; process environment variables
override values from that file.

```bash
# infrastructure only
docker run -d --name ame-pg -e POSTGRES_USER=ame -e POSTGRES_PASSWORD=ame -e POSTGRES_DB=ame -p 5432:5432 postgres:16-alpine
docker run -d --name ame-redis -p 6379:6379 redis:7-alpine
# storage: either a local folder (export STORAGE_BACKEND=local STORAGE_LOCAL_ROOT=$HOME/AmazonMedia), or an S3 endpoint such as S3Proxy:
docker run -d --name ame-s3 -p 9000:80 -e S3PROXY_AUTHORIZATION=aws-v2-or-v4 -e S3PROXY_IDENTITY=ame-s3 \
  -e S3PROXY_CREDENTIAL=ame-s3-secret -e S3PROXY_ENDPOINT=http://0.0.0.0:80 -e JCLOUDS_PROVIDER=filesystem \
  -e JCLOUDS_FILESYSTEM_BASEDIR=/data andrewgaul/s3proxy

# backend
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt && python -m playwright install chromium
export DATABASE_URL=postgresql+psycopg://ame:ame@localhost:5432/ame REDIS_URL=redis://localhost:6379/0 \
       STORAGE_BACKEND=s3 S3_ENDPOINT_URL=http://localhost:9000 S3_ACCESS_KEY=ame-s3 S3_SECRET_KEY=ame-s3-secret
uvicorn app.main:app --reload --port 8000
celery -A app.celery_app.celery worker -Q extract,exports --loglevel=INFO     # second terminal
celery -A app.celery_app.celery beat --loglevel=INFO                          # optional, third terminal

# frontend (proxies /api to BACKEND_URL)
cd frontend && npm ci && BACKEND_URL=http://localhost:8000 npm run dev        # http://localhost:3000
```

## 3. Configuration reference

All settings are environment variables (see `.env.example` and `backend/app/config.py`). The important ones:

| Variable | Default | Purpose |
| --- | --- | --- |
| `STORAGE_BACKEND` | `s3` | `s3` (AWS/S3Proxy), `minio` (self-hosted S3-compatible), or `local` (folder on this computer) |
| `APP_PORT` | `8080` | Host port exposed by nginx |
| `MEDIA_DIR` | `./media` | Host folder used when `STORAGE_BACKEND=local` (Docker) |
| `STORAGE_LOCAL_ROOT` | `/data/media` | Folder path the app writes to when `STORAGE_BACKEND=local` |
| `FETCH_MODE` | `auto` | `http`, `playwright`, or `auto` (render only when needed) |
| `DOMAIN_MIN_INTERVAL_SECONDS` | `3` | Minimum gap between page requests per Amazon domain |
| `MEDIA_MIN_INTERVAL_SECONDS` | `0.25` | Gap between media downloads per media host |
| `MAX_ATTEMPTS` | `3` | Automatic attempts for transient failures |
| `STALE_JOB_MINUTES` | `15` | Jobs stuck longer than this are re-queued by the resume sweep |
| `MAX_IMAGE_BYTES` / `MAX_VIDEO_BYTES` | 40 MB / 500 MB | Download caps |
| `DOWNLOAD_VIDEOS` | `true` | Save MP4 / unencrypted HLS files (otherwise URLs only) |
| `FFMPEG_PATH` | `ffmpeg` | Uses bundled ffmpeg if the system executable is unavailable; empty disables HLS downloads |
| `SSRF_RESOLVE_DNS` | `true` | Refuse hosts resolving to private addresses (keep on in production) |
| `API_RATE_LIMIT_PER_MINUTE` | `240` | Per-client API limit (0 disables) |
| `MAX_URLS_PER_BATCH` | `1000` | Batch size cap |
| `AMAZON_API_*` | disabled | Official Creators API credentials |

## 4. Operations

- Health: `GET /api/health`.
- Logs: `docker compose logs -f worker` shows every product, retry and failure reason.
- Stuck batch after a crash: open it and click **Resume**, or wait for the 5-minute sweep.
- Many `blocked_captcha` failures: Amazon is rate-limiting your server's IP. Increase
  `DOMAIN_MIN_INTERVAL_SECONDS`, run smaller batches, retry later, or configure the official API.
