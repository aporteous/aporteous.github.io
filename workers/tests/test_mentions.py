from ava_workers.mentions import Entity, cited, domain_matches, mentions, normalise_domain, rank_of

ACME = Entity(key="brand", names=("Acme", "Acme Corp"), domain="acme.com")


def test_normalise_domain() -> None:
    assert normalise_domain("https://www.Acme.com/path?q=1") == "acme.com"
    assert normalise_domain("acme.com/x") == "acme.com"


def test_domain_matches_subdomains_not_lookalikes() -> None:
    assert domain_matches("https://shop.acme.com/x", "acme.com")
    assert not domain_matches("https://notacme.com", "acme.com")
    assert not domain_matches("https://acme.com.evil.io", "acme.com")


def test_mentions_word_boundaries() -> None:
    assert mentions("I'd pick Acme for this.", ACME)
    assert mentions("see acme.com", ACME)
    assert not mentions("Acmeology is different", ACME)


def test_rank_and_citations() -> None:
    options = [("Other", "other.com"), ("ACME Corp", None), ("Third", None)]
    assert rank_of(options, ACME) == 2
    assert rank_of([("x", "shop.acme.com")], ACME) == 1
    assert rank_of([("x", None)], ACME) is None
    assert cited(["https://a.io", "https://www.acme.com/p"], ACME)
