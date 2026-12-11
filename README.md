# Amazon Product Media Extractor

Paste Amazon product URLs (or upload a CSV), click **Start extraction**, and get every publicly available
product image, A+ Content image, video, description, bullet list and price, organised product by product
in a drag-and-drop gallery, with one-click ZIP / CSV / XLSX exports.

```
Paste URLs / CSV  ->  Review  ->  Background extraction (Celery)  ->  Product galleries  ->  Arrange & select  ->  ZIP
```

## What's inside

| Area | Stack |
| --- | --- |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, shadcn/ui (Radix), Framer Motion, dnd-kit, TanStack React Query |
| API | Python 3.12, FastAPI, SQLAlchemy 2, Pydantic 2 |
| Jobs | Celery 5 + Redis (per-product jobs, retries, auto-resume of interrupted jobs) |
| Data | PostgreSQL 16 (`schema.sql`) |
| Media | Your choice: S3-compatible storage (bundled S3Proxy, AWS S3 / R2 / B2 / Spaces, MinIO, or RustFS), **or a plain folder on your own computer** |
| Extraction | Marketplace adapters, HTML/structured-data parser, optional Playwright rendering, optional official Amazon API (Creators API) adapter, ffmpeg for unencrypted HLS |
| Ops | Docker Compose (nginx, frontend, API, worker, beat, Postgres, Redis, S3) |

## Quick start (Docker)

```bash
cp .env.example .env          # set alphanumeric POSTGRES_PASSWORD and strong S3_SECRET_KEY before deployment
docker compose up -d --build
```

Open `http://localhost:8080`. On Windows PowerShell, copy the template with:

```powershell
Copy-Item .env.example .env
```

Change the example passwords/secrets in `.env` before exposing the service publicly. Use an alphanumeric
`POSTGRES_PASSWORD` so it is safe to place in the database URL. Set `APP_PORT` to
choose a different host port. To stop the stack:

```bash
docker compose down
```

### Saving media to a folder on your computer instead of S3

All storage options are supported; pick one in `.env`:

```bash
STORAGE_BACKEND=local
MEDIA_DIR=/home/me/AmazonMedia      # any folder; default ./media next to docker-compose.yml
LOCAL_UID=1000                      # Linux only: your `id -u` / `id -g`, so the files belong to you
LOCAL_GID=1000
```

Images, videos, thumbnails and finished ZIP exports are then written as normal files you can browse:
`MEDIA_DIR/ws/<workspace>/products/<MARKETPLACE>_<ASIN>/…` and `MEDIA_DIR/exports/…`. No S3 keys are needed
(the bundled S3 service still starts but stays unused). Switch back any time with `STORAGE_BACKEND=s3`. Media
saved under one option isn't moved automatically when you switch.

To use a self-hosted MinIO or RustFS server instead, set `STORAGE_BACKEND=minio` or `STORAGE_BACKEND=rustfs`
and configure `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY`, and `S3_SECRET_KEY` for that
server. Both implement the S3 API, so no AWS account is required. See
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#using-your-laptop-as-s3-compatible-storage).

Local development without Docker for the app processes: see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#local-development).

## Features

**Input**: single URL, multi-line paste, CSV upload (a `url` column, any cell containing an Amazon link, or
`asin` + `marketplace` columns). Every URL is validated, the marketplace (23 storefronts: .com, .in, .co.uk,
.de, .ae, .ca, .fr, .it, .es, .nl, .se, .pl, .com.tr, .sa, .eg, .co.jp, .com.au, .sg, .com.mx, .com.br,
.com.be, .ie, .co.za) and ASIN are detected, duplicates and already-extracted products are flagged, and you
choose what to run before anything starts.

**Extraction (only these fields)**: title, URL, ASIN, brand, current price, original/strike price,
description, bullet points, images, videos. No reviews, seller data or technical specs.

