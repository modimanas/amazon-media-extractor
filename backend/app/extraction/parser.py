"""HTML parsing for Amazon product detail pages.

Works on raw HTML (from a plain request or a Playwright-rendered DOM). Extraction is
limited to the fields the product needs: title, ASIN, brand, prices, description,
bullet points, images (gallery / description / A+ / brand story) and videos.
"""
from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from .marketplaces import Marketplace, is_allowed_media_host


# ---------------------------------------------------------------- data classes
@dataclass
class ImageCandidate:
    urls: list[str]  # best first; downloader falls back down the list
    section: str  # gallery | description | aplus | brand_story
    source_url: str
    variant: str | None = None  # MAIN, PT01, ...
    alt: str | None = None
    hint_width: int | None = None
    hint_height: int | None = None

    @property
    def key(self) -> str:
        return image_identity(self.urls[0])


@dataclass
class VideoCandidate:
    url: str
    section: str = "video"
    thumbnail_url: str | None = None
    title: str | None = None
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None
    mime: str | None = None


@dataclass
class ParsedPage:
    asin: str | None = None
    title: str | None = None
    brand: str | None = None
    price_current: float | None = None
    price_original: float | None = None
    price_text: str | None = None
    price_original_text: str | None = None
    currency: str | None = None
    description: str | None = None
    bullets: list[str] = field(default_factory=list)
    images: list[ImageCandidate] = field(default_factory=list)
    videos: list[VideoCandidate] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class PageBlocked(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------- image URL helpers
_AMZ_IMG_RE = re.compile(
    r"^(?P<base>https?://[^/]+/images/[A-Z]/[^?#]+?)(?P<mods>\._[^/]*?_)?\.(?P<ext>jpe?g|png|gif|webp)(?:[?#].*)?$",
    re.I,
)
_SKIP_IMAGE_PATTERNS = re.compile(
    r"(grey-pixel|transparent-pixel|pixel\.gif|loading|spinner|sprite|x-locale|/images/G/|"
    r"play-icon|play-button|icon[-_]|_SS40_|blank\.gif|1x1)",
    re.I,
)


def upgrade_image_url(url: str) -> list[str]:
    """Return candidate URLs best-first: the original (modifier-free) file, then the URL as found.

    Amazon serves resized renditions by inserting modifiers such as `._AC_SX679_` before the
    extension. Removing them yields the originally uploaded file in its native resolution.
    """
    url = url.strip()
    if url.startswith("//"):
        url = "https:" + url
    m = _AMZ_IMG_RE.match(url)
    if not m:
        return [url]
    original = f"{m.group('base')}.{m.group('ext')}"
    if original == url.split("?")[0]:
        return [original]
    return [original, url]


def image_identity(url: str) -> str:
    """Stable identity for duplicate detection by URL: the image id without size modifiers."""
    m = _AMZ_IMG_RE.match(url.strip())
    if m:
        return m.group("base").rsplit("/", 1)[-1].lower()
    return url.split("?")[0].lower()


def _is_media_url(url: str) -> bool:
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return False
    return is_allowed_media_host(host)


def _clean_img_url(raw: str | None, base: str) -> str | None:
    if not raw:
        return None
    raw = raw.strip()
    if raw.startswith("data:"):
        return None
    url = urljoin(base, raw)
    if url.startswith("//"):
        url = "https:" + url
    if not _is_media_url(url) or _SKIP_IMAGE_PATTERNS.search(url):
        return None
    if not re.search(r"\.(jpe?g|png|gif|webp)(\?|$)", url, re.I):
        return None
    return url


def _largest_from_srcset(srcset: str) -> str | None:
    best, best_w = None, -1.0
    for part in srcset.split(","):
        bits = part.strip().split()
        if not bits:
            continue
        w = 1.0
        if len(bits) > 1:
            d = bits[1].lower()
            try:
                w = float(d[:-1]) if d.endswith(("w", "x")) else 1.0
            except ValueError:
                w = 1.0
        if w > best_w:
            best, best_w = bits[0], w
    return best


# ---------------------------------------------------------------- JS data helpers
def extract_balanced(text: str, start: int) -> str | None:
    """Return the JSON-ish array/object starting at text[start] ('[' or '{')."""
    if start < 0 or start >= len(text) or text[start] not in "[{":
        return None
    pairs = {"[": "]", "{": "}"}
    stack = [pairs[text[start]]]
    i = start + 1
    in_str: str | None = None
    while i < len(text):
        c = text[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == in_str:
                in_str = None
        elif c in "\"'":
            in_str = c
        elif c in pairs:
            stack.append(pairs[c])
        elif c in "]}":
            if not stack or c != stack[-1]:
                return None
            stack.pop()
            if not stack:
                return text[start : i + 1]
        i += 1
    return None


def loads_js(fragment: str):
    """Parse a JS literal that is almost JSON (single-quoted keys, trailing commas)."""
    try:
        return json.loads(fragment)
    except json.JSONDecodeError:
        pass
    fixed = re.sub(r"'([A-Za-z0-9_]+)'\s*:", r'"\1":', fragment)
    fixed = re.sub(r",\s*([\]}])", r"\1", fixed)
    fixed = re.sub(r":\s*'([^'\\]*)'", r': "\1"', fixed)
    return json.loads(fixed)


def _js_string_at(text: str, start: int) -> str | None:
    if start >= len(text) or text[start] not in "\"'":
        return None
    quote = text[start]
    i = start + 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == quote:
            literal = text[start : i + 1]
            try:
                value = json.loads(literal) if quote == '"' else ast.literal_eval(literal)
            except (json.JSONDecodeError, SyntaxError, ValueError):
                return None
            return value if isinstance(value, str) else None
        i += 1
    return None


def find_js_values(html: str, key: str) -> list:
    """Find JS literals under a key, including parseJSON-wrapped initial arrays."""
    out = []
    for m in re.finditer(r"""["']%s["']\s*:\s*""" % re.escape(key), html):
        frag = extract_balanced(html, m.end())
        if not frag:
            continue
        try:
            out.append(loads_js(frag))
        except (json.JSONDecodeError, ValueError):
            initial = re.search(
                r"""["']initial["']\s*:\s*(?:[\w$]+\s*\.\s*)*parseJSON\s*\(\s*(['"])""",
                frag,
            )
            if not initial:
                continue
            payload = _js_string_at(frag, initial.end() - 1)
            if payload is None:
                continue
            try:
                items = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if isinstance(items, list):
                out.append({"initial": items})
    return out


# ---------------------------------------------------------------- text helpers
def _text(el: Tag | None) -> str | None:
    if not el:
        return None
    t = " ".join(el.get_text(" ", strip=True).split())
    return t or None


def _block_text(el: Tag) -> str:
    for br in el.find_all("br"):
        br.replace_with("\n")
    for tag in el.find_all(["script", "style"]):
        tag.decompose()
    parts = []
    for block in el.find_all(["p", "li", "h1", "h2", "h3", "h4", "h5", "div"], recursive=True):
        if block.find(["p", "li", "div"]):
            continue
        t = " ".join(block.get_text(" ", strip=True).split())
        if t:
            parts.append(t)
    if not parts:
        parts = [line.strip() for line in el.get_text("\n").splitlines() if line.strip()]
    deduped: list[str] = []
    for p in parts:
        if not deduped or deduped[-1] != p:
            deduped.append(p)
    return "\n\n".join(deduped)


def parse_money(text: str | None, market: Marketplace | None) -> float | None:
    if not text:
        return None
    t = text.replace("\xa0", " ").strip()
    m = re.search(r"\d[\d.,\s]*", t)
    if not m:
        return None
    num = m.group(0).strip().replace(" ", "")
    decimal_comma = market.decimal_comma if market else False
    if decimal_comma:
        num = num.replace(".", "").replace(",", ".")
    else:
        num = num.replace(",", "")
    num = num.rstrip(".")
    try:
        return round(float(num), 2)
    except ValueError:
        return None


# ---------------------------------------------------------------- block detection
CAPTCHA_MARKERS = (
    "/errors/validatecaptcha",
    "enter the characters you see below",
    "type the characters you see in this image",
    "to discuss automated access to amazon data",
    "api-services-support@amazon.com",
)


def detect_block(html: str, final_url: str, status: int) -> None:
    low = html[:200_000].lower()
    if "/ap/signin" in final_url or ("ap_email" in low and "signin" in low and "producttitle" not in low):
        raise PageBlocked("auth_required", "Amazon requires sign-in for this page; it is not publicly accessible.")
    if any(mk in low for mk in CAPTCHA_MARKERS):
        raise PageBlocked(
            "blocked_captcha",
            "Amazon returned a CAPTCHA / robot check for this request. CAPTCHAs are not bypassed; "
            "retry later, lower the request rate, or configure the official Amazon API.",
        )
    if status == 404 or ("looking for something?" in low and "producttitle" not in low):
        raise PageBlocked("not_found", "Amazon reports this product page does not exist (404).")
    if status in (429, 503):
        raise PageBlocked("rate_limited", f"Amazon throttled the request (HTTP {status}). Retry later.")
    if status >= 400:
        raise PageBlocked("http_error", f"Amazon returned HTTP {status}.")


# ---------------------------------------------------------------- main parser
PRICE_CONTAINERS = [
    "#corePriceDisplay_desktop_feature_div",
    "#corePrice_desktop",
    "#corePrice_feature_div",
    "#apex_desktop",
    "#apex_offerDisplay_desktop",
    "#price",
    "#tp_price_block_total_price_ww",
]
LEGACY_PRICE_IDS = ["#priceblock_dealprice", "#priceblock_ourprice", "#priceblock_saleprice", "#price_inside_buybox", "#kindle-price"]

APLUS_SELECTORS = [
    "#aplus_feature_div",
    "#aplus",
    "#aplusProductDescription",
    "#aplus3p_feature_div",
    "#premium-aplus",
    "#premium-aplus-module-1",
    "div.aplus-v2",
]
BRAND_STORY_SELECTORS = ["#aplusBrandStory_feature_div", "div[class*='apm-brand-story']", "#brandStory_feature_div"]
DESCRIPTION_SELECTORS = ["#productDescription", "#productDescription_feature_div", "#bookDescription_feature_div"]


def _is_product_description_module(node: Tag) -> bool:
    heading = node.find(re.compile(r"^h[1-6]$"))
    if not heading:
        return False
    title = re.sub(r"\s+", " ", _text(heading) or "").strip().rstrip(":").casefold()
    return title == "product description"


class AmazonPageParser:
    def __init__(self, market: Marketplace | None = None):
        self.market = market

    def parse(self, html: str, page_url: str, expected_asin: str | None = None) -> ParsedPage:
        soup = BeautifulSoup(html, "lxml")
        page = ParsedPage()
        page.asin = self._asin(soup, html) or expected_asin
        page.title = self._title(soup)
        page.brand = self._brand(soup)
        self._prices(soup, page)
        page.bullets = self._bullets(soup)
        page.description = self._description(soup)

        seen: set[str] = set()
        for cand in self._gallery_images(soup, html, page_url):
            if cand.key not in seen:
                seen.add(cand.key)
                page.images.append(cand)

        description_nodes = [n for sel in DESCRIPTION_SELECTORS for n in soup.select(sel)]
        description_node_ids = {id(node) for node in description_nodes}
        for node in soup.select("#aplus"):
            if id(node) not in description_node_ids and _is_product_description_module(node):
                description_nodes.append(node)
                description_node_ids.add(id(node))
        for node in description_nodes:
            for cand in self._images_in(node, page_url, "description"):
                if cand.key not in seen:
                    seen.add(cand.key)
                    page.images.append(cand)
            node.extract()

        brand_story_nodes = [n for sel in BRAND_STORY_SELECTORS for n in soup.select(sel)]
        for node in brand_story_nodes:
            for cand in self._images_in(node, page_url, "brand_story"):
                if cand.key not in seen:
                    seen.add(cand.key)
                    page.images.append(cand)
            node.extract()  # don't count again as A+

        for sel in APLUS_SELECTORS:
            for node in soup.select(sel):
                for cand in self._images_in(node, page_url, "aplus"):
                    if cand.key not in seen:
                        seen.add(cand.key)
                        page.images.append(cand)

        page.videos = self._videos(soup, html, page_url)

        if not page.title and not page.images:
            raise PageBlocked(
                "unrecognized_page",
                "The page did not contain recognisable product content (possibly an interstitial or a changed layout).",
            )
        if not any(i.section == "gallery" for i in page.images):
            page.warnings.append("No gallery images were found on the page.")
        if page.price_current is None:
            page.warnings.append("No current price shown (product may be unavailable or price hidden).")
        return page

    # -------------------------------------------------- fields
    def _asin(self, soup: BeautifulSoup, html: str) -> str | None:
        el = soup.select_one("input#ASIN, input[name='ASIN']")
        if el and el.get("value"):
            return el["value"].strip().upper()
        el = soup.select_one("[data-asin]")
        if el and re.fullmatch(r"[A-Z0-9]{10}", (el.get("data-asin") or "").upper()):
            return el["data-asin"].upper()
        m = re.search(r'"(?:parentAsin|mediaAsin|currentAsin)"\s*:\s*"([A-Z0-9]{10})"', html)
        return m.group(1) if m else None

    def _title(self, soup: BeautifulSoup) -> str | None:
        for sel in ("#productTitle", "#title", "#ebooksProductTitle"):
            t = _text(soup.select_one(sel))
            if t:
                return t
        meta = soup.select_one("meta[name='title']")
        if meta and meta.get("content"):
            return meta["content"].split(" : ")[0].strip()
        return None

    def _brand(self, soup: BeautifulSoup) -> str | None:
        row = soup.select_one("tr.po-brand td.a-span9, tr.po-brand td:nth-of-type(2)")
        t = _text(row)
        if t:
            return t
        for th in soup.select("#productDetails_techSpec_section_1 th, #productDetails_detailBullets_sections1 th"):
            if _text(th) and _text(th).lower() in ("brand", "marke", "marque", "marca", "brand name"):
                td = th.find_next_sibling("td")
                if _text(td):
                    return _text(td)
        byline = _text(soup.select_one("#bylineInfo"))
        if byline:
            patterns = [
                r"^Visit the (.+?) Store$",
                r"^Brand:\s*(.+)$",
                r"^Marke:\s*(.+)$",
                r"^Besuche den (.+?)-Store$",
                r"^Visiter la boutique (.+)$",
                r"^Marque\s*:\s*(.+)$",
                r"^Visita la tienda de (.+)$",
                r"^Visita lo Store di (.+)$",
                r"^Marca:\s*(.+)$",
            ]
            for p in patterns:
                m = re.match(p, byline, re.I)
                if m:
                    return m.group(1).strip()
            return byline
        el = soup.select_one("#brand, a#brand")
        return _text(el)

    def _prices(self, soup: BeautifulSoup, page: ParsedPage) -> None:
        container = None
        for sel in PRICE_CONTAINERS:
            container = soup.select_one(sel)
            if container and container.select_one(".a-price"):
                break
            container = None
        current_text = original_text = None
        if container:
            for price in container.select(".a-price"):
                classes = price.get("class") or []
                if "a-text-price" in classes or price.get("data-a-strike") == "true":
                    continue
                current_text = self._price_text(price)
                if current_text:
                    break
            strike = container.select_one(
                ".a-price.a-text-price[data-a-strike='true'] .a-offscreen, .basisPrice .a-offscreen, "
                "span[data-a-strike='true'] .a-offscreen"
            )
            if strike is None:
                strike = container.select_one(".a-price.a-text-price .a-offscreen")
            original_text = _text(strike)
        if not current_text:
            for sel in LEGACY_PRICE_IDS:
                t = _text(soup.select_one(sel))
                if t:
                    current_text = t
                    break
        if not original_text:
            legacy_strike = soup.select_one("#priceblock_ourprice_lbl ~ .a-text-strike, span.priceBlockStrikePriceString, .a-text-strike")
            original_text = _text(legacy_strike)
        page.price_text = current_text
        page.price_current = parse_money(current_text, self.market)
        page.price_original_text = original_text
        orig = parse_money(original_text, self.market)
        page.price_original = orig if orig and (page.price_current is None or orig > page.price_current) else None
        if page.price_original is None:
            page.price_original_text = None
        page.currency = self.market.currency if self.market else None

    @staticmethod
    def _price_text(price: Tag) -> str | None:
        off = price.select_one(".a-offscreen")
        t = _text(off)
        if t:
            return t
        whole = _text(price.select_one(".a-price-whole"))
        if whole:
            sym = _text(price.select_one(".a-price-symbol")) or ""
            frac = _text(price.select_one(".a-price-fraction")) or ""
            whole = whole.rstrip(".,")
            return f"{sym}{whole}.{frac}" if frac else f"{sym}{whole}"
        return None

    def _bullets(self, soup: BeautifulSoup) -> list[str]:
        bullets: list[str] = []
        for li in soup.select(
            "#feature-bullets ul li:not(#replacementPartsFitmentBullet) span.a-list-item, "
            "#featurebullets_feature_div ul li span.a-list-item"
        ):
            t = _text(li)
            if t and t not in bullets and not t.lower().startswith("make sure this fits"):
                bullets.append(t)
        return bullets

    def _description(self, soup: BeautifulSoup) -> str | None:
        for sel in DESCRIPTION_SELECTORS:
            node = soup.select_one(sel)
            if node:
                clone = BeautifulSoup(str(node), "lxml")
                text = _block_text(clone)
                text = re.sub(r"^(Product description|Produktbeschreibung|Description du produit)\s*", "", text, flags=re.I)
                if text.strip():
                    return text.strip()
        return None

    # -------------------------------------------------- images
    def _gallery_images(self, soup: BeautifulSoup, html: str, base: str) -> list[ImageCandidate]:
        out: list[ImageCandidate] = []
        image_block_thumb_ids: set[str] = set()
        # 1. ImageBlock data: 'colorImages': {'initial': [...]}
        for block in find_js_values(html, "colorImages"):
            items = block.get("initial") if isinstance(block, dict) else None
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                thumb = item.get("thumb")
                if isinstance(thumb, str) and thumb:
                    thumb = re.sub(r"\._SS40_\.(?=(?:jpe?g|png|webp)$)", ".", thumb, flags=re.I)
                    thumb = _clean_img_url(thumb, base)
                    if thumb:
                        image_block_thumb_ids.add(image_identity(thumb))
                main = item.get("main") or {}
                hint_w = hint_h = None
                main_best = None
                if isinstance(main, dict) and main:
                    try:
                        main_best, dims = max(main.items(), key=lambda kv: (kv[1][0] if kv[1] else 0))
                        hint_w, hint_h = (list(dims or []) + [None, None])[:2]
                    except (TypeError, IndexError):
                        main_best = None
                ordered = [u for u in (item.get("hiRes"), main_best, item.get("large"), item.get("thumb")) if u]
                cleaned = [c for c in (_clean_img_url(u, base) if not u.endswith("_SS40_.jpg") else u for u in ordered) if c]
                if not cleaned:
                    continue
                chosen = cleaned[0]
                urls: list[str] = []
                for c in cleaned:
                    for u in upgrade_image_url(c):
                        if u not in urls:
                            urls.append(u)
                out.append(ImageCandidate(urls=urls, section="gallery", source_url=chosen, variant=item.get("variant"),
                                          hint_width=hint_w, hint_height=hint_h))
            if out:
                break
        # 2. The image block can be incomplete on rendered pages; supplement it from the image strip.
        if not out:
            landing = soup.select_one("#landingImage, #imgBlkFront, #ebooksImgBlkFront, #main-image")
        else:
            landing = None
        if landing:
            src = landing.get("data-old-hires") or None
            dyn = landing.get("data-a-dynamic-image")
            if not src and dyn:
                try:
                    data = json.loads(dyn)
                    src = max(data.items(), key=lambda kv: kv[1][0] * kv[1][1])[0]
                except (ValueError, TypeError, IndexError):
                    src = None
            src = _clean_img_url(src or landing.get("src"), base)
            if src:
                out.append(ImageCandidate(urls=upgrade_image_url(src), section="gallery", source_url=src, variant="MAIN"))
        for img in soup.select("#altImages img, #imageBlockThumbs img"):
            raw = img.get("data-old-hires") or img.get("data-a-hires") or img.get("data-src") or img.get("data-lazy-src")
            if not raw and img.get("srcset"):
                raw = _largest_from_srcset(img["srcset"])
            if not raw and img.get("data-a-dynamic-image"):
                try:
                    data = json.loads(img["data-a-dynamic-image"])
                    raw = max(data.items(), key=lambda kv: kv[1][0] * kv[1][1])[0]
                except (ValueError, TypeError, IndexError):
                    raw = None
            raw = raw or img.get("src")
            if raw:
                # Amazon's thumbnail strip often exposes only a 40px rendition in `src`.
                raw = re.sub(r"\._SS40_\.(?=(?:jpe?g|png|webp)$)", ".", raw, flags=re.I)
            src = _clean_img_url(raw, base)
            if (src and image_identity(src) not in image_block_thumb_ids
                    and all(image_identity(src) != image_identity(c.urls[0]) for c in out)):
                out.append(ImageCandidate(urls=upgrade_image_url(src), section="gallery", source_url=src))
        return out

    def _images_in(self, node: Tag, base: str, section: str) -> list[ImageCandidate]:
        out: list[ImageCandidate] = []
        for img in node.find_all("img"):
            raw = img.get("data-a-hires") or img.get("data-src") or img.get("data-lazy-src")
            if not raw and img.get("srcset"):
                raw = _largest_from_srcset(img["srcset"])
            raw = raw or img.get("src")
            url = _clean_img_url(raw, base)
            if not url:
                continue
            w = _int(img.get("width"))
            h = _int(img.get("height"))
            if w is not None and h is not None and w <= 2 and h <= 2:
                continue
            out.append(ImageCandidate(urls=upgrade_image_url(url), section=section, source_url=raw, alt=(img.get("alt") or None),
                                      hint_width=w, hint_height=h))
        for el in node.select("[style*='background-image']"):
            m = re.search(r"url\(['\"]?([^'\")]+)['\"]?\)", el.get("style", ""))
            url = _clean_img_url(m.group(1) if m else None, base)
            if url:
                out.append(ImageCandidate(urls=upgrade_image_url(url), section=section, source_url=m.group(1)))
        return out

    # -------------------------------------------------- videos
    def _videos(self, soup: BeautifulSoup, html: str, base: str) -> list[VideoCandidate]:
        found: dict[str, VideoCandidate] = {}

        def add(v: VideoCandidate) -> None:
            if not v.url or not _is_media_url(v.url):
                return
            k = v.url.split("?")[0]
            if k in found:
                existing = found[k]
                existing.title = existing.title or v.title
                existing.thumbnail_url = existing.thumbnail_url or v.thumbnail_url
                existing.duration_seconds = existing.duration_seconds or v.duration_seconds
                return
            found[k] = v

        for arr in find_js_values(html, "videos"):
            if not isinstance(arr, list):
                continue
            for v in arr:
                if not isinstance(v, dict):
                    continue
                url = v.get("url") or v.get("videoUrl") or v.get("hlsUrl")
                if not url:
                    continue
                add(VideoCandidate(
                    url=urljoin(base, url),
                    thumbnail_url=v.get("thumbUrl") or v.get("slateUrl") or v.get("thumb") or v.get("thumbnailUrl"),
                    title=v.get("title"),
                    duration_seconds=_duration(v.get("durationSeconds") or v.get("durationTimestamp") or v.get("duration")),
                    width=_int(v.get("videoWidth")),
                    height=_int(v.get("videoHeight")),
                    mime=v.get("mimeType") or v.get("type"),
                ))
        for el in soup.select("[data-video-url]"):
            url = el.get("data-video-url")
            if not url:
                continue
            add(VideoCandidate(
                url=urljoin(base, url),
                thumbnail_url=el.get("data-thumbnail-url") or el.get("data-video-thumbnail") or None,
                title=el.get("data-title") or el.get("data-video-title") or None,
                duration_seconds=_duration(el.get("data-duration")),
                section="aplus" if el.find_parent(id=re.compile("aplus")) else "video",
            ))
        for el in soup.select("video source[src], video[src]"):
            if el.find_parent(class_=re.compile(r"multi-brand-video", re.I)):
                continue
            add(VideoCandidate(url=urljoin(base, el.get("src")), mime=el.get("type")))
        # Prefer one entry per video: drop .mp4/.m3u8 pairs that share a path stem.
        return list(found.values())


def _int(v) -> int | None:
    try:
        return int(str(v).strip().replace("px", "")) if v not in (None, "") else None
    except ValueError:
        return None


def _duration(v) -> float | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return float(s)
    parts = s.split(":")
    try:
        total = 0.0
        for p in parts:
            total = total * 60 + float(p)
        return total
    except ValueError:
        return None
