import pytest

from app.extraction.marketplaces import UrlError, parse_product_url


@pytest.mark.parametrize("url,code,asin", [
    ("https://www.amazon.in/Acme-Bottle/dp/B0TESTIN01/ref=sr_1_1?keywords=x", "IN", "B0TESTIN01"),
    ("https://amazon.com/dp/b07xyz1234", "US", "B07XYZ1234"),
    ("www.amazon.co.uk/gp/product/B012345678?th=1", "UK", "B012345678"),
    ("https://www.amazon.de/-/en/Thermos/dp/B0TESTDE01", "DE", "B0TESTDE01"),
    ("https://www.amazon.ae/gp/aw/d/B0AEAEAE01", "AE", "B0AEAEAE01"),
    ("https://m.amazon.co.jp/dp/4088725093", "JP", "4088725093"),
    ("https://www.amazon.com.au/x/dp/B0AUAUAU01/", "AU", "B0AUAUAU01"),
])
def test_valid_urls(url, code, asin):
    p = parse_product_url(url)
    assert p.marketplace.code == code
    assert p.asin == asin
    assert p.canonical_url == f"https://{p.marketplace.host}/dp/{asin}"


@pytest.mark.parametrize("url,code", [
    ("https://evil.com/dp/B0TESTIN01", "not_amazon"),
    ("https://amazon.in.evil.com/dp/B0TESTIN01", "not_amazon"),
    ("https://127.0.0.1/dp/B0TESTIN01", "not_amazon"),
    ("https://user:pass@www.amazon.in/dp/B0TESTIN01", "credentials"),
    ("https://www.amazon.in:8080/dp/B0TESTIN01", "bad_port"),
    ("ftp://www.amazon.in/dp/B0TESTIN01", "bad_scheme"),
    ("https://www.amazon.in/s?k=bottle", "no_asin"),
    ("https://amzn.to/3abc", "short_link"),
    ("", "empty"),
])
def test_invalid_urls(url, code):
    with pytest.raises(UrlError) as e:
        parse_product_url(url)
    assert e.value.code == code
