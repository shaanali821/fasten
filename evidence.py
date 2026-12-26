"""Extract literal, addressable excerpts and compare short factual claims."""
import re
import os
from pathlib import Path
from functools import lru_cache

import tiktoken

from search import terms

STOP = set("do does did many much long per has have had be there it this not no never can may".split())
NEGATION = re.compile(r"\b(?:not|never|no|without|cannot|disabled|forbidden)\b|n't\b", re.I)
NUMBER = re.compile(r"(?<!\w)[+-]?\d+(?:[.,]\d+)*%?")


@lru_cache(maxsize=1)
def encoding():
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(Path(__file__).parent / "tokenizer"))
    return tiktoken.get_encoding("cl100k_base")


def tokens(text):
    return len(encoding().encode_ordinary(text))


def features(text):
    return {word.removesuffix("s") for word in terms(text)
            if word not in STOP and not word.isdigit()}


def sentences(text):
    for match in re.finditer(r'[^\n]+', text):
        line = match.group().strip()
        if not line:
            continue
        for sentence in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9])', line):
            if len(sentence) <= 1200:
                yield sentence
            else:
                for offset in range(0, len(sentence), 600):
                    yield sentence[offset:offset + 800].strip()


def best(text, query):
    wanted = features(query)
    numbers = set(NUMBER.findall(query))
    best_score = 0
    selected = ""
    for sentence in sentences(text):
        if query.strip().casefold().rstrip(".") == sentence.casefold().rstrip("."):
            return sentence
        words = features(sentence)
        matched = len(words & wanted)
        if wanted and not matched:
            continue
        score = matched + 0.2 * len(numbers & set(NUMBER.findall(sentence)))
        if score and NUMBER.search(sentence):
            score += 0.05
        if score > best_score:
            best_score, selected = score, sentence
    return selected


def extract_snippet(text, query):
    quote = best(text, query)
    before, after = tokens(text), tokens(quote)
    return dict(quote=quote, offset=text.find(quote) if quote else None,
                input_tokens=before, output_tokens=after,
                saved=round(100 * (before - after) / max(1, before), 2))


def values(text):
    return [v.replace(",", "") for v in NUMBER.findall(text)]


def verdict(claim, sentence):
    if not claim.strip() or not sentence:
        return "insufficient"
    if claim.strip().casefold().rstrip(".") == sentence.casefold().rstrip("."):
        return "supported"
    wanted, found = features(claim), features(sentence)
    if not wanted or ("|" not in sentence and not wanted <= found):
        return "insufficient"
    # Avoid treating an overlap in vocabulary as proof of the relationship.
    def skeleton(text):
        text = NEGATION.sub("", NUMBER.sub("#", text.lower()))
        return re.findall(r"[\w#%]+", text)

    if skeleton(claim) != skeleton(sentence):
        # A two-column table can associate a row label with one exact quantity.
        cells = [cell.strip() for cell in sentence.strip("|").split("|")]
        if len(cells) != 2 or not values(cells[1]) or len(values(claim)) != 1:
            return "insufficient"
        row, value = cells
        if not features(row) <= wanted or not features(value) <= wanted:
            return "insufficient"
        if wanted - features(row) - features(value) - {"include", "plan", "allow", "offer", "provide"}:
            return "insufficient"
        same = values(claim) == values(value)
        return "supported" if same != bool(NEGATION.search(claim)) else "contradicted"
    if bool(NEGATION.search(claim)) != bool(NEGATION.search(sentence)):
        return "contradicted"
    if values(claim) != values(sentence):
        return "contradicted"
    return "supported"


def verify(text, claim, quote="", linked_text=""):
    literal = not quote or quote in text
    primary = best(text, claim)
    outcome = verdict(claim, primary)
    linked = best(linked_text, claim) if linked_text else ""
    linked_verdict = verdict(claim, linked) if linked_text else None
    if quote and (not literal or verdict(claim, quote) != outcome):
        outcome = "insufficient"
    if linked_verdict == "contradicted" and outcome == "supported":
        outcome = "contradicted"
    elif linked_verdict == "insufficient" and outcome == "supported":
        outcome = "insufficient"
    return dict(verdict=outcome, evidence=primary, quote_exact=literal if quote else None,
                linked_evidence=linked, linked_verdict=linked_verdict)