**Images**
- Main image, all gallery views (from the page's image-block data), description images, A+ modules,
  premium A+, brand story images (including CSS background images), lazy-loaded `data-src` images.
- Amazon modules explicitly headed "Product Description" are kept in the Product Description section,
  even when Amazon nests them inside its broader A+ page container.
- Highest resolution: Amazon size modifiers (`._AC_SX679_`, `._SL1500_` …) are stripped to fetch the
  original upload; if that fails the next-best rendition is used.
- Original files are stored unmodified; a WebP thumbnail is generated for previews.
- Duplicates: same image id (URL), identical bytes (SHA-256) and near-identical images (perceptual dHash).
  The highest-resolution copy is kept; duplicates are hidden and excluded from exports by default.
- Dimensions, file size, source URL and resolved URL are recorded for every image.
- Images that are referenced but can't be downloaded are listed as *unavailable* with the reason and
  never counted as extracted.
- Gallery images are auto-sorted into Main Gallery / Product Details / Lifestyle / Infographics with a
  lightweight image heuristic (MAIN variant, background, text density, alt text such as "size chart").
  It is a starting point; drag images onto a category to correct it.

**Videos**: product videos from the page's video data, A+ videos and `<video>` sources. Up to three videos
per product download concurrently before they appear in the gallery. Progressive MP4s are saved; unencrypted
HLS streams are remuxed to MP4 with system ffmpeg or the bundled `imageio-ffmpeg` binary. Encrypted/DRM
streams are never downloaded: their URL, title, duration and thumbnail are stored instead. Set `FFMPEG_PATH`
to an empty value to disable HLS downloads.

**Gallery**: product cards (main image, title, ASIN, price, image/video counts, status); a workspace per
product with tabs *All Images, Product Gallery, A+ Content, Videos, Product Description, Product
Information*; masonry and grid layouts; full-screen viewer with zoom/pan and keyboard navigation;
multi-select (shift-click ranges), select all, single and bulk download; drag-and-drop ordering
(auto-saved); drag onto category chips to move images; set primary image; rename files; include/exclude
assets from exports.

**Bulk jobs**: one Celery job per product; live progress (completed / processing / pending / failed);
one failure never stops a batch; automatic retries with backoff for transient errors; *Retry failed*;
*Resume* plus an automatic sweep every 5 minutes for jobs interrupted by a worker restart (Celery
`acks_late`); duplicate products are reused instead of re-fetched; per-domain rate limiting shared by all
workers through Redis.

**Download center**: all images of one product, all videos of one product, images of selected products,
all A+ images, all descriptions, the complete catalog, plus instant `products.csv / .xlsx / .json`.
Custom root folder, product folder and file name templates (`{index:03}`, `{asin}`, `{brand}`, `{title}`,
`{marketplace}`, `{category}`, `{n:02}`, `{width}`, `{height}`). ZIP layout:

```
Amazon_Catalog/
  <Product_Name>_<ASIN>/
    Images/
      Product_Gallery/ (primary image is primary.<ext>)
      A+_Content/
        Product_Description_Images/
    Product_Description.txt
    product.json
    Videos/ (mp4 files, thumbnails, video_links.json for stream-only videos)
  Master_Catalog/ products.csv  products.xlsx  products.json
```

**No login**: an anonymous workspace is created automatically and remembered in the browser. A recovery
code lets you open the same workspace on another device. `workspaces.owner_user_id` is reserved for
optional accounts later.

## Compliance and access limits (please read)

- The app reads **publicly accessible** product pages or uses the **official Amazon API** when you configure
  credentials. It never logs in to Amazon, and never bypasses CAPTCHAs, sign-in walls, DRM or other access
  controls. It does not use proxy rotation, fingerprint spoofing, stealth plugins or other anti-bot evasion.
- When Amazon answers with a robot check / CAPTCHA, a sign-in page, a 404 or throttling, the product is
  marked **failed** with that reason (for example `blocked_captcha`) and the rest of the batch continues.
  You can retry later. Polite defaults: one page request per Amazon domain every 3 s, shared across workers.
- Amazon does show robot checks to automated traffic, especially from cloud/datacenter IPs and at higher
  volumes. Expect some products to fail this way. The reliable, authorised route at scale is the official
  API (see below). It does not include A+ Content or videos, so the app can still read those from the public
  page (`AMAZON_API_MERGE_PAGE_MEDIA`).
- Product images, A+ content and videos are copyrighted by the brand or seller. Make sure your use is
  permitted (for example, you own the brand, are an authorised reseller, or have permission), and review
  Amazon's Conditions of Use for your marketplace.

## Official Amazon API

Amazon retired PA-API 5.0 in 2026 in favour of the **Creators API** (Amazon Associates). Set
`AMAZON_API_ENABLED=true` with your credential id, secret, version and partner tag. The adapter
(`backend/app/extraction/amazon_api.py`) handles the OAuth client-credentials token (Cognito v2.x or Login
with Amazon v3.x), calls `getItems`, and maps title, brand, features, offer price/savings and images. Its
endpoints and field names follow Amazon's migration guide and are configurable. It is covered by
unit tests with recorded-shape responses, but **has not been run against live credentials**, so verify it with
your account first.

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && pytest          # 65 tests
cd frontend && npm ci && npm test && npm run lint && npm run build
```

Backend tests run the full pipeline (API → Celery in eager mode → parser → media download → storage →
ZIP/CSV/XLSX export) against **saved HTML fixtures** (`backend/tests/fixtures`) and mocked media hosts, with no
live Amazon traffic. They cover marketplace/ASIN detection, gallery/A+/brand story/description separation,
high-resolution URL upgrade and fallback, video discovery, prices (including decimal-comma markets),
CAPTCHA/404/sign-in detection, duplicate handling, retries, resume, reordering, categories, renaming,
workspace isolation, SSRF (foreign redirects, private DNS answers, IP literals, ports, credentials), size
limits, non-image payloads, DRM-encrypted HLS refusal, the official-API adapter, naming templates and every
export preset. The fixtures are hand-built to match Amazon's page structure; Amazon changes its markup
from time to time, so add a fresh saved page to `tests/fixtures` when that happens.

## Repository layout

```
backend/   FastAPI app (app/), Celery tasks, extraction engine, tests/
frontend/  Next.js app (src/app pages, src/components, src/lib)
deploy/    nginx.conf
docs/      DEPLOYMENT.md, ARCHITECTURE.md
schema.sql PostgreSQL schema (also auto-created at API start-up)
docker-compose.yml, .env.example, samples/products.csv
```
