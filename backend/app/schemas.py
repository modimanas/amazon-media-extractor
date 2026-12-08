from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class WorkspaceCreated(BaseModel):
    id: str
    key: str
    name: str


class ReviewRequest(BaseModel):
    text: str = Field(max_length=2_000_000)


class BatchCreate(BaseModel):
    urls: list[str] = Field(min_length=1)
    source: str = Field(default="multiple", pattern="^(single|multiple|csv)$")
    name: str | None = Field(default=None, max_length=300)
    reextract: bool = False


class AssetOut(ORM):
    id: str
    product_id: str
    kind: str
    section: str
    category: str
    auto_category: str | None
    source_url: str
    original_url: str
    content_type: str | None
    file_ext: str | None
    width: int | None
    height: int | None
    bytes: int | None
    duplicate_of_id: str | None
    position: int
    selected: bool
    custom_name: str | None
    status: str
    error: str | None
    meta: dict
    has_file: bool = False
    has_thumb: bool = False


class ProductSummary(ORM):
    id: str
    asin: str
    marketplace: str
    domain: str
    url: str
    title: str | None
    brand: str | None
    currency: str | None
    price_current: float | None
    price_original: float | None
    price_text: str | None
    price_original_text: str | None
    status: str
    error_code: str | None
    error_message: str | None
    primary_asset_id: str | None
    attempts: int
    created_at: datetime
    extracted_at: datetime | None
    image_count: int = 0
    gallery_count: int = 0
    aplus_count: int = 0
    description_image_count: int = 0
    video_count: int = 0


class ProductDetail(ProductSummary):
    description: str | None
    bullets: list[str]
    warnings: list[str]
    data_source: str | None
    assets: list[AssetOut]


class BatchItemOut(BaseModel):
    id: str
    input_url: str
    position: int
    reused: bool
    product: ProductSummary


class BatchOut(ORM):
    id: str
    name: str
    product_title: str | None = None
    source: str
    status: str
    created_at: datetime
    finished_at: datetime | None
    counts: dict[str, int] = {}
    preview_asset_ids: list[str] = []


class BatchDetail(BatchOut):
    items: list[BatchItemOut]


class AssetPatch(BaseModel):
    category: str | None = Field(default=None, pattern="^(main_gallery|product_details|lifestyle|infographics|description|aplus)$")
    selected: bool | None = None
    custom_name: str | None = Field(default=None, max_length=200)


class BulkAssetAction(BaseModel):
    asset_ids: list[str] = Field(min_length=1, max_length=5000)
    action: str = Field(pattern="^(select|deselect|move)$")
    category: str | None = Field(default=None, pattern="^(main_gallery|product_details|lifestyle|infographics|description|aplus)$")


class ReorderRequest(BaseModel):
    asset_ids: list[str] = Field(min_length=1)


class ProductPatch(BaseModel):
    primary_asset_id: str | None = None


class ExportCreate(BaseModel):
    preset: str = Field(pattern="^(product_images|product_videos|selected_products_images|aplus_images|descriptions|full_catalog|custom)$")
    product_ids: list[str] | None = None
    asset_ids: list[str] | None = None
    categories: list[str] | None = None
    images: bool | None = None
    aplus: bool | None = None
    videos: bool | None = None
    info: bool | None = None
    master: bool | None = None
    selected_only: bool = True
    include_duplicates: bool = False
    root_folder: str | None = Field(default=None, max_length=80)
    product_folder_template: str | None = Field(default=None, max_length=120)
    filename_template: str | None = Field(default=None, max_length=120)
    label: str | None = Field(default=None, max_length=200)


class ExportOut(ORM):
    id: str
    preset: str
    options: dict
    status: str
    progress: float
    filename: str | None
    bytes: int | None
    file_count: int | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None
