"""Read a public source and expose only the outgoing links present in it."""
from urllib.parse import urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup

from passages import extract
from web import FetchError, fetch


def read_source(url, *, reference=False):
    final, media, body = fetch(url)
    title, _, chunks = extract(body, media)
    text = "\n".join(chunk for _, _, chunk in chunks)
    if not text.strip():
        raise FetchError("not_found", "This page has no readable text.")
    if reference:
        # Never traverse or return outgoing links from a second document.
        return {"title": title, "url": final, "text": text}
    if len(text) > 500000:
        raise FetchError("unsupported", "Page too large. Paste the relevant passage instead.")
    links = {}
    if media != "text/plain":
        soup = BeautifulSoup(body, "html.parser")
        root = soup.find(id="mw-content-text") or soup.find("main") or soup.body or soup
        for tag in root.select("nav, footer, aside, form, [hidden], [aria-hidden=true]"):
            tag.decompose()
        for anchor in root.select("a[href]"):
            try:
                target = urldefrag(urljoin(final, anchor["href"])).url
                parts = urlsplit(target)
                if (parts.scheme not in ("http", "https") or not parts.hostname
                        or parts.username is not None or target in {final, url}
                        or len(target) > 4000):
                    continue
            except ValueError:
                continue
            label = anchor.get_text(" ", strip=True)[:120] or parts.hostname
            links.setdefault(target, label)
    return {"title": title, "url": final, "text": text, "links": links}
