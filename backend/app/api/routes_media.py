"""Media and export file delivery. Asset and export ids are random UUIDs and act as capability URLs
so that <img> tags can load them without custom headers."""
import mimetypes
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Asset, ExportJob
from ..services.naming import sanitize
from ..services.storage import get_storage

router = APIRouter(prefix="/api/media")


def _disposition(name: str, inline: bool) -> str:
    kind = "inline" if inline else "attachment"
    ascii_name = name.encode("ascii", "ignore").decode() or "download"
    return f"{kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"


def _stream(key: str, content_type: str, filename: str, inline: bool, cache: bool = True):
    storage = get_storage()
    headers = {"Content-Disposition": _disposition(filename, inline), "X-Content-Type-Options": "nosniff"}
    size = storage.size(key)
    if size is None:
        raise HTTPException(404, "File missing from storage")
    headers["Content-Length"] = str(size)
    if cache:
        headers["Cache-Control"] = "private, max-age=86400, immutable"
    return StreamingResponse(storage.open_stream(key), media_type=content_type, headers=headers)


def _asset_filename(a: Asset) -> str:
    ext = a.file_ext or "bin"
    if a.custom_name:
        base = a.custom_name if a.custom_name.lower().endswith(f".{ext}") else f"{a.custom_name}.{ext}"
        return sanitize(base)
    return f"{a.product.asin}_{a.category}_{a.position + 1:02d}.{ext}"


@router.get("/{asset_id}/file")
def asset_file(asset_id: str, download: bool = False, db: Session = Depends(get_db)):
    a = db.get(Asset, asset_id)
    if not a or not a.storage_key:
        raise HTTPException(404, "File not available")
    return _stream(a.storage_key, a.content_type or mimetypes.guess_type(a.storage_key)[0] or "application/octet-stream",
                   _asset_filename(a), inline=not download)


@router.get("/{asset_id}/thumb")
def asset_thumb(asset_id: str, db: Session = Depends(get_db)):
    a = db.get(Asset, asset_id)
    if not a or not a.thumb_key:
        raise HTTPException(404, "Thumbnail not available")
    return _stream(a.thumb_key, "image/webp", f"{a.id}.webp", inline=True)


@router.get("/exports/{job_id}")
def export_file(job_id: str, db: Session = Depends(get_db)):
    job = db.get(ExportJob, job_id)
    if not job or job.status != "ready" or not job.storage_key:
        raise HTTPException(404, "Export not ready")
    return _stream(job.storage_key, "application/zip", job.filename or f"{job.id}.zip", inline=False, cache=False)
