from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import get_settings
from ..db import get_db
from ..models import Asset, Batch, BatchItem, Product, Workspace
from ..schemas import BatchCreate, BatchDetail, BatchItemOut, BatchOut
from ..services.batches import batch_counts, create_batch, refresh_batch
from ..services.dispatch import enqueue_products
from .deps import current_workspace
from .serializers import product_summaries

router = APIRouter(prefix="/api/batches")


def _get(db: Session, ws: Workspace, batch_id: str) -> Batch:
    b = db.get(Batch, batch_id)
    if not b or b.workspace_id != ws.id:
        raise HTTPException(404, "Extraction not found")
    return b


def _batch_out(db: Session, b: Batch) -> BatchOut:
    counts = batch_counts(db, b.id)
    refresh_batch(db, b, counts)
    out = BatchOut.model_validate(b)
    out.counts = counts
    items = list(b.items)
    if len(items) == 1:
        out.product_title = db.execute(
            select(Product.title).where(Product.id == items[0].product_id)
        ).scalar_one_or_none()
    pids = [i.product_id for i in items[:4]]
    if pids:
        prods = db.execute(select(Product.primary_asset_id).where(Product.id.in_(pids))).scalars().all()
        out.preview_asset_ids = [p for p in prods if p]
    return out


@router.post("", response_model=BatchOut)
def start(body: BatchCreate, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    if len(body.urls) > get_settings().max_urls_per_batch:
        raise HTTPException(400, f"At most {get_settings().max_urls_per_batch} URLs per extraction")
    try:
        batch, to_enqueue = create_batch(db, ws.id, body.urls, body.source, body.name, body.reextract)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    enqueue_products(to_enqueue)
    db.refresh(batch)
    return _batch_out(db, batch)


@router.get("", response_model=list[BatchOut])
def history(limit: int = Query(50, le=200), offset: int = 0, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    batches = db.execute(
        select(Batch).where(Batch.workspace_id == ws.id).options(selectinload(Batch.items))
        .order_by(Batch.created_at.desc()).limit(limit).offset(offset)
    ).scalars().all()
    return [_batch_out(db, b) for b in batches]


@router.get("/{batch_id}", response_model=BatchDetail)
def detail(batch_id: str, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    b = _get(db, ws, batch_id)
    items = db.execute(select(BatchItem).where(BatchItem.batch_id == b.id).options(selectinload(BatchItem.product))
                       .order_by(BatchItem.position)).scalars().all()
    summaries = {s.id: s for s in product_summaries(db, [i.product for i in items])}
    base = _batch_out(db, b)
    return BatchDetail(**base.model_dump(), items=[
        BatchItemOut(id=i.id, input_url=i.input_url, position=i.position, reused=i.reused, product=summaries[i.product_id])
        for i in items
    ])


def _requeue(db: Session, b: Batch, statuses: tuple[str, ...]) -> int:
    products = db.execute(select(Product).join(BatchItem, BatchItem.product_id == Product.id)
                          .where(BatchItem.batch_id == b.id, Product.status.in_(statuses))).scalars().all()
    for p in products:
        p.status = "queued"
        p.error_code = p.error_message = None
        if "failed" in statuses:
            p.attempts = 0
    if b.status == "cancelled":
        b.status = "queued"
    db.commit()
    enqueue_products([p.id for p in products])
    refresh_batch(db, b)
    return len(products)


@router.post("/{batch_id}/retry-failed")
def retry_failed(batch_id: str, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    return {"requeued": _requeue(db, _get(db, ws, batch_id), ("failed", "partial"))}


@router.post("/{batch_id}/resume")
def resume(batch_id: str, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    """Re-dispatch anything that is still pending/processing (e.g. after a worker restart)."""
    return {"requeued": _requeue(db, _get(db, ws, batch_id), ("pending", "queued", "processing"))}


@router.delete("/{batch_id}")
def delete(batch_id: str, delete_products: bool = False, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    from ..services.storage import get_storage

    b = _get(db, ws, batch_id)
    pids = [i.product_id for i in b.items]
    db.delete(b)
    db.flush()
    if delete_products and pids:
        still_used = set(db.execute(select(BatchItem.product_id).where(BatchItem.product_id.in_(pids))).scalars())
        storage = get_storage()
        for p in db.execute(select(Product).where(Product.id.in_([x for x in pids if x not in still_used]))).scalars():
            for a in db.execute(select(Asset).where(Asset.product_id == p.id)).scalars():
                for k in {a.storage_key, a.thumb_key} - {None}:
                    try:
                        storage.delete(k)
                    except Exception:
                        pass
            db.delete(p)
    db.commit()
    return {"ok": True}
