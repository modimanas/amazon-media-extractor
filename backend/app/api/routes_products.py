from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Asset, BatchItem, Product, Workspace
from ..schemas import AssetOut, AssetPatch, BulkAssetAction, ProductDetail, ProductPatch, ProductSummary, ReorderRequest
from ..services.batches import refresh_batches_for_product
from ..services.dispatch import enqueue_products
from ..services.storage import get_storage
from .deps import current_workspace
from .serializers import asset_out, product_detail, product_summaries

router = APIRouter(prefix="/api")


def _product(db: Session, ws: Workspace, product_id: str) -> Product:
    p = db.execute(select(Product).where(Product.id == product_id).options(selectinload(Product.assets))).scalar_one_or_none()
    if not p or p.workspace_id != ws.id:
        raise HTTPException(404, "Product not found")
    return p


def _asset(db: Session, ws: Workspace, asset_id: str) -> Asset:
    a = db.get(Asset, asset_id)
    if not a or a.product.workspace_id != ws.id:
        raise HTTPException(404, "Asset not found")
    return a


@router.get("/products", response_model=list[ProductSummary])
def list_products(
    status: str | None = None,
    q: str | None = Query(None, max_length=200),
    batch_id: str | None = None,
    limit: int = Query(200, le=1000),
    offset: int = 0,
    ws: Workspace = Depends(current_workspace),
    db: Session = Depends(get_db),
):
    stmt = select(Product).where(Product.workspace_id == ws.id)
    if status:
        statuses = status.split(",")
        if "completed" in statuses:
            statuses.append("partial")
        if "pending" in statuses:
            statuses += ["queued", "processing"]
        stmt = stmt.where(Product.status.in_(statuses))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Product.title.ilike(like), Product.asin.ilike(like), Product.brand.ilike(like)))
    if batch_id:
        stmt = stmt.join(BatchItem, BatchItem.product_id == Product.id).where(BatchItem.batch_id == batch_id)
    products = db.execute(stmt.order_by(Product.created_at.desc()).limit(limit).offset(offset)).scalars().all()
    return product_summaries(db, list(products))


@router.get("/products/{product_id}", response_model=ProductDetail)
def get_product(product_id: str, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    return product_detail(db, _product(db, ws, product_id))


@router.patch("/products/{product_id}", response_model=ProductDetail)
def patch_product(product_id: str, body: ProductPatch, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    p = _product(db, ws, product_id)
    if body.primary_asset_id is not None:
        a = next((a for a in p.assets if a.id == body.primary_asset_id), None)
        if not a or a.kind != "image" or a.status != "downloaded":
            raise HTTPException(400, "Primary image must be a downloaded image of this product")
        p.primary_asset_id = a.id
        a.selected = True
    db.commit()
    return product_detail(db, p)


@router.post("/products/{product_id}/retry", response_model=ProductSummary)
def retry_product(product_id: str, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    p = _product(db, ws, product_id)
    if p.status in ("queued", "processing"):
        raise HTTPException(409, "Product is already being processed")
    p.status = "queued"
    p.attempts = 0
    p.error_code = p.error_message = None
    db.commit()
    refresh_batches_for_product(db, p.id)
    enqueue_products([p.id])
    return product_summaries(db, [p])[0]


@router.delete("/products/{product_id}")
def delete_product(product_id: str, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    p = _product(db, ws, product_id)
    storage = get_storage()
    for a in p.assets:
        for k in {a.storage_key, a.thumb_key} - {None}:
            try:
                storage.delete(k)
            except Exception:
                pass
    db.delete(p)
    db.commit()
    return {"ok": True}


@router.put("/products/{product_id}/order", response_model=ProductDetail)
def reorder(product_id: str, body: ReorderRequest, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    """Persist a user-defined order. IDs not listed keep their relative order after the listed ones."""
    p = _product(db, ws, product_id)
    by_id = {a.id: a for a in p.assets}
    if any(i not in by_id for i in body.asset_ids):
        raise HTTPException(400, "Unknown asset id in order")
    listed = [by_id[i] for i in body.asset_ids]
    rest = sorted((a for a in p.assets if a.id not in set(body.asset_ids)), key=lambda a: a.position)
    for pos, a in enumerate(listed + rest):
        a.position = pos if a.kind == "image" else 10_000 + pos
    db.commit()
    db.refresh(p)
    return product_detail(db, p)


@router.get("/assets", response_model=list[AssetOut])
def list_assets(
    kind: str = Query("image", pattern="^(image|video)$"),
    category: str | None = None,
    section: str | None = None,
    product_id: str | None = None,
    include_duplicates: bool = False,
    limit: int = Query(500, le=5000),
    offset: int = 0,
    ws: Workspace = Depends(current_workspace),
    db: Session = Depends(get_db),
):
    stmt = select(Asset).join(Product, Product.id == Asset.product_id).where(Product.workspace_id == ws.id, Asset.kind == kind)
    if kind == "image":
        stmt = stmt.where(Asset.status == "downloaded")
        if not include_duplicates:
            stmt = stmt.where(Asset.duplicate_of_id.is_(None))
    if category:
        stmt = stmt.where(Asset.category.in_(category.split(",")))
    if section:
        stmt = stmt.where(Asset.section.in_(section.split(",")))
    if product_id:
        stmt = stmt.where(Asset.product_id == product_id)
    rows = db.execute(stmt.order_by(Product.created_at.desc(), Asset.position).limit(limit).offset(offset)).scalars().all()
    return [asset_out(a) for a in rows]


@router.patch("/assets/{asset_id}", response_model=AssetOut)
def patch_asset(asset_id: str, body: AssetPatch, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    a = _asset(db, ws, asset_id)
    if body.category is not None:
        if a.kind != "image":
            raise HTTPException(400, "Only images can change category")
        a.category = body.category
    if body.selected is not None:
        a.selected = body.selected
    if "custom_name" in body.model_fields_set:
        from ..services.naming import sanitize

        a.custom_name = sanitize(body.custom_name) if body.custom_name else None
    db.commit()
    return asset_out(a)


@router.post("/assets/bulk")
def bulk_assets(body: BulkAssetAction, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    assets = db.execute(select(Asset).join(Product, Product.id == Asset.product_id)
                        .where(Asset.id.in_(body.asset_ids), Product.workspace_id == ws.id)).scalars().all()
    if body.action == "move" and not body.category:
        raise HTTPException(400, "category is required for move")
    for a in assets:
        if body.action == "select":
            a.selected = True
        elif body.action == "deselect":
            a.selected = False
        elif a.kind == "image":
            a.category = body.category
    db.commit()
    return {"updated": len(assets)}
