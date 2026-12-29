"""What kind of page a citation points at, read from its address and title (ADR 0037).

A cited source has been filed by site until now: the client's, a rival's, a
forum, a publisher. That says who owns the page and nothing about what the page
is, and "publisher" held 85 to 95 percent of every project's citations. The
question a content team asks is the other one: are the engines citing product
pages, comparison articles, PDFs, papers or business listings, and is that mix
different for the client than for the rivals.

`classify_page` answers from the two things every stored citation already has,
its address and (for about 99 percent of them) its title. It is a pure function
with no model and no network, so it costs nothing, it runs every time a report
is built, and a rule that is improved here re-files every stored citation at
once. It returns `None` when the address and title do not settle the question.
That is deliberate: a page the rules cannot place is reported as unclassified
and left for the paid reader (`page_type_judge`), never guessed into a bucket.

The order of the rules is the design:

1. **Google's own surfaces.** A link to Maps, a place card or a Shopping panel
   is not a web page somebody wrote.
2. **Who publishes the site**, when that settles the type on its own: a video
   host, a forum, a journal, a review site, an encyclopedia, a marketplace.
3. **The file format.** A PDF is a document whatever it is about.
4. **The front page.** Decided before any title is read, because a company's
   front page is titled like an advertisement ("Best copier leasing services").
5. **What the address and title say the page is**: a comparison, a press
   release, an article, a help page, a product page.

A site's identity outranks a page's wording, so "The 10 best LC-MS systems" on
a review site is a review-site page and on a magazine is a listicle. That is
the distinction an outreach plan needs: one is a listing to claim, the other an
article to be included in.

Hosts are matched on a label boundary. `sciex.com` does not end with `x.com`.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Final
from urllib.parse import unquote, urlsplit

__all__ = ["PAGE_TYPE_LABELS", "PageType", "classify_page"]


class PageType(StrEnum):
    """The kinds of page a citation can point at."""

    LISTICLE = "listicle"
    REVIEW = "review_directory"
    PRODUCT = "product_service"
    BLOG = "blog_article"
    ACADEMIC = "academic_government"
    FORUM = "forum_social"
    VIDEO = "video"
    DOCUMENT = "document"
    NEWS = "news"
    SUPPORT = "support"
    REFERENCE = "reference"
    MAP = "map_listing"
    SHOPPING = "shopping_listing"
    HOMEPAGE = "homepage"
    OTHER = "other"


PAGE_TYPE_LABELS: Final[dict[PageType, str]] = {
    PageType.LISTICLE: "Listicle / comparison",
    PageType.REVIEW: "Review site / directory",
    PageType.PRODUCT: "Product / service page",
    PageType.BLOG: "Blog / article",
    PageType.ACADEMIC: "Academic / government",
    PageType.FORUM: "Forum / social",
    PageType.VIDEO: "Video",
    PageType.DOCUMENT: "Document (PDF)",
    PageType.NEWS: "News / press",
    PageType.SUPPORT: "Support / documentation",
    PageType.REFERENCE: "Reference / encyclopedia",
    PageType.MAP: "Map / business listing",
    PageType.SHOPPING: "Shopping listing",
    PageType.HOMEPAGE: "Homepage",
    PageType.OTHER: "Other",
}

# -- sites whose identity settles the type ----------------------------------------

_VIDEO: Final = frozenset(
    {
        "youtube.com",
        "youtu.be",
        "vimeo.com",
        "tiktok.com",
        "dailymotion.com",
        "wistia.com",
        "loom.com",
        "twitch.tv",
    }
)
_FORUM: Final = frozenset(
    {
        "reddit.com",
        "quora.com",
        "stackexchange.com",
        "stackoverflow.com",
        "superuser.com",
        "serverfault.com",
        "askubuntu.com",
        "linkedin.com",
        "facebook.com",
        "x.com",
        "twitter.com",
        "instagram.com",
        "threads.net",
        "pinterest.com",
        "tumblr.com",
        "discord.com",
        "nextdoor.com",
        "chromforum.org",
        "news.ycombinator.com",
        "spiceworks.com",
    }
)
_ACADEMIC: Final = frozenset(
    {
        "sciencedirect.com",
        "springer.com",
        "springeropen.com",
        "nature.com",
        "wiley.com",
        "acs.org",
        "tandfonline.com",
        "mdpi.com",
        "frontiersin.org",
        "plos.org",
        "oup.com",
        "biomedcentral.com",
        "cell.com",
        "sagepub.com",
        "elsevier.com",
        "jstor.org",
        "arxiv.org",
        "biorxiv.org",
        "medrxiv.org",
        "ieee.org",
        "rsc.org",
        "science.org",
        "pnas.org",
        "bmj.com",
        "thelancet.com",
        "nejm.org",
        "jamanetwork.com",
        "karger.com",
        "liebertpub.com",
        "iop.org",
        "aip.org",
        "annualreviews.org",
        "cambridge.org",
        "europepmc.org",
        "semanticscholar.org",
        "doi.org",
        "ssrn.com",
        "hindawi.com",
        "asm.org",
        "aacrjournals.org",
        "ahajournals.org",
        "physiology.org",
        "jbc.org",
        "mcponline.org",
        "who.int",
        "europa.eu",
        "un.org",
        "oecd.org",
        "worldbank.org",
        "iso.org",
        "nist.gov",
    }
)
_ACADEMIC_SUFFIXES: Final = (".gov", ".edu", ".mil")
_ACADEMIC_LABELS: Final = frozenset({"gov", "edu", "ac", "gouv", "gob", "govt"})
"""Second-level labels of a country's public bodies: `nhs.gov.uk`, `u-tokyo.ac.jp`."""
_REVIEW: Final = frozenset(
    {
        "g2.com",
        "capterra.com",
        "trustpilot.com",
        "yelp.com",
        "clutch.co",
        "bbb.org",
        "trustradius.com",
        "gartner.com",
        "softwareadvice.com",
        "getapp.com",
        "sourceforge.net",
        "producthunt.com",
        "sitejabber.com",
        "glassdoor.com",
        "crunchbase.com",
        "zoominfo.com",
        "dnb.com",
        "manta.com",
        "yellowpages.com",
        "superpages.com",
        "chamberofcommerce.com",
        "foursquare.com",
        "tripadvisor.com",
        "angi.com",
        "thumbtack.com",
        "houzz.com",
        "expertise.com",
        "upcity.com",
        "goodfirms.co",
        "designrush.com",
        "sortlist.com",
        "birdeye.com",
        "cylex.us.com",
        "opencorporates.com",
        "bizapedia.com",
        "thomasnet.com",
        "selectscience.net",
        "labx.com",
        "biocompare.com",
        "labcompare.com",
        "americanlaboratorytrading.com",
        "peerspot.com",
        "consumeraffairs.com",
    }
)
_REFERENCE: Final = frozenset(
    {
        "wikipedia.org",
        "britannica.com",
        "wiktionary.org",
        "merriam-webster.com",
        "dictionary.com",
        "investopedia.com",
        "wikihow.com",
        "fandom.com",
    }
)
_MAPS: Final = frozenset({"mapquest.com", "waze.com", "maps.apple.com", "openstreetmap.org"})
_MARKETPLACE: Final = frozenset(
    {
        "amazon.com",
        "ebay.com",
        "walmart.com",
        "etsy.com",
        "alibaba.com",
        "aliexpress.com",
        "bestbuy.com",
        "target.com",
        "newegg.com",
        "staples.com",
        "officedepot.com",
        "bhphotovideo.com",
        "costco.com",
        "homedepot.com",
    }
)
_NEWS: Final = frozenset(
    {
        "prnewswire.com",
        "businesswire.com",
        "globenewswire.com",
        "einpresswire.com",
        "accesswire.com",
        "newswire.com",
        "prweb.com",
        "reuters.com",
        "apnews.com",
        "bloomberg.com",
        "nytimes.com",
        "wsj.com",
        "ft.com",
        "cnbc.com",
        "cnn.com",
        "bbc.com",
        "bbc.co.uk",
        "theguardian.com",
        "washingtonpost.com",
        "usatoday.com",
        "forbes.com",
        "businessinsider.com",
        "techcrunch.com",
        "theverge.com",
        "wired.com",
        "yahoo.com",
        "marketwatch.com",
        "genengnews.com",
        "fiercebiotech.com",
        "statnews.com",
    }
)
_BLOG_HOSTS: Final = frozenset(
    {"medium.com", "substack.com", "wordpress.com", "blogspot.com", "hashnode.dev", "dev.to"}
)
_GOOGLE: Final = frozenset({"google.com"})

