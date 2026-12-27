"""Read explicit page data, without executing untrusted scripts."""

import json
from library_index import read_mirror
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from web import fetch, FetchError

SHELL = re.compile(
    r"sign in to (?:view|read)|log in to (?:view|read)|login required|please log in|members only|enable javascript|loading (?:replies|posts|comments)|(?:sign|log) in (?:for|to)|(?:replies|comments) (?:are )?(?:hidden|private|restricted)|requires? (?:authentication|a login)|members[- ]only",
    re.I,
)
ENDPOINT = re.compile(r"""(?:fetch\(\s*|data-(?:src|endpoint|url|api)=)["']([^"'<>\s]+)["']""")
PRIVATE = re.compile(r"password|secret|credential|token|cookie|session|authorization", re.I)


def cookie_for(account, url):
    if not account or not account.cookie:
        return ""
    target = urlsplit(url)
    login = urlsplit(account.login_url)
    if target.scheme != "https" or target.netloc != login.netloc or login.scheme != "https":
        raise FetchError("blocked", "The supplied session is restricted to its original HTTPS site.")
    return account.cookie.get_secret_value()


def json_text(value, depth=0):
    if depth > 10:
        return
    if isinstance(value, list):
        for child in value[:500]:
            yield from json_text(child, depth + 1)
    elif isinstance(value, dict):
        for key, child in value.items():
            if PRIVATE.search(key):
                continue
            if isinstance(child, (str, int, float)):
                yield f"{key}: {child}"
            else:
                yield from json_text(child, depth + 1)
    elif isinstance(value, str):
        yield value


def read_page(url, cookie=""):
    if not cookie:
        mirrored = read_mirror(url)
        if mirrored:
            return mirrored
    options = {"headers": {"Cookie": cookie}} if cookie else {}
    if url.startswith("https://www.sec.gov/Archives/edgar/data/"):
        options["max_bytes"] = 16_000_000
    final, media, body = fetch(url, **options)
    if media.endswith("json"):
        return "text/plain", "\n".join(json_text(json.loads(body))).encode()
    if media not in {"text/html", "application/xhtml+xml"}:
        return media, body
    # Limit additional requests to small app shells, not every article with scripts.
    if len(body) > 200000 or (not cookie and b"<script" not in body.lower() and b"data-" not in body):
        return media, body
    soup = BeautifulSoup(body, "html.parser")
    if cookie:
        # Preserve the attribution and the status label for each forum response.
        articles = soup.select("article")
        if len(articles) > 1:
            for article in articles:
                if article.find("article"):
                    continue
                for hidden in article.select("script,style,[hidden],[aria-hidden=true]"):
                    hidden.decompose()
                parts = [article.get_text(" ", strip=True)]
                if re.search(r"accepted|solution|resolved", " ".join(article.get("class", [])), re.I):
                    parts.insert(0, "Accepted response")
                article.clear()
                article.name = "p"
                article.string = " ".join(parts)
        # Keep the visible text of replies even when a site uses bare divs.
        for el in soup.select('[data-answer], [data-reply], .reply, .answer, .comment, [role="article"]'):
            if not el.select_one("p,ul,ol,table,article,blockquote,li") and el.get_text(strip=True):
                el.name = "p"
        body = soup.encode()
    root = soup.find("main") or soup.body or soup
    if len(root.get_text(strip=True)) > 2200 and not SHELL.search(root.get_text(" ")):
        return media, body
    extra = []
    for tag in soup.select('script[type="application/json"], script#__NEXT_DATA__')[:3]:
        try:
            extra.extend(json_text(json.loads(tag.string or "")))
        except (ValueError, RecursionError):
            continue
    for path in list(dict.fromkeys(ENDPOINT.findall(body.decode("utf8", "ignore"))))[:2]:
        endpoint = urljoin(final, path)
        dest = urlsplit(endpoint)
        if (
            dest.netloc != urlsplit(final).netloc
            or dest.scheme != "https"
            or dest.username
            or endpoint == final
            or re.search(r"logout|delete|remove|unsubscribe", path, re.I)
        ):
            continue
        try:
            _, kind, data = fetch(
                endpoint,
                headers={"Cookie": cookie} if cookie else {"Accept": "application/json, text/html"},
                max_bytes=500000,
            )
            if kind.endswith("json"):
                extra.extend(json_text(json.loads(data)))
            elif kind == "text/html":
                extra.append(BeautifulSoup(data, "html.parser").get_text(" ", strip=True))
        except (ValueError, FetchError, RecursionError):
            continue
    if extra:
        addition = soup.new_tag("section")
        for line in extra[:2000]:
            node = soup.new_tag("p")
            node.string = line
            addition.append(node)
        root.append(addition)
        return media, soup.encode()
    return media, body
