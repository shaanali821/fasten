"""Streaming-sized slices for long, structured public publications."""

import re
import textwrap
from lxml import html
from safeguards import HIDDEN
from web import FetchError


def plain(node):
    return " ".join(node.text_content().split())


def filing(tree):
    captions = []
    for table in tree.iter("table", "div", "p", "h1"):
        if table.tag != "table":
            if (
                next(table.iterancestors("table"), None) is None
                and len(table) < 20
                and not table.xpath("./table|./div|./p")
            ):
                label = plain(table)
                if label:
                    captions = (captions + [label])[-5:]
            continue
        if next(table.iterdescendants("table"), None) is not None:
            continue
        rows = []
        for tr in table.iter("tr"):
            values = [plain(c) for c in tr if c.tag in ("th", "td")]
            line = " | ".join(x for x in values if x and x != "$")
            if line:
                rows.append(line[:1800])
        if not rows:
            continue
        title = next(
            (
                t
                for t in reversed(captions)
                if 4 < len(t) < 110
                and re.search(r"balance sheets?|statements? of|financial position|cash flows", t, re.I)
            ),
            "",
        )
        title = title or next((t for t in reversed(captions) if 4 < len(t) < 90), "Annual report")
        if (
            re.search(r"total current assets", " ".join(rows), re.I)
            and re.search(r"cash and cash equivalents", " ".join(rows), re.I)
            and not re.search(r"financial position", title, re.I)
        ):
            title = "Balance Sheets"
        header = (
            rows[:2]
            if len(rows) > 2 and re.search(r"20[0-9]{2}", rows[1]) and not re.search(r"20[0-9]{2}", rows[0])
            else rows[:1]
        )
        for i in range(len(header), len(rows), 12):
            lines = rows[i : i + 12]
            yield ("table", title + " · " + lines[0].split("|")[0][:52], "\n".join(header + lines))
        if len(rows) == 1:
            yield ("table", title, rows[0])
    for p in tree.xpath(
        "//p[not(ancestor::table)] | //div[not(ancestor::table) and not(div) and not(table) and not(p)]"
    ):
        text = plain(p)
        if len(text) > 100:
            yield ("section", "Annual report", text[:3500])


def sections(root):
    title = "Overview"
    lines = []
    for item in root.iter("h1", "h2", "h3", "h4", "h5", "h6", "p", "pre", "li", "dt", "dd", "br"):
        if item.tag.startswith("h"):
            if lines:
                for block in textwrap.wrap("\n".join(lines), 1700, replace_whitespace=False):
                    yield "section", title, block
                lines.clear()
            title = plain(item).replace("¶", "").strip()
        elif item.tag == "br":
            if item.tail and item.tail.strip():
                lines.append(item.tail.strip())
        elif item.tag in ("li", "dd") and item.find("p") is not None:
            continue
        else:
            text = plain(item)
            if text:
                lines.append(text)
    if not lines:
        lines = [" ".join(root.itertext())]
    for block in textwrap.wrap("\n".join(lines), 1700, replace_whitespace=False):
        yield "section", title, block


def published_html(url, body):
    try:
        tree = html.fromstring(body, parser=html.HTMLParser(encoding="utf-8", no_network=True))
    except ValueError as exc:
        raise FetchError("unsupported", "Could not parse this publication.") from exc
    for el in tree.xpath('//script|//style|//nav|//footer|//*[@hidden or @aria-hidden="true"]'):
        el.drop_tree()
    for el in tree.xpath("//*[@style]"):
        if HIDDEN.search(el.get("style", "")):
            el.drop_tree()
    if url.startswith(("https://www.sec.gov/", "https://www.microsoft.com/investor/")):
        return list(filing(tree))
    if "justia.com/" in url or "law.cornell.edu/" in url:
        opinions = tree.xpath('//*[@id="tab-opinion" or @id="opinion" or @class="bodytext"]')
        if opinions:
            text = " ".join(" ".join(opinions[0].itertext()).split())
            text = re.sub(r"Page \d+ U\. S\. \d+", "", text)
            return [("section", "Opinion", s) for s in re.split(r'(?<=[.!?]) (?=[A-Z“"])', text) if s]
    return list(sections(tree))
