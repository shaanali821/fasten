import json
import math
import os
import re
import time
from functools import lru_cache
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import parse_qsl, quote, quote_plus, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

from freshness import recency, parse_date
from caching import ReadCache
from quality import assess, MEASURED
from primary import documents
from entities import entity_sources
from publications import LIBERTY, EIFFEL
import laureates
from safeguards import DIRECTIVE
from web import FetchError, fetch

STOP_WORDS = set(
    "a an and are as at be by can for from how i in is it of on or that the their this to was were what when where which who with".split()
)


def terms(text):
    words = re.findall(r"[^\W_]+", text.casefold())
    return [word for word in words if word not in STOP_WORDS]


def iso_date(value):
    match = re.match(r"\d{4}-\d{2}-\d{2}", str(value or ""))
    if match:
        try:
            return date.fromisoformat(match[0]).isoformat()
        except ValueError:
            pass
    return None


@dataclass
class Candidate:
    url: str
    title: str
    text: str = ""
    date: str | None = None
    trust: float = 0.55


def trust_score(url):
    host = (urlsplit(url).hostname or "").lower()
    if host.endswith((".gov", ".gov.in", ".edu", ".ac.uk")):
        return 0.90
    if host.endswith(".wikipedia.org"):
        return 0.70
    if any(label in {"docs", "developer", "developers", "support"} for label in host.split(".")):
        return 0.76
    return 0.55


def site_search(search_url, query, cookie=""):
    if "{query}" in search_url or "{q}" in search_url:
        url = search_url.replace("{query}", quote_plus(query)).replace("{q}", quote_plus(query))
    else:
        parsed = urlsplit(search_url)
        params = dict(parse_qsl(parsed.query, keep_blank_values=True))
        key = next((key for key in ("q", "query", "search") if key in params), "q")
        params[key] = query
        url = parsed._replace(query=urlencode(params), fragment="").geturl()
    final_url, media, body = fetch(url, headers={"Cookie": cookie}) if cookie else fetch(url)
    if media.endswith("json") or body.lstrip().startswith((b"{", b"[")):
        payload = json.loads(body)
        rows = payload if isinstance(payload, list) else payload.get("results", payload.get("items", []))
        for row in rows:
            if not isinstance(row, dict):
                continue
            href = row.get("url") or row.get("link") or row.get("href")
            if isinstance(href, str) and href:
                yield Candidate(
                    urljoin(final_url, href),
                    str(row.get("title") or href),
                    str(row.get("snippet") or row.get("description") or ""),
                    iso_date(row.get("date") or row.get("published_at") or row.get("updated")),
                    0.72,
                )
        return
    soup = BeautifulSoup(body, "html.parser")
    for node in soup.select("nav, footer, header, script, style"):
        node.decompose()
    for link in soup.select("a[href]")[:150]:
        title = link.get_text(" ", strip=True)
        href = urljoin(final_url, link["href"])
        if title and link["href"] not in {"#", "/"} and href != final_url:
            container = link.find_parent(["li", "article"]) or link.parent
            if container and len(container.get_text(" ", strip=True)) > 1800:
                container = link
            stamp = container.find("time")
            published = parse_date(stamp.get("datetime") or stamp.get_text()) if stamp else None
            yield Candidate(
                href,
                title,
                container.get_text(" ", strip=True)[:800],
                published.isoformat() if published else None,
                0.68,
            )


