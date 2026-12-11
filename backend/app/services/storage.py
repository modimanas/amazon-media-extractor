"""S3-compatible media storage (AWS S3, MinIO, Cloudflare R2, ...) with a local-disk backend for dev/tests."""
from __future__ import annotations

import os
import re
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

from ..config import get_settings

_KEY_RE = re.compile(r"^[A-Za-z0-9/_.\-]+$")


def _check_key(key: str) -> str:
    if not _KEY_RE.match(key) or ".." in key or key.startswith("/"):
        raise ValueError(f"Unsafe storage key: {key!r}")
    return key


class Storage:
    def put_bytes(self, key: str, data: bytes, content_type: str) -> None: ...
    def put_file(self, key: str, path: str, content_type: str) -> None: ...
    def open_stream(self, key: str, chunk: int = 1024 * 256) -> Iterator[bytes]: ...
    def read_bytes(self, key: str) -> bytes: ...
    def download_to(self, key: str, fh: BinaryIO) -> None: ...
    def size(self, key: str) -> int | None: ...
    def delete(self, key: str) -> None: ...
    def ensure_ready(self) -> None: ...


class LocalStorage(Storage):
    """Stores media as plain files in a folder on this computer (STORAGE_LOCAL_ROOT)."""

    def __init__(self, root: str):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        p = self.root / _check_key(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def ensure_ready(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    def put_bytes(self, key, data, content_type):
        dst = self._path(key)
        tmp = dst.with_name(dst.name + ".part")
        tmp.write_bytes(data)
        os.replace(tmp, dst)  # atomic: never leaves half-written files

    def put_file(self, key, path, content_type):
        dst = self._path(key)
        tmp = dst.with_name(dst.name + ".part")
        shutil.copyfile(path, tmp)
        os.replace(tmp, dst)

    def open_stream(self, key, chunk=1024 * 256):
        with open(self._path(key), "rb") as fh:
            while True:
                b = fh.read(chunk)
                if not b:
                    break
                yield b

    def read_bytes(self, key):
        return self._path(key).read_bytes()

    def download_to(self, key, fh):
        with open(self._path(key), "rb") as src:
            shutil.copyfileobj(src, fh)

    def size(self, key):
        p = self.root / _check_key(key)
        return p.stat().st_size if p.exists() else None

    def delete(self, key):
        p = self.root / _check_key(key)
        if p.exists():
            os.remove(p)


class S3Storage(Storage):
    def __init__(self):
        import boto3
        from botocore.config import Config

        s = get_settings()
        self.backend = s.storage_backend
        self.bucket = s.s3_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=s.s3_endpoint_url,
            region_name=s.s3_region,
            aws_access_key_id=s.s3_access_key,
            aws_secret_access_key=s.s3_secret_key,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )

    def ensure_ready(self) -> None:
        from botocore.exceptions import ClientError

        try:
            self.client.head_bucket(Bucket=self.bucket)
        except ClientError:
            self.client.create_bucket(Bucket=self.bucket)

    def put_bytes(self, key, data, content_type):
        self.client.put_object(Bucket=self.bucket, Key=_check_key(key), Body=data, ContentType=content_type)

    def put_file(self, key, path, content_type):
        key = _check_key(key)
        if self.backend == "rustfs" and os.path.getsize(path) <= 5 * 1024**3:
            # Avoid RustFS multipart completion, which currently fails for uploaded parts.
            with open(path, "rb") as body:
                self.client.put_object(
                    Bucket=self.bucket,
                    Key=key,
                    Body=body,
                    ContentLength=os.path.getsize(path),
                    ContentType=content_type,
                )
            return
        self.client.upload_file(path, self.bucket, key, ExtraArgs={"ContentType": content_type})

    def open_stream(self, key, chunk=1024 * 256):
        obj = self.client.get_object(Bucket=self.bucket, Key=_check_key(key))
        yield from obj["Body"].iter_chunks(chunk)

    def read_bytes(self, key):
        return self.client.get_object(Bucket=self.bucket, Key=_check_key(key))["Body"].read()

    def download_to(self, key, fh):
        self.client.download_fileobj(self.bucket, _check_key(key), fh)

    def size(self, key):
        from botocore.exceptions import ClientError

        try:
            return self.client.head_object(Bucket=self.bucket, Key=_check_key(key))["ContentLength"]
        except ClientError:
            return None

    def delete(self, key):
        self.client.delete_object(Bucket=self.bucket, Key=_check_key(key))


_storage: Storage | None = None


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        s = get_settings()
        if s.storage_backend in ("s3", "minio", "rustfs"):
            _storage = S3Storage()
        elif s.storage_backend == "local":
            _storage = LocalStorage(s.storage_local_root)
        else:
            raise ValueError(f"Unsupported storage backend: {s.storage_backend}")
    return _storage


def set_storage(storage: Storage | None) -> None:
    global _storage
    _storage = storage
