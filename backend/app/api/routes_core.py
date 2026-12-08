import secrets

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..extraction.marketplaces import MARKETPLACES
from ..models import Asset, Batch, Product, Workspace
from ..schemas import ReviewRequest, WorkspaceCreated
from ..services.batches import review_urls
from ..services.csv_import import CsvError, extract_urls_from_csv
from .deps import current_workspace, hash_key

router = APIRouter(prefix="/api")


@router.get("/health")
def health():
    return {"ok": True}


@router.get("/marketplaces")
def marketplaces():
    return [{"code": m.code, "host": m.host, "name": m.name, "currency": m.currency} for m in MARKETPLACES.values()]


@router.post("/workspaces", response_model=WorkspaceCreated)
def create_workspace(db: Session = Depends(get_db)):
    key = secrets.token_urlsafe(32)
    ws = Workspace(secret_hash=hash_key(key))
    db.add(ws)
    db.commit()
    return WorkspaceCreated(id=ws.id, key=key, name=ws.name)


@router.get("/workspace")
def get_workspace(ws: Workspace = Depends(current_workspace)):
    return {"id": ws.id, "name": ws.name, "created_at": ws.created_at, "account_linked": bool(ws.owner_user_id)}


@router.post("/imports/review")
def review(body: ReviewRequest, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    lines = [line for line in body.text.replace("\r", "\n").split("\n")]
    # also allow comma/space separated lists of URLs on one line
    expanded: list[str] = []
    for line in lines:
        parts = [p for p in line.replace(",", " ").split() if p] if line.count("http") > 1 else [line]
        expanded.extend(parts)
    s = get_settings()
    rows = review_urls(expanded[: s.max_urls_per_batch + 1], db, ws.id)
    return {"rows": rows, "truncated": len([e for e in expanded if e.strip()]) > s.max_urls_per_batch}


@router.post("/imports/csv")
async def review_csv(file: UploadFile = File(...), ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    s = get_settings()
    name = (file.filename or "").lower()
    if not name.endswith((".csv", ".txt", ".tsv")):
        raise HTTPException(400, "Please upload a .csv file")
    data = await file.read(s.max_csv_bytes + 1)
    if len(data) > s.max_csv_bytes:
        raise HTTPException(413, f"CSV is larger than {s.max_csv_bytes // (1024 * 1024)} MB")
    try:
        urls = extract_urls_from_csv(data, max_rows=s.max_urls_per_batch)
    except CsvError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"rows": review_urls(urls, db, ws.id), "truncated": len(urls) >= s.max_urls_per_batch}


@router.get("/stats")
def stats(ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    def count(q):
        return int(db.execute(q).scalar() or 0)

    pid = select(Product.id).where(Product.workspace_id == ws.id)
    status_rows = dict(db.execute(select(Product.status, func.count()).where(Product.workspace_id == ws.id).group_by(Product.status)).all())
    return {
        "total_products": sum(status_rows.values()),
        "completed": status_rows.get("completed", 0) + status_rows.get("partial", 0),
        "failed": status_rows.get("failed", 0),
        "in_progress": status_rows.get("queued", 0) + status_rows.get("processing", 0) + status_rows.get("pending", 0),
        "total_images": count(select(func.count()).select_from(Asset).where(
            Asset.product_id.in_(pid), Asset.kind == "image", Asset.status == "downloaded", Asset.duplicate_of_id.is_(None))),
        "aplus_images": count(select(func.count()).select_from(Asset).where(
            Asset.product_id.in_(pid), Asset.kind == "image", Asset.status == "downloaded", Asset.duplicate_of_id.is_(None),
            Asset.section.in_(["aplus", "brand_story"]))),
        "total_videos": count(select(func.count()).select_from(Asset).where(Asset.product_id.in_(pid), Asset.kind == "video")),
        "total_batches": count(select(func.count()).select_from(Batch).where(Batch.workspace_id == ws.id)),
    }
