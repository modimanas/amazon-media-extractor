"""End-to-end: API -> Celery (eager) -> extractor -> storage -> exports, with Amazon mocked by fixtures."""
import io
import json
import re
import threading
import zipfile

import httpx
import pytest
import respx
from openpyxl import load_workbook

from tests.conftest import fixture_html, make_image

IN_URL = "https://www.amazon.in/Acme-Bottle/dp/B0TESTIN01/ref=sr_1_1"
CAPTCHA_URL = "https://www.amazon.com/dp/B0CAPTCHA1"


def mock_amazon(router: respx.Router, captcha_status=200):
    router.get("https://www.amazon.in/dp/B0TESTIN01").mock(return_value=httpx.Response(200, html=fixture_html("product_in.html")))
    router.get("https://www.amazon.com/dp/B0CAPTCHA1").mock(return_value=httpx.Response(captcha_status, html=fixture_html("captcha.html")))
    img = lambda kind, **kw: httpx.Response(200, content=make_image(kind, **kw), headers={"content-type": "image/jpeg"})  # noqa: E731
    base = "https://m.media-amazon.com/images"
    router.get(f"{base}/I/61mainAAA.jpg").mock(return_value=img("white_product"))
    router.get(f"{base}/I/71lifeBBB.jpg").mock(return_value=img("lifestyle", size=(600, 600)))
    router.get(f"{base}/I/71infoCCC.jpg").mock(return_value=img("infographic"))
    # original missing -> must fall back to the next candidate
    router.get(f"{base}/I/41detlDDD.jpg").mock(return_value=httpx.Response(404))
    router.get(f"{base}/I/41detlDDD._AC_SX425_.jpg").mock(return_value=img("white_product2", size=(425, 425)))
    router.get(f"{base}/I/81descEEE.jpg").mock(return_value=img("lifestyle", size=(800, 400)))
    a = f"{base}/S/aplus-media-library-service-media"
    router.get(f"{a}/brand111.jpg").mock(return_value=img("pattern1", size=(1464, 600)))
    router.get(f"{a}/brandbg222.jpg").mock(return_value=img("pattern2", size=(1464, 625)))
    router.get(f"{a}/aplus333.jpg").mock(return_value=img("pattern3", size=(970, 600)))
    # aplus444 is unavailable everywhere -> reported as failed, never claimed
    router.get(re.compile(r".*/aplus444.*")).mock(return_value=httpx.Response(404))
    router.get(re.compile(r".*/I/51vid.*")).mock(return_value=img("black", size=(640, 360)))
    router.get(re.compile(r".*/I/51aplusvidthumb.*")).mock(return_value=img("gray", size=(640, 360)))
    router.get(re.compile(r".*/video\.mp4$")).mock(return_value=httpx.Response(200, content=b"\x00\x00\x00\x18ftypmp42" + b"0" * 2000))
    router.get(re.compile(r".*/aplusvideo\.mp4$")).mock(return_value=httpx.Response(200, content=b"\x00\x00\x00\x18ftypmp42" + b"1" * 1000))


@pytest.fixture
def amazon():
    with respx.mock(assert_all_called=False) as router:
        mock_amazon(router)
        yield router


def start(client, urls, source="multiple"):
    r = client.post("/api/batches", json={"urls": urls, "source": source})
    assert r.status_code == 200, r.text
    return r.json()


def test_review_flags_invalid_and_duplicates(client, workspace):
    text = f"{IN_URL}\nhttps://www.amazon.in/dp/B0TESTIN01?th=1\nhttps://example.com/x\n\nhttps://www.amazon.de/dp/B0TESTDE01"
    rows = client.post("/api/imports/review", json={"text": text}).json()["rows"]
    assert [r["valid"] for r in rows] == [True, True, False, True]
    assert rows[1]["duplicate_of_row"] == 1
    assert rows[0]["marketplace"] == "IN" and rows[3]["marketplace"] == "DE"
    assert rows[2]["error_code"] == "not_amazon"


