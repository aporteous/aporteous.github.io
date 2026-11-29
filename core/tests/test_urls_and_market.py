import pytest
from ava_core.schemas.entities import BrandCreate, Market
from ava_core.urls import name_from_host, normalise_url, site_host, slugify
from pydantic import ValidationError


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "HTTPS://WWW.Example.com:443/a/b/?utm_source=x&id=2#top",
            "https://www.example.com/a/b?id=2",
        ),
        ("http://example.com", "http://example.com/"),
        ("http://example.com:8080//x//", "http://example.com:8080/x"),
        ("mailto:a@b.c", None),
        ("javascript:void(0)", None),
    ],
)
def test_normalise_url(raw: str, expected: str | None) -> None:
    assert normalise_url(raw) == expected


def test_normalise_relative() -> None:
    assert normalise_url("../c?gclid=1", "https://x.com/a/b/") == "https://x.com/a/c"


def test_identity_helpers() -> None:
    assert site_host("https://www.shop.Acme.co.uk:8443/x") == "shop.acme.co.uk"
    assert name_from_host("shop.northwind-coffee.co.uk") == "Northwind Coffee"
    assert slugify("www.Northwind Coffee!") == "www-northwind-coffee"


def test_market_normalisation_and_validation() -> None:
    m = Market(country="gb", language="EN-gb")
    assert (m.country, m.language) == ("GB", "en-GB")
    assert Market(language="zh-Hant-TW").language == "zh-Hant-TW"
    assert m.accept_language == "en-GB,en;q=0.9,*;q=0.5"
    for bad in ({"country": "GBR"}, {"language": "english!"}):
        with pytest.raises(ValidationError):
            Market(**bad)


def test_brand_create_defaults() -> None:
    body = BrandCreate.model_validate({"root_url": "https://example.com"})
    assert body.max_pages == 150 and body.ingest and body.name is None
