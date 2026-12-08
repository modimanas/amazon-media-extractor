"""CSV upload parsing: finds Amazon product URLs (or ASIN + marketplace columns)."""
from __future__ import annotations

import csv
import io
import re

from ..extraction.marketplaces import ASIN_RE, MARKETPLACES

URL_HEADERS = ("url", "link", "product_url", "product url", "amazon_url", "amazon url", "product link", "producturl")
_URLISH = re.compile(r"(https?://)?(www\.|smile\.|m\.)?amazon\.[a-z.]{2,8}/\S+", re.I)


class CsvError(ValueError):
    pass


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            if "\x00" in text and enc != "utf-16":
                continue
            return text
        except UnicodeDecodeError:
            continue
    raise CsvError("Could not decode the CSV file")


def extract_urls_from_csv(data: bytes, max_rows: int = 5000) -> list[str]:
    if b"\x00" in data[:4096] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise CsvError("This does not look like a text CSV file")
    text = decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))[: max_rows + 1]
    if not rows:
        raise CsvError("The CSV file is empty")
    header = [h.strip().lower() for h in rows[0]]
    urls: list[str] = []
    url_cols = [i for i, h in enumerate(header) if h in URL_HEADERS]
    asin_col = next((i for i, h in enumerate(header) if h == "asin"), None)
    market_col = next((i for i, h in enumerate(header) if h in ("marketplace", "domain", "market", "country")), None)
    has_header = bool(url_cols or asin_col is not None)
    body = rows[1:] if has_header else rows
    for row in body:
        found = None
        for i in url_cols:
            if i < len(row) and row[i].strip():
                found = row[i].strip()
                break
        if not found:
            for cell in row:
                m = _URLISH.search(cell or "")
                if m:
                    found = m.group(0)
                    break
        if not found and asin_col is not None and asin_col < len(row):
            asin = row[asin_col].strip().upper()
            if ASIN_RE.match(asin):
                market = (row[market_col].strip().lower() if market_col is not None and market_col < len(row) else "") or "amazon.com"
                host = _market_host(market)
                if host:
                    found = f"https://{host}/dp/{asin}"
                else:
                    found = f"{market} / {asin}"  # surfaces as an invalid row in review
        if found:
            urls.append(found)
    if not urls:
        raise CsvError("No Amazon product URLs found. Add a 'url' column or paste full product links.")
    return urls


def _market_host(value: str) -> str | None:
    v = value.removeprefix("https://").removeprefix("http://").removeprefix("www.").strip("/")
    if v in MARKETPLACES:
        return MARKETPLACES[v].host
    for m in MARKETPLACES.values():
        if v.upper() == m.code or v == m.name.lower():
            return m.host
    return None