def test_csv_upload(client, workspace):
    csv_bytes = ("name,url\nBottle,https://www.amazon.in/dp/B0TESTIN01\nBad,https://evil.example/dp/B0TESTIN01\n"
                 "UK,https://www.amazon.co.uk/gp/product/B012345678\n").encode()
    r = client.post("/api/imports/csv", files={"file": ("links.csv", csv_bytes, "text/csv")})
    assert r.status_code == 200, r.text
    rows = r.json()["rows"]
    assert len(rows) == 3 and [x["valid"] for x in rows] == [True, False, True]
    r = client.post("/api/imports/csv", files={"file": ("x.csv", b"asin,marketplace\nB0TESTIN01,amazon.in\nB012345678,UK\n", "text/csv")})
    assert [x["canonical_url"] for x in r.json()["rows"]] == ["https://www.amazon.in/dp/B0TESTIN01", "https://www.amazon.co.uk/dp/B012345678"]
    assert client.post("/api/imports/csv", files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 400


def test_single_batch_includes_product_title(client, workspace, amazon):
    batch = start(client, [IN_URL], source="single")

    assert batch["product_title"] == "Acme Steel Water Bottle 1L, Leak-Proof, Vacuum Insulated"


def test_video_downloads_run_in_parallel(workspace, monkeypatch):
    from app.db import SessionLocal
    from app.extraction.media import MediaDownloader
    from app.extraction.parser import ParsedPage, VideoCandidate
    from app.models import Product
    from app.services.extractor import ProductExtractor

    db = SessionLocal()
    product = Product(workspace_id=workspace["id"], marketplace="IN", domain="www.amazon.in",
                      asin="B0VID00001", url=IN_URL, status="processing")
    db.add(product)
    db.commit()
    extractor = ProductExtractor(db)
    barrier = threading.Barrier(3)
    lock = threading.Lock()
    active = 0
    max_active = 0
    started = 0

    def fake_download_video(_downloader, _url):
        nonlocal active, max_active, started
        with lock:
            active += 1
            started += 1
            call_number = started
            max_active = max(max_active, active)
        try:
            if call_number <= 3:
                barrier.wait(timeout=5)
        finally:
            with lock:
                active -= 1
        return None

    monkeypatch.setattr(MediaDownloader, "download_video", fake_download_video)
    page = ParsedPage(videos=[
        VideoCandidate(url=f"https://m.media-amazon.com/video-{i}.mp4") for i in range(5)
    ])
    try:
        assert extractor._store_videos(product, page) == 0
        assert max_active == 3
    finally:
        extractor.http.close()
        db.close()


def test_full_extraction_flow(client, workspace, amazon):
    batch = start(client, [IN_URL, CAPTCHA_URL])
    detail = client.get(f"/api/batches/{batch['id']}").json()
    assert detail["status"] == "completed_with_errors"
    assert detail["counts"]["total"] == 2 and detail["counts"]["failed"] == 1
    by_asin = {i["product"]["asin"]: i["product"] for i in detail["items"]}

    # one blocked product does not stop the batch, and the reason is reported
    failed = by_asin["B0CAPTCHA1"]
    assert failed["status"] == "failed" and failed["error_code"] == "blocked_captcha"
    assert "not bypassed" in failed["error_message"]

    ok = by_asin["B0TESTIN01"]
    assert ok["status"] == "partial"  # aplus444 could not be downloaded
    assert ok["gallery_count"] == 4 and ok["aplus_count"] == 3 and ok["description_image_count"] == 1
    assert ok["image_count"] == 8 and ok["video_count"] == 3
    assert ok["price_current"] == 1299.0 and ok["price_original"] == 2499.0

    p = client.get(f"/api/products/{ok['id']}").json()
    imgs = [a for a in p["assets"] if a["kind"] == "image"]
    main = next(a for a in imgs if a["meta"].get("variant") == "MAIN")
    assert p["primary_asset_id"] == main["id"]
    assert (main["width"], main["height"]) == (1500, 1500)
    assert main["original_url"].endswith("/61mainAAA.jpg")
    assert main["category"] == "main_gallery"
    cats = {a["meta"].get("variant"): a["category"] for a in imgs if a["section"] == "gallery"}
    assert cats == {"MAIN": "main_gallery", "PT01": "lifestyle", "PT02": "infographics", "PT03": "product_details"}
    pt03 = next(a for a in imgs if a["meta"].get("variant") == "PT03")
    assert pt03["original_url"].endswith("_AC_SX425_.jpg") and pt03["width"] == 425
    failed_img = next(a for a in imgs if a["status"] == "failed")
    assert "aplus444" in failed_img["original_url"] and not failed_img["has_file"] and not failed_img["selected"]
    assert any("could not be downloaded" in w for w in p["warnings"])

    videos = [a for a in p["assets"] if a["kind"] == "video"]
    hls = next(v for v in videos if v["original_url"].endswith(".m3u8"))
    assert hls["status"] == "url_only" and hls["has_thumb"] and hls["meta"]["title"] == "Acme bottle in action"
    assert sum(1 for v in videos if v["status"] == "downloaded") == 2

    # media endpoints
    r = client.get(f"/api/media/{main['id']}/file?download=1")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert "attachment" in r.headers["content-disposition"]
    assert client.get(f"/api/media/{main['id']}/thumb").headers["content-type"] == "image/webp"

    stats = client.get("/api/stats").json()
    assert stats["total_products"] == 2 and stats["failed"] == 1 and stats["completed"] == 1
    assert stats["total_images"] == 8 and stats["total_videos"] == 3


def test_duplicate_processing_avoided(client, workspace, amazon):
    start(client, [IN_URL])
    calls = amazon.routes[0].call_count
    b2 = start(client, [IN_URL, "https://amazon.in/dp/B0TESTIN01"])
    assert amazon.routes[0].call_count == calls  # reused, not fetched again
    d = client.get(f"/api/batches/{b2['id']}").json()
    assert len(d["items"]) == 1 and d["items"][0]["reused"] is True
    assert d["status"] == "completed"


def test_retry_failed(client, workspace):
    with respx.mock(assert_all_called=False) as router:
        mock_amazon(router)
        b = start(client, [CAPTCHA_URL])
        assert client.get(f"/api/batches/{b['id']}").json()["counts"]["failed"] == 1
    with respx.mock(assert_all_called=False) as router:
        mock_amazon(router)
        router.routes[1].mock(return_value=httpx.Response(200, html=fixture_html("product_in.html").replace("B0TESTIN01", "B0CAPTCHA1")))
        r = client.post(f"/api/batches/{b['id']}/retry-failed")
        assert r.json()["requeued"] == 1
    d = client.get(f"/api/batches/{b['id']}").json()
    assert d["items"][0]["product"]["status"] in ("completed", "partial")
    assert d["items"][0]["product"]["attempts"] == 1


def test_transient_errors_retry_then_fail(client, workspace):
    with respx.mock(assert_all_called=False) as router:
        route = router.get("https://www.amazon.com/dp/B0SLOWSLOW").mock(side_effect=httpx.ConnectTimeout("timeout"))
        import app.tasks as tasks
        orig = tasks.extract_product.retry

        def fast_retry(*a, **kw):
            kw["countdown"] = 0
            return orig(*a, **kw)

        from app.celery_app import celery

        tasks.extract_product.retry = fast_retry
        celery.conf.task_eager_propagates = False  # eager retries re-raise Retry to the caller otherwise
        try:
            b = start(client, ["https://www.amazon.com/dp/B0SLOWSLOW"])
        finally:
            tasks.extract_product.retry = orig
            celery.conf.task_eager_propagates = True
        assert route.call_count == 3  # MAX_ATTEMPTS
    p = client.get(f"/api/batches/{b['id']}").json()["items"][0]["product"]
    assert p["status"] == "failed" and p["error_code"] == "timeout"


def test_gallery_management(client, workspace, amazon):
    b = start(client, [IN_URL])
    pid = client.get(f"/api/batches/{b['id']}").json()["items"][0]["product"]["id"]
    p = client.get(f"/api/products/{pid}").json()
    imgs = [a for a in p["assets"] if a["kind"] == "image" and a["status"] == "downloaded"]

    # reorder (drag and drop) persists
    new_order = [a["id"] for a in reversed(imgs)]
    p2 = client.put(f"/api/products/{pid}/order", json={"asset_ids": new_order}).json()
    assert [a["id"] for a in p2["assets"] if a["kind"] == "image" and a["status"] == "downloaded"] == new_order

    # set primary image
    target = imgs[2]["id"]
    assert client.patch(f"/api/products/{pid}", json={"primary_asset_id": target}).json()["primary_asset_id"] == target

    # move category, rename, deselect
    a = client.patch(f"/api/assets/{imgs[1]['id']}", json={"category": "infographics", "custom_name": "my/../bottle side.jpg"}).json()
    assert a["category"] == "infographics" and a["custom_name"] == "my_._bottle_side.jpg"
    assert client.post("/api/assets/bulk", json={"asset_ids": [imgs[3]["id"]], "action": "deselect"}).json()["updated"] == 1
    assert client.post("/api/assets/bulk", json={"asset_ids": [imgs[4]["id"]], "action": "move", "category": "lifestyle"}).status_code == 200
    r = client.get(f"/api/media/{imgs[1]['id']}/file?download=1")
    assert "my_._bottle_side.jpg" in r.headers["content-disposition"]

    # another workspace cannot touch it
    other = client.post("/api/workspaces").json()
    r = client.patch(f"/api/assets/{imgs[1]['id']}", json={"selected": False},
                     headers={"X-Workspace-Id": other["id"], "X-Workspace-Key": other["key"]})
    assert r.status_code == 404
    assert client.get("/api/stats", headers={"X-Workspace-Id": other["id"], "X-Workspace-Key": "wrong"}).status_code == 401


def _download_zip(client, body) -> zipfile.ZipFile:
    job = client.post("/api/exports", json=body).json()
    job = client.get(f"/api/exports/{job['id']}").json()
    assert job["status"] == "ready", job
    r = client.get(f"/api/media/exports/{job['id']}")
    assert r.status_code == 200
    return zipfile.ZipFile(io.BytesIO(r.content))


def test_full_catalog_zip_structure(client, workspace, amazon):
    start(client, [IN_URL, CAPTCHA_URL])
    z = _download_zip(client, {"preset": "full_catalog"})
    names = z.namelist()
    root = "Amazon_Catalog/Acme_Steel_Water_Bottle_1L,_Leak-Proof,_Vacuum_Insulated_B0TESTIN01"
    assert f"{root}/product.json" in names
    assert f"{root}/Product_Description.txt" in names
    assert f"{root}/Images/Product_Gallery/primary.jpg" in names
    assert any(n.startswith(f"{root}/Images/Product_Gallery/") and n.endswith(".jpg") for n in names)
    assert sum(1 for n in names if n.startswith(f"{root}/Images/A+_Content/") and not n.endswith("/")
               and "/Product_Description_Images/" not in n) == 3
    assert any(n.startswith(f"{root}/Images/A+_Content/Product_Description_Images/") for n in names)
    assert sum(1 for n in names if n.startswith(f"{root}/Videos/") and n.endswith(".mp4")) == 2
    links = json.loads(z.read(f"{root}/Videos/video_links.json"))
    assert links[0]["url"].endswith(".m3u8")
    # a failed product gets no empty folder, but is listed in the master catalogue with its error
    assert not any("B0CAPTCHA1" in n for n in names)
    for f in ("products.csv", "products.xlsx", "products.json"):
        assert f"Amazon_Catalog/Master_Catalog/{f}" in names
    products = json.loads(z.read("Amazon_Catalog/Master_Catalog/products.json"))
    assert products[0]["asin"] == "B0TESTIN01" and products[0]["aplus_images"] == 3 and products[1]["status"] == "failed" and "CAPTCHA" in products[1]["error"]
    wb = load_workbook(io.BytesIO(z.read("Amazon_Catalog/Master_Catalog/products.xlsx")))
    assert wb.active.cell(2, 2).value == "B0TESTIN01"
    desc = z.read(f"{root}/Product_Description.txt").decode()
    assert "Keeps drinks cold" in desc and "built for long days" in desc
    info = json.loads(z.read(f"{root}/product.json"))
    assert info["assets"][0]["primary"] is True and info["assets"][0]["width"] == 1500


def test_default_product_folder_keeps_asin_with_long_titles():
    from app.services.naming import default_product_folder_name

    folder = default_product_folder_name("A product name " * 30, "B0TESTIN01")
    assert folder.endswith("_B0TESTIN01")
    assert len(folder) <= 120


def test_custom_naming_selection_and_presets(client, workspace, amazon):
    b = start(client, [IN_URL])
    pid = client.get(f"/api/batches/{b['id']}").json()["items"][0]["product"]["id"]
    p = client.get(f"/api/products/{pid}").json()
    life = next(a for a in p["assets"] if a["category"] == "lifestyle")
    client.patch(f"/api/assets/{life['id']}", json={"selected": False})

    z = _download_zip(client, {"preset": "product_images", "product_ids": [pid], "root_folder": "My Shop",
                               "product_folder_template": "{brand}_{asin}", "filename_template": "{asin}-{n:03}"})
    names = [n for n in z.namelist() if not n.endswith("/")]
    assert all(n.startswith("My_Shop/Acme_B0TESTIN01/") for n in names)
    assert "My_Shop/Acme_B0TESTIN01/Images/Product_Gallery/B0TESTIN01-001.jpg" in names
    assert sum(1 for n in names if n.startswith("My_Shop/Acme_B0TESTIN01/Images/Product_Gallery/")) == 3
    assert not any(n.endswith(".mp4") or n.endswith("product.json") or "Master_Catalog" in n for n in names)

    z = _download_zip(client, {"preset": "aplus_images"})
    names = [n for n in z.namelist() if not n.endswith("/")]
    assert names and all("/Images/A+_Content/" in n for n in names)

    z = _download_zip(client, {"preset": "product_videos", "product_ids": [pid]})
    assert all("/Videos/" in n for n in z.namelist() if not n.endswith("/"))

    z = _download_zip(client, {"preset": "descriptions"})
    assert any(n.endswith("Product_Description.txt") for n in z.namelist())
    assert not any(n.endswith(".jpg") for n in z.namelist())

    z = _download_zip(client, {"preset": "custom", "asset_ids": [life["id"]], "images": True})
    assert len([n for n in z.namelist() if n.endswith(".jpg")]) == 1  # explicit selection wins

    r = client.post("/api/exports", json={"preset": "full_catalog", "filename_template": "{evil}"})
    assert r.status_code == 400
    r = client.post("/api/exports", json={"preset": "full_catalog", "filename_template": "../x"})
    assert r.status_code == 400


def test_catalog_quick_downloads(client, workspace, amazon):
    start(client, [IN_URL])
    r = client.get("/api/catalog/csv")
    assert r.status_code == 200 and "B0TESTIN01" in r.content.decode("utf-8-sig")
    r = client.get("/api/catalog/xlsx")
    assert load_workbook(io.BytesIO(r.content)).active.max_row == 2
    assert client.get("/api/catalog/json").json()[0]["brand"] == "Acme"


def test_resume_requeues_interrupted(client, workspace, amazon):
    from app.db import SessionLocal
    from app.models import Product

    b = start(client, [IN_URL])
    db = SessionLocal()
    p = db.query(Product).first()
    p.status = "processing"  # simulate a worker that died mid-job
    db.commit()
    db.close()
    assert client.get(f"/api/batches/{b['id']}").json()["status"] == "running"  # derived from product status
    assert client.post(f"/api/batches/{b['id']}/resume").json()["requeued"] == 1
    d = client.get(f"/api/batches/{b['id']}").json()
    assert d["items"][0]["product"]["status"] == "partial"
