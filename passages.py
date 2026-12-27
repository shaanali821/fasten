import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from library_index import read_mirror
from publications import CASELAW
import math
from collections import Counter
import re
import textwrap
from dataclasses import dataclass
from functools import cached_property
from caching import ReadCache

from bs4 import BeautifulSoup

from search import iso_date, terms
from freshness import parse_date, recency
from safeguards import DIRECTIVE, HIDDEN, quarantine
from structured import table_contents, charts, pdf_sections
from web import FetchError
from access import read_page
from primary import PUBLIC_DOCUMENT
from documents_html import published_html
from encyclopedia import article
from publications import CORNELL
import laureates
from source_extract import TECH, technical, release_page
from publications import RELEASE_DATES


@dataclass(frozen=True)
class Passage:
    slice_id: str
    kind: str
    title: str
    content: str

    @cached_property
    def flagged(self):
        # Scan each immutable passage once. No global storage of private page contents.
        return bool(DIRECTIVE.search(self.content))

    def outline(self):
        return {
            "slice_id": self.slice_id,
            "kind": self.kind,
            "title": self.title,
            "tokens": len(re.findall(r"\w+|[^\w\s]", self.content)),
        }


def extract(body, media):
    if media == "application/pdf" or body.startswith(b"%PDF-"):
        return pdf_sections(body)
    if media == "text/csv":
        import csv, io

        reader = csv.reader(io.StringIO(body.decode("utf-8-sig", "replace")))
        header = " | ".join(next(reader, []))
        chunks = []
        rows = []
        size = 0
        for row in reader:
            line = " | ".join(row)
            if rows and size + len(line) > 3000:
                chunks.append(("table", "CSV", "\n".join([header] + rows)))
                rows = []
                size = 0
            rows.append(line)
            size += len(line) + 1
        if rows:
            chunks.append(("table", "CSV", "\n".join([header] + rows)))
        return "CSV", None, chunks
    if media == "text/plain":
        return (
            "Document",
            None,
            [
                ("section", "Document", chunk)
                for chunk in textwrap.wrap(body.decode("utf-8", "replace"), 3600)
            ],
        )
    if media not in {"text/html", "application/xhtml+xml"}:
        raise FetchError("unsupported", "This version reads HTML and plain text.")
    soup = BeautifulSoup(body, "lxml")
    page_title = soup.title.get_text(" ", strip=True) if soup.title else "Document"
    stamp = soup.select_one(
        'meta[property="article:published_time"], meta[name="date"], meta[itemprop="datePublished"]'
    )
    published = iso_date(stamp.get("content")) if stamp else None
    if not published:
        stamp = soup.select_one('time[datetime], meta[property="article:modified_time"]')
        if stamp:
            parsed = parse_date(stamp.get("datetime") or stamp.get("content"))
            published = parsed.isoformat() if parsed else None
    root = soup.find(id="mw-content-text") or soup.find("main") or soup.body or soup
    for element in root.select(
        "nav, footer, aside, script, style, template, noscript, form, [hidden], [aria-hidden=true], [role=navigation], .navbox, .sidebar, .mw-editsection, .mw-portlet, .metadata, .hatnote, sup.reference"
    ):
        element.decompose()

    for element in root.find_all(style=HIDDEN):
        element.decompose()
    chunks = list(charts(root))
    title = page_title
    buffer = []

    def flush():
        content = "\n".join(buffer)
        for chunk in textwrap.wrap(content, 3600, replace_whitespace=False, break_long_words=True):
            chunks.append(("section", title, chunk))
        buffer.clear()

    for element in root.find_all(re.compile(r"^(h[1-6]|table|p|li|pre|blockquote|dt|dd)$")):
        if element.name != "table" and element.find_parent(["table", "li", "blockquote", "pre"]):
            continue
        if element.name == "table":
            flush()
            caption = element.find("caption")
            table_title = caption.get_text(" ", strip=True) if caption else title
            chunks.extend(("table", table_title, content) for content in table_contents(element))
        elif re.fullmatch(r"h[1-6]", element.name):
            flush()
            title = element.get_text(" ", strip=True) or page_title
        else:
            value = element.get_text(" ", strip=True)
            if value:
                buffer.append(value)
    flush()
    if not any(kind != "chart" for kind, _, _ in chunks):
        chunks.extend(
            ("section", page_title, chunk) for chunk in textwrap.wrap(root.get_text(" ", strip=True), 3600)
        )
    return page_title, published, chunks


