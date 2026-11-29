# Fixture sites

Two small websites, saved locally, used by the ingestion tests. `fixture_server.py` serves them
over HTTP on 127.0.0.1. When it serves them it:

- replaces `__BASE__` in text responses with the server's base URL, so canonical links,
  sitemaps and robots.txt contain absolute URLs;
- serves `<file>.gz` by gzipping `<file>` when only the uncompressed version exists;
- records every request path, so tests can check that disallowed URLs were never fetched.

| Site | What it exercises |
|---|---|
| `northwind/` (coffee shop) | A well-built static site. Every priority page type is present; JSON-LD covers Organization (in `@graph`), Product + Offer + AggregateRating, FAQPage and LocalBusiness subtypes. Also: an RSS feed link, a `/products.json` feed, `llms.txt`, a sitemap with a page that is only in the sitemap (`/pages/wholesale/`), robots.txt disallowing `/private/` and `/account/` and blocking GPTBot, plus cart and login links that must be skipped. |
| `brightside/` (e-bikes) | A JS-rendered single-page app. Its h1, text, prices, nav links and Product JSON-LD only appear after `static/app.js` runs. It also has server-rendered delivery and returns pages, `en-gb` and `fr-fr` locale folders with hreflang, and a sitemap index pointing to a gzipped sitemap. There is no `llms.txt` and no meta descriptions on the SPA pages. |
