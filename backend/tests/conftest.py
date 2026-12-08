import io
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="ame-test-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{_tmp}/test.db",
    "REDIS_URL": "redis://127.0.0.1:1/0",
    "STORAGE_BACKEND": "local",
    "STORAGE_LOCAL_ROOT": f"{_tmp}/media",
    "DOMAIN_MIN_INTERVAL_SECONDS": "0",
    "MEDIA_MIN_INTERVAL_SECONDS": "0",
    "SSRF_RESOLVE_DNS": "false",
    "FETCH_MODE": "http",
    "FFMPEG_PATH": "",
    "AMAZON_API_ENABLED": "false",
    "API_RATE_LIMIT_PER_MINUTE": "0",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from app.celery_app import celery  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.extraction.rate_limit import LocalRateLimiter, set_rate_limiter  # noqa: E402

celery.conf.task_always_eager = True
celery.conf.task_eager_propagates = True
set_rate_limiter(LocalRateLimiter())

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_html(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_image(kind: str, size=(1500, 1500), fmt="JPEG") -> bytes:
    """Synthetic test images that exercise the category heuristics."""
    w, h = size
    if kind == "white_product":
        img = Image.new("RGB", size, "white")
        d = ImageDraw.Draw(img)
        d.ellipse([w * 0.3, h * 0.2, w * 0.7, h * 0.8], fill=(40, 90, 160))
    elif kind == "white_product2":
        img = Image.new("RGB", size, "white")
        d = ImageDraw.Draw(img)
        d.rectangle([w * 0.1, h * 0.45, w * 0.9, h * 0.6], fill=(200, 60, 40))
    elif kind == "infographic":
        img = Image.new("RGB", size, "white")
        d = ImageDraw.Draw(img)
        for y in range(40, h - 40, 24):
            for x in range(40, w - 40, 60):
                d.rectangle([x, y, x + 40, y + 6], fill=(20, 20, 20))
    elif kind == "lifestyle":
        img = Image.new("RGB", size)
        px = img.load()
        for y in range(h):
            for x in range(w):
                px[x, y] = ((x * 7 + y * 3) % 200 + 30, (x * 2 + y * 5) % 180 + 40, (x + y) % 160 + 60)
    elif kind.startswith("pattern"):
        import random

        rnd = random.Random(kind)
        img = Image.new("RGB", size, (rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)))
        d = ImageDraw.Draw(img)
        for _ in range(12):
            x, y = rnd.randrange(w), rnd.randrange(h)
            d.rectangle([x, y, x + w // 4, y + h // 4], fill=(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)))
    else:
        img = Image.new("RGB", size, kind)
    buf = io.BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def fresh_db():
    from app import models  # noqa: F401

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def workspace(client):
    r = client.post("/api/workspaces")
    data = r.json()
    client.headers.update({"X-Workspace-Id": data["id"], "X-Workspace-Key": data["key"]})
    return data