# -- what the address and the title say -------------------------------------------

_NOT_A_PAGE: Final = re.compile(
    r"^(mailto|tel|sms|javascript|data|file|blob|about):", re.IGNORECASE
)
_ADDRESS: Final = re.compile(r"[0-9.]+")
_FILE: Final = re.compile(r"\.(pdf|docx?|pptx?|xlsx?|csv|epub)$")
_LANGUAGES: Final = frozenset(
    {
        "en",
        "de",
        "fr",
        "es",
        "it",
        "pt",
        "ja",
        "zh",
        "ko",
        "nl",
        "sv",
        "da",
        "no",
        "fi",
        "pl",
        "tr",
        "ru",
        "cs",
        "hu",
        "el",
        "he",
        "ar",
        "th",
        "vi",
        "id",
        "hi",
    }
)
_COUNTRIES: Final = frozenset(
    {
        "us",
        "uk",
        "gb",
        "ca",
        "au",
        "nz",
        "ie",
        "in",
        "sg",
        "hk",
        "jp",
        "cn",
        "kr",
        "tw",
        "de",
        "fr",
        "es",
        "it",
        "pt",
        "br",
        "mx",
        "ar",
        "nl",
        "be",
        "ch",
        "at",
        "se",
        "dk",
        "no",
        "fi",
        "pl",
        "tr",
        "ru",
        "cz",
        "hu",
        "gr",
        "il",
        "ae",
        "sa",
        "za",
        "th",
        "vn",
        "id",
        "my",
        "ph",
        "eu",
        "xg",
        "ec",
    }
)
_HOME_NAMES: Final = frozenset({"index", "home", "default", "main", "welcome"})
_SEGMENT: Final = re.compile(r"[^a-z0-9]+")

