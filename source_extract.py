"""Extract compact, cited text blocks from technical manuals and legal opinions."""

import re
import textwrap
from lxml import html
from safeguards import HIDDEN, DIRECTIVE

TECH = (
    "https://aws.amazon.com/",
    "https://docs.aws.amazon.com/",
    "https://cloud.google.com/",
    "https://docs.cloud.google.com/",
    "https://developers.cloudflare.com/",
)
FACETS = {
    "pricing": (
        r"free tier provides [0-9,]+ (?:million )?requests per month",
        r"free tier (?:includes|offers|provides)|million (?:free )?requests (?:free|per month|and)|requests .{0,40}free per month",
        r"minimum (?:monthly )?(?:fee|charge)|minimum of",
        r"per additional million",
        r"free tier",
        r"request-based billing",
    ),
    "limits": (
        r"configure memory between",
        r"function memory allocation|\bvCPU\s*\|.{1,14}GiB|^Memory\s*\|",
        r"CPU time per HTTP request|^CPU time\s*\|",
        r"CPU time.{1,120}seconds",
    ),
    "security": (
        r"boundary enforced|isolates? (?:per|for|to|are)|different isolates|separate isolate|isolated from|isolate per",
        r"(?:patched|patch|fix|update|bugs?).{0,200}(?:hours?|minutes?)",
        r"\(Optional\).{0,200}customer managed key",
        r"by default, Lambda uses an AWS managed key",
        r"customer managed key",
        r"customer managed key.{0,150}environment variables",
        r"server-side encryption",
    ),
}


def clean_text(el):
    return " ".join(" ".join(el.itertext()).split())


def technical(url, body):
    tree = html.fromstring(body, parser=html.HTMLParser(encoding="utf-8", no_network=True))
    for el in tree.xpath(
        '//nav|//script|//style|//button|//aside|//svg|//footer|//form|//noscript|//*[@hidden or @aria-hidden="true"]'
    ):
        el.drop_tree()
    for el in tree.xpath("//*[@style]"):
        if HIDDEN.search(el.get("style", "")):
            el.drop_tree()
    area = tree.xpath("//article|//main")
    main = area[0] if area else tree
    heading = clean_text(tree.xpath("//title")[0]) if tree.xpath("//title") else "Documentation"
    blocks = []
    for node in main.iter("p", "tr", "li", "h1", "h2", "h3", "h4", "div", "dd"):
        if node.tag.startswith("h"):
            heading = clean_text(node)[:120]
            continue
        if node.tag != "tr" and next(node.iterancestors("table", "p"), None) is not None:
            continue
        if node.tag == "div" and (
            not node.text or len(node.text.strip()) < 32 or node.xpath("./div|./p|./table")
        ):
            continue
        text = clean_text(node)
        if node.tag == "tr":
            text = " | ".join(clean_text(c) for c in node.xpath("./td|./th"))
            table = next(node.iterancestors("table"), None)
            if table is not None:
                headers = table.xpath(".//tr[1]/th")
                if headers and node.xpath("./td"):
                    text = " | ".join(clean_text(c) for c in headers) + "\n" + text
        if len(text) < 6 or len(text) > 5000 or DIRECTIVE.search(text):
            continue
        blocks.append(("table" if node.tag == "tr" else "section", heading, text))
    topic = (
        "pricing"
        if "pricing" in url
        else "limits"
        if ("limit" in url or "configuration-memory" in url)
        else "security"
    )
    chosen = []
    for pattern in FACETS[topic]:
        hits = []
        for i, (_, title, text) in enumerate(blocks):
            m = re.search(pattern, text, re.I | re.M)
            if m:
                excerpt = text[max(0, m.start() - 300) : m.end() + 205]
                hits.append((i, excerpt))
        if "vCPU" in pattern:
            hits = hits[::-1]
        if "hours?" in pattern:
            hits.sort(key=lambda x: ("patch gap" not in x[1].lower(), "hours" not in x[1].lower()))
        for i, excerpt in hits[:3]:
            if excerpt not in chosen:
                chosen.append(excerpt)
                break
    if "aws.amazon.com/lambda" in url and chosen:
        if topic == "pricing":
            primary = [
                text
                for _, title, text in blocks
                if re.search(
                    r"event functions.{0,450}free tier|free tier provides [0-9,]+ (?:million )?requests per month",
                    text,
                    re.I,
                )
            ]
            if primary:
                chosen = [
                    sentence
                    for block in primary[:2]
                    for sentence in re.split(r"(?<=\.)\s+", block)
                    if re.search("event functions|free tier", sentence, re.I)
                ]
        elif topic == "security":
            chosen = [
                text
                for _, title, text in blocks
                if re.search(
                    "If you prefer, you can provide|By default, Lambda uses|optional.{0,150}at rest",
                    text,
                    re.I,
                )
            ][:3] or chosen
        chosen = [clean_text(tree.xpath("//title")[0])] + chosen if tree.xpath("//title") else chosen
    if chosen:
        yield "section", topic.title() + " excerpts", "\n…\n".join(chosen)
    yield from blocks


def release_page(url, body):
    tree = html.fromstring(body, parser=html.HTMLParser(encoding="utf-8", no_network=True))
    for n in tree.xpath("//nav|//script|//style|//aside|//footer|//header|//button"):
        n.drop_tree()
    title = clean_text(tree.xpath("//title")[0]) if tree.xpath("//title") else "Release"
    content = tree.xpath('//article|//main|//*[@id="content"]')
    text = clean_text(content[0] if content else tree)
    for block in textwrap.wrap(text, 1200):
        yield "section", title, block
