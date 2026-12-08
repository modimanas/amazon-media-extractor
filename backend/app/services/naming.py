"""Safe, user-customisable folder and file naming."""
from __future__ import annotations

import re
import unicodedata

CATEGORY_FOLDERS = {
    "main_gallery": "Images/Product_Gallery",
    "product_details": "Images/Product_Gallery",
    "lifestyle": "Images/Product_Gallery",
    "infographics": "Images/Product_Gallery",
    "description": "Images/A+_Content/Product_Description_Images",
    "aplus": "Images/A+_Content",
    "video": "Videos",
}
CATEGORY_LABELS = {
    "main_gallery": "Main_Gallery",
    "product_details": "Product_Details",
    "lifestyle": "Lifestyle",
    "infographics": "Infographics",
    "description": "Description",
    "aplus": "A+_Content",
    "video": "Video",
}
DEFAULT_ROOT = "Amazon_Catalog"
DEFAULT_PRODUCT_FOLDER = "{title}_{asin}"
DEFAULT_FILENAME = "{asin}_{category}_{n:02}"
_TOKEN = re.compile(r"\{([a-z_]+)(?::0?(\d+))?\}")
ALLOWED_TOKENS = {"index", "asin", "brand", "title", "marketplace", "category", "n", "width", "height", "original"}


def sanitize(name: str, max_len: int = 120) -> str:
    name = unicodedata.normalize("NFKD", name)
    name = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", "_", name)
    name = re.sub(r"\s+", "_", name.strip())
    name = re.sub(r"\.{2,}", ".", name)
    name = re.sub(r"_+", "_", name).strip("._ ")
    if name in ("", ".", ".."):
        name = "untitled"
    return name[:max_len]


def validate_template(template: str) -> str:
    for m in _TOKEN.finditer(template):
        if m.group(1) not in ALLOWED_TOKENS:
            raise ValueError(f"Unknown token {{{m.group(1)}}}. Allowed: {', '.join(sorted(ALLOWED_TOKENS))}")
    if "/" in template or "\\" in template or ".." in template:
        raise ValueError("Templates cannot contain path separators")
    return template


def render(template: str, values: dict, max_len: int = 120) -> str:
    def repl(m: re.Match) -> str:
        key, pad = m.group(1), m.group(2)
        val = values.get(key, "")
        if val is None:
            val = ""
        if pad and isinstance(val, int):
            return str(val).zfill(int(pad))
        if key == "title" and isinstance(val, str):
            val = " ".join(val.split()[:8])
        return str(val)

    return sanitize(_TOKEN.sub(repl, template), max_len)


def default_product_folder_name(title: str | None, asin: str) -> str:
    title_part = " ".join((title or "Product").split()[:8])
    title_part = sanitize(title_part, max(1, 119 - len(asin)))
    return f"{title_part}_{asin}"


class UniqueNamer:
    def __init__(self) -> None:
        self.used: set[str] = set()

    def __call__(self, path: str) -> str:
        if path.lower() not in self.used:
            self.used.add(path.lower())
            return path
        stem, dot, ext = path.rpartition(".")
        if not dot:
            stem, ext = path, ""
        i = 2
        while True:
            cand = f"{stem}_{i}.{ext}" if ext else f"{stem}_{i}"
            if cand.lower() not in self.used:
                self.used.add(cand.lower())
                return cand
            i += 1
