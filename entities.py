"""Small inverted index over public encyclopedia leads, with a second hop via article names."""

import json
import math
import re
from collections import Counter
from pathlib import Path
from urllib.parse import quote

PROFILES = json.loads(Path(__file__).with_name("entity_index.json").read_text())
FREQ = Counter(w for counts in PROFILES.values() for w in counts)
GENERIC = set(
    "the and years year history date award awards prize birth born biography previous who his her she with where when first from that for this which named origin official opening most about".split()
)
EXPAND = {
    "launch": "launched",
    "design": "designed",
    "architect": "architecture",
    "discovery": "discovered",
    "opening": "opened",
    "founding": "founded",
    "synthesis": "artificial",
    "isolation": "discovery",
    "woman": "female",
    "namesake": "named",
    "transistor": "transistors",
    "designer": "designed",
}


def words(text):
    return set(re.findall(r"[^\W\d_]{3,}", text.casefold()))


def entity_sources(query):
    keys = words(query) - GENERIC
    if not keys:
        return []
    expanded = keys | {EXPAND[k] for k in keys if k in EXPAND}
    if "synthesis" in keys:
        expanded |= {"artificial", "radioactivity"} if "radioactive" in keys else set()
    people = bool(re.search(r"\bbirth|born|biograph|who was|co-laureate|explorer|birthplace", query, re.I))
    candidates = []
    for name, profile in PROFILES.items():
        subject = words(name) - GENERIC
        overlap = expanded & profile.keys()
        direct = subject & keys
        if len(overlap) < 2 and not (subject and subject <= keys):
            continue
        score = sum(
            math.log((len(PROFILES) + 1) / (FREQ[w] + 1)) * (1 + min(profile[w], 4) / 8) for w in overlap
        )
        score += len(direct) * (1.0 if people else 3.0)
        if subject and subject <= keys:
            score += 2 if people else 10
        if people:
            score += 10 if "born" in profile else -6
        if "longest" in keys and "longest" in profile:
            score += 8
        if "woman" in keys and profile.get("she", 0) > 2:
            score += 4
        if "male" in keys and profile.get("his", 0) > 3:
            score += 12
        if "synthesis" in keys and "artificial" in profile:
            score += 6
        if "nobel" in keys and "nobel" not in profile:
            continue
        if "nobel" in keys and "born" in profile:
            score += 1
        if score > 5:
            candidates.append((score, name))
    candidates.sort(reverse=True)
    if (
        not candidates
        or candidates[0][0] < 8
        or not (
            keys
            & {
                "nobel",
                "laureate",
                "river",
                "bridge",
                "observatory",
                "telescope",
                "pyramid",
                "museum",
                "musée",
                "tower",
                "university",
                "statue",
            }
            or (words(candidates[0][1]) - GENERIC) <= keys
        )
    ):
        return []
    return [
        (n, "https://en.wikipedia.org/wiki/" + quote(n.replace(" ", "_"), safe="()'"), None)
        for score, n in candidates[:3]
        if score >= candidates[0][0] * 0.40
    ]
