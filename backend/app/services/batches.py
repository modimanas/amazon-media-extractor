"""Batch creation, de-duplication and status aggregation."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..extraction.marketplaces import ParsedProductUrl, UrlError, parse_product_url
from ..models import Batch, BatchItem, Product

ACTIVE = ("pending", "queued", "processing")
DONE_OK = ("completed", "partial")


def review_urls(lines: list[str], db: Session | None = None, workspace_id: str | None = None) -> list[dict]:
    """Validate raw inputs for the review step. Flags invalid URLs, duplicates in the list and
    products already extracted in this workspace."""
    seen: dict[tuple[str, str], int] = {}
    out = []
    existing: dict[tuple[str, str], Product] = {}
    parsed_all: list[tuple[str, ParsedProductUrl | None, UrlError | None]] = []
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            parsed_all.append((raw, parse_product_url(raw), None))
        except UrlError as exc:
            parsed_all.append((raw, None, exc))
    if db is not None and workspace_id:
        asins = {p.asin for _, p, _ in parsed_all if p}
        if asins:
            for prod in db.execute(select(Product).where(Product.workspace_id == workspace_id, Product.asin.in_(asins))).scalars():
                existing[(prod.marketplace, prod.asin)] = prod
    for i, (raw, parsed, err) in enumerate(parsed_all):
        row: dict = {"row": i + 1, "input": raw, "valid": parsed is not None}
        if err:
            row.update(error_code=err.code, error=err.message)
        else:
            key = (parsed.marketplace.code, parsed.asin)
            row.update(asin=parsed.asin, marketplace=parsed.marketplace.code, marketplace_name=parsed.marketplace.name,
                       domain=parsed.marketplace.host, canonical_url=parsed.canonical_url)
            if key in seen:
                row["duplicate_of_row"] = seen[key]
            else:
                seen[key] = i + 1
            if key in existing:
                prod = existing[key]
                row["existing_product_id"] = prod.id
                row["existing_status"] = prod.status
        out.append(row)
    return out


def create_batch(db: Session, workspace_id: str, urls: list[str], source: str, name: str | None,
                 reextract: bool = False) -> tuple[Batch, list[str]]:
    """Create a batch; returns (batch, product_ids_to_enqueue). Duplicate URLs are collapsed and
    products already extracted are reused unless `reextract` is set."""
    rows = [r for r in review_urls(urls, db, workspace_id) if r["valid"] and "duplicate_of_row" not in r]
    if not rows:
        raise ValueError("No valid Amazon product URLs to process")
    batch = Batch(workspace_id=workspace_id, source=source, status="queued",
                  name=name or _default_name(rows, source))
    db.add(batch)
    db.flush()
    to_enqueue: list[str] = []
    for pos, r in enumerate(rows):
        product = None
        if r.get("existing_product_id"):
            product = db.get(Product, r["existing_product_id"])
        reused = False
        if product is None:
            product = Product(workspace_id=workspace_id, marketplace=r["marketplace"], domain=r["domain"], asin=r["asin"],
                              url=r["canonical_url"], status="queued")
            db.add(product)
            db.flush()
            to_enqueue.append(product.id)
        elif product.status in ACTIVE:
            reused = True  # already being processed by another batch
        elif product.status in DONE_OK and not reextract:
            reused = True
        else:
            product.status = "queued"
            product.error_code = product.error_message = None
            product.attempts = 0
            to_enqueue.append(product.id)
        db.add(BatchItem(batch_id=batch.id, product_id=product.id, input_url=r["input"], position=pos, reused=reused))
    db.commit()
    refresh_batch(db, batch)
    return batch, to_enqueue


def _default_name(rows: list[dict], source: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%d %b %Y %H:%M")
    if len(rows) == 1:
        return f"{rows[0]['asin']} ({rows[0]['marketplace']}) - {stamp}"
    label = {"csv": "CSV import", "multiple": "URL list"}.get(source, "Extraction")
    return f"{label} - {len(rows)} products - {stamp}"


def batch_counts(db: Session, batch_id: str) -> dict[str, int]:
    rows = db.execute(
        select(Product.status, func.count()).join(BatchItem, BatchItem.product_id == Product.id)
        .where(BatchItem.batch_id == batch_id).group_by(Product.status)
    ).all()
    counts = {"total": 0, "pending": 0, "processing": 0, "completed": 0, "partial": 0, "failed": 0}
    for status, n in rows:
        counts["total"] += n
        if status in ("pending", "queued"):
            counts["pending"] += n
        elif status in counts:
            counts[status] += n
    return counts


def derive_status(c: dict[str, int]) -> str:
    if c["pending"] or c["processing"]:
        return "running" if (c["processing"] or c["completed"] or c["failed"] or c["partial"]) else "queued"
    return "completed_with_errors" if c["failed"] else "completed"


def refresh_batch(db: Session, batch: Batch, counts: dict[str, int] | None = None) -> Batch:
    """Batch status is always derived from its products' statuses, so concurrent workers
    finishing different products cannot leave it stale (it is re-derived on every read too)."""
    if batch.status == "cancelled":
        return batch
    c = counts or batch_counts(db, batch.id)
    status = derive_status(c)
    if status != batch.status:
        batch.status = status
        if status in ("completed", "completed_with_errors"):
            batch.finished_at = batch.finished_at or datetime.now(timezone.utc)
        else:
            batch.finished_at = None
        db.commit()
    return batch


def refresh_batches_for_product(db: Session, product_id: str) -> None:
    for batch in db.execute(
        select(Batch).join(BatchItem, BatchItem.batch_id == Batch.id).where(BatchItem.product_id == product_id).distinct()
    ).scalars():
        refresh_batch(db, batch)
