"""Read encyclopedia pages in document order, retaining column context."""

from lxml import html
import re
import textwrap
from safeguards import HIDDEN


def normalize(element):
    return " ".join(" ".join(element.itertext()).split())


def article(body):
    root = html.fromstring(body, parser=html.HTMLParser(encoding="utf-8", no_network=True))
    headings = root.xpath("//h1|//title")
    heading = normalize(headings[0]) if headings else "Introduction"
    for el in root.xpath(
        '//script|//style|//nav|//sup|//footer|//noscript|//*[@hidden or @aria-hidden="true" or contains(@class,"navbox") or contains(@class,"mw-editsection") or contains(@class,"sortkey") or contains(@class,"reference-text")]'
    ):
        el.drop_tree()
    for el in root.xpath("//*[@style]"):
        if HIDDEN.search(el.get("style", "")):
            el.drop_tree()
    main = root.xpath('//*[@id="mw-content-text"]|//main')
    doc = main[-1] if main else root
    for node in doc.iter("h2", "h3", "h4", "p", "table", "li"):
        if next(node.iterancestors("table", "li", "figure"), None) is not None:
            continue
        if node.tag.startswith("h"):
            heading = normalize(node)
        elif node.tag == "table":
            if not re.search(r"wiki(table|sortable)|infobox|sortable", node.get("class", "")):
                continue
            captions = node.xpath("./caption")
            title = normalize(captions[0]) if captions else heading
            head = []
            rows = []
            for tr in node.xpath("./tbody/tr|./tr|./thead/tr"):
                cells = tr.xpath("./th|./td")
                fields = [normalize(c)[:360] for c in cells]
                if not any(fields):
                    continue
                line = " | ".join(fields)[:1300]
                if not rows and all(c.tag == "th" for c in cells) and len(head) < 3:
                    head.append(line)
                else:
                    rows.append(line)
            for i in range(0, len(rows), 7):
                yield "table", title, "\n".join(head + rows[i : i + 7])[:3600]
        else:
            text = normalize(node)
            if len(text) > 40:
                yield from (("section", heading, part) for part in textwrap.wrap(text, 1250))
