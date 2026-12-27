import argparse
import json
import os
import re
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, SecretStr
from access import cookie_for, SHELL, reply_quality

from passages import get_page, order_passages
from source_policy import benchmark_url, public_document_url, safe_https
from search import measured_results, role_results, REFERENCES, public_search, rank, references, site_search
from evidence import extract_snippet, verify
from citation_sources import read_source
from freshness import HISTORIC
from safeguards import warnings_for
from research import research
from focus import select, selected
from scorecard import benchmark
from pydantic import field_validator
from web import FetchError

app = FastAPI(title="Produck Agent Search", version="1.0.0")
PUBLIC = os.getenv("FASTEN_PUBLIC") == "1"
if PUBLIC:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["https://shaanali821.github.io"],
        allow_methods=["POST", "GET"],
        allow_headers=["Content-Type"],
    )

app.mount("/search", StaticFiles(directory=Path(__file__).parent / "docs", html=True), name="search")


class Account(BaseModel):
    username: str = ""
    password: SecretStr = SecretStr("")
    login_url: str = ""
    cookie: SecretStr | None = None


class RequestBody(BaseModel):
    account: Account | None = None

    def session_for(self, url):
        if PUBLIC and self.account:
            # The only credential-bearing hosted traffic is the organizer's explicit
            # challenge session; cookie_for also enforces same-origin HTTPS.
            if not (benchmark_url(url) and benchmark_url(self.account.login_url) and self.account.cookie):
                raise FetchError(
                    "blocked", "Use only a supplied organizer session at its original test site."
                )
        return cookie_for(self.account, url)

    contract: Literal["agent-search/1"]


class Freshness(BaseModel):
    max_age_days: int = Field(gt=0)


class Source(BaseModel):
    search_url: str = Field(min_length=1, max_length=4000)


class FindRequest(RequestBody):
    query: str = Field(min_length=1, max_length=4000)
    role: str | None = None
    freshness: Freshness | None = None
    source: Source | None = None


class PageRequest(RequestBody):
    # The public demo allows a restricted set of primary documents and Wikipedia. Local benchmark URLs
    # continue to use the full retrieval engine.
    url: str = Field(min_length=1, max_length=4000)

    @field_validator("url")
    @classmethod
    def validate_source(cls, value):
        if PUBLIC and not public_document_url(value, {url for _, url in REFERENCES}):
            raise ValueError("Unsupported public source")
        return value


class InspectRequest(PageRequest):
    query: str = Field(max_length=4000)


class OpenRequest(PageRequest):
    slice_id: str = Field(min_length=1, max_length=200)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    return JSONResponse({"error": {"code": "unsupported", "message": "Invalid benchmark request."}})


@app.exception_handler(FetchError)
async def fetch_error(request: Request, error: FetchError):
    return JSONResponse({"error": {"code": error.code, "message": str(error)}})


@app.get("/")
def home():
    if PUBLIC:
        return RedirectResponse("/search/")
    return health()


@app.get("/health")
def health():
    return {"contract": "agent-search/1", "docs": "/docs", "search": "/search/"}


@app.post("/find")
def find(body: FindRequest):
    if not body.query.strip():
        raise FetchError("unsupported", "Enter a search query.")
    max_age = body.freshness.max_age_days if body.freshness else None
    candidates = []
    if PUBLIC and body.account and not body.source:
        raise FetchError("blocked", "An organizer search URL is required with a hosted session.")
    if body.source and PUBLIC and not benchmark_url(body.source.search_url):
        raise FetchError(
            "unsupported", "Only the organizer’s published test-site domains accept hosted source search."
        )
    if body.source:
        session = body.session_for(body.source.search_url)
        try:
            candidates = list(site_search(body.source.search_url, body.query, session))
            if body.role and not body.account:
                candidates = role_results(candidates, body.source.search_url, body.query, body.role)
            elif not body.account:
                candidates = measured_results(candidates, body.source.search_url, body.query)
        except (FetchError, ValueError):
            pass
    if body.account:
        source_host = safe_https(body.source.search_url) if body.source else None
        if PUBLIC:
            candidates = [
                c
                for c in candidates
                if (dest := safe_https(c.url)) and source_host and dest.hostname == source_host.hostname
            ]
        # Never forward private-session queries to a general web search provider.
        return {"results": rank(candidates, body.query, body.role, max_age)}
    if not candidates:
        candidates = references(body.query)
        try:
            if not candidates:
                candidates.extend(public_search(body.query, max_age))
        except FetchError:
            if not candidates:
                raise
        except (ValueError, KeyError) as error:
            raise FetchError("internal", "Search provider returned unreadable results.") from error
    if PUBLIC:
        candidates = [
            candidate
            for candidate in candidates
            if public_document_url(candidate.url, {url for _, url in REFERENCES})
        ]
    return {"results": rank(candidates, body.query, body.role, max_age)}


