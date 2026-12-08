import json

import pytest

from app.extraction.marketplaces import MARKETPLACES
from app.extraction.parser import AmazonPageParser, PageBlocked, detect_block, parse_money, upgrade_image_url
from tests.conftest import fixture_html

IN = MARKETPLACES["amazon.in"]
DE = MARKETPLACES["amazon.de"]


def parse_in():
    return AmazonPageParser(IN).parse(fixture_html("product_in.html"), "https://www.amazon.in/dp/B0TESTIN01", "B0TESTIN01")


def test_product_fields():
    p = parse_in()
    assert p.asin == "B0TESTIN01"
    assert p.title == "Acme Steel Water Bottle 1L, Leak-Proof, Vacuum Insulated"
    assert p.brand == "Acme"
    assert p.price_current == 1299.0
    assert p.price_original == 2499.0
    assert p.currency == "INR"
    assert p.bullets == [
        "Keeps drinks cold for 24 hours and hot for 12 hours.",
        "Food-grade 18/8 stainless steel, BPA free.",
        "Leak-proof lid with carry loop.",
    ]
    assert "built for long days outdoors" in p.description
    assert not p.description.lower().startswith("product description")


def test_gallery_images_high_res_and_deduped():
    p = parse_in()
    gallery = [i for i in p.images if i.section == "gallery"]
    assert [i.variant for i in gallery] == ["MAIN", "PT01", "PT02", "PT03"]  # PT04 duplicates MAIN
    assert gallery[0].urls[0] == "https://m.media-amazon.com/images/I/61mainAAA.jpg"
    assert gallery[0].urls[1] == "https://m.media-amazon.com/images/I/61mainAAA._SL1500_.jpg"
    # hiRes missing -> falls back to largest 'main' rendition, upgraded to the original file
    assert gallery[3].urls[0] == "https://m.media-amazon.com/images/I/41detlDDD.jpg"


def test_gallery_image_strip_supplements_incomplete_image_block():
    html = """
    <h1 id="productTitle">Test product</h1>
    <img id="landingImage" src="https://m.media-amazon.com/images/I/main._SS40_.jpg">
    <script>var data = {'colorImages': {'initial': [
      {'hiRes': 'https://m.media-amazon.com/images/I/main._SL1500_.jpg', 'variant': 'MAIN'}
    ]}};</script>
    <div id="altImages">
      <img src="https://m.media-amazon.com/images/I/main._SS40_.jpg">
      <img data-a-hires="https://m.media-amazon.com/images/I/side._SL1500_.jpg"
           src="https://m.media-amazon.com/images/I/side._SS40_.jpg">
      <img src="https://m.media-amazon.com/images/I/back._SS40_.jpg">
    </div>
    """
    page = AmazonPageParser(IN).parse(html, "https://www.amazon.in/dp/B0TESTIN01", "B0TESTIN01")
    gallery = [image for image in page.images if image.section == "gallery"]
    assert [image.urls[0] for image in gallery] == [
        "https://m.media-amazon.com/images/I/main.jpg",
        "https://m.media-amazon.com/images/I/side.jpg",
        "https://m.media-amazon.com/images/I/back.jpg",
    ]


def test_gallery_images_parse_imageblock_parsejson_payload():
    variants = ["MAIN"] + [f"PT{i:02}" for i in range(1, 9)]
    items = [
        {
            "variant": variant,
            "hiRes": f"https://m.media-amazon.com/images/I/{variant.lower()}.jpg",
            "thumb": f"https://m.media-amazon.com/images/I/{variant.lower()}._SS40_.jpg",
            "main": {f"https://m.media-amazon.com/images/I/{variant.lower()}._SX425_.jpg": [425, 425]},
        }
        for variant in variants
    ]
    payload = json.dumps(items)
    html = f"""
    <h1 id="productTitle">Test product</h1>
    <script>var data = {{'colorImages': {{'initial': A.$.parseJSON('{payload}')}}}};</script>
    <div id="altImages">
      <img src="https://m.media-amazon.com/images/I/main._SS40_.jpg">
      <img src="https://m.media-amazon.com/images/I/pt08._SS40_.jpg">
      <span class="textMoreImages">4+</span>
    </div>
    """

    page = AmazonPageParser(IN).parse(html, "https://www.amazon.in/dp/B0TESTIN01", "B0TESTIN01")
    gallery = [image for image in page.images if image.section == "gallery"]

    assert [image.variant for image in gallery] == variants
    assert [image.urls[0] for image in gallery] == [
        f"https://m.media-amazon.com/images/I/{variant.lower()}.jpg" for variant in variants
    ]


def test_aplus_brand_story_description_are_separated():
    p = parse_in()
    by_section = {}
    for i in p.images:
        by_section.setdefault(i.section, []).append(i)
    assert len(by_section["description"]) == 1
    assert len(by_section["brand_story"]) == 2  # img data-src + background image
    assert len(by_section["aplus"]) == 2  # aplus333 (deduped) + aplus444; grey pixel & data: skipped
    all_urls = " ".join(u for i in p.images for u in i.urls)
    assert "grey-pixel" not in all_urls and "sponsored999" not in all_urls and "/images/G/" not in all_urls
    assert any(i.alt == "Comparison chart" for i in by_section["aplus"])


