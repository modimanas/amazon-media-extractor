"""Amazon marketplace registry, URL validation and ASIN detection.

Each marketplace is a small adapter record. Parsing differences between storefronts
(price formats, currency symbols) are handled from here so that adding a marketplace is
a one-line change.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlsplit


@dataclass(frozen=True)
class Marketplace:
    code: str
    host: str  # canonical host, e.g. www.amazon.in
    currency: str
    decimal_comma: bool = False  # "1.234,56" style prices
    name: str = ""

    @property
    def base_url(self) -> str:
        return f"https://{self.host}"

    def product_url(self, asin: str) -> str:
        return f"https://{self.host}/dp/{asin}"


MARKETPLACES: dict[str, Marketplace] = {
    m.host.removeprefix("www."): m
    for m in [
        Marketplace("US", "www.amazon.com", "USD", name="United States"),
        Marketplace("IN", "www.amazon.in", "INR", name="India"),
        Marketplace("UK", "www.amazon.co.uk", "GBP", name="United Kingdom"),
        Marketplace("DE", "www.amazon.de", "EUR", True, name="Germany"),
        Marketplace("AE", "www.amazon.ae", "AED", name="United Arab Emirates"),
        Marketplace("CA", "www.amazon.ca", "CAD", name="Canada"),
        Marketplace("MX", "www.amazon.com.mx", "MXN", name="Mexico"),
        Marketplace("BR", "www.amazon.com.br", "BRL", True, name="Brazil"),
        Marketplace("FR", "www.amazon.fr", "EUR", True, name="France"),
        Marketplace("IT", "www.amazon.it", "EUR", True, name="Italy"),
        Marketplace("ES", "www.amazon.es", "EUR", True, name="Spain"),
        Marketplace("NL", "www.amazon.nl", "EUR", True, name="Netherlands"),
        Marketplace("BE", "www.amazon.com.be", "EUR", True, name="Belgium"),
        Marketplace("SE", "www.amazon.se", "SEK", True, name="Sweden"),
        Marketplace("PL", "www.amazon.pl", "PLN", True, name="Poland"),
        Marketplace("TR", "www.amazon.com.tr", "TRY", True, name="Turkey"),
        Marketplace("IE", "www.amazon.ie", "EUR", name="Ireland"),
        Marketplace("SA", "www.amazon.sa", "SAR", name="Saudi Arabia"),
        Marketplace("EG", "www.amazon.eg", "EGP", name="Egypt"),
        Marketplace("JP", "www.amazon.co.jp", "JPY", name="Japan"),
        Marketplace("AU", "www.amazon.com.au", "AUD", name="Australia"),
        Marketplace("SG", "www.amazon.sg", "SGD", name="Singapore"),
        Marketplace("ZA", "www.amazon.co.za", "ZAR", name="South Africa"),
    ]
}

# Hosts we are allowed to download media from (images / videos referenced by product pages).
MEDIA_HOST_SUFFIXES = (
    ".media-amazon.com",
    ".ssl-images-amazon.com",
    ".images-amazon.com",
    ".cloudfront.net",  # some Amazon video renditions
)
MEDIA_HOSTS_EXACT = {"m.media-amazon.com", "images-na.ssl-images-amazon.com", "images-eu.ssl-images-amazon.com"}

ASIN_RE = re.compile(r"^[A-Z0-9]{10}$")
_PATH_ASIN_PATTERNS = [
    re.compile(r"/dp/([A-Z0-9]{10})(?:[/?#]|$)", re.I),
    re.compile(r"/gp/product/([A-Z0-9]{10})(?:[/?#]|$)", re.I),
    re.compile(r"/gp/aw/d/([A-Z0-9]{10})(?:[/?#]|$)", re.I),
    re.compile(r"/exec/obidos/(?:tg/detail/-/|ASIN/)([A-Z0-9]{10})(?:[/?#]|$)", re.I),
    re.compile(r"/o/ASIN/([A-Z0-9]{10})(?:[/?#]|$)", re.I),
    re.compile(r"/product/([A-Z0-9]{10})(?:[/?#]|$)", re.I),
]


class UrlError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ParsedProductUrl:
    input_url: str
    marketplace: Marketplace
    asin: str

    @property
    def canonical_url(self) -> str:
        return self.marketplace.product_url(self.asin)


def marketplace_for_host(host: str) -> Marketplace | None:
    host = (host or "").lower().rstrip(".")
    for prefix in ("www.", "smile.", "m."):
        if host.startswith(prefix):
            host = host[len(prefix):]
            break
    return MARKETPLACES.get(host)


def parse_product_url(raw: str) -> ParsedProductUrl:
    """Validate an Amazon product URL and extract marketplace + ASIN.

    Only https/http URLs on known Amazon storefront hosts are accepted; anything else
    (IP literals, other hosts, credentials in URL, odd ports) is rejected, which is the
    first layer of SSRF protection.
    """
    text = (raw or "").strip().strip('"').strip("'")
    if not text:
        raise UrlError("empty", "Empty URL")
    if len(text) > 2048:
        raise UrlError("too_long", "URL is longer than 2048 characters")
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urlsplit(text)
    except ValueError as exc:
        raise UrlError("malformed", f"Malformed URL: {exc}") from exc
    if parts.scheme.lower() not in ("http", "https"):
        raise UrlError("bad_scheme", "Only http(s) URLs are supported")
    if parts.username or parts.password:
        raise UrlError("credentials", "URLs containing credentials are not allowed")
    try:
        port = parts.port
    except ValueError as exc:
        raise UrlError("malformed", "Invalid port") from exc
    if port not in (None, 80, 443):
        raise UrlError("bad_port", "Custom ports are not allowed")
    host = (parts.hostname or "").lower()
    if host in ("amzn.to", "amzn.eu", "amzn.in", "a.co"):
        raise UrlError("short_link", "Short links are not supported; open the link and paste the full product URL")
    market = marketplace_for_host(host)
    if not market:
        raise UrlError("not_amazon", f"'{host or text}' is not a supported Amazon marketplace")

    path = unquote(parts.path)
    asin = None
    for pattern in _PATH_ASIN_PATTERNS:
        m = pattern.search(path)
        if m:
            asin = m.group(1).upper()
            break
    if not asin:
        qs = parse_qs(parts.query)
        for key in ("asin", "ASIN", "pd_rd_i"):
            if key in qs and ASIN_RE.match(qs[key][0].upper()):
                asin = qs[key][0].upper()
                break
    if not asin:
        raise UrlError("no_asin", "Could not find a product ASIN in this URL")
    return ParsedProductUrl(input_url=raw.strip(), marketplace=market, asin=asin)


def is_allowed_media_host(host: str) -> bool:
    host = (host or "").lower()
    return host in MEDIA_HOSTS_EXACT or any(host.endswith(s) for s in MEDIA_HOST_SUFFIXES)
