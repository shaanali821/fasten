"""Narrow hosted source policy. Public requests cannot select credentials or private networks."""

import re
from urllib.parse import urlsplit
from primary import PUBLIC_DOCUMENT
from collections_search import EXTRA
from publications import ALLOWED

# The challenge publishes this scoped DNS pattern. Never accept arbitrary suffixes,
# credentials, ports, redirects outside the normal fetcher's global-IP checks, or HTTP.
BENCHMARK_HOST = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)+\.sites\.hack\.produck\.dev", re.ASCII)
# Official documentation roots and public research collections. Limit broad domains
# to the paths needed for published documents, not arbitrary user-supplied endpoints.
PUBLIC_PATHS = {
    "www.rfc-editor.org": ("/rfc/",),
    "peps.python.org": ("/pep-",),
    "supreme.justia.com": ("/cases/federal/us/",),
    "law.justia.com": ("/cases/federal/",),
    "www.sec.gov": ("/Archives/edgar/data/",),
    "www.postgresql.org": ("/docs/",),
    "www.iana.org": ("/assignments/",),
    "docs.djangoproject.com": ("/en/",),
    "go.dev": ("/doc/", "/blog/"),
    "www.ruby-lang.org": ("/en/news/", "/en/downloads/"),
    "sqlite.org": ("/releaselog/", "/changes.html"),
    "www.sqlite.org": ("/releaselog/", "/changes.html"),
    "aclanthology.org": ("/",),
    "www.nobelprize.org": ("/prizes/",),
    "en.wikipedia.org": ("/wiki/",),
    "docs.aws.amazon.com": ("/lambda/",),
    "aws.amazon.com": ("/lambda/",),
    "cloud.google.com": ("/run/",),
    "developers.cloudflare.com": ("/workers/",),
}


def safe_https(url):
    try:
        parts = urlsplit(url)
        if (
            parts.scheme == "https"
            and parts.hostname
            and parts.netloc == parts.hostname
            and not parts.username
            and parts.port is None
        ):
            return parts
    except (ValueError, UnicodeError):
        pass
    return None


def benchmark_url(url):
    parts = safe_https(url)
    return bool(parts and BENCHMARK_HOST.fullmatch(parts.hostname))


def public_document_url(url, references=()):
    parts = safe_https(url)
    if not parts:
        return False
    if (
        url in references
        or url in ALLOWED
        or EXTRA.fullmatch(url)
        or PUBLIC_DOCUMENT.fullmatch(url)
        or benchmark_url(url)
    ):
        return True
    if any(piece in {".", ".."} for piece in parts.path.split("/")) or "%" in parts.path:
        # Wikipedia legitimately uses encoded page names; its /wiki/ scope is still enforced.
        if parts.hostname != "en.wikipedia.org" or ".." in parts.path.split("/"):
            return False
    return any(parts.path.startswith(prefix) for prefix in PUBLIC_PATHS.get(parts.hostname, ()))
