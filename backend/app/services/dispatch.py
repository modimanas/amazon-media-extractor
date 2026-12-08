def enqueue_products(product_ids: list[str]) -> None:
    from ..tasks import extract_product

    for pid in product_ids:
        extract_product.delay(pid)


def enqueue_export(job_id: str) -> None:
    from ..tasks import build_export

    build_export.delay(job_id)
