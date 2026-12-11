"""Application settings, loaded from environment variables (see .env.example)."""
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env.backend",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Amazon Product Media Extractor"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://ame:ame@localhost:5432/ame"
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # Storage: "s3" (AWS/R2/S3Proxy), "minio"/"rustfs" (self-hosted S3-compatible), or "local"
    storage_backend: str = "s3"  # default alredy set by .env file, but can be overridden by env var STORAGE_BACKEND
    storage_local_root: str = "/data/media"
    s3_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_bucket: str = "ame-media"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None

    # Extraction behaviour
    fetch_mode: str = "auto"  # "http", "playwright", or "auto" (http first, render if content looks incomplete)
    user_agent: str = (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0 Safari/537.36 AmazonMediaExtractor/1.0"
    )
    ssrf_resolve_dns: bool = True  # resolve hosts and refuse private/loopback addresses
    domain_min_interval_seconds: float = 3.0  # polite per-domain delay between page requests
    media_min_interval_seconds: float = 0.25  # per media-host delay between file downloads
    request_timeout_seconds: float = 30.0
    max_image_bytes: int = 40 * 1024 * 1024
    max_video_bytes: int = 500 * 1024 * 1024
    download_videos: bool = True
    ffmpeg_path: str | None = "ffmpeg"  # falls back to bundled ffmpeg; set empty to disable HLS remuxing
    thumbnail_size: int = 480
    max_attempts: int = 3
    stale_job_minutes: int = 15  # processing items older than this are considered interrupted

    # Official Amazon API (Creators API, the successor of PA-API 5.0). Used first when configured.
    amazon_api_enabled: bool = False
    amazon_api_credential_id: str | None = None
    amazon_api_credential_secret: str | None = None
    amazon_api_credential_version: str = "2.1"
    amazon_api_partner_tag: str | None = None
    amazon_api_base_url: str = "https://creatorsapi.amazon/catalog/v1"
    amazon_api_token_url: str | None = None  # overrides the per-version default
    amazon_api_merge_page_media: bool = True  # also read the public page for A+ content and videos

    # API protection
    api_rate_limit_per_minute: int = 240
    max_urls_per_batch: int = 1000
    max_csv_bytes: int = 5 * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