_LIST_NOUN: Final = (
    r"(companies|providers|vendors|suppliers|manufacturers|dealers|brands|systems|instruments|"
    r"software|tools|platforms|services|solutions|products|options|picks|alternatives|apps|"
    r"machines|devices|models|agencies|firms|stores|shops|places|sites|websites|"
    r"spectrometers|analyzers|printers|copiers|laptops)"
)
_LISTICLE: Final = re.compile(
    rf"\b(?:top|best)\s+\d+\b"
    rf"|\b\d+\s+(?:of\s+the\s+)?(?:best|top|leading|great|popular)\b"
    rf"|\b(?:best|top|leading)\b(?!\s+practices?\b)[^|:]{{0,40}}?\b{_LIST_NOUN}\b"
    rf"|\balternatives?\s+(?:to|for)\b|\bcompetitors\b"
    rf"|\bvs\.?\s|\bversus\b"
    rf"|\bcompar(?:e|ed|ing|ison|isons)\b"
    rf"|\bbuyer'?s'?\s+guide\b|\bbuying\s+guide\b|\bhow\s+to\s+choose\b|\bwhich\s+is\s+better\b"
    rf"|\brank(?:ed|ing|ings)\b",
    re.IGNORECASE,
)
_ARTICLE_TITLE: Final = re.compile(
    r"^\s*(?:what\s+(?:is|are|does)|how\s+(?:to|do|does|is|are)|why\s|when\s+to\s|"
    r"(?:a|an|the)\s+(?:complete\s+|ultimate\s+|beginner'?s\s+)?guide\s+to|guide\s+to|"
    r"understanding\s|introduction\s+to\s|an?\s+overview\s+of\s)",
    re.IGNORECASE,
)

