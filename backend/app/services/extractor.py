"""Product extraction pipeline: fetch -> parse -> download media -> organise -> persist."""
from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..extraction.amazon_api import AmazonApiClient, AmazonApiError
from ..extraction.fetcher import PageFetcher
from ..extraction.marketplaces import MARKETPLACES, ParsedProductUrl, marketplace_for_host
from ..extraction.media import MediaDownloader, hamming
from ..extraction.parser import AmazonPageParser, PageBlocked, ParsedPage
from ..extraction.safe_http import FetchError, SafeHttpClient
from ..models import Asset, Product
from .storage import get_storage

log = logging.getLogger(__name__)

TRANSIENT_CODES = {"timeout", "network_error", "rate_limited", "dns_error", "api_throttled"}
VIDEO_DOWNLOAD_WORKERS = 3


class ExtractionFailed(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def transient(self) -> bool:
        return self.code in TRANSIENT_CODES


def asset_key(product: Product, asset_id: str, ext: str, thumb: bool = False) -> str:
    # Human-browsable layout (useful with the local-folder storage option):
    # ws/<workspace>/products/<MARKETPLACE>_<ASIN>/<asset>.<ext>
    base = f"ws/{product.workspace_id}/products/{product.marketplace}_{product.asin}"
    return f"{base}/thumbs/{asset_id}.webp" if thumb else f"{base}/{asset_id}.{ext}"


def _aplus_needs_render(html: str, page: ParsedPage) -> bool:
    low = html.lower()
    has_aplus_markup = "aplus" in low
    aplus_imgs = sum(1 for i in page.images if i.section in ("aplus", "brand_story"))
    return (has_aplus_markup and aplus_imgs == 0) or not any(i.section == "gallery" for i in page.images)


class ProductExtractor:
    def __init__(self, db: Session, http: SafeHttpClient | None = None, api: AmazonApiClient | None = None,
                 fetcher: PageFetcher | None = None):
        self.db = db
        self.s = get_settings()
        self.http = http or SafeHttpClient()
        self.fetcher = fetcher or PageFetcher(self.http)
        self.api = api or AmazonApiClient()
        self.downloader = MediaDownloader(self.http)
        self.storage = get_storage()

    # ------------------------------------------------------------ page acquisition
    def _from_page(self, target: ParsedProductUrl, warnings: list[str]) -> tuple[ParsedPage, str]:
        parser = AmazonPageParser(target.marketplace)
        mode = self.s.fetch_mode
        try:
            if mode == "playwright":
                fetch = self.fetcher.fetch_rendered(target)
            else:
                fetch = self.fetcher.fetch_http(target)
            parser_url = fetch.url
            detect_block_and_parse = self._detect_and_parse
            page = detect_block_and_parse(parser, fetch.html, parser_url, fetch.status, target.asin)
            source = "html+render" if fetch.rendered else "html"
            if mode == "auto" and not fetch.rendered and _aplus_needs_render(fetch.html, page):
                try:
                    rendered = self.fetcher.fetch_rendered(target)
                    page2 = detect_block_and_parse(parser, rendered.html, rendered.url, rendered.status, target.asin)
                    if len(page2.images) >= len(page.images):
                        page, source = page2, "html+render"
                except (FetchError, PageBlocked) as exc:
                    warnings.append(f"Rendered pass skipped: {getattr(exc, 'message', exc)}")
            return page, source
        except PageBlocked as exc:
            raise ExtractionFailed(exc.code, exc.message) from exc
        except FetchError as exc:
            raise ExtractionFailed(exc.code, exc.message) from exc

    @staticmethod
    def _detect_and_parse(parser: AmazonPageParser, html: str, url: str, status: int, asin: str) -> ParsedPage:
        from ..extraction.parser import detect_block

        detect_block(html, url, status)
        return parser.parse(html, url, expected_asin=asin)

    def acquire(self, target: ParsedProductUrl) -> tuple[ParsedPage, str, list[str]]:
        warnings: list[str] = []
        if self.api.configured:
            try:
                page = self.api.get_item(target.asin, target.marketplace)
            except AmazonApiError as exc:
                warnings.append(f"Official Amazon API unavailable for this item ({exc.message}); used the public page.")
                page, source = self._from_page(target, warnings)
                return page, source, warnings
            source = "amazon_api"
            if self.s.amazon_api_merge_page_media:
                try:
                    html_page, _ = self._from_page(target, warnings)
                    merge_pages(page, html_page)
                    source = "amazon_api+html"
                except ExtractionFailed as exc:
                    warnings.append(f"A+ content and videos unavailable: {exc.message}")
            return page, source, warnings
        page, source = self._from_page(target, warnings)
        return page, source, warnings

    # ------------------------------------------------------------ main
    def run(self, product: Product) -> Product:
        market = marketplace_for_host(product.domain) or MARKETPLACES[product.domain.removeprefix("www.")]
        target = ParsedProductUrl(input_url=product.url, marketplace=market, asin=product.asin)
        page, source, warnings = self.acquire(target)

        product.title = page.title
        product.brand = page.brand
        product.price_current = page.price_current
        product.price_original = page.price_original
        product.price_text = page.price_text
        product.price_original_text = page.price_original_text
        product.currency = page.currency
        product.description = page.description
        product.bullets = page.bullets
        product.data_source = source

        self._clear_assets(product)
        failed_images = self._store_images(product, page)
        failed_videos = self._store_videos(product, page)

        warnings.extend(page.warnings)
        if failed_images:
            warnings.append(f"{failed_images} image(s) could not be downloaded; their URLs are recorded.")
        if failed_videos:
            warnings.append(f"{failed_videos} video(s) could not be processed.")
        product.warnings = warnings
        product.status = "partial" if (failed_images or failed_videos) else "completed"
        product.error_code = None
        product.error_message = None
        product.extracted_at = datetime.now(timezone.utc)
        self.db.commit()
        return product

    def _clear_assets(self, product: Product) -> None:
        keys = set()
        for a in list(product.assets):
            keys.update(k for k in (a.storage_key, a.thumb_key) if k)
            self.db.delete(a)
        product.primary_asset_id = None
        self.db.flush()
        for k in keys:
            try:
                self.storage.delete(k)
            except Exception:  # pragma: no cover - best effort
                log.warning("could not delete %s", k)
        self.db.expire(product, ["assets"])

    def _store_images(self, product: Product, page: ParsedPage) -> int:
        failed = 0
        position = 0
        stored: list[Asset] = []
        for cand in page.images:
            asset = Asset(product_id=product.id, kind="image", section=cand.section, source_url=cand.source_url,
                          original_url=cand.urls[0], position=position,
                          meta={k: v for k, v in {"variant": cand.variant, "alt": cand.alt}.items() if v})
            position += 1
            try:
                img = self.downloader.download_image(cand.urls, cand.section, cand.variant, cand.alt)
            except Exception as exc:  # any media failure is recorded per asset, never fatal for the product
                asset.status, asset.error, asset.selected = "failed", getattr(exc, "message", None) or str(exc), False
                asset.category = {"gallery": "main_gallery", "description": "description"}.get(cand.section, "aplus")
                self.db.add(asset)
                failed += 1
                continue
            asset.original_url = img.url
            asset.width, asset.height, asset.bytes = img.width, img.height, len(img.data)
            asset.sha256, asset.dhash = img.sha256, img.dhash
            asset.content_type, asset.file_ext = img.content_type, img.ext
            asset.category = asset.auto_category = img.auto_category
            self.db.add(asset)
            self.db.flush()

            exact = next((a for a in stored if a.sha256 == img.sha256), None)
            near = None if exact else next(
                (a for a in stored if a.dhash and a.dhash != "0000000000000000" and a.section == asset.section and hamming(a.dhash, img.dhash) <= 4), None)
            if exact:
                asset.duplicate_of_id, asset.selected = exact.id, False
                asset.storage_key, asset.thumb_key = exact.storage_key, exact.thumb_key
                continue
            asset.storage_key = asset_key(product, asset.id, img.ext)
            asset.thumb_key = asset_key(product, asset.id, img.ext, thumb=True)
            self.storage.put_bytes(asset.storage_key, img.data, img.content_type)
            self.storage.put_bytes(asset.thumb_key, img.thumbnail, "image/webp")
            if near:
                # keep the higher-resolution copy as the primary version
                if (asset.width or 0) * (asset.height or 0) > (near.width or 0) * (near.height or 0):
                    near.duplicate_of_id, near.selected = asset.id, False
                else:
                    asset.duplicate_of_id, asset.selected = near.id, False
            stored.append(asset)
        main = next((a for a in stored if a.meta.get("variant") == "MAIN" and not a.duplicate_of_id), None) or next(
            (a for a in stored if a.section == "gallery" and not a.duplicate_of_id), None) or (stored[0] if stored else None)
        if main:
            product.primary_asset_id = main.id
        return failed

    def _store_videos(self, product: Product, page: ParsedPage) -> int:
        failed = 0
        base_pos = 10_000
        if not page.videos:
            return failed

        with ThreadPoolExecutor(max_workers=min(VIDEO_DOWNLOAD_WORKERS, len(page.videos))) as executor:
            futures = [executor.submit(self.downloader.download_video, video.url) for video in page.videos]
            results = []
            for future in futures:
                try:
                    results.append((future.result(), None))
                except Exception as exc:
                    results.append((None, exc))

        temporary_paths = {result[0] for result, _ in results if result}
        try:
            for i, (video, (result, error)) in enumerate(zip(page.videos, results)):
                asset = Asset(product_id=product.id, kind="video", section=video.section,
                              category="video", auto_category="video", source_url=video.url, original_url=video.url,
                              position=base_pos + i, status="url_only",
                              meta={k: val for k, val in {"title": video.title, "duration_seconds": video.duration_seconds,
                                                          "thumbnail_url": video.thumbnail_url, "mime": video.mime,
                                                          "found_in": video.section}.items() if val is not None},
                              width=video.width, height=video.height)
                self.db.add(asset)
                self.db.flush()
                if video.thumbnail_url:
                    thumb = self.downloader.download_thumbnail(video.thumbnail_url)
                    if thumb:
                        asset.thumb_key = asset_key(product, asset.id, "webp", thumb=True)
                        self.storage.put_bytes(asset.thumb_key, thumb[0], "image/webp")
                if error:
                    if isinstance(error, FetchError):
                        asset.error = error.message
                        if error.code != "drm_protected":
                            failed += 1
                    else:
                        asset.error = str(error)
                        failed += 1
                    continue
                if result:
                    path, ext, size = result
                    try:
                        asset.storage_key = asset_key(product, asset.id, ext)
                        self.storage.put_file(asset.storage_key, path, "video/mp4")
                        asset.status, asset.file_ext, asset.bytes, asset.content_type = "downloaded", ext, size, "video/mp4"
                    finally:
                        os.remove(path)
                        temporary_paths.discard(path)
        finally:
            for path in temporary_paths:
                if os.path.exists(path):
                    os.remove(path)
        return failed


def merge_pages(api_page: ParsedPage, html_page: ParsedPage) -> None:
    """Merge the public page into an API result: API fields win, page adds missing fields and media."""
    for f in ("title", "brand", "description", "price_current", "price_original", "price_text", "price_original_text"):
        if getattr(api_page, f) in (None, "", []):
            setattr(api_page, f, getattr(html_page, f))
    if not api_page.bullets:
        api_page.bullets = html_page.bullets
    keys = {i.key for i in api_page.images}
    html_gallery = [i for i in html_page.images if i.section == "gallery"]
    # The page gallery usually lists more and higher-resolution images than the API.
    if len(html_gallery) >= len([i for i in api_page.images if i.section == "gallery"]):
        api_page.images = [i for i in api_page.images if i.section != "gallery"]
        keys = set()
        for i in html_gallery:
            api_page.images.append(i)
            keys.add(i.key)
    for i in html_page.images:
        if i.key not in keys:
            api_page.images.append(i)
            keys.add(i.key)
    api_page.videos = html_page.videos


def mark_failed(db: Session, product: Product, code: str, message: str) -> None:
    product.status = "failed"
    product.error_code = code
    product.error_message = message
    db.commit()


def get_product(db: Session, product_id: str) -> Product | None:
    return db.execute(select(Product).where(Product.id == product_id)).scalar_one_or_none()
