"""Unit tests for the ingestion worker's pure functions (no network, DB or browser)."""

import gzip

import pytest
from ava_core.funnel import PageType
from ava_core.schemas.llm_outputs import CitedFact, CompetitorSuggestion, PropositionProfileData
from ava_workers.ingestion import urls as pu
from ava_workers.ingestion.chunking import chunk_sections
from ava_workers.ingestion.citations import completeness, validate_citations
from ava_workers.ingestion.evidence import EvidenceItem, pack
from ava_workers.ingestion.html import Section, parse_html
from ava_workers.ingestion.jsdiff import compare
from ava_workers.ingestion.jsonld import extract_entities, summarise
from ava_workers.ingestion.pipeline import filter_suggestions, flatten
from ava_workers.ingestion.robots import RobotsPolicy
from ava_workers.ingestion.sitemaps import parse_sitemap

GB = pu.Market(country="GB", language="en-GB")


@pytest.mark.parametrize(
    ("url", "anchor", "expected"),
    [
        ("https://x.com/", "", PageType.HOME),
        ("https://x.com/en-gb/", "", PageType.HOME),
        ("https://x.com/pricing", "", PageType.PRICING),
        ("https://x.com/pages/shipping-info", "", PageType.DELIVERY),
        ("https://x.com/help/returns-policy", "", PageType.RETURNS),
        ("https://x.com/pages/our-story", "", PageType.ABOUT),
        ("https://x.com/faq", "", PageType.FAQ),
        ("https://x.com/store-locator", "", PageType.STORE_LOCATOR),
        ("https://x.com/rewards", "", PageType.LOYALTY),
        ("https://x.com/products/blue-mug", "", PageType.PRODUCT),
        ("https://x.com/collections/mugs", "", PageType.CATEGORY),
        ("https://x.com/blog/post", "", PageType.BLOG),
        ("https://x.com/de/versand", "", PageType.DELIVERY),
        ("https://x.com/info/123", "Delivery & returns", PageType.DELIVERY),  # anchor text
        ("https://x.com/info/456", "", PageType.OTHER),
    ],
)
def test_classify(url: str, anchor: str, expected: PageType) -> None:
    assert pu.classify(url, anchor) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://x.com/cart",
        "https://x.com/account/orders",
        "https://x.com/login",
        "https://x.com/search?q=mug",
        "https://x.com/shop?page=3",
        "https://x.com/file.pdf",
    ],
)
def test_should_skip(url: str) -> None:
    assert pu.should_skip(url)


def test_priority_order_and_locale_affinity() -> None:
    def p(path: str) -> int:
        url = f"https://x.com{path}"
        return pu.priority(pu.classify(url), url, GB, 1)

    assert p("/en-gb/delivery") > p("/delivery") > p("/fr-fr/livraison")
    assert p("/pricing") > p("/products/a") > p("/blog/x")
    assert pu.locale_affinity("https://x.com/de/", GB) < 0
    assert pu.locale_affinity("https://x.com/uk/x", pu.Market(country="UK")) > 0
    assert pu.locale_affinity("https://x.com/en/x", None) == 0


def test_robots_policy() -> None:
    policy = RobotsPolicy(
        "User-agent: *\nDisallow: /private/\nAllow: /private/ok\nDisallow: /*?sort=\n"
        "Crawl-delay: 2\n\nUser-agent: GPTBot\nDisallow: /\n\nSitemap: https://x.com/s.xml\n",
        "AgentVisibilityAnalyser",
    )
    assert policy.allowed("https://x.com/a")
    assert not policy.allowed("https://x.com/private/a")
    assert policy.allowed("https://x.com/private/ok")
    assert not policy.allowed("https://x.com/shop?sort=price")
    assert policy.crawl_delay() == 2
    assert policy.sitemaps == ["https://x.com/s.xml"]
    agents = policy.ai_agents_allowed("https://x.com/")
    assert agents["GPTBot"] is False and agents["ClaudeBot"] is True
    assert RobotsPolicy(None, "x").allowed("https://x.com/anything")