_NEWS_SEGMENTS: Final = frozenset(
    {
        "news",
        "newsroom",
        "press",
        "press-release",
        "press-releases",
        "pressrelease",
        "pressreleases",
        "media-center",
        "media-centre",
        "announcements",
        "in-the-news",
    }
)
_BLOG_SEGMENTS: Final = frozenset(
    {
        "blog",
        "blogs",
        "article",
        "articles",
        "insights",
        "insight",
        "learn",
        "learning",
        "learning-center",
        "guide",
        "guides",
        "knowledge",
        "knowledge-center",
        "knowledge-hub",
        "library",
        "stories",
        "story",
        "post",
        "posts",
        "resources",
        "resource",
        "resource-center",
        "tech-notes",
        "tech-note",
        "technical-notes",
        "application-notes",
        "application-note",
        "app-notes",
        "whitepapers",
        "white-papers",
        "case-studies",
        "case-study",
        "magazine",
        "education",
        "academy",
        "tutorials",
        "tutorial",
        "tips",
        "explainers",
        "glossary",
    }
)
_SUPPORT_SEGMENTS: Final = frozenset(
    {
        "support",
        "docs",
        "documentation",
        "help",
        "help-center",
        "helpcenter",
        "faq",
        "faqs",
        "manual",
        "manuals",
        "kb",
        "knowledge-base",
        "knowledgebase",
        "troubleshooting",
        "user-guide",
        "user-guides",
        "customer-service",
    }
)
_PRODUCT_SEGMENTS: Final = frozenset(
    {
        "product",
        "products",
        "service",
        "services",
        "solution",
        "solutions",
        "application",
        "applications",
        "instrument",
        "instruments",
        "system",
        "systems",
        "equipment",
        "pricing",
        "price",
        "prices",
        "plans",
        "shop",
        "store",
        "catalog",
        "catalogue",
        "category",
        "categories",
        "collections",
        "collection",
        "features",
        "platform",
        "software",
        "technology",
        "technologies",
        "industries",
        "industry",
        "p",
        "dp",
        "item",
        "items",
        "buy",
        "order",
        "quote",
        "rental",
        "rentals",
        "lease",
        "leasing",
    }
)
_DATED: Final = re.compile(r"/(19|20)\d\d/\d\d?/")
_BLOG_WORDS: Final = frozenset({"blog", "blogs", "articles", "insights"})
_PRODUCT_WORDS: Final = frozenset(
    {"products", "services", "solutions", "product", "service", "leasing", "rentals", "pricing"}
)
_FORUM_SEGMENTS: Final = frozenset(
    {
        "forum",
        "forums",
        "community",
        "communities",
        "thread",
        "threads",
        "discussion",
        "discussions",
    }
)
_VIDEO_SEGMENTS: Final = frozenset({"video", "videos", "watch", "webinar", "webinars"})
_HOST_LABELS: Final[dict[str, PageType]] = {
    "blog": PageType.BLOG,
    "blogs": PageType.BLOG,
    "news": PageType.NEWS,
    "newsroom": PageType.NEWS,
    "press": PageType.NEWS,
    "docs": PageType.SUPPORT,
    "support": PageType.SUPPORT,
    "help": PageType.SUPPORT,
    "kb": PageType.SUPPORT,
    "forum": PageType.FORUM,
    "forums": PageType.FORUM,
    "community": PageType.FORUM,
    "discuss": PageType.FORUM,
    "shop": PageType.PRODUCT,
    "store": PageType.PRODUCT,
}


def _on(host: str, sites: frozenset[str]) -> bool:
    """True when `host` is one of `sites` or a subdomain of one."""
    if host in sites:
        return True
    cut = host.find(".")
    while cut != -1:
        if host[cut + 1 :] in sites:
            return True
        cut = host.find(".", cut + 1)
    return False


def _public_body(host: str) -> bool:
    """A government, military or university host, in the US form or a country's."""
    if host.endswith(_ACADEMIC_SUFFIXES):
        return True
    labels = host.split(".")
    return len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _ACADEMIC_LABELS


def _google(path: str, query: str) -> PageType:
    """Google's own surfaces. A link to a results page is a search, not a source."""
    if path.startswith(("/maps", "/searchviewer", "/localservices")):
        return PageType.MAP
    if "ibp=oshop" in query or "tbm=shop" in query or "udm=28" in query:
        return PageType.SHOPPING
    if path.startswith("/shopping"):
        return PageType.SHOPPING
    return PageType.OTHER


def _split(url: str) -> tuple[str, str, str] | None:
    candidate = url.strip()
    if not candidate or _NOT_A_PAGE.match(candidate):
        return None
    if "://" not in candidate:
        candidate = f"https://{candidate.lstrip('/')}"
    try:
        parts = urlsplit(candidate)
        host = (parts.hostname or "").lower().rstrip(".")
    except ValueError:
        return None
    # A bare word, `localhost` or an address is not a site anybody published.
    if "." not in host or _ADDRESS.fullmatch(host) or ":" in host:
        return None
    for prefix in ("www.", "m.", "mobile.", "amp."):
        if host.startswith(prefix) and host.count(".") >= 2:
            host = host[len(prefix) :]
            break
    path = unquote(parts.path or "/").lower()
    return host, path, parts.query.lower()


