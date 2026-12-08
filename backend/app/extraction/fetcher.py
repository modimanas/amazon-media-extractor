"""Fetch a product page: plain HTTP first, optional Playwright rendering for permitted pages.

Playwright is used only to render public pages (lazy-loaded A+ images, video widgets).
It does not use stealth plugins, proxy rotation or fingerprint spoofing, and it never
interacts with CAPTCHAs or sign-in forms; those are reported as failures.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from ..config import get_settings
from .marketplaces import ParsedProductUrl
from .safe_http import FetchError, SafeHttpClient, page_host_policy, validate_url

log = logging.getLogger(__name__)


@dataclass
class PageFetch:
    url: str
    status: int
    html: str
    rendered: bool


class PageFetcher:
    def __init__(self, http: SafeHttpClient):
        self.http = http
        self.settings = get_settings()

    def fetch_http(self, target: ParsedProductUrl) -> PageFetch:
        res = self.http.get(
            target.canonical_url,
            policy=page_host_policy,
            max_bytes=15 * 1024 * 1024,
            min_interval=self.settings.domain_min_interval_seconds,
            accept="text/html,application/xhtml+xml",
        )
        return PageFetch(url=res.url, status=res.status, html=res.text, rendered=False)

    def fetch_rendered(self, target: ParsedProductUrl) -> PageFetch:
        url = target.canonical_url
        validate_url(url, page_host_policy, resolve=self.http.resolve_dns)
        self.http.limiter.wait(target.marketplace.host, self.settings.domain_min_interval_seconds)
        try:
            from playwright.sync_api import Error as PwError
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover
            raise FetchError("render_unavailable", "Playwright is not installed") from exc
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                try:
                    context = browser.new_context(user_agent=self.settings.user_agent, locale="en-US")
                    page = context.new_page()

                    def guard(route):
                        # SSRF guard for every sub-request the page makes: only Amazon hosts.
                        try:
                            from urllib.parse import urlsplit

                            host = urlsplit(route.request.url).hostname or ""
                            from .marketplaces import is_allowed_media_host, marketplace_for_host

                            if route.request.url.startswith("data:") or marketplace_for_host(host) or is_allowed_media_host(host) \
                                    or host.endswith(".amazon.com") or host.endswith(".amazon.dev") or host.endswith(".a2z.com"):
                                route.continue_()
                            else:
                                route.abort()
                        except Exception:
                            route.abort()

                    page.route("**/*", guard)
                    resp = page.goto(url, wait_until="domcontentloaded", timeout=int(self.settings.request_timeout_seconds * 1000))
                    # Scroll gradually so lazy-loaded A+ / description images get their real src.
                    for _ in range(12):
                        page.mouse.wheel(0, 1600)
                        page.wait_for_timeout(350)
                    page.wait_for_timeout(800)
                    html = page.content()
                    final = page.url
                    status = resp.status if resp else 200
                finally:
                    browser.close()
        except PwError as exc:
            raise FetchError("render_failed", f"Page rendering failed: {exc}") from exc
        return PageFetch(url=final, status=status, html=html, rendered=True)