page_cache = ReadCache()


def parse_page(media, body, url=""):
    if url.startswith(laureates.ROOT) and media == "application/json":
        # Local operator's optional export of the same public /inspect and /open slices.
        record = json.loads(body)
        if record["url"] != url:
            raise FetchError("unsupported", "Mismatched public extract.")
        published, chunks = (
            None,
            [(item["kind"], item["title"], item["content"]) for item in record["passages"]],
        )
    elif url.startswith("https://www.nps.gov/") and "html" in media:
        # These pages contain long articles nested inside layout tables.
        soup = BeautifulSoup(body, "lxml")
        for element in soup.select("nav,aside,footer,header,style,script,[hidden],[aria-hidden=true]"):
            element.decompose()
        for element in soup.find_all(style=HIDDEN):
            element.decompose()
        title = soup.title.get_text(" ", strip=True) if soup.title else "History"
        chunks = []
        for el in soup.find_all(["h1", "h2", "h3", "p"]):
            text = el.get_text(" ", strip=True)
            if el.name != "p":
                title = text
            elif text:
                chunks.extend(("section", title, part) for part in textwrap.wrap(text, 2400))
        published = None
    elif url.startswith(CASELAW):
        record = json.loads(body)
        published = iso_date(record.get("decision_date"))
        chunks = []
        for opinion in record["casebody"]["opinions"]:
            for chunk in textwrap.wrap(opinion["text"], 3000):
                chunks.append(("section", record["name_abbreviation"] + " · " + opinion["type"], chunk))
    elif url == laureates.URL and body.startswith(b"prize_year,"):
        published, chunks = None, list(laureates.records(body))
    elif url in RELEASE_DATES and "html" in media:
        published, chunks = RELEASE_DATES[url], list(release_page(url, body))
    elif url.startswith(TECH) and "html" in media:
        published, chunks = None, list(technical(url, body))
        if not chunks:
            _, published, chunks = extract(body, media)
    elif url.startswith("https://en.wikipedia.org/wiki/") and "html" in media:
        published, chunks = None, list(article(body))
    elif (
        (
            PUBLIC_DOCUMENT.fullmatch(url)
            or CORNELL.fullmatch(url)
            or url.startswith(("https://law.justia.com/", "https://www.microsoft.com/investor/"))
        )
        and "html" in media
        and "peps.python.org" not in url
    ):
        published, chunks = None, published_html(url, body)
    else:
        _, published, chunks = extract(body, media)
    passages = []
    duplicate_counts = {}
    isolated = []
    for kind, heading, raw in chunks:
        clean, flagged = quarantine(raw)
        if clean.strip():
            isolated.append((kind, heading, clean))
        if flagged:
            isolated.append(("section", "Untrusted quoted instructions", flagged))
    for kind, title, content in isolated:
        digest = hashlib.sha256(f"{kind}\n{title}\n{content}".encode()).hexdigest()[:18]
        duplicate_counts[digest] = duplicate_counts.get(digest, 0) + 1
        passages.append(Passage(f"{kind}-{digest}-{duplicate_counts[digest]}", kind, title[:180], content))
    return published, passages


