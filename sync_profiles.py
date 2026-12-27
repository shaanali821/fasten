"""Export public profile slices from an operator's hosted Fasten deployment."""

import argparse
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen
from urllib.parse import urlsplit
from laureates import ROOT, PROFILES
from library_index import file_for


def export(base, url, folder):
    def call(method, **fields):
        payload = json.dumps(dict(contract="agent-search/1", url=url, **fields)).encode()
        req = Request(
            base.rstrip("/") + "/" + method, data=payload, headers={"Content-Type": "application/json"}
        )
        with urlopen(req, timeout=30) as res:
            return json.loads(res.read(128000))

    parts = []
    for item in call("inspect", query="")["outline"]:
        if item["kind"] != "section" or item["slice_id"].startswith("focus-"):
            continue
        if item["title"].lower() in ("facts", "biographical") or (
            url.endswith("/summary/") and not item["title"].startswith("Nobel Prizes ")
        ):
            block = call("open", slice_id=item["slice_id"])
            if not block["warnings"] and block["slice_id"] == item["slice_id"]:
                parts.append(dict(item, content=block["content"]))
    if not parts:
        return False
    with NamedTemporaryFile("w", dir=folder, delete=False) as f:
        json.dump(dict(url=url, passages=parts), f)
    os.replace(f.name, file_for(folder, url))
    return True


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base")
    p.add_argument("folder", type=Path)
    args = p.parse_args()
    if urlsplit(args.base).scheme != "https":
        p.error("Choose an HTTPS deployment")
    args.folder.mkdir(exist_ok=True, parents=True, mode=0o700)
    urls = set()
    for records in PROFILES.values():
        for record in records:
            urls.add(ROOT + record + "/facts/")
            if record.startswith("medicine/"):
                urls.add(ROOT + record + "/biographical/")
                urls.add(ROOT + record.rsplit("/", 1)[0] + "/summary/")
    for url in sorted(urls):
        try:
            print("Saved" if export(args.base, url, args.folder) else "Unavailable", url)
        except (KeyError, ValueError, OSError) as e:
            print("Unavailable", url, type(e).__name__)