HTML = """<!doctype html><html lang="en-GB"><head>
<title> Acme  Mugs </title>
<meta name="description" content="Mugs for everyone">
<meta property="og:title" content="Acme">
<link rel="canonical" href="/mugs/">
<link rel="alternate" hreflang="fr-fr" href="https://acme.test/fr/">
<link rel="alternate" type="application/rss+xml" href="/feed.xml">
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[
  {"@type":"Organization","name":"Acme"},
  {"@type":"http://schema.org/Product","name":"Blue mug",
   "offers":{"@type":"Offer","price":"8.00","priceCurrency":"GBP"},
   "aggregateRating":{"@type":"AggregateRating","ratingValue":"4.5","reviewCount":"10"}}]}</script>
<script type="application/ld+json">{not json}</script>
<script>var hidden = "not visible text";</script>
</head><body><nav><a href="/cart">Basket</a><a href="/mugs/blue#reviews">Blue mug</a></nav>
<main><h1>Acme Mugs</h1><p>Handmade mugs from £8.00.</p>
<h2>Delivery</h2><p>Free delivery over £30.</p><a href="/products.json">feed</a></main>
<footer>© Acme</footer></body></html>"""


def test_parse_html() -> None:
    parsed = parse_html(HTML, "https://acme.test/mugs/")
    assert parsed.title == "Acme Mugs"
    assert parsed.lang == "en-GB"
    assert parsed.meta["description"] == "Mugs for everyone" and parsed.meta["og:title"] == "Acme"
    assert parsed.canonical == "https://acme.test/mugs"
    assert parsed.hreflang == [{"lang": "fr-fr", "href": "https://acme.test/fr"}]
    assert {f.kind for f in parsed.feeds} == {"rss", "product_feed"}
    assert parsed.h1 == ["Acme Mugs"]
    assert "not visible text" not in parsed.text
    assert "https://acme.test/mugs/blue" in [link.url for link in parsed.links]
    assert parsed.prices == ["£8.00", "£30"]
    assert parsed.schema_types == {"Organization", "Product", "Offer", "AggregateRating"}
    assert any(b.get("_invalid") for b in parsed.jsonld_blocks if isinstance(b, dict))
    assert [s.heading for s in parsed.sections] == ["Acme Mugs", "Delivery"]
    assert parsed.sections[1].text.startswith("Free delivery over £30.")


