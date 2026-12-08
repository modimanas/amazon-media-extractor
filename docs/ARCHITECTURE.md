# Architecture

```
Browser (Next.js) ──/api──▶ nginx ──▶ FastAPI ──▶ PostgreSQL
                                   │            └─▶ Redis (Celery broker, per-domain rate limiter, API rate limit)
                                   └─ media/exports streamed from S3-compatible storage
Celery worker(s) ──▶ Amazon page / official API ──▶ media hosts (m.media-amazon.com …) ──▶ S3
Celery beat ──▶ resume_stale (every 5 min)
```

## Extraction pipeline (`app/services/extractor.py`)

1. **URL intake** (`extraction/marketplaces.py`): validate scheme/host/port, reject credentials, short links
   and non-Amazon hosts, detect marketplace + ASIN, build the canonical `https://<host>/dp/<ASIN>` URL.
2. **Acquire data**
   - Official API configured → `amazon_api.py` (`getItems`), optionally merged with the public page for A+
     content, description images and videos.
   - Otherwise `fetcher.py` fetches the page over HTTP. In `FETCH_MODE=auto`, if the page clearly has
     A+ markup but no A+ images, or no gallery, it renders once with Playwright (headless Chromium, every
     sub-request restricted to Amazon hosts, scrolls to trigger lazy images). No stealth or evasion.
   - `parser.detect_block` turns CAPTCHA, sign-in, 404 and throttling pages into explicit failures.
3. **Parse** (`parser.py`): title, brand (overview table → byline in several languages), price block
   (current vs. strike/basis price, legacy ids, decimal-comma marketplaces), bullets, description,
   gallery images from `colorImages.initial` (fallback: landing image + thumbnails), brand story, A+,
   description images, videos (`videos` data, `data-video-url`, `<video>`, generic media-URL sweep).
4. **Media** (`media.py`): download best-first candidate URLs through `SafeHttpClient`, verify with Pillow
   (format allow-list, decompression-bomb guard), record dimensions/size/SHA-256/dHash, WebP thumbnail,
   gallery category heuristic. Videos: MP4 download or unencrypted-HLS remux via system or bundled ffmpeg;
   DRM-protected streams remain URL-only.
5. **Organise & persist**: exact and near duplicates linked (`duplicate_of_id`), primary = MAIN image,
   positions kept in page order, status `completed` or `partial` (some assets unavailable) with warnings.

## Security

- **SSRF**: `safe_http.SafeHttpClient` only talks to Amazon storefront hosts (pages) or Amazon media hosts
  (files); rejects IP literals, non-standard ports and credentials; resolves DNS and refuses private,
  loopback, link-local, multicast and reserved addresses; follows redirects manually and re-validates every hop;
  caps response size. Playwright sub-requests are filtered by the same host policy. HLS segments must be on
  Amazon hosts before ffmpeg is invoked.
- **Rate limiting**: per-domain politeness (Redis Lua slot reservation shared by all workers) and a per-client
  API rate limit middleware.
- **File validation**: CSV extension/size/binary checks; images decoded and format-checked; video size caps;
  storage keys are server-generated and validated; download filenames sanitised; spreadsheet formula
  injection neutralised in XLSX exports; naming templates use an allow-list of tokens with no path separators.
- **Workspace isolation**: every API call carries the workspace id + secret (stored hashed); all queries
  are scoped to the workspace. Media and export files are served by random UUID (capability URLs) so that
  `<img>` tags work without headers.
- **Errors**: one product's failure is recorded on that product (code + message) and never aborts the batch;
  unexpected errors are logged and returned as a generic 500.

## Data model (`schema.sql`)

`workspaces` → `batches` (extraction projects) → `batch_items` → `products` (unique per workspace +
marketplace + ASIN, which avoids duplicate processing) → `assets` (images/videos with section, category,
order, selection, custom name, dimensions, hashes, status). `export_jobs` tracks ZIP builds.
