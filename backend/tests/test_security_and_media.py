import io
import os
import socket
from types import SimpleNamespace

import httpx
import pytest
import respx
from PIL import Image

from app.extraction import safe_http
from app.extraction.amazon_api import AmazonApiClient
from app.extraction.marketplaces import MARKETPLACES
from app.extraction.media import MediaDownloader, classify_gallery_image
from app.extraction.safe_http import FetchError, SafeHttpClient, media_host_policy, page_host_policy, validate_url
from app.services.csv_import import CsvError, extract_urls_from_csv
from app.services.naming import render, sanitize, validate_template
from tests.conftest import make_image


def client(resolve=False):
    return SafeHttpClient(resolve_dns=resolve)


def test_redirect_to_foreign_host_blocked():
    with respx.mock() as r:
        r.get("https://www.amazon.in/dp/B0TESTIN01").mock(return_value=httpx.Response(302, headers={"location": "http://169.254.169.254/latest"}))
        with pytest.raises(FetchError) as e:
            client().get("https://www.amazon.in/dp/B0TESTIN01", page_host_policy, 10_000, 0)
        assert e.value.code == "blocked_url"


def test_redirect_within_amazon_followed():
    with respx.mock() as r:
        r.get("https://www.amazon.in/dp/B0TESTIN01").mock(return_value=httpx.Response(301, headers={"location": "/Acme/dp/B0TESTIN01"}))
        r.get("https://www.amazon.in/Acme/dp/B0TESTIN01").mock(return_value=httpx.Response(200, text="ok"))
        res = client().get("https://www.amazon.in/dp/B0TESTIN01", page_host_policy, 10_000, 0)
        assert res.text == "ok" and res.url.endswith("/Acme/dp/B0TESTIN01")


def test_private_dns_resolution_blocked(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("10.0.0.5", 0))])
    with pytest.raises(FetchError) as e:
        validate_url("https://m.media-amazon.com/images/I/x.jpg", media_host_policy, resolve=True)
    assert "non-public" in e.value.message


@pytest.mark.parametrize("url", ["https://127.0.0.1/x.jpg", "https://evil.com/images/I/x.jpg", "file:///etc/passwd",
                                 "https://m.media-amazon.com:8443/x.jpg", "https://u:p@m.media-amazon.com/x.jpg"])
def test_validate_url_rejects(url):
    with pytest.raises(FetchError):
        validate_url(url, media_host_policy, resolve=False)


def test_size_cap():
    with respx.mock() as r:
        r.get("https://m.media-amazon.com/images/I/big.jpg").mock(return_value=httpx.Response(200, content=b"x" * 5000))
        with pytest.raises(FetchError) as e:
            client().get("https://m.media-amazon.com/images/I/big.jpg", media_host_policy, 1000, 0)
        assert e.value.code == "too_large"


def test_non_image_rejected():
    with respx.mock() as r:
        r.get("https://m.media-amazon.com/images/I/fake.jpg").mock(return_value=httpx.Response(200, content=b"<html>not an image</html>"))
        with pytest.raises(FetchError) as e:
            MediaDownloader(client()).download_image(["https://m.media-amazon.com/images/I/fake.jpg"], "gallery", None, None)
        assert e.value.code == "invalid_image"


def test_encrypted_hls_not_downloaded(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "ffmpeg_path", "sh")  # any existing binary; must never be invoked
    with respx.mock() as r:
        r.get("https://m.media-amazon.com/v/master.m3u8").mock(return_value=httpx.Response(
            200, text="#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI=\"https://m.media-amazon.com/k\"\n#EXTINF:4,\nseg1.ts\n"))
        with pytest.raises(FetchError) as e:
            MediaDownloader(client()).download_video("https://m.media-amazon.com/v/master.m3u8")
        assert e.value.code == "drm_protected"


def test_video_without_ffmpeg_reports_missing_tool():
    with respx.mock() as r:
        r.get("https://m.media-amazon.com/v/master.m3u8").mock(return_value=httpx.Response(
            200, text="#EXTM3U\n#EXTINF:4,\nseg1.ts\n"))
        with pytest.raises(FetchError) as e:
            MediaDownloader(client()).download_video("https://m.media-amazon.com/v/master.m3u8")
        assert e.value.code == "ffmpeg_missing"


