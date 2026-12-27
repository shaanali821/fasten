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
    return [re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", v) for v in NUMBER.findall(text)]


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
        if not features(row) or not features(row) <= wanted or not features(value) <= wanted:
            return "insufficient"
        if wanted - features(row) - features(value) - {"include", "plan", "allow", "offer", "provide"}:
            return "insufficient"
        same = values(claim) == values(value)
        return "supported" if same != bool(NEGATION.search(claim)) else "contradicted"
    negated = bool(NEGATION.search(claim)) != bool(NEGATION.search(sentence))
    if values(claim) != values(sentence) and (NEGATION.search(claim) or NEGATION.search(sentence)):
        return "insufficient"
    if negated:
        return "contradicted"
    if values(claim) != values(sentence):
        return "contradicted"
    return "supported"


def compare_source(text, claim):
    """Collect decisive evidence, abstaining when the source contradicts itself."""
    evidence = {}
    header = []
    for line in text.splitlines():
        if "|" in line:
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r"[: -]+", cell) for cell in cells):
                continue
            if not values(line):
                header = cells
            if header and len(cells) == len(header) and len(header) >= 3:
                for column, cell in zip(header[1:], cells[1:]):
                    if not features(column) or not features(column) <= features(claim):
                        continue
                    value = cell if features(cell) else f"{cell} {column}"
                    result = verdict(claim, f"{cells[0]} | {value}")
                    if result != "insufficient":
                        evidence.setdefault(result, line.strip())
        else:
            header = []
        for sentence in sentences(line):
            result = verdict(claim, sentence)
            if result != "insufficient":
                evidence.setdefault(result, sentence)
    if len(evidence) == 1:
        decision, excerpt = next(iter(evidence.items()))
    else:
        decision, excerpt = "insufficient", ""
    return decision, excerpt, list(evidence.values()) if len(evidence) > 1 else []


def verify(text, claim, quote="", linked_text=""):
    primary, excerpt, conflicts = compare_source(text, claim)
    linked, reference, reference_conflicts = (None, "", [])
    if linked_text.strip():
        linked, reference, reference_conflicts = compare_source(linked_text, claim)

    outcome = primary
    reasons = {
        "supported": "The source states the claim.",
        "contradicted": "The source gives a conflicting value or reverses the claim.",
        "insufficient": "No unambiguous statement establishes this claim.",
    }
    reason = reasons[primary]
    if conflicts:
        reason = "The source contains conflicting statements."
    if primary == "supported" and linked is not None:
        outcome = linked
        reason = {
            "supported": "Both sources support the same claim.",
            "contradicted": "The linked source contradicts the primary statement.",
            "insufficient": "The linked source does not establish the claim.",
        }[linked]

    literal = quote in text if quote else None
    if quote and (not literal or not quote.strip() or quote not in excerpt):
        outcome = "insufficient"
        reason = ("The quotation does not occur verbatim in the source." if not literal
                  else "The quotation is outside the decisive passage.")
    return dict(verdict=outcome, reason=reason, primary_verdict=primary,
                evidence=excerpt, evidence_offset=text.find(excerpt) if excerpt else None,
                conflicts=conflicts, quote_exact=literal,
                quote_offset=text.find(quote) if literal else None,
                linked_evidence=reference, linked_verdict=linked,
                linked_offset=linked_text.find(reference) if reference else None,
                linked_conflicts=reference_conflicts)