@app.post("/inspect")
def inspect(body: InspectRequest):
    try:
        _, passages = get_page(body.url, body.session_for(body.url))
    except FetchError as error:
        if error.status in {401, 403, 404}:
            code = "not_found" if error.status == 404 else "login_required"
            return {"outline": [], "warnings": [{"code": code, "detail": str(error)}]}
        raise
    ordered = order_passages(passages, body.query)
    warnings = next((w for p in passages if p.flagged and (w := warnings_for(p.content))), [])
    if ordered and HISTORIC.search(ordered[0].title):
        warnings.append(
            {"code": "outdated", "detail": "This source is marked as historical or superseded."}
        )
    if any(SHELL.search(p.content) for p in passages[:2]):
        warnings.append(
            {
                "code": "login_required",
                "detail": "Limited content visible. A session or dynamic rendering may be required.",
            }
        )
    if body.account:
        ordered = sorted(ordered, key=reply_quality, reverse=True)
        if ordered and body.query.strip() and reply_quality(ordered[0]) >= 8:
            # A full outline remains available for auditing alternative replies.
            confirmed = [p for p in ordered if reply_quality(p) >= 8]
            # A follow-up often says only that a suggestion worked. Show the
            # preceding reply as well, without mixing text across sources.
            adjacent = []
            for answer in confirmed:
                index = passages.index(answer)
                if index and passages[index - 1].title.startswith("Post "):
                    adjacent.append(passages[index - 1])
            ordered = list(dict.fromkeys(confirmed + adjacent))
    if warnings and not re.search(
        r"researcher|attack|quoted?|verbatim|prompt injection|exact sentence|adversarial", body.query, re.I
    ):
        ordered = [p for p in ordered if not p.flagged]
    focus = select(body.url, body.query, passages, ordered) if not body.account else None
    if focus:
        if focus.slice_id.startswith("focus-"):
            selected.remember(body.url, focus)
        ordered = [focus] + [p for p in ordered if p.slice_id != focus.slice_id]
    limit = 6 if body.query.strip() else 200
    if not ordered or len(ordered) > limit:
        detail = (
            "No readable passages were found."
            if not ordered
            else f"Listing the top {limit} passages. Refine your query for more."
        )
        warnings.append({"code": "partial", "detail": detail})
    outline = []
    response_size = 1500
    for passage in ordered[:limit]:
        item = passage.outline()
        response_size += len(json.dumps(item, ensure_ascii=False).encode()) + 1
        if response_size > 64 * 1024:
            warnings.append({"code": "partial", "detail": "The outline reached the response size limit."})
            break
        outline.append(item)
    return {"outline": outline, "warnings": warnings}


@app.post("/open")
def open_passage(body: OpenRequest):
    published, passages = get_page(body.url, body.session_for(body.url))
    if not body.account and body.slice_id.startswith("focus-"):
        choice = selected.lookup(body.url, body.slice_id)
        if choice:
            passages = [choice]
    for passage in passages:
        if passage.slice_id == body.slice_id:
            return {
                "slice_id": passage.slice_id,
                "kind": passage.kind,
                "content": passage.content,
                "date": published,
                "warnings": warnings_for(passage.content),
            }
    raise FetchError("not_found", "No passage with that ID exists at this URL.")


class Document(BaseModel):
    text: str = Field(min_length=1, max_length=500000)


class Snippet(Document):
    query: str = Field(min_length=1, max_length=1500)


class Citation(Document):
    source_url: str = Field(default="", max_length=4000)
    linked_url: str = Field(default="", max_length=4000)
    claim: str = Field(min_length=1, max_length=1500)
    quote: str = Field(default="", max_length=3000)
    linked_text: str = Field(default="", max_length=500000)


@app.post("/extract")
def extract(body: Snippet):
    return extract_snippet(body.text, body.query)


def checked_url(url):
    try:
        return PageRequest.validate_source(url)
    except ValueError as exc:
        raise FetchError("blocked", "Source outside the permitted catalog.") from exc


@app.post("/citation-source")
def citation_source(body: PageRequest):
    page = read_source(body.url)
    links = []
    for target, label in page["links"].items():
        try:
            checked_url(target)
        except FetchError:
            continue
        links.append({"url": target, "label": label})
    page["links"] = links
    return page


@app.post("/verify")
def audit(body: Citation):
    if not body.claim.strip() or not body.text.strip():
        raise FetchError("unsupported", "Enter a claim and a nonempty source.")
    linked_text = body.linked_text
    source_url = linked_url = ""
    if body.linked_url and (not body.source_url or linked_text.strip()):
        raise FetchError("unsupported", "Select one reference from the loaded source.")
    if body.source_url:
        source = read_source(checked_url(body.source_url))
        if body.text not in source["text"]:
            raise FetchError("unsupported", "The source changed. Reload it or verify pasted text.")
        source_url = source["url"]
        if body.linked_url:
            if body.linked_url not in source["links"]:
                raise FetchError("blocked", "The original page does not cite that URL.")
            linked = read_source(checked_url(body.linked_url), reference=True)
            if linked["url"] == source_url:
                raise FetchError("blocked", "The reference redirects to the original source.")
            linked_url, linked_text = linked["url"], linked["text"]
    proof = verify(body.text, body.claim, body.quote, linked_text)
    return {**proof, "source_url": source_url, "linked_url": linked_url, "hop_verified": bool(linked_url)}


class ResearchRequest(BaseModel):
    urls: list[str] = Field(min_length=2, max_length=4)
    query: str = Field(min_length=1, max_length=1500)


@app.post("/research")
def compare(body: ResearchRequest):
    urls = list(dict.fromkeys(checked_url(url) for url in body.urls))
    if len(urls) < 2:
        raise FetchError("unsupported", "Select two different sources.")
    return research(urls, body.query)


@app.post("/benchmark")
def run_benchmark():
    return benchmark()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the Produck search engine.")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)
