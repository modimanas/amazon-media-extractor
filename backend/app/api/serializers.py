from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..models import Asset, Product
from ..schemas import AssetOut, ProductDetail, ProductSummary


def asset_out(a: Asset) -> AssetOut:
    out = AssetOut.model_validate(a)
    out.has_file = bool(a.storage_key)
    out.has_thumb = bool(a.thumb_key)
    return out


def _counted(a: Asset) -> bool:
    return a.kind == "image" and a.status == "downloaded" and not a.duplicate_of_id


def asset_counts(db: Session, product_ids: list[str]) -> dict[str, dict[str, int]]:
    if not product_ids:
        return {}
    img = (Asset.kind == "image") & (Asset.status == "downloaded") & Asset.duplicate_of_id.is_(None)
    rows = db.execute(
        select(
            Asset.product_id,
            func.sum(case((img, 1), else_=0)),
            func.sum(case((img & (Asset.section == "gallery"), 1), else_=0)),
            func.sum(case((img & Asset.section.in_(["aplus", "brand_story"]), 1), else_=0)),
            func.sum(case((img & (Asset.section == "description"), 1), else_=0)),
            func.sum(case((Asset.kind == "video", 1), else_=0)),
        ).where(Asset.product_id.in_(product_ids)).group_by(Asset.product_id)
    ).all()
    return {
        r[0]: {"image_count": int(r[1] or 0), "gallery_count": int(r[2] or 0), "aplus_count": int(r[3] or 0),
               "description_image_count": int(r[4] or 0), "video_count": int(r[5] or 0)}
        for r in rows
    }


def product_summaries(db: Session, products: list[Product]) -> list[ProductSummary]:
    counts = asset_counts(db, [p.id for p in products])
    out = []
    for p in products:
        s = ProductSummary.model_validate(p)
        for k, v in counts.get(p.id, {}).items():
            setattr(s, k, v)
        out.append(s)
    return out


def product_detail(db: Session, p: Product) -> ProductDetail:
    assets = sorted(p.assets, key=lambda a: a.position)
    summary = product_summaries(db, [p])[0]
    return ProductDetail(
        **summary.model_dump(),
        description=p.description,
        bullets=p.bullets or [],
        warnings=p.warnings or [],
        data_source=p.data_source,
        assets=[asset_out(a) for a in assets],
    )
