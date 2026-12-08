from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import ExportJob, Product, Workspace
from ..schemas import ExportCreate, ExportOut
from ..services.dispatch import enqueue_export
from ..services.exporter import ExportOptions, product_row, rows_to_csv, rows_to_xlsx
from ..services.naming import sanitize
from .deps import current_workspace

router = APIRouter(prefix="/api")

PRESET_NAMES = {
    "product_images": "Images",
    "product_videos": "Videos",
    "selected_products_images": "Selected_Products_Images",
    "aplus_images": "A+_Content_Images",
    "descriptions": "Product_Descriptions",
    "full_catalog": "Amazon_Catalog",
    "custom": "Custom_Export",
}


@router.post("/exports", response_model=ExportOut)
def create_export(body: ExportCreate, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    opts = body.model_dump(exclude_none=True)
    label = opts.pop("label", None)
    try:
        ExportOptions.from_dict(opts)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if body.product_ids:
        n = db.execute(select(Product.id).where(Product.workspace_id == ws.id, Product.id.in_(body.product_ids))).scalars().all()
        if len(n) != len(set(body.product_ids)):
            raise HTTPException(400, "Unknown product id")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    prefix = sanitize(label) if label else PRESET_NAMES[body.preset]
    if body.product_ids and len(body.product_ids) == 1:
        p = db.get(Product, body.product_ids[0])
        prefix = f"{p.asin}_{prefix}"
    job = ExportJob(workspace_id=ws.id, preset=body.preset, options=opts, filename=f"{prefix}_{stamp}.zip")
    db.add(job)
    db.commit()
    enqueue_export(job.id)
    db.refresh(job)
    return job


@router.get("/exports", response_model=list[ExportOut])
def list_exports(limit: int = Query(50, le=200), ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    return db.execute(select(ExportJob).where(ExportJob.workspace_id == ws.id).order_by(ExportJob.created_at.desc()).limit(limit)).scalars().all()


@router.get("/exports/{job_id}", response_model=ExportOut)
def get_export(job_id: str, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    job = db.get(ExportJob, job_id)
    if not job or job.workspace_id != ws.id:
        raise HTTPException(404, "Export not found")
    return job


@router.get("/catalog/{fmt}")
def catalog_file(fmt: str, product_ids: str | None = None, ws: Workspace = Depends(current_workspace), db: Session = Depends(get_db)):
    """Instant master-catalogue download (CSV / XLSX / JSON) without building a ZIP."""
    q = select(Product).where(Product.workspace_id == ws.id).options(selectinload(Product.assets)).order_by(Product.created_at)
    if product_ids:
        q = q.where(Product.id.in_(product_ids.split(",")))
    rows = [product_row(i, p, p.assets) for i, p in enumerate(db.execute(q).scalars(), start=1)]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    if fmt == "csv":
        return Response(rows_to_csv(rows), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="products_{stamp}.csv"'})
    if fmt == "xlsx":
        return Response(rows_to_xlsx(rows), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="products_{stamp}.xlsx"'})
    if fmt == "json":
        import json

        return Response(json.dumps(rows, indent=2, ensure_ascii=False, default=str), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="products_{stamp}.json"'})
    raise HTTPException(404, "Unknown format")
