import re
from functools import lru_cache
from datetime import date, datetime

MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
DATED = re.compile(rf"\b(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}} {MONTHS} \d{{4}}|{MONTHS} \d{{1,2}},? \d{{4}})\b", re.I)
HISTORIC = re.compile(r"\b(?:archived?|obsolete|outdated|superseded|withdrawn|deprecated)\b", re.I)
RECENT = re.compile(r"\b(?:newest|latest|current|recent|now|today)\b", re.I)


@lru_cache(maxsize=512)
def parse_date(text):
    match = DATED.search(text or "")
    if match:
        for fmt in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"):
            try:
                return datetime.strptime(match[0].replace(",", ""), fmt).date()
            except ValueError:
                continue
    return None


def recency(query, title, published):
    target = parse_date(query) or date.today()
    score = -1.7 if HISTORIC.search(title) and not HISTORIC.search(query) else 0
    stamp = parse_date(published) or parse_date(title)
    if stamp:
        if stamp > target:
            return score - 3
        if RECENT.search(query) or parse_date(query):
            score += 2 / (1 + (target - stamp).days / 180)
    return score