def test_video_uses_bundled_ffmpeg_when_system_binary_is_missing(monkeypatch):
    from app.config import get_settings
    from app.extraction import media as media_module
    import imageio_ffmpeg

    monkeypatch.setattr(get_settings(), "ffmpeg_path", "ffmpeg")
    monkeypatch.setattr(media_module.shutil, "which", lambda _path: None)
    invoked = {}

    def fake_run(command, **_kwargs):
        invoked["ffmpeg"] = command[0]
        with open(command[-1], "wb") as output:
            output.write(b"mp4")
        return SimpleNamespace(returncode=0, stderr=b"")

    monkeypatch.setattr(media_module.subprocess, "run", fake_run)
    with respx.mock() as router:
        router.get("https://m.media-amazon.com/v/master.m3u8").mock(return_value=httpx.Response(
            200, text="#EXTM3U\n#EXTINF:4,\nseg1.ts\n"))
        result = MediaDownloader(client()).download_video("https://m.media-amazon.com/v/master.m3u8")

    assert result is not None
    path, ext, size = result
    try:
        assert invoked["ffmpeg"] == imageio_ffmpeg.get_ffmpeg_exe()
        assert ext == "mp4" and size == 3
    finally:
        os.remove(path)


@pytest.mark.parametrize("kind,variant,alt,expected", [
    ("white_product", "PT01", None, "product_details"),
    ("white_product", "MAIN", None, "main_gallery"),
    ("infographic", "PT02", None, "infographics"),
    ("lifestyle", "PT03", None, "lifestyle"),
    ("lifestyle", "PT04", "Size chart for bottle", "infographics"),
])
def test_classification(kind, variant, alt, expected):
    img = Image.open(io.BytesIO(make_image(kind, size=(400, 400))))
    assert classify_gallery_image(img, variant, alt) == expected


def test_amazon_api_response_parsing():
    data = {"itemsResult": {"items": [{
        "asin": "B0TESTIN01",
        "images": {"primary": {"large": {"url": "https://m.media-amazon.com/images/I/61mainAAA._SL500_.jpg"}},
                   "variants": [{"large": {"url": "https://m.media-amazon.com/images/I/71lifeBBB._SL500_.jpg"}}]},
        "itemInfo": {"title": {"displayValue": "Acme Bottle"}, "byLineInfo": {"brand": {"displayValue": "Acme"}},
                     "features": {"displayValues": ["Cold 24h"]}},
        "offersV2": {"listings": [{"price": {"money": {"amount": 1299, "currency": "INR", "displayAmount": "₹1,299"},
                                             "savingBasis": {"money": {"amount": 2499, "displayAmount": "₹2,499"}}}}]},
    }]}}
    p = AmazonApiClient.parse_item_response(data, "B0TESTIN01", MARKETPLACES["amazon.in"])
    assert p.title == "Acme Bottle" and p.brand == "Acme" and p.bullets == ["Cold 24h"]
    assert p.price_current == 1299 and p.price_original == 2499 and p.currency == "INR"
    assert p.images[0].urls[0] == "https://m.media-amazon.com/images/I/61mainAAA.jpg"
    assert len(p.images) == 2


def test_amazon_api_used_when_configured(monkeypatch):
    from app.config import Settings

    s = Settings(amazon_api_enabled=True, amazon_api_credential_id="id", amazon_api_credential_secret="sec",
                 amazon_api_partner_tag="tag-21", amazon_api_credential_version="2.2")
    with respx.mock() as r:
        tok = r.post("https://creatorsapi.auth.eu-south-2.amazoncognito.com/oauth2/token").mock(
            return_value=httpx.Response(200, json={"access_token": "T", "expires_in": 3600}))
        get = r.post("https://creatorsapi.amazon/catalog/v1/getItems").mock(return_value=httpx.Response(200, json={
            "itemsResult": {"items": [{"asin": "B0TESTDE01", "itemInfo": {"title": {"displayValue": "X"}}}]}}))
        api = AmazonApiClient(settings=s)
        page = api.get_item("B0TESTDE01", MARKETPLACES["amazon.de"])
        api.get_item("B0TESTDE01", MARKETPLACES["amazon.de"])
        assert page.title == "X"
        assert tok.call_count == 1  # token cached
        req = get.calls[0].request
        assert req.headers["x-marketplace"] == "www.amazon.de"
        assert req.headers["authorization"] == "Bearer T, Version 2.2"


