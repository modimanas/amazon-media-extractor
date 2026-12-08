"""Adapter for Amazon's official product data API (Creators API, successor of PA-API 5.0).

Enabled when AMAZON_API_ENABLED=true and credentials are set. It provides title, brand,
features, price and gallery images through an authorised channel. The API does not
return A+ Content or videos, so by default the public page is also read for those
(AMAZON_API_MERGE_PAGE_MEDIA).

Endpoints and field names follow Amazon's published migration guide; they are
configurable because Amazon may adjust them. The response parser accepts both the
lowerCamelCase (Creators API) and PascalCase (PA-API 5.0) shapes.
"""
from __future__ import annotations

import base64
import time
from dataclasses import dataclass

import httpx

from ..config import Settings, get_settings
from .marketplaces import Marketplace
from .parser import ImageCandidate, ParsedPage, upgrade_image_url

TOKEN_URLS = {
    "2.1": "https://creatorsapi.auth.us-east-1.amazoncognito.com/oauth2/token",
    "2.2": "https://creatorsapi.auth.eu-south-2.amazoncognito.com/oauth2/token",
    "2.3": "https://creatorsapi.auth.us-west-2.amazoncognito.com/oauth2/token",
    "3.1": "https://api.amazon.com/auth/o2/token",
    "3.2": "https://api.amazon.co.uk/auth/o2/token",
    "3.3": "https://api.amazon.co.jp/auth/o2/token",
}

RESOURCES = [
    "images.primary.large",
    "images.variants.large",
    "itemInfo.title",
    "itemInfo.byLineInfo",
    "itemInfo.features",
    "offersV2.listings.price",
]


class AmazonApiError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _g(d, *keys):
    """Get a nested value trying camelCase and PascalCase for each key."""
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k, cur.get(k[:1].upper() + k[1:]))
    return cur


@dataclass
class _Token:
    value: str
    expires_at: float


class AmazonApiClient:
    def __init__(self, settings: Settings | None = None, client: httpx.Client | None = None):
        self.s = settings or get_settings()
        self.client = client or httpx.Client(timeout=20)
        self._token: _Token | None = None

    @property
    def configured(self) -> bool:
        s = self.s
        return bool(s.amazon_api_enabled and s.amazon_api_credential_id and s.amazon_api_credential_secret and s.amazon_api_partner_tag)

    def _access_token(self) -> str:
        if self._token and self._token.expires_at > time.time() + 60:
            return self._token.value
        s = self.s
        version = s.amazon_api_credential_version
        url = s.amazon_api_token_url or TOKEN_URLS.get(version)
        if not url:
            raise AmazonApiError("api_config", f"Unknown credential version {version}; set AMAZON_API_TOKEN_URL")
        if version.startswith("3"):
            resp = self.client.post(url, json={
                "grant_type": "client_credentials",
                "client_id": s.amazon_api_credential_id,
                "client_secret": s.amazon_api_credential_secret,
                "scope": "creatorsapi::default",
            })
        else:
            basic = base64.b64encode(f"{s.amazon_api_credential_id}:{s.amazon_api_credential_secret}".encode()).decode()
            resp = self.client.post(
                url,
                data={"grant_type": "client_credentials", "scope": "creatorsapi/default"},
                headers={"Authorization": f"Basic {basic}"},
            )
        if resp.status_code != 200:
            raise AmazonApiError("api_auth_failed", f"Amazon API token request failed (HTTP {resp.status_code})")
        data = resp.json()
        self._token = _Token(data["access_token"], time.time() + float(data.get("expires_in", 3600)))
        return self._token.value

    def get_item(self, asin: str, market: Marketplace) -> ParsedPage:
        token = self._access_token()
        version = self.s.amazon_api_credential_version
        auth = f"Bearer {token}" if version.startswith("3") else f"Bearer {token}, Version {version}"
        resp = self.client.post(
            f"{self.s.amazon_api_base_url.rstrip('/')}/getItems",
            json={
                "itemIds": [asin],
                "itemIdType": "ASIN",
                "partnerTag": self.s.amazon_api_partner_tag,
                "marketplace": market.host,
                "resources": RESOURCES,
            },
            headers={"Authorization": auth, "x-marketplace": market.host, "Content-Type": "application/json"},
        )
        if resp.status_code == 429:
            raise AmazonApiError("api_throttled", "Amazon API request limit reached")
        if resp.status_code >= 400:
            raise AmazonApiError("api_error", f"Amazon API returned HTTP {resp.status_code}: {resp.text[:300]}")
        return self.parse_item_response(resp.json(), asin, market)

    @staticmethod
    def parse_item_response(data: dict, asin: str, market: Marketplace) -> ParsedPage:
        items = _g(data, "itemsResult", "items") or []
        if not items:
            errors = _g(data, "errors") or []
            msg = errors[0].get("message") if errors and isinstance(errors[0], dict) else "Item not returned by Amazon API"
            raise AmazonApiError("api_item_not_found", msg)
        item = items[0]
        page = ParsedPage(asin=_g(item, "asin") or asin, currency=market.currency)
        page.title = _g(item, "itemInfo", "title", "displayValue")
        page.brand = _g(item, "itemInfo", "byLineInfo", "brand", "displayValue") or _g(
            item, "itemInfo", "byLineInfo", "manufacturer", "displayValue"
        )
        page.bullets = list(_g(item, "itemInfo", "features", "displayValues") or [])
        listings = _g(item, "offersV2", "listings") or _g(item, "offers", "listings") or []
        if listings:
            price = _g(listings[0], "price") or {}
            money = _g(price, "money") or price
            amount = _g(money, "amount")
            page.price_current = float(amount) if amount is not None else None
            page.price_text = _g(money, "displayAmount")
            page.currency = _g(money, "currency") or page.currency
            basis = _g(price, "savingBasis", "money") or _g(price, "savingBasis")
            if isinstance(basis, dict) and _g(basis, "amount") is not None:
                page.price_original = float(_g(basis, "amount"))
                page.price_original_text = _g(basis, "displayAmount")
        primary = _g(item, "images", "primary", "large", "url")
        if primary:
            page.images.append(ImageCandidate(urls=upgrade_image_url(primary), section="gallery", source_url=primary, variant="MAIN"))
        for idx, v in enumerate(_g(item, "images", "variants") or []):
            u = _g(v, "large", "url")
            if u:
                page.images.append(ImageCandidate(urls=upgrade_image_url(u), section="gallery", source_url=u, variant=f"PT{idx + 1:02d}"))
        return page
