"""Celery background jobs: per-product extraction, export building, interrupted-job recovery."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone

from celery.signals import worker_ready
from sqlalchemy import or_, select

from .celery_app import celery
from .config import get_settings
from .db import SessionLocal
from .models import ExportJob, Product
from .services.batches import refresh_batches_for_product
from .services.exporter import ExportOptions, build_catalog_zip
from .services.extractor import ExtractionFailed, ProductExtractor, mark_failed
from .services.storage import get_storage

log = logging.getLogger(__name__)


@celery.task(bind=True, name="app.tasks.extract_product", max_retries=None)
def extract_product(self, product_id: str) -> str:
    s = get_settings()
    db = SessionLocal()
    try:
        product = db.get(Product, product_id)
        if product is None:
            return "missing"
        if product.status not in ("pending", "queued", "processing"):
            return "already-done"  # duplicate delivery of a finished job
        product.status = "processing"
        product.processing_started_at = datetime.now(timezone.utc)
        product.attempts = (product.attempts or 0) + 1
        db.commit()
        try:
            ProductExtractor(db).run(product)
        except ExtractionFailed as exc:
            db.rollback()
            product = db.get(Product, product_id)
            if exc.transient and product.attempts < s.max_attempts:
                product.status = "queued"
                product.error_code, product.error_message = exc.code, f"{exc.message} (retrying)"
                db.commit()
                raise self.retry(countdown=30 * product.attempts, exc=exc)
            mark_failed(db, product, exc.code, exc.message)
        except Exception as exc:  # unexpected: one product must never break the batch
            log.exception("extraction crashed for %s", product_id)
            db.rollback()
            product = db.get(Product, product_id)
            mark_failed(db, product, "internal_error", f"Unexpected error: {exc.__class__.__name__}: {exc}")
        refresh_batches_for_product(db, product_id)
        return db.get(Product, product_id).status
    finally:
        db.close()


@celery.task(name="app.tasks.build_export")
def build_export(job_id: str) -> str:
    db = SessionLocal()
    try:
        job = db.get(ExportJob, job_id)
        if not job:
            return "missing"
        job.status = "running"
        db.commit()
        try:
            opts = ExportOptions.from_dict(job.options or {})

            def progress(v: float) -> None:
                job.progress = round(v, 3)
                db.commit()

            path, count = build_catalog_zip(db, job.workspace_id, opts, progress)
            try:
                key = f"exports/{job.workspace_id}/{job.id}.zip"
                get_storage().put_file(key, path, "application/zip")
                job.storage_key = key
                job.bytes = os.path.getsize(path)
            finally:
                os.remove(path)
            job.file_count = count
            job.status = "ready"
        except Exception as exc:
            log.exception("export failed")
            db.rollback()
            job = db.get(ExportJob, job_id)
            job.status = "failed"
            job.error = str(exc)
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
        return job.status
    finally:
        db.close()


@celery.task(name="app.tasks.resume_stale")
def resume_stale() -> int:
    """Re-queue products whose job was interrupted (worker restart, crash, lost message)."""
    s = get_settings()
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=s.stale_job_minutes)
    db = SessionLocal()
    try:
        stale = db.execute(
            select(Product).where(
                Product.status.in_(["queued", "processing"]),
                or_(Product.processing_started_at.is_(None), Product.processing_started_at < cutoff),
                Product.updated_at < cutoff,
            )
        ).scalars().all()
        for p in stale:
            p.status = "queued"
            p.processing_started_at = datetime.now(timezone.utc)
        db.commit()
        for p in stale:
            extract_product.delay(p.id)
        return len(stale)
    finally:
        db.close()


@worker_ready.connect
def _on_worker_ready(sender=None, **kwargs):  # pragma: no cover - runtime hook
    try:
        resume_stale.delay()
    except Exception:
        log.warning("could not schedule resume_stale on startup")
