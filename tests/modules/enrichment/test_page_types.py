"""The page-type rules: what an address and a title settle, and what they do not."""

from __future__ import annotations

import pytest

from src.modules.enrichment.page_types import PAGE_TYPE_LABELS, PageType, classify_page

T = PageType


@pytest.mark.parametrize(
    ("url", "title", "expected"),
    [
        # Google's own surfaces are not pages somebody wrote.
        ("https://www.google.com/maps/place/Acme+Copiers/@40.7,-74.0,17z", "Acme Copiers", T.MAP),
        ("https://www.google.com/searchviewer?lsig=abc&q=acme", "Acme", T.MAP),
        ("https://maps.google.com/?cid=123", "", T.MAP),
        ("https://www.google.com/search?ibp=oshop&q=copier&prds=pid:1", "Copier X", T.SHOPPING),
        ("https://www.google.com/shopping/product/123", "", T.SHOPPING),
        ("https://www.google.com/search?q=lease+quotes&udm=50", "lease quotes", T.OTHER),
        ("https://scholar.google.com/scholar?q=lc-ms", "", T.ACADEMIC),
        ("https://patents.google.com/patent/US123", "", T.ACADEMIC),
        ("https://support.google.com/maps/answer/123", "", T.SUPPORT),
        ("https://sites.google.com/view/acme/pricing", "", T.PRODUCT),
        # Sites whose identity settles it.
        ("https://www.youtube.com/watch?v=abc", "Anything", T.VIDEO),
        ("https://m.youtube.com/watch?v=abc", "", T.VIDEO),
        ("youtu.be/abc", "", T.VIDEO),
        (
            "https://www.reddit.com/r/labrats/comments/1/best_lcms/",
            "Best LC-MS? : r/labrats",
            T.FORUM,
        ),
        ("https://x.com/someone/status/1", "", T.FORUM),
        ("https://www.linkedin.com/pulse/10-companies-to-watch-abc", "10 Companies", T.FORUM),
        ("https://www.researchgate.net/post/Which_system_is_best", "", T.FORUM),
        ("https://www.researchgate.net/publication/123_A_method", "", T.ACADEMIC),
        ("https://en.wikipedia.org/wiki/Mass_spectrometry", "", T.REFERENCE),
        ("https://pubmed.ncbi.nlm.nih.gov/12345/", "", T.ACADEMIC),
        ("https://pubs.acs.org/doi/10.1021/ac000", "", T.ACADEMIC),
        ("https://www.mit.edu/research/", "", T.ACADEMIC),
        ("https://www.service.gov.uk/guidance/x", "", T.ACADEMIC),
        ("https://www.u-tokyo.ac.jp/en/x.html", "", T.ACADEMIC),
        ("https://journal.example.org/index.php/j/article/view/11", "", T.ACADEMIC),
        ("https://example.org/doi/full/10.1/x", "", T.ACADEMIC),
        ("https://www.g2.com/categories/procurement", "Best Procurement Software", T.REVIEW),
        ("https://www.yelp.com/biz/acme-new-york", "", T.REVIEW),
        ("https://www.mapquest.com/us/new-york/acme-1", "", T.MAP),
        ("https://www.amazon.com/dp/B000123", "", T.SHOPPING),
        # The file format.
        ("https://brand.com/content/dam/brochure.PDF", "Brochure", T.DOCUMENT),
        ("https://brand.com/download?file=spec.pdf", "", T.DOCUMENT),
        ("https://brand.com/library/item/12", "[PDF] A long report", T.DOCUMENT),
        ("https://brand.com/files/deck.pptx", "", T.DOCUMENT),
        # The front page, in each of its spellings.
        ("brand.com", "", T.HOMEPAGE),
        ("https://www.brand.com/", "Best copier leasing services in NYC", T.HOMEPAGE),
        ("https://brand.com/en-us/", "", T.HOMEPAGE),
        ("https://brand.com/us/en/home.html", "", T.HOMEPAGE),
        ("https://brand.com/index.html", "", T.HOMEPAGE),
        # What the wording says.
        ("https://mag.example.com/a/b", "10 Best LC-MS Systems in 2026", T.LISTICLE),
        ("https://example.com/best-copier-leasing-companies", "", T.LISTICLE),
        ("https://example.com/qtof-vs-triple-quad", "", T.LISTICLE),
        ("https://example.com/x", "Top 10 Public Mass Spectrometry Companies", T.LISTICLE),
        ("https://example.com/x", "Alternatives to Acme for small teams", T.LISTICLE),
        (
            "https://www.forbes.com/advisor/business/software/best-crm/",
            "Best CRM Software",
            T.LISTICLE,
        ),
        ("https://brand.com/about-us/press-releases/2017/a-launch", "A launch", T.NEWS),
        ("https://www.prnewswire.com/news-releases/acme-launches-1.html", "", T.NEWS),
        ("https://investor.brand.com/news-and-events/news/2023/Acme-Announces", "", T.NEWS),
        ("https://brand.com/blog/what-is-microflow", "", T.BLOG),
        ("https://blog.brand.com/a-post", "", T.BLOG),
        ("https://example.com/2022/03/16/back-to-basics", "", T.BLOG),
        ("https://community.brand.com/2022/03/16/back-to-basics", "", T.BLOG),
        ("https://business.brand.com/simply-smarter-blog/a-simple-guide", "", T.BLOG),
        ("https://brand.com/microflow", "What is microflow LC?", T.BLOG),
        ("https://medium.com/@someone/a-post-1", "", T.BLOG),
        ("https://community.brand.com/t/a-question/123", "", T.FORUM),
        ("https://brand.com/forum/viewtopic.php?t=1", "", T.FORUM),
        ("https://brand.com/videos/an-introduction", "", T.VIDEO),
        ("https://brand.com/support/plans", "", T.SUPPORT),
        ("https://docs.brand.com/api/start", "", T.SUPPORT),
        ("https://brand.com/faq", "", T.SUPPORT),
        ("https://brand.com/products/mass-spectrometers", "", T.PRODUCT),
        ("https://brand.com/Products/Mass-Spectrometers", "", T.PRODUCT),
        ("https://brand.com/print-services/equipment-and-leasing", "", T.PRODUCT),
        ("https://brand.com/copier-leasing/new-york-ny", "", T.PRODUCT),
        ("https://shop.brand.com/toner-black", "", T.PRODUCT),
        ("https://brand.com/%70roducts/x", "", T.PRODUCT),
    ],
)
def test_a_page_is_filed_by_its_address_and_title(url: str, title: str, expected: PageType) -> None:
    assert classify_page(url, title) is expected