def load_document(url):
    """Persist parsing work only when the operator already mirrored this public body."""
    raw = read_mirror(url)
    if not raw:
        return parse_page(*read_page(url), url=url)
    media, body = raw
    key = hashlib.sha256(
        b"parsed-v2"
        + (b"tech3" if url.startswith(TECH) else b"nps1" if url.startswith("https://www.nps.gov/") else b"")
        + url.encode()
        + body
    ).hexdigest()
    cache = Path(os.environ["FASTEN_LIBRARY"]) / (key + ".json")
    try:
        if cache.stat().st_size > 16_000_000:
            raise ValueError("Oversize cache")
        published, rows, *metadata = json.loads(cache.read_bytes())
        passages = [Passage(*r) for r in rows]
        # Retain the safety classification with the local parse. A changed rule,
        # URL or response requires rescanning the content before it can be used.
        if metadata and metadata[0] == DIRECTIVE.pattern and metadata[1] == DIRECTIVE.flags:
            flagged = set(metadata[2])
            for passage in passages:
                passage.__dict__["flagged"] = passage.slice_id in flagged
            return published, passages
    except (OSError, ValueError, TypeError, IndexError):
        published, passages = parse_page(media, body, url)

    try:
        with NamedTemporaryFile("w", dir=cache.parent, delete=False) as f:
            json.dump(
                [
                    published,
                    [[p.slice_id, p.kind, p.title, p.content] for p in passages],
                    DIRECTIVE.pattern,
                    int(DIRECTIVE.flags),
                    [p.slice_id for p in passages if p.flagged],
                ],
                f,
            )
        os.replace(f.name, cache)
    except OSError:
        pass
    return published, passages


def get_page(url, cookie=""):
    if cookie:
        return parse_page(*read_page(url, cookie))
    return page_cache.get(url, lambda: load_document(url))


def order_passages(passages, query):
    query_terms = set(terms(query))
    data_query = query_terms & {
        "table",
        "column",
        "row",
        "balance",
        "medal",
        "assets",
        "chart",
        "figure",
        "graph",
    }

    matches = {
        p.slice_id: (query_terms.intersection(terms(p.content)), query_terms.intersection(terms(p.title)))
        for p in passages
    }
    freq = Counter(w for body, heading in matches.values() for w in body | heading)
    weights = {w: 1 + math.log((len(passages) + 1) / (count + 1)) for w, count in freq.items()}

    def score(passage):
        body, heading = matches[passage.slice_id]
        body_hits = sum(weights[w] for w in body)
        title_hits = sum(weights[w] for w in heading)
        # An image caption repeated as its own heading is a single signal.
        # Keep actual chart values and explicitly requested images discoverable.
        label = (
            passage.kind == "chart"
            and passage.content.strip() == passage.title.strip()
            and not query_terms.intersection(
                {"image", "figure", "chart", "graph", "photo", "caption", "diagram"}
            )
        )
        relevance = recency(query, passage.title, None) + body_hits
        if passage.kind == "table" and re.match(
            r"(?:consolidated )?(?:balance sheets?|(?:statements? of )?financial position)\s*(?:·|$)",
            passage.title,
            re.I,
        ):
            relevance += (
                15
                if data_query
                or query_terms
                & {"inventories", "inventory", "goodwill", "equipment", "taxes", "liabilities", "cash"}
                else 0
            )
        if passage.kind == "table":
            if (
                query_terms & {"goals", "standings", "gf", "ga", "tournament"}
                and "final result" in passage.content.lower()
            ):
                relevance += 18
            if (
                query_terms & {"medals", "medal", "gold", "silver", "bronze"}
                and "bronze" in passage.content.lower()
            ):
                relevance += 10
        if not label:
            relevance += 0.8 * title_hits
            if (
                re.match(
                    r"consolidated (balance sheet|statements? of financial position)", passage.title, re.I
                )
                and body_hits
            ):
                relevance += 4
            if data_query and passage.kind != "section":
                relevance += 2
        return (
            not passage.flagged,
            relevance,
            passage.kind == "section",
            len(passage.content) >= 100,
        )

    return sorted(passages, reverse=True, key=score)