def test_description_images_stay_separate_when_nested_in_aplus_container():
    html = """
    <h1 id="productTitle">Test product</h1>
    <div id="aplus_feature_div">
      <div id="productDescription_feature_div">
        <div id="productDescription">
          <img src="https://m.media-amazon.com/images/I/description.jpg">
        </div>
      </div>
      <div class="aplus-v2">
        <img src="https://m.media-amazon.com/images/I/aplus.jpg">
      </div>
    </div>
    """
    page = AmazonPageParser(IN).parse(html, "https://www.amazon.in/dp/B0TESTIN01", "B0TESTIN01")
    sections = {image.urls[0]: image.section for image in page.images}
    assert sections["https://m.media-amazon.com/images/I/description.jpg"] == "description"
    assert sections["https://m.media-amazon.com/images/I/aplus.jpg"] == "aplus"


def test_heading_labeled_description_module_inside_aplus_stays_separate():
    html = """
    <h1 id="productTitle">Test product</h1>
    <div id="aplus_feature_div">
      <div id="aplus">
        <h2>Product Description</h2>
        <img data-src="https://m.media-amazon.com/images/I/description-module.jpg">
      </div>
      <div class="aplus-v2">
        <img src="https://m.media-amazon.com/images/I/aplus-module.jpg">
      </div>
    </div>
    """
    page = AmazonPageParser(IN).parse(html, "https://www.amazon.in/dp/B0TESTIN01", "B0TESTIN01")
    sections = {image.urls[0]: image.section for image in page.images}
    assert sections["https://m.media-amazon.com/images/I/description-module.jpg"] == "description"
    assert sections["https://m.media-amazon.com/images/I/aplus-module.jpg"] == "aplus"


def test_videos():
    p = parse_in()
    urls = [v.url for v in p.videos]
    assert len(p.videos) == 3
    assert urls[0].endswith(".m3u8")
    assert p.videos[0].title == "Acme bottle in action"
    assert p.videos[0].duration_seconds == 65
    assert p.videos[0].width == 1920
    assert p.videos[1].duration_seconds == 42
    aplus_video = next(v for v in p.videos if v.url.endswith("aplusvideo.mp4"))
    assert aplus_video.section == "aplus"
    assert aplus_video.thumbnail_url.endswith("51aplusvidthumb.jpg")


def test_videos_ignore_unrelated_video_widgets_and_unstructured_urls():
    html = """
    <h1 id="productTitle">Test product</h1>
    <script>
      var data = {'videos': [{
        'title': 'Main gallery video',
        'url': 'https://m.media-amazon.com/images/S/vse-vms-transcoding-artifact-eu-west-1-prod/main/video.m3u8'
      }]};
      var preview = 'https://m.media-amazon.com/images/S/preview.mp4';
    </script>
    <div id="altImages">
      <li class="videoThumbnail">
        <span data-thumb-action='{"actionOnClick":"openVideoImmersiveView","type":"chromeful-video"}'></span>
      </li>
    </div>
    <div class="_multi-brand-video-desktop">
      <video src="https://m.media-amazon.com/images/S/recommended.mp4"></video>
    </div>
    """

    page = AmazonPageParser(IN).parse(html, "https://www.amazon.in/dp/B0TESTIN01", "B0TESTIN01")

    assert [(video.title, video.url) for video in page.videos] == [
        (
            "Main gallery video",
            "https://m.media-amazon.com/images/S/vse-vms-transcoding-artifact-eu-west-1-prod/main/video.m3u8",
        )
    ]


def test_legacy_layout_and_decimal_comma():
    p = AmazonPageParser(DE).parse(fixture_html("product_de_legacy.html"), "https://www.amazon.de/dp/B0TESTDE01")
    assert p.brand == "Acme"
    assert p.price_current == 24.99
    assert p.price_original == 1029.0
    gallery = [i for i in p.images if i.section == "gallery"]
    assert gallery[0].urls[0] == "https://m.media-amazon.com/images/I/51deMain.jpg"
    assert len(gallery) == 2  # transparent pixel skipped


def test_captcha_detected():
    with pytest.raises(PageBlocked) as e:
        detect_block(fixture_html("captcha.html"), "https://www.amazon.com/dp/B000000000", 200)
    assert e.value.code == "blocked_captcha"


def test_not_found_and_signin():
    with pytest.raises(PageBlocked) as e:
        detect_block(fixture_html("not_found.html"), "https://www.amazon.com/dp/B000000000", 404)
    assert e.value.code == "not_found"
    with pytest.raises(PageBlocked) as e:
        detect_block("<html></html>", "https://www.amazon.com/ap/signin?x", 200)
    assert e.value.code == "auth_required"


def test_empty_page_is_reported():
    with pytest.raises(PageBlocked) as e:
        AmazonPageParser(IN).parse("<html><body>hello</body></html>", "https://www.amazon.in/dp/X")
    assert e.value.code == "unrecognized_page"


@pytest.mark.parametrize("text,market,value", [
    ("₹1,299.00", IN, 1299.0), ("$24.99", None, 24.99), ("24,99 €", DE, 24.99), ("1.234,56 €", DE, 1234.56),
    ("AED 79.00", None, 79.0), ("$10.99 - $15.99", None, 10.99), (None, None, None), ("Currently unavailable", None, None),
])
def test_parse_money(text, market, value):
    assert parse_money(text, market) == value


def test_upgrade_image_url():
    assert upgrade_image_url("https://m.media-amazon.com/images/I/71abc+X-y._AC_SX679_.jpg")[0] == \
        "https://m.media-amazon.com/images/I/71abc+X-y.jpg"
    assert upgrade_image_url("https://m.media-amazon.com/images/I/71abc.jpg") == ["https://m.media-amazon.com/images/I/71abc.jpg"]
    assert upgrade_image_url("//m.media-amazon.com/images/I/71abc._SL1500_.png")[0] == "https://m.media-amazon.com/images/I/71abc.png"
