"""Search the TidyTuesday Nobel Prize archive by topic, birth place and co-award."""

import csv
import io
import math
import re
from collections import Counter

URL = "https://raw.githubusercontent.com/rfordatascience/tidytuesday/main/data/2019/2019-05-14/nobel_winners.csv"


def records(data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    seen = set()
    for row in reader:
        key = (row["prize"], row["laureate_id"])
        if key in seen:
            continue
        seen.add(key)
        fields = [row["prize"], row["full_name"]]
        if row["birth_date"] != "NA":
            fields.extend([row["birth_date"], row["birth_city"], row["birth_country"]])
        if row["motivation"] != "NA":
            fields.append(row["motivation"])
        yield "table", row["prize"] + " · " + row["full_name"], " | ".join(fields)


def matches(query, passages):
    terms = set(re.findall(r"[^\W_]{3,}", query.lower())) - set(
        "nobel prize date birth first born later year shared award laureate who the and".split()
    )
    hits = [terms & set(re.findall(r"[^\W_]{3,}", p.content.lower())) for p in passages]
    freq = Counter(t for h in hits for t in h)
    scores = [sum(math.log(1 + len(passages) / freq[t]) for t in h) for h in hits]
    best = sorted(range(len(scores)), key=lambda i: -scores[i])[:3]
    if not best or not scores[best[0]]:
        return []
    anchors = {passages[i].title.split(" · ")[0] for i in best if scores[i] >= scores[best[0]] * 0.72}
    group = [p for p in passages if p.title.split(" · ")[0] in anchors]
    names = {p.title.split(" · ")[-1] for p in group}
    repeat = [p for p in passages if p.title.split(" · ")[-1] in names and p not in group]
    return [p.content for p in (group + repeat)[:10]]


# Publisher paths for profiles in the encyclopedia index. Multiple entries
# for one subject distinguish editions and fields. Text stays with the source.
ROOT = "https://www.nobelprize.org/prizes/"
PROFILES = {
    "Marie Curie": ["physics/1903/marie-curie", "chemistry/1911/marie-curie"],
    "Pierre Curie": ["physics/1903/pierre-curie"],
    "Irène Joliot-Curie": ["chemistry/1935/joliot-curie"],
    "Frédéric Joliot-Curie": ["chemistry/1935/joliot-fred"],
    "Alexander Fleming": ["medicine/1945/fleming"],
    "Ernst Chain": ["medicine/1945/chain"],
    "Howard Florey": ["medicine/1945/florey"],
    "Henry Dunant": ["peace/1901/dunant"],
    "Frédéric Passy": ["peace/1901/passy"],
    "International Committee of the Red Cross": [
        "peace/1917/red-cross",
        "peace/1944/red-cross",
        "peace/1963/red-cross",
    ],
    "William Shockley": ["physics/1956/shockley"],
    "John Bardeen": ["physics/1956/bardeen", "physics/1972/bardeen"],
    "Walter Brattain": ["physics/1956/brattain"],
    "Subrahmanyan Chandrasekhar": ["physics/1983/chandrasekhar"],
}


def profiles(name, query):
    paths = PROFILES.get(name, [])
    words = set(re.findall(r"\w+", query.lower()))
    subject = [path for path in paths if path.split("/")[0] in words]
    paths = subject or paths
    if words & {"later", "latest", "last"}:
        paths = paths[::-1]
    if "first" in words:
        paths = paths[:1]
    for path in paths:
        field, year, slug = path.split("/")
        yield f"{name} · Nobel Prize {field.title()} {year} · Facts", ROOT + path + "/facts/"