@pytest.mark.parametrize(
    ("url", "title"),
    [
        ("https://brand.com/printers", "Lease our printers in Manhattan"),
        ("https://brand.com/copier-leasing-near-you-atlanta-edition", "Copier leasing near you"),
        ("https://brand.com/lc-ms", "LC-MS training courses"),
        ("https://brand.com/?p=123", ""),
        ("https://brand.com/x", "Best practices for method validation"),
        ("https://brand.com/x", "A review of the use of tandem mass spectrometry"),
        ("", ""),
        ("   ", ""),
        ("not a url", ""),
        ("localhost/blog/x", ""),
        ("http://192.168.1.10/products/x", ""),
        ("http://[::1]/blog/x", ""),
        ("http://[::1/blog", ""),
        ("mailto:someone@brand.com", ""),
        ("javascript:void(0)", ""),
        ("tel:+15550100", ""),
    ],
)
def test_what_the_rules_cannot_settle_is_left_unfiled(url: str, title: str) -> None:
    assert classify_page(url, title) is None


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        # `latex.com` does not end with `x.com`, nor `notreddit.com` with `reddit.com`.
        ("https://latex.com/products/a", T.PRODUCT),
        ("https://notreddit.com/", T.HOMEPAGE),
        ("https://myyoutube.com/blog/a", T.BLOG),
        # ...and a subdomain of a listed site is that site.
        ("https://old.reddit.com/r/x/comments/1/a", T.FORUM),
        ("https://uk.trustpilot.com/review/brand.com", T.REVIEW),
        # `education.com` is not a university, `gov.example.com` is not a government.
        ("https://education.com/", T.HOMEPAGE),
        ("https://gov.example.com/", T.HOMEPAGE),
    ],
)
def test_a_host_is_matched_on_a_label_boundary(url: str, expected: PageType) -> None:
    assert classify_page(url) is expected


def test_the_site_outranks_the_wording_and_the_format() -> None:
    # A "best of" page on a review site is a listing to claim, not an article to pitch.
    assert classify_page("https://www.capterra.com/x/", "Best CRM Software 2026") is T.REVIEW
    # A PDF on a public body's site is that body's publication.
    assert classify_page("https://www.fda.gov/media/1/download.pdf") is T.ACADEMIC
    # A video host is a video whatever the title promises.
    assert classify_page("https://vimeo.com/123", "Top 10 tips, compared") is T.VIDEO


def test_a_scheme_a_www_and_a_trailing_slash_change_nothing() -> None:
    spellings = [
        "https://www.brand.com/products/x/",
        "http://brand.com/products/x",
        "brand.com/products/x",
        "//brand.com/products/x",
        "HTTPS://WWW.BRAND.COM/products/x",
        "https://brand.com./products/x",
        "https://brand.com:443/products/x#specs",
    ]
    assert {classify_page(s) for s in spellings} == {T.PRODUCT}


def test_a_locale_is_a_language_or_a_country_and_nothing_else() -> None:
    assert classify_page("https://brand.com/fr/") is T.HOMEPAGE
    assert classify_page("https://brand.com/pt_br/") is T.HOMEPAGE
    assert classify_page("https://brand.com/us/en/products/x") is T.PRODUCT
    # Two letters, a hyphen and two letters is not always a locale.
    assert classify_page("https://brand.com/lc-ms") is None
    assert classify_page("https://brand.com/qa-qc") is None


def test_every_type_has_a_label_and_no_two_share_one() -> None:
    assert set(PAGE_TYPE_LABELS) == set(PageType)
    assert len(set(PAGE_TYPE_LABELS.values())) == len(PageType)
