"""Build a traceable evidence set across independently selected pages."""
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

from evidence import extract_snippet
from passages import get_page, order_passages
from safeguards import DIRECTIVE
from search import terms
from web import FetchError


def evidence_for(url, query):
    started = perf_counter()
    try:
        published, passages = get_page(url)
        ordered = order_passages(passages, query)
        for passage in ordered[:8]:
            if DIRECTIVE.search(passage.content):
                continue
            excerpt = extract_snippet(passage.content, query)
            if excerpt["quote"]:
                return dict(url=url, title=passage.title, date=published, slice_id=passage.slice_id,
                            **excerpt, ms=round((perf_counter()-started)*1000))
    except FetchError as exc:
        return {"url": url, "error": str(exc)}
    return {"url": url, "error": "No matching safe excerpt."}


def research(urls, query):
    urls = list(dict.fromkeys(urls))
    with ThreadPoolExecutor(max_workers=3) as pool:
        evidence = list(pool.map(lambda url: evidence_for(url, query), urls))
    sources = [item for item in evidence if item.get("quote")]
    links = []
    for i, left in enumerate(sources):
        for right in sources[i+1:]:
            shared = set(terms(left["quote"])) & set(terms(right["quote"]))
            shared = {token for token in shared if len(token) > 3 or token.isdigit()}
            if shared:
                links.append(dict(sources=[left["url"], right["url"]], shared=sorted(shared)[:10]))
    return dict(evidence=evidence, connections=links,
                summary="\n".join(f"[{i}] {item['quote']}" for i, item in enumerate(evidence, 1) if "quote" in item))