def test_jsonld_buckets_and_summary() -> None:
    entities = extract_entities(
        [
            {"@type": ["CafeOrCoffeeShop"], "name": "Shop", "address": {"addressLocality": "York"}},
            {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": "Fresh?"}]},
            {
                "@type": "Product",
                "name": "Mug",
                "offers": [{"@type": "AggregateOffer", "lowPrice": "5"}],
            },
        ]
    )
    assert set(entities) == {"LocalBusiness", "FAQPage", "Product", "Offer"}
    digest = summarise(entities)
    assert "LocalBusiness: Shop York" in digest and "price 5" in digest and "Fresh?" in digest


def test_js_dependence() -> None:
    raw = parse_html(
        "<html><head><title>Bikes</title></head><body><div id=app></div></body></html>",
        "https://b.test/",
    )
    rendered = parse_html(
        "<html><head><title>Bikes</title><script type='application/ld+json'>"
        '{"@type":"Product","name":"E1"}</script></head><body><h1>E-bikes</h1><p>'
        + "word " * 150
        + "£1,899</p></body></html>",
        "https://b.test/",
    )
    diff = compare(raw, rendered)
    assert diff.js_dependent is True
    assert {"main_text", "h1", "price", "jsonld:Product"} <= set(diff.signals)
    assert compare(rendered, rendered).js_dependent is False
    assert compare(raw, None).js_dependent is None


def test_sitemaps() -> None:
    ns = b'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
    urlset = (
        b"<?xml version='1.0'?><urlset "
        + ns
        + b"><url><loc> https://a.test/x </loc></url></urlset>"
    )
    assert parse_sitemap(urlset).urls == ["https://a.test/x"]
    assert parse_sitemap(gzip.compress(urlset)).urls == ["https://a.test/x"]
    index = b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://a.test/s1.xml</loc></sitemap></sitemapindex>'
    assert parse_sitemap(index).sitemaps == ["https://a.test/s1.xml"]
    assert parse_sitemap(b"https://a.test/1\nhttps://a.test/2\n").urls == [
        "https://a.test/1",
        "https://a.test/2",
    ]
    assert parse_sitemap(b"").kind == "invalid"
    xxe = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><urlset><url><loc>&e;</loc></url></urlset>'
    assert all("root:" not in u for u in parse_sitemap(xxe).urls)


def test_chunking() -> None:
    sections = [
        Section(heading="A", text="alpha " * 50),
        Section(heading="B", text="beta " * 50),
        Section(heading="Long", text="gamma " * 900),
    ]
    chunks = chunk_sections(sections, target_tokens=200, max_tokens=300, overlap_tokens=30)
    assert chunks[0].heading == "A" and "B" in chunks[0].text  # small sections packed together
    long_chunks = [c for c in chunks if c.heading == "Long"]
    assert len(long_chunks) >= 3 and all(c.token_estimate <= 300 for c in long_chunks)
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert chunk_sections([], target_tokens=10, max_tokens=20, overlap_tokens=2) == []


def test_evidence_pack_budget_and_dedupe() -> None:
    a = EvidenceItem(url="https://a/1", page_type="home", text="x" * 100)
    b = EvidenceItem(url="https://a/2", page_type="faq", text="y" * 5000)
    c = EvidenceItem(url="https://a/3", page_type="faq", text="z" * 50)
    packed = pack([a, a, b, c], budget=400)
    assert [i.url for i in packed] == ["https://a/1", "https://a/3"]  # b too big, a de-duplicated
    assert len(pack([b], budget=10_000)[0].text) == 3000  # per-item truncation


def test_validate_citations() -> None:
    profile = PropositionProfileData(
        summary=CitedFact(value="s", source_urls=["https://a.test/"], quote="Fresh  COFFEE daily"),
        category=CitedFact(value="c", source_urls=["https://elsewhere.test/"]),
        delivery=[
            CitedFact(
                value="free over £25",
                source_urls=["https://a.test/delivery/", "https://x.test/"],
                quote="Free UK delivery on orders over £25",
            ),
            CitedFact(value="made up", source_urls=["https://nope.test/"]),
        ],
        returns=[
            CitedFact(value="30 days", source_urls=["https://a.test/returns"], quote="sixty days")
        ],
    )
    texts = {
        "https://a.test/": "We roast fresh coffee daily in Leeds.",
        "https://a.test/delivery": "Free UK delivery on orders over £25.",
        "https://a.test/returns": "30-day returns.",
    }
    clean, report = validate_citations(profile, texts)
    assert clean.category is None and clean.summary is not None
    assert [f.value for f in clean.delivery] == ["free over £25"]
    assert clean.delivery[0].source_urls == ["https://a.test/delivery"]  # normalised to stored URL
    assert report.facts_total == 5 and report.facts_kept == 3
    problems = {(i.field, i.problem) for i in report.issues}
    assert ("category", "no_valid_source") in problems
    assert ("delivery", "unknown_url") in problems
    assert ("returns", "quote_not_found") in problems
    assert ("summary", "quote_not_found") not in problems  # case/whitespace-insensitive
    assert 0 < completeness(clean) < 1
    assert flatten(clean)["summary"] == "s"


def test_filter_suggestions() -> None:
    def s(name: str, domain: str | None = None) -> CompetitorSuggestion:
        return CompetitorSuggestion(name=name, domain=domain, rationale="r", confidence=0.5)

    kept = filter_suggestions(
        [
            s("Acme"),
            s("Rival", "rival.com"),
            s("RIVAL"),
            s("Other", "https://www.rival.com"),
            s("Old Foe"),
            s("New", "new.com"),
            s("Acme Shop", "acme.com"),
        ],
        brand_names=["Acme"],
        brand_domain="acme.com",
        existing_names={"oldfoe"},
        existing_domains=set(),
    )
    assert [k.name for k in kept] == ["Rival", "New"]
