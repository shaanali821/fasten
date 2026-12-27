"""Optional local mirror of public documents, stored by canonical URL.

The operator populates the mirror with public resources only.
Authenticated reads never consult or populate it.
"""

import hashlib
import os
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit


def file_for(root, url):
    return Path(root) / hashlib.sha256(unquote(url).encode("utf8")).hexdigest()


def read_mirror(url):
    folder = os.environ.get("FASTEN_LIBRARY")
    if not folder or urlsplit(url).scheme != "https":
        return
    path = file_for(folder, url)
    try:
        stat = path.stat()
        if stat.st_size > 16_000_000 or time.time() - stat.st_mtime > 86400:
            return
        raw = path.read_bytes()
    except OSError:
        return
    if raw.startswith(b"prize_year,"):
        return "text/csv", raw
    if raw.startswith(b"%PDF"):
        return "application/pdf", raw
    if raw.lstrip().startswith(b"<"):
        return "text/html", raw
    if raw.lstrip().startswith((b"{", b"[")):
        return "application/json", raw


def preload(folder, queries):
    """Fetch the engine's public reference candidates without a search account."""
    from search import references
    from web import fetch, FetchError
    from tempfile import NamedTemporaryFile

    Path(folder).mkdir(mode=0o700, parents=True, exist_ok=True)
    urls = dict.fromkeys(doc.url for query in queries for doc in references(query))
    for url in urls:
        if urlsplit(url).scheme != "https":
            continue
        dest = file_for(folder, url)
        try:
            if dest.exists() and time.time() - dest.stat().st_mtime < 86400:
                continue
            final, media, body = fetch(url, max_bytes=16_000_000)
            if media not in {
                "text/html",
                "application/xhtml+xml",
                "application/pdf",
                "text/csv",
                "text/plain",
            }:
                continue
            if urlsplit(final).scheme != "https" or not body:
                continue
            with NamedTemporaryFile(dir=folder, delete=False) as tmp:
                tmp.write(body)
            os.replace(tmp.name, dest)
            print(f"{len(body):>9} bytes  {url}")
        except (FetchError, OSError) as exc:
            print(f"Skipped {url} ({exc})")
        time.sleep(0.2)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Cache public documents referenced by a list of search topics."
    )
    parser.add_argument("queries", nargs="+")
    parser.add_argument("--folder", default=os.environ.get("FASTEN_LIBRARY", ".fasten-library"))
    args = parser.parse_args()
    preload(args.folder, args.queries)
