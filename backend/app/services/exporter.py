"""ZIP catalogue builder plus CSV / XLSX / JSON master catalogue exports."""
from __future__ import annotations

import csv
import io
import json
import os
import tempfile
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field

from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import Asset, Product
from .naming import (
    CATEGORY_FOLDERS,
    CATEGORY_LABELS,
    DEFAULT_FILENAME,
    DEFAULT_PRODUCT_FOLDER,
    DEFAULT_ROOT,
    UniqueNamer,
    default_product_folder_name,
    render,
    sanitize,
    validate_template,
)
from .storage import get_storage

PRESETS = {
    "product_images": dict(images=True, aplus=True, videos=False, info=False, master=False),
    "product_videos": dict(images=False, aplus=False, videos=True, info=False, master=False),
    "selected_products_images": dict(images=True, aplus=True, videos=False, info=False, master=False),
    "aplus_images": dict(images=False, aplus=True, videos=False, info=False, master=False),
    "descriptions": dict(images=False, aplus=False, videos=False, info=True, master=True),
    "full_catalog": dict(images=True, aplus=True, videos=True, info=True, master=True),
    "custom": dict(images=True, aplus=True, videos=True, info=True, master=True),
}


@dataclass
class ExportOptions:
    preset: str = "full_catalog"
    product_ids: list[str] | None = None
    asset_ids: list[str] | None = None
    images: bool = True
    aplus: bool = True
    videos: bool = True
    info: bool = True
    master: bool = True
    selected_only: bool = True
    include_duplicates: bool = False
    root_folder: str = DEFAULT_ROOT
    product_folder_template: str = DEFAULT_PRODUCT_FOLDER
    filename_template: str = DEFAULT_FILENAME
    categories: list[str] | None = None
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> ExportOptions:
        preset = d.get("preset", "full_catalog")
        base = dict(PRESETS.get(preset, PRESETS["custom"]))
        if preset == "custom":
            for k in ("images", "aplus", "videos", "info", "master"):
                if k in d and d[k] is not None:
                    base[k] = bool(d[k])
        opts = cls(preset=preset, **base)
        for k in ("product_ids", "asset_ids", "categories"):
            if d.get(k):
                setattr(opts, k, list(d[k]))
        for k in ("selected_only", "include_duplicates"):
            if k in d and d[k] is not None:
                setattr(opts, k, bool(d[k]))
        opts.root_folder = sanitize(d.get("root_folder") or DEFAULT_ROOT, 80)
        opts.product_folder_template = validate_template(d.get("product_folder_template") or DEFAULT_PRODUCT_FOLDER)
        opts.filename_template = validate_template(d.get("filename_template") or DEFAULT_FILENAME)
        return opts


def product_row(idx: int, p: Product, assets: list[Asset]) -> dict:
    imgs = [a for a in assets if a.kind == "image" and a.status == "downloaded" and not a.duplicate_of_id]
    return {
        "index": idx,
        "asin": p.asin,
        "marketplace": p.marketplace,
        "url": p.url,
        "title": p.title or "",
        "brand": p.brand or "",
        "currency": p.currency or "",
        "price_current": p.price_current,
        "price_original": p.price_original,
        "price_text": p.price_text or "",
        "gallery_images": sum(1 for a in imgs if a.section == "gallery"),
        "description_images": sum(1 for a in imgs if a.section == "description"),
        "aplus_images": sum(1 for a in imgs if a.section in ("aplus", "brand_story")),
        "videos": sum(1 for a in assets if a.kind == "video"),
        "status": p.status,
        "error": p.error_message or "",
        "bullets": " | ".join(p.bullets or []),
        "description": p.description or "",
        "extracted_at": p.extracted_at.isoformat() if p.extracted_at else "",
    }


MASTER_FIELDS = ["index", "asin", "marketplace", "url", "title", "brand", "currency", "price_current", "price_original",
                 "price_text", "gallery_images", "description_images", "aplus_images", "videos", "status", "error", "bullets",
                 "description", "extracted_at"]