def _is_locale(segment: str) -> bool:
    """`en`, `us`, `en-us`, `pt_br`: a language, a country, or the two together."""
    head, _, tail = segment.replace("_", "-").partition("-")
    if not tail:
        return head in _LANGUAGES or head in _COUNTRIES
    return (head in _LANGUAGES and tail in _COUNTRIES) or (
        head in _COUNTRIES and tail in _LANGUAGES
    )


def _is_home(segments: list[str], query: str) -> bool:
    """The front page, a country's front page (`/en-us`), or `index.html`."""
    if query:
        return False
    rest = [s for s in segments if not _is_locale(s)]
    if len(segments) - len(rest) > 2:
        return False
    return not rest or (len(rest) == 1 and rest[0].rsplit(".", 1)[0] in _HOME_NAMES)


def _by_site(host: str, path: str, segments: list[str]) -> PageType | None:
    if _on(host, _VIDEO):
        return PageType.VIDEO
    if host == "researchgate.net" or host.endswith(".researchgate.net"):
        return PageType.FORUM if path.startswith("/post/") else PageType.ACADEMIC
    if _on(host, _FORUM):
        return PageType.FORUM
    if _on(host, _REFERENCE):
        return PageType.REFERENCE
    if _on(host, _ACADEMIC) or _public_body(host):
        return PageType.ACADEMIC
    if "/doi/" in path or path.startswith("/articles/pmc") or "/article/view/" in path:
        return PageType.ACADEMIC
    if _on(host, _REVIEW):
        return PageType.REVIEW
    if _on(host, _MAPS):
        return PageType.MAP
    if _on(host, _MARKETPLACE):
        return PageType.SHOPPING
    return None


def _by_wording(host: str, path: str, segments: list[str], title: str) -> PageType | None:
    words = _SEGMENT.sub(" ", path)
    if _LISTICLE.search(title) or _LISTICLE.search(words):
        return PageType.LISTICLE
    first = host.split(".")[0]
    keys = set(segments)
    if _on(host, _NEWS) or keys & _NEWS_SEGMENTS or first in ("news", "newsroom", "press"):
        return PageType.NEWS
    if keys & _FORUM_SEGMENTS:
        return PageType.FORUM
    if keys & _VIDEO_SEGMENTS:
        return PageType.VIDEO
    dated = bool(_DATED.search(path))
    if first in _HOST_LABELS and host.count(".") >= 2 and not dated:
        return _HOST_LABELS[first]
    # A folder's name is read word by word (`/simply-smarter-blog/`, `/print-services/`).
    # The last segment is the page's own slug and is only ever matched whole.
    folders = {word for segment in segments[:-1] for word in segment.split("-")}
    if dated or _on(host, _BLOG_HOSTS) or keys & _BLOG_SEGMENTS or folders & _BLOG_WORDS:
        return PageType.BLOG
    if keys & _SUPPORT_SEGMENTS:
        return PageType.SUPPORT
    if keys & _PRODUCT_SEGMENTS or folders & _PRODUCT_WORDS:
        return PageType.PRODUCT
    if _ARTICLE_TITLE.search(title):
        return PageType.BLOG
    return None


def classify_page(url: str, title: str = "") -> PageType | None:
    """The kind of page `url` is, or `None` when the address and title do not say.

    Args:
        url: A cited address, with or without a scheme. A Google redirect must be
            unwrapped by the caller; this reads the address it is given.
        title: The title the engine showed for the link, when it gave one.
    """
    parsed = _split(url)
    if parsed is None:
        return None
    host, path, query = parsed
    segments = [s for s in path.split("/") if s]
    if _on(host, _GOOGLE) and not host.startswith(("sites.", "cloud.", "support.", "developers.")):
        if host.startswith("scholar.") or host.startswith("patents."):
            return PageType.ACADEMIC
        if host.startswith("maps."):
            return PageType.MAP
        return _google(path, query)
    by_site = _by_site(host, path, segments)
    if by_site is not None:
        return by_site
    if _FILE.search(path) or ".pdf" in query or re.search(r"^\s*\[pdf\]", title, re.IGNORECASE):
        return PageType.DOCUMENT
    if _is_home(segments, query):
        return PageType.HOMEPAGE
    return _by_wording(host, path, segments, title.strip())
