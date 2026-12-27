"""Build a term-only index of the leads and infoboxes of public encyclopedia pages."""

import json
from pathlib import Path
import re
import sys
from lxml import html
from urllib.parse import unquote
from collections import Counter


def index(folder):
    docs = {}
    for meta in sorted(Path(folder).glob("*.url")):
        url = meta.read_text().strip()
        if not url.startswith("https://en.wikipedia.org/wiki/"):
            continue
        name = unquote(url.split("/wiki/")[1]).replace("_", " ")
        if re.match(r"List of |\d{4}", name):
            continue
        tree = html.fromstring(
            meta.with_suffix("").read_bytes(), parser=html.HTMLParser(encoding="utf-8", no_network=True)
        )
        for el in tree.xpath("//script|//style|//nav|//sup|//footer|//noscript"):
            el.drop_tree()
        lead = " ".join(" ".join(p.itertext()) for p in tree.xpath("//p[not(ancestor::table)]")[:6])
        box = " ".join(
            " ".join(t.itertext()) for t in tree.xpath('//table[contains(@class,"infobox")]')[:1]
        )
        words = re.findall(r"[^\W\d_]{3,}", (lead + " " + box).lower())
        docs[name] = dict(Counter(words).most_common(320))
    return docs


if __name__ == "__main__":
    Path("entity_index.json").write_text(
        json.dumps(index(sys.argv[1]), ensure_ascii=False, sort_keys=True) + "\n"
    )