def rows_to_csv(rows: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=MASTER_FIELDS, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return ("﻿" + buf.getvalue()).encode("utf-8")


def rows_to_xlsx(rows: list[dict]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Products"
    ws.append(MASTER_FIELDS)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append([_xlsx_safe(r.get(f)) for f in MASTER_FIELDS])
    widths = {"title": 60, "description": 80, "bullets": 80, "url": 45}
    for i, f in enumerate(MASTER_FIELDS, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = widths.get(f, 16)
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _xlsx_safe(v):
    # neutralise spreadsheet formula injection
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        return "'" + v
    if isinstance(v, str) and len(v) > 32000:
        return v[:32000]
    return v


def description_text(p: Product) -> str:
    lines = [p.title or "", f"ASIN: {p.asin}", f"Brand: {p.brand or '-'}",
             f"Price: {p.price_text or '-'}" + (f" (was {p.price_original_text})" if p.price_original_text else ""),
             f"URL: {p.url}", ""]
    if p.bullets:
        lines.append("About this item")
        lines.extend(f"- {b}" for b in p.bullets)
        lines.append("")
    if p.description:
        lines.append("Product description")
        lines.append(p.description)
    return "\n".join(lines).strip() + "\n"


def _zinfo(name: str, compress: int = zipfile.ZIP_STORED) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(name, date_time=time.localtime()[:6])
    zi.compress_type = compress
    zi.external_attr = (0o40755 << 16) | 0x10 if name.endswith("/") else 0o644 << 16
    return zi


def _category_enabled(opts: ExportOptions, a: Asset) -> bool:
    if opts.categories and a.category not in opts.categories:
        return False
    if a.kind == "video":
        return opts.videos
    if a.category == "aplus":
        return opts.aplus
    return opts.images


def build_catalog_zip(db: Session, workspace_id: str, opts: ExportOptions,
                      progress: Callable[[float], None] | None = None) -> tuple[str, int]:
    """Build the ZIP into a temp file. Returns (path, file_count)."""
    storage = get_storage()
    q = (select(Product).where(Product.workspace_id == workspace_id)
         .options(selectinload(Product.assets)).order_by(Product.created_at))
    if opts.product_ids:
        q = q.where(Product.id.in_(opts.product_ids))
    products = list(db.execute(q).scalars())
    if opts.product_ids:
        order = {pid: i for i, pid in enumerate(opts.product_ids)}
        products.sort(key=lambda p: order.get(p.id, 1 << 30))
    asset_filter = set(opts.asset_ids) if opts.asset_ids else None

    fd, path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    files = 0
    rows: list[dict] = []
    failed_rows: list[dict] = []
    total = max(1, len(products))
    root = opts.root_folder
    namer = UniqueNamer()
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        idx = 0
        for pnum, p in enumerate(products, start=1):
            assets = sorted(p.assets, key=lambda a: a.position)
            if p.status == "failed" and not any(a.storage_key for a in assets) and not opts.product_ids:
                # nothing was extracted: list it in the master catalogue (with its error) but no empty folder
                failed_row = product_row(0, p, assets)
                failed_row["index"] = ""
                failed_rows.append(failed_row)
                if progress:
                    progress(pnum / total * 0.95)
                continue
            idx += 1
            rows.append(product_row(idx, p, assets))
            pvals = {"index": idx, "asin": p.asin, "brand": p.brand or "", "title": p.title or "", "marketplace": p.marketplace}
            product_folder = (
                default_product_folder_name(p.title, p.asin)
                if opts.product_folder_template == DEFAULT_PRODUCT_FOLDER
                else render(opts.product_folder_template, pvals)
            )
            pfolder = f"{root}/{product_folder}"
            manifest_assets = []
            counters: dict[str, int] = {}
            video_links = []
            # primary image always first in its category
            if p.primary_asset_id:
                assets.sort(key=lambda a: (a.id != p.primary_asset_id, a.position))
            for a in assets:
                if asset_filter is not None and a.id not in asset_filter:
                    continue
                if opts.selected_only and not a.selected and asset_filter is None:
                    continue
                if a.duplicate_of_id and not opts.include_duplicates and asset_filter is None:
                    continue
                if not _category_enabled(opts, a):
                    continue
                folder = CATEGORY_FOLDERS.get(a.category, "Images/Other")
                if a.kind == "video" and a.status != "downloaded":
                    video_links.append({"url": a.original_url, **(a.meta or {})})
                    if a.thumb_key:
                        tname = namer(f"{pfolder}/{folder}/{sanitize(a.custom_name or (a.meta or {}).get('title') or a.id)}_thumbnail.webp")
                        zf.writestr(_zinfo(tname), storage.read_bytes(a.thumb_key))
                        files += 1
                    continue
                if a.status != "downloaded" or not a.storage_key:
                    continue
                n = counters.get(a.category, 0) + 1
                counters[a.category] = n
                if a.custom_name:
                    stem = sanitize(a.custom_name.rsplit(".", 1)[0] if a.custom_name.lower().endswith(f".{a.file_ext}") else a.custom_name)
                elif a.id == p.primary_asset_id and opts.filename_template == DEFAULT_FILENAME:
                    stem = "primary"
                else:
                    stem = render(opts.filename_template, {**pvals, "category": CATEGORY_LABELS.get(a.category, a.category), "n": n,
                                                           "width": a.width or "", "height": a.height or "",
                                                           "original": a.original_url.rsplit("/", 1)[-1].rsplit(".", 1)[0]})
                arc = namer(f"{pfolder}/{folder}/{stem}.{a.file_ext or 'bin'}")
                with zf.open(_zinfo(arc), "w", force_zip64=True) as dst:
                    storage.download_to(a.storage_key, dst)
                files += 1
                manifest_assets.append({"file": arc.removeprefix(pfolder + "/"), "kind": a.kind, "category": a.category,
                                        "section": a.section, "url": a.original_url, "width": a.width, "height": a.height,
                                        "bytes": a.bytes, "primary": a.id == p.primary_asset_id})
            if opts.images or opts.aplus or opts.videos:
                # keep the documented folder layout even when a category is empty
                wanted = []
                if opts.images:
                    wanted += ["Images/Product_Gallery", "Images/A+_Content/Product_Description_Images"]
                if opts.aplus:
                    wanted.append("Images/A+_Content")
                if opts.videos:
                    wanted.append("Videos")
                existing = set(zf.namelist())
                for folder in wanted:
                    prefix = f"{pfolder}/{folder}/"
                    if not any(n.startswith(prefix) for n in existing):
                        zf.writestr(_zinfo(prefix), b"")
            if video_links:
                zf.writestr(f"{pfolder}/Videos/video_links.json", json.dumps(video_links, indent=2, ensure_ascii=False))
                files += 1
            if opts.info:
                info = {k: v for k, v in rows[-1].items() if k not in ("index",)}
                info["bullets"] = p.bullets or []
                info["warnings"] = p.warnings or []
                info["assets"] = manifest_assets
                zf.writestr(f"{pfolder}/product.json", json.dumps(info, indent=2, ensure_ascii=False, default=str))
                zf.writestr(f"{pfolder}/Product_Description.txt", description_text(p))
                files += 2
            if progress:
                progress(pnum / total * 0.95)
        rows.extend(failed_rows)
        if opts.master:
            zf.writestr(f"{root}/Master_Catalog/products.csv", rows_to_csv(rows))
            zf.writestr(f"{root}/Master_Catalog/products.xlsx", rows_to_xlsx(rows))
            zf.writestr(f"{root}/Master_Catalog/products.json", json.dumps(rows, indent=2, ensure_ascii=False, default=str))
            files += 3
    if progress:
        progress(1.0)
    return path, files