def test_naming():
    assert sanitize('a/b\\c:"d"<e>|f?*') == "a_b_c_d_e_f"
    assert sanitize("..") == "untitled"
    assert render("Product_{index:03}_{asin}", {"index": 7, "asin": "B0X"}) == "Product_007_B0X"
    with pytest.raises(ValueError):
        validate_template("{password}")
    with pytest.raises(ValueError):
        validate_template("a/{asin}")


def test_csv_errors():
    with pytest.raises(CsvError):
        extract_urls_from_csv(b"name,price\nfoo,1\n")
    with pytest.raises(CsvError):
        extract_urls_from_csv(b"\x00\x01\x02binary")
    assert extract_urls_from_csv(b"https://www.amazon.in/dp/B0TESTIN01\nhttps://www.amazon.ae/dp/B0AEAEAE01\n") == [
        "https://www.amazon.in/dp/B0TESTIN01", "https://www.amazon.ae/dp/B0AEAEAE01"]
    assert extract_urls_from_csv("url;note\nhttps://www.amazon.de/dp/B0TESTDE01;ü\n".encode("cp1252")) == ["https://www.amazon.de/dp/B0TESTDE01"]


def test_local_folder_storage(tmp_path):
    from app.services.storage import LocalStorage

    st = LocalStorage(str(tmp_path / "media"))
    st.ensure_ready()
    st.put_bytes("ws/a/products/IN_B0TESTIN01/x.jpg", b"abc", "image/jpeg")
    assert (tmp_path / "media/ws/a/products/IN_B0TESTIN01/x.jpg").read_bytes() == b"abc"
    assert not list((tmp_path / "media").rglob("*.part"))
    assert st.size("ws/a/products/IN_B0TESTIN01/x.jpg") == 3
    with pytest.raises(ValueError):
        st.put_bytes("../escape.jpg", b"x", "image/jpeg")
    st.delete("ws/a/products/IN_B0TESTIN01/x.jpg")
    assert st.size("ws/a/products/IN_B0TESTIN01/x.jpg") is None


@pytest.mark.parametrize("backend", ["s3", "minio", "rustfs"])
def test_s3_compatible_storage_backends_use_boto3(monkeypatch, backend):
    from types import SimpleNamespace

    from app.services import storage

    settings = SimpleNamespace(
        storage_backend=backend,
        s3_bucket="ame-media",
        s3_endpoint_url="https://storage.example.test",
        s3_region="us-east-1",
        s3_access_key="test-access-key",
        s3_secret_key="test-secret-key",
    )
    monkeypatch.setattr(storage, "get_settings", lambda: settings)
    storage.set_storage(None)
    try:
        client = storage.get_storage()
        assert isinstance(client, storage.S3Storage)
        assert client.client.meta.endpoint_url == "https://storage.example.test"
        assert client.client.meta.config.s3["addressing_style"] == "path"
    finally:
        storage.set_storage(None)


def test_rustfs_file_upload_uses_single_put_object(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from app.services import storage

    uploaded = {}

    class FakeS3Client:
        def put_object(self, **kwargs):
            uploaded.update({key: value for key, value in kwargs.items() if key != "Body"})
            uploaded["Body"] = kwargs["Body"].read()

        def upload_file(self, *_args, **_kwargs):
            pytest.fail("RustFS file uploads should avoid multipart upload")

    monkeypatch.setattr("boto3.client", lambda *_args, **_kwargs: FakeS3Client())
    monkeypatch.setattr(storage, "get_settings", lambda: SimpleNamespace(
        storage_backend="rustfs",
        s3_bucket="ame-media",
        s3_endpoint_url="https://storage.example.test",
        s3_region="us-east-1",
        s3_access_key="test-access-key",
        s3_secret_key="test-secret-key",
    ))

    path = tmp_path / "video.mp4"
    path.write_bytes(b"video data")
    storage.S3Storage().put_file("videos/test.mp4", str(path), "video/mp4")

    assert uploaded == {
        "Bucket": "ame-media",
        "Key": "videos/test.mp4",
        "ContentLength": len(b"video data"),
        "ContentType": "video/mp4",
        "Body": b"video data",
    }


def test_unknown_storage_backend_is_rejected(monkeypatch):
    from types import SimpleNamespace

    from app.services import storage

    monkeypatch.setattr(storage, "get_settings", lambda: SimpleNamespace(storage_backend="unknown"))
    storage.set_storage(None)
    try:
        with pytest.raises(ValueError, match="Unsupported storage backend"):
            storage.get_storage()
    finally:
        storage.set_storage(None)
