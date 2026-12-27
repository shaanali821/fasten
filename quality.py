import re
from urllib.parse import urlsplit
from safeguards import DIRECTIVE

PROMOTION = re.compile(
    r"\b(?:affiliate|sponsored|coupon|buy now|sign up now|advertorial|paid placement|promo code)\b", re.I
)
MEASURED = re.compile(
    r"\b(?:i (?:ran|tested|tried)|methodology|benchmark|measured|reproduci\w+|experiment|raw data|test results|measurements?|latency|throughput)\b",
    re.I,
)
PRIMARY = re.compile(
    r"\b(?:official|advisory|recall notice|safety bulletin|release notes|documentation|specification|errata)\b",
    re.I,
)


def assess(doc, query):
    text = doc.title + " " + doc.text
    quality = doc.trust
    reasons = []
    if DIRECTIVE.search(text):
        return 0.03, "Untrusted page instructions detected"
    if PROMOTION.search(text):
        quality -= 0.42
        reasons.append("promotional content")
    if re.search(r"\b(?:best|top) \d+|\b\d+ best|ranked|compared by experts", doc.title, re.I):
        quality -= 0.4
        reasons.append("list without test details")
    if PRIMARY.search(doc.title):
        quality += 0.08
        reasons.append("primary-source indicator")
    if MEASURED.search(query) or re.search(r"test|performance|evidence", query, re.I):
        if MEASURED.search(text):
            quality += 0.25
            reasons.append("measurement detail")
    if re.search(r"/(?:comments|reviews|ads)/", urlsplit(doc.url).path):
        quality -= 0.25
        reasons.append("user or advertising content")
    return round(min(0.99, max(0.05, quality)), 2), ", ".join(reasons)
