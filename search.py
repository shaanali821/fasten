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

from web import FetchError, fetch

STOP_WORDS = set("a an and are as at be by can for from how i in is it of on or that the their this to was were what when where which who with".split())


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


def site_search(search_url, query):
    if "{query}" in search_url or "{q}" in search_url:
        url = search_url.replace("{query}", quote_plus(query)).replace("{q}", quote_plus(query))
    else:
        parsed = urlsplit(search_url)
        params = dict(parse_qsl(parsed.query, keep_blank_values=True))
        key = next((key for key in ("q", "query", "search") if key in params), "q")
        params[key] = query
        url = parsed._replace(query=urlencode(params), fragment="").geturl()
    final_url, media, body = fetch(url)
    if media.endswith("json") or body.lstrip().startswith((b"{", b"[")):
        payload = json.loads(body)
        rows = payload if isinstance(payload, list) else payload.get("results", payload.get("items", []))
        for row in rows:
            if not isinstance(row, dict):
                continue
            href = row.get("url") or row.get("link") or row.get("href")
            if isinstance(href, str) and href:
                yield Candidate(urljoin(final_url, href), str(row.get("title") or href),
                                str(row.get("snippet") or row.get("description") or ""),
                                iso_date(row.get("date")), 0.72)
        return
    soup = BeautifulSoup(body, "html.parser")
    for node in soup.select("nav, footer, header, script, style"):
        node.decompose()
    for link in soup.select("a[href]")[:150]:
        title = link.get_text(" ", strip=True)
        href = urljoin(final_url, link["href"])
        if title and link["href"] not in {"#", "/"} and href != final_url:
            container = link.find_parent(["li", "article"]) or link
            yield Candidate(href, title, container.get_text(" ", strip=True)[:800], trust=0.68)


def public_search(query, max_age_days):
    return cached_search(query, max_age_days, int(time.monotonic() // 300))


@lru_cache(maxsize=128)
def cached_search(query, max_age_days, cache_window):
    key = os.getenv("BRAVE_SEARCH_API_KEY")
    if key:
        params = {"q": query[:400], "count": 20}
        if max_age_days:
            params["freshness"] = "pd" if max_age_days == 1 else "pw" if max_age_days <= 7 else "pm" if max_age_days <= 31 else "py"
        endpoint = "https://api.search.brave.com/res/v1/web/search?" + urlencode(params)
        try:
            _, _, body = fetch(endpoint, headers={"X-Subscription-Token": key})
            rows = json.loads(body).get("web", {}).get("results", [])
            if rows:
                return [
                    Candidate(row["url"], BeautifulSoup(row["title"], "html.parser").get_text(),
                              BeautifulSoup(row.get("description", ""), "html.parser").get_text(),
                              iso_date(row.get("page_age")), trust_score(row["url"]))
                    for row in rows
                ]
        except (FetchError, ValueError, KeyError):
            pass
    params = {
        "action": "query", "list": "search", "srsearch": query[:300],
        "srlimit": 15, "srprop": "snippet", "format": "json",
    }
    _, _, body = fetch("https://en.wikipedia.org/w/api.php?" + urlencode(params))
    return [
        Candidate("https://en.wikipedia.org/wiki/" + quote(row["title"].replace(" ", "_")),
                  row["title"], BeautifulSoup(row.get("snippet") or "", "html.parser").get_text(),
                  trust=0.70)
        for row in json.loads(body)["query"]["search"]
    ]


def rank(candidates, query, role=None, max_age_days=None):
    unique = {}
    for candidate in candidates:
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
    cutoff = date.today() - timedelta(days=min(max_age_days, 36500)) if max_age_days else None
    scored = []
    for position, (doc, frequency) in enumerate(zip(documents, frequencies)):
        matched = query_terms & frequency.keys()
        title_matches = query_terms & set(terms(doc.title))
        normalization = 1.2 * (0.25 + 0.75 * sum(frequency.values()) / average_length)
        lexical = sum(
            math.log(1 + (len(documents) - document_frequency[word] + 0.5) / (document_frequency[word] + 0.5))
            * 2.2 * frequency[word] / (frequency[word] + normalization)
            for word in matched
        )
        date_score = 0
        if cutoff and doc.date:
            date_score = 0.7 if date.fromisoformat(doc.date) >= cutoff else -1.0
        score = (lexical + 0.85 * len(title_matches) + 0.25 * len(role_terms & frequency.keys())
                 + doc.trust + date_score + 1 / (position + 1))
        why = f"Matches {', '.join(sorted(matched))}." if matched else "Returned by the search source."
        scored.append((score, {
            "url": doc.url, "title": doc.title[:250], "date": doc.date,
            "trust": doc.trust, "why": why[:300],
        }))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [result for _, result in scored[:10]]