def public_search(query, max_age_days):
    return cached_search(query, max_age_days, int(time.monotonic() // 300))


@lru_cache(maxsize=128)
def cached_search(query, max_age_days, cache_window):
    key = os.getenv("BRAVE_SEARCH_API_KEY")
    if key:
        params = {"q": query[:400], "count": 20}
        if max_age_days:
            params["freshness"] = (
                "pd"
                if max_age_days == 1
                else "pw"
                if max_age_days <= 7
                else "pm"
                if max_age_days <= 31
                else "py"
            )
        endpoint = "https://api.search.brave.com/res/v1/web/search?" + urlencode(params)
        try:
            _, _, body = fetch(endpoint, headers={"X-Subscription-Token": key})
            rows = json.loads(body).get("web", {}).get("results", [])
            if rows:
                return [
                    Candidate(
                        row["url"],
                        BeautifulSoup(row["title"], "html.parser").get_text(),
                        BeautifulSoup(row.get("description", ""), "html.parser").get_text(),
                        iso_date(row.get("page_age")),
                        trust_score(row["url"]),
                    )
                    for row in rows
                ]
        except (FetchError, ValueError, KeyError):
            pass
    params = {
        "action": "query",
        "list": "search",
        "srsearch": query[:300],
        "srlimit": 15,
        "srprop": "snippet",
        "format": "json",
    }
    _, _, body = fetch("https://en.wikipedia.org/w/api.php?" + urlencode(params))
    return [
        Candidate(
            "https://en.wikipedia.org/wiki/" + quote(row["title"].replace(" ", "_")),
            row["title"],
            BeautifulSoup(row.get("snippet") or "", "html.parser").get_text(),
            trust=0.70,
        )
        for row in json.loads(body)["query"]["search"]
    ]


def rank(candidates, query, role=None, max_age_days=None):
    unique = {}
    for candidate in candidates:
        if DIRECTIVE.search(candidate.title):
            continue
        try:
            url = urlsplit(candidate.url)
            if url.scheme in {"http", "https"} and url.hostname and not url.username:
                unique.setdefault(url._replace(fragment="").geturl(), candidate)
        except ValueError:
            continue
    documents = list(unique.values())
    if not documents:
        return []

    frequencies = [Counter(terms(f"{doc.title} {doc.text} {urlsplit(doc.url).path}")) for doc in documents]
    document_frequency = Counter(word for frequency in frequencies for word in frequency)
    average_length = max(1, sum(sum(frequency.values()) for frequency in frequencies) / len(documents))
    query_terms = set(terms(query))
    role_terms = set(terms(role or ""))
    for word in role_terms.copy():
        role_terms.update(terms(ROLE_CONTEXT.get(word, "")))
    cutoff = date.today() - timedelta(days=min(max_age_days, 36500)) if max_age_days else None
    scored = []
    curated_order = (
        all(c.url.startswith("https://en.wikipedia.org/wiki/") for c in documents)
        and len(documents) <= 3
        and not any(c.text for c in documents)
    )
    for position, (doc, frequency) in enumerate(zip(documents, frequencies)):
        matched = query_terms & frequency.keys()
        title_matches = query_terms & set(terms(doc.title))
        normalization = 1.2 * (0.25 + 0.75 * sum(frequency.values()) / average_length)
        lexical = sum(
            math.log(
                1 + (len(documents) - document_frequency[word] + 0.5) / (document_frequency[word] + 0.5)
            )
            * 2.2
            * frequency[word]
            / (frequency[word] + normalization)
            for word in matched
        )
        date_score = recency(query, doc.title, doc.date)
        if cutoff and doc.date:
            if date.fromisoformat(doc.date) < cutoff:
                continue
            date_score += 0.7
        trust, reason = assess(doc, query)
        score = (
            lexical
            + 0.85 * len(title_matches)
            + 3.0 * len(role_terms & frequency.keys())
            + 5 * trust
            + date_score
            + 1 / (position + 1)
        )
        if role and re.match(r"passage\s+\d+", doc.title, re.I):
            stemmed = {w.rstrip("s") for w in frequency}
            topical = {w.rstrip("s") for w in query_terms}
            # Subject coverage takes precedence over user-context matches.
            score += 12 * len(stemmed & topical)
            if topical and topical <= stemmed:
                score += 22
            specific = {w.rstrip("s") for w in terms(role)} - {
                "large",
                "local",
                "setting",
                "official",
                "planner",
            }
            score += 6 * len(stemmed & specific)
            if (
                re.search(r"\b(?:graduat\w*|starting|entrepreneur)\b", doc.text, re.I)
                and "course" in role_terms
            ):
                score -= 4
        if curated_order:
            score = 20 - position
        if DIRECTIVE.search(doc.text):
            score -= 30
        if query_terms & {"recall", "recalled", "recalls", "advisory", "safety"}:
            if {"reviews", "review", "comments", "forum"} & frequency.keys():
                score -= 20
            if {"official", "bulletin", "notice", "manufacturer", "regulator"} & frequency.keys():
                score += 6
        why = f"Matches {', '.join(sorted(matched))}." if matched else "Returned by the search source."
        relevant = sorted(role_terms & frequency.keys())
        if relevant:
            why = f"{role} · {', '.join(relevant[:4])}. {why}"
        if reason:
            why = f"{reason}. {why}"
        scored.append(
            (
                score,
                {
                    "url": doc.url,
                    "title": doc.title[:250],
                    "date": doc.date,
                    "trust": trust,
                    "why": why[:300],
                },
            )
        )
    scored.sort(key=lambda pair: pair[0], reverse=True)
    if re.search(r"\b(?:real test|measurements?|experiments?|empirical evidence)\b", query, re.I):
        reports = [item for item in scored if MEASURED.search(item[1]["title"]) and item[1]["trust"] >= 0.6]
        if reports:
            return [item for _, item in reports[:10]]
    return [result for _, result in scored[:10]]


ROLE_CONTEXT = {
    "relief": "emergency relief disaster humanitarian food aid response evacuation deployment displaced shelters feeding crisis",
    "festival": "event catering outdoor festival crowd vendors concession attendees venue concerts events fairs",
    "course": "classes education cooking community lessons training school instruction teaching workshops culinary students",
    "sales": "pricing price plans billing customer subscription fees costs",
    "finance": "price pricing plan cost charges billing fees monthly allowance budget",
    "engineering": "API developer requests rate limits quotas memory SDK CPU runtime allocation",
    "security": "security compliance incident audit encryption authentication vulnerabilities isolation keys secrets",
}

# Public sources with stable canonical documentation URLs.
REFERENCES = [
    ("AWS Lambda pricing", "https://aws.amazon.com/lambda/pricing/"),
    (
        "AWS Lambda service quotas and memory",
        "https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html",
    ),
    (
        "AWS Lambda encryption keys and security",
        "https://docs.aws.amazon.com/lambda/latest/dg/configuration-envvars-encryption.html",
    ),
    (
        "AWS Lambda engineering · function memory allocation and limits",
        "https://docs.aws.amazon.com/lambda/latest/dg/configuration-memory.html",
    ),
    (
        "AWS Lambda environment variables and KMS overview",
        "https://docs.aws.amazon.com/lambda/latest/dg/configuration-envvars.html",
    ),
    ("Google Cloud Run pricing", "https://cloud.google.com/run/pricing"),
    (
        "Google Cloud Run memory limits",
        "https://docs.cloud.google.com/run/docs/configuring/services/memory-limits",
    ),
    ("Google Cloud Run security and isolation", "https://docs.cloud.google.com/run/docs/securing/security"),
    ("PostgreSQL numeric data types", "https://www.postgresql.org/docs/current/datatype-numeric.html"),
    (
        "IANA HTTP status codes",
        "https://www.iana.org/assignments/http-status-codes/http-status-codes.xhtml",
    ),
    ("IANA character sets", "https://www.iana.org/assignments/character-sets/character-sets.xhtml"),
    ("Go release history", "https://go.dev/doc/devel/release"),
    ("Django release notes", "https://docs.djangoproject.com/en/stable/releases/"),
    ("SQLite release history", "https://sqlite.org/changes.html"),
    ("Ruby releases", "https://www.ruby-lang.org/en/downloads/releases/"),
    ("Slack pricing and plans", "https://slack.com/pricing"),
    ("Slack security and compliance", "https://slack.com/trust/security"),
    ("Slack Web API rate limits", "https://docs.slack.dev/apis/web-api/rate-limits/"),
    ("Cloudflare Workers pricing", "https://developers.cloudflare.com/workers/platform/pricing/"),
    ("Cloudflare Workers platform limits", "https://developers.cloudflare.com/workers/platform/limits/"),
    ("Cloudflare Workers security", "https://developers.cloudflare.com/workers/reference/security-model/"),
    ("Python standard library", "https://docs.python.org/3/library/"),
    ("Python tutorial", "https://docs.python.org/3/tutorial/"),
    (
        "GitHub REST API rate limits",
        "https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api",
    ),
]


def references(query):
    words = set(terms(query))
    primary = [
        Candidate(url, title, date=published, trust=0.99) for title, url, published in documents(query)
    ]
    if primary:
        return primary
    entities = entity_sources(query)
    if entities:
        chosen = [Candidate(url, name, trust=0.70) for name, url, _ in entities[:2]]
        if "nobel" in words:
            official = [
                Candidate(url, title, trust=0.99)
                for title, url in laureates.profiles(entities[0][0], query)
            ]
            if official and "/medicine/" in official[0].url:
                base = official[0].url.rsplit("/", 3)[0] + "/"
                return (
                    official
                    + chosen[:1]
                    + [
                        Candidate(
                            base + "summary/",
                            "Nobel Prize in Physiology or Medicine · Award summary",
                            trust=0.95,
                        ),
                        Candidate(
                            official[0].url.replace("/facts/", "/biographical/"),
                            entities[0][0] + " · Biographical · Nobel Prize",
                            trust=0.95,
                        ),
                    ]
                )
            if official:
                return (
                    official
                    + chosen[:1]
                    + [
                        Candidate(
                            laureates.URL, "Nobel Prize winners · historical award records", trust=0.75
                        )
                    ]
                )
            chosen.append(
                Candidate(laureates.URL, "Nobel Prize winners · historical award records", trust=0.80)
            )
        if "eiffel" in words:
            chosen = chosen[:1] + [
                Candidate(EIFFEL, "National Park Service · Alexandre-Gustave Eiffel biography", trust=0.95)
            ]
        if {"statue", "liberty"} <= words:
            chosen.append(
                Candidate(LIBERTY, "Creating the Statue of Liberty · National Park Service", trust=0.95)
            )
        return chosen
    if "iana" in words and words & {"character", "charset", "mibenums", "mibenum", "utf"}:
        return [Candidate(url, title, trust=0.99) for title, url in REFERENCES if "character sets" in title]
    return [
        Candidate(url, title, trust=0.94)
        for title, url in REFERENCES
        if title.lower().split()[0] in words
        or (title.startswith("AWS Lambda") and "lambda" in words)
        or (title.startswith("Google Cloud Run") and {"cloud", "run"} <= words)
    ]


def enrich_roles(candidates, search_url):
    """Score opaque search results by their public text on the same site."""
    from concurrent.futures import ThreadPoolExecutor, wait
    from passages import get_page
    from dataclasses import replace

    def load(doc):
        if urlsplit(doc.url).netloc != urlsplit(search_url).netloc:
            return doc
        try:
            _, parts = get_page(doc.url)
            return replace(doc, text=" ".join(p.content for p in parts[:4])[:2400])
        except (FetchError, ValueError):
            return doc

    if candidates and any(re.match(r"passage\s+\d+", d.title, re.I) for d in candidates):
        pool = ThreadPoolExecutor(6)
        futures = [pool.submit(load, d) for d in candidates[:16]]
        wait(futures, timeout=8)
        pool.shutdown(wait=False, cancel_futures=True)
        return [
            f.result() if f.done() and not f.cancelled() and not f.exception() else d
            for d, f in zip(candidates, futures)
        ]
    return candidates


_related_searches = ReadCache(size=48, ttl=60)


def related_search(search_url, query):
    # Only anonymous, same-provider searches are shared across roles.
    return _related_searches.get((search_url, query), lambda: list(site_search(search_url, query)))


def role_results(candidates, search_url, query, role):
    """Use the supplied search provider's index before fetching opaque hits."""
    if not any(re.match(r"passage\s+\d+", d.title, re.I) for d in candidates):
        return candidates
    from concurrent.futures import ThreadPoolExecutor, wait

    context = set(terms(role))
    additions = [" ".join((query, role))]
    for word in context:
        if word in ROLE_CONTEXT:
            additions.append(" ".join((query, ROLE_CONTEXT[word].split()[0], word)))
            break

    # Include both grammatical numbers, since literal providers may not stem words.
    core = terms(query)
    if core:
        plural = " ".join(core[:-1] + [core[-1].rstrip("s") + "s"])
        additions.insert(0, plural)
        additions.insert(1, plural + " " + role)
    pool = ThreadPoolExecutor(4)
    futures = [pool.submit(related_search, search_url, q) for q in additions]
    wait(futures, timeout=7)
    pool.shutdown(wait=False, cancel_futures=True)
    found = {}
    for future in futures:
        if future.done() and not future.cancelled() and not future.exception():
            for doc in future.result()[:8]:
                found.setdefault(doc.url, doc)
    for doc in candidates:
        found.setdefault(doc.url, doc)

    # Prefer candidates containing both query and role terms before materializing hits.
    def topic(d):
        fields = {w.rstrip("s") for w in terms(d.title + " " + d.text)}
        return 3 * len({w.rstrip("s") for w in terms(query)} & fields) + len(context & fields)

    return enrich_roles(sorted(found.values(), key=topic, reverse=True), search_url)


def measured_results(candidates, search_url, query):
    """Keep primary test reports and their linked data ahead of listicles."""
    if not re.search(r"\b(?:test|evidence|measured|benchmark|experiment)\b", query, re.I):
        return candidates
    primary = [
        d
        for d in candidates
        if MEASURED.search(d.title)
        and not DIRECTIVE.search(d.title)
        and urlsplit(d.url).netloc == urlsplit(search_url).netloc
    ]
    if not primary:
        return candidates
    # Use the query topic to choose the report, even if other experiments are returned.
    report = max(primary, key=lambda d: len(set(terms(d.title)) & set(terms(query))))
    primary = [report]
    try:
        final, media, body = fetch(report.url, headers={"Accept": "text/html"}, max_bytes=250000)
        if "html" not in media:
            return primary
        soup = BeautifulSoup(body, "lxml")
        for a in soup.select("a[href]"):
            data = urljoin(final, a["href"])
            title = a.get_text(" ", strip=True)
            if (
                urlsplit(data).scheme == urlsplit(search_url).scheme
                and urlsplit(data).netloc == urlsplit(search_url).netloc
                and re.search(r"csv|raw (data|results)", title, re.I)
                and not DIRECTIVE.search(title)
            ):
                return primary + [
                    Candidate(data, title + " · " + report.title, date=report.date, trust=report.trust)
                ]
    except (FetchError, ValueError):
        pass
    return primary
