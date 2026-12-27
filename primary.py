"""Resolve common bibliographic identifiers before using broad web search."""

import json
from collections_search import series
from publications import resolve, REPORTS
import re
from pathlib import Path

FILINGS = json.loads(Path(__file__).with_name("filings.json").read_text())
PUBLIC_DOCUMENT = re.compile(
    r"https://(?:www\.rfc-editor\.org/rfc/rfc\d{1,5}\.html|peps\.python\.org/pep-\d{4}/"
    r"|www\.law\.cornell\.edu/supremecourt/text/\d{1,4}/\d{1,4}"
    r"|supreme\.justia\.com/cases/federal/us/\d{1,4}/\d{1,4}/"
    r"|www\.sec\.gov/Archives/edgar/data/\d+/\d{18}/[a-zA-Z0-9_.-]+\.htm[l]?)"
)
PEPS = {
    8: "Style Guide for Python Code",
    484: "Type Hints",
    526: "Syntax for Variable Annotations",
    544: "Protocols Structural subtyping",
    563: "Postponed Evaluation of Annotations",
    585: "Type Hinting Generics In Standard Collections builtins",
    594: "Removing dead batteries from the standard library obsolete modules retirement",
    604: "Union type operator",
    613: "Explicit Type Aliases annotation",
    634: "Structural Pattern Matching",
    649: "Deferred Evaluation Of Annotations",
    695: "Type Parameter Syntax generic type alias statement",
    703: "Making the Global Interpreter Lock Optional",
}
CASES = {
    "Brown v. Board of Education": (347, 483),
    "Gideon v. Wainwright": (372, 335),
    "Miranda v. Arizona": (384, 436),
    "West Virginia State Board of Education v. Barnette": (319, 624),
    "Marbury v. Madison": (5, 137),
    "Loving v. Virginia": (388, 1),
    "United States v. Nixon": (418, 683),
    "Tinker v. Des Moines": (393, 503),
    "New York Times v. Sullivan": (376, 254),
    "Mapp v. Ohio": (367, 643),
    "Plessy v. Ferguson": (163, 537),
}


def documents(query):
    editions = list(resolve(query)) or list(series(query))
    if editions:
        yield from editions
        return
    q = query.lower()
    words = set(re.findall(r"[a-z0-9]+", q))
    for n in re.findall(r"\brfc[ -]?(\d{1,5})\b", q)[:4]:
        yield f"RFC {n} — RFC Editor", f"https://www.rfc-editor.org/rfc/rfc{int(n)}.html", None
    for n in re.findall(r"\bpep[ -]?(\d{1,4})\b", q)[:4]:
        yield f"Python PEP {n} {PEPS.get(int(n), '')}", f"https://peps.python.org/pep-{int(n):04d}/", None
    if {"python", "pep"} & words and words & {
        "proposal",
        "pep",
        "alias",
        "typing",
        "collections",
        "generics",
        "modules",
        "retirement",
        "obsolete",
        "generic",
        "aliases",
    }:
        for n, title in PEPS.items():
            if (words - {"the", "a", "of", "in", "for", "from", "python", "type", "standard"}) & set(
                title.lower().split()
            ):
                yield f"Python PEP {n} {title}", f"https://peps.python.org/pep-{n:04d}/", None
    for v, p in re.findall(r"\b(\d{1,4})\s+u\.?\s?s\.?\s+(\d{1,4})\b", q)[:3]:
        yield (
            f"{v} U.S. {p} Supreme Court opinion (Cornell LII)",
            f"https://www.law.cornell.edu/supremecourt/text/{v}/{p}",
            None,
        )
        yield (
            f"{v} U.S. {p} Supreme Court opinion",
            f"https://supreme.justia.com/cases/federal/us/{v}/{p}/",
            None,
        )
    for name, (v, p) in CASES.items():
        if name.split()[0].lower() in words and name.split()[-1].lower() in words:
            yield (
                f"{name} {v} U.S. {p} Supreme Court opinion",
                f"https://supreme.justia.com/cases/federal/us/{v}/{p}/",
                None,
            )
    if re.search(
        r"10[ -]?k\b|annual report|balance sheet|financial position|financial statement|assets|inventor(?:y|ies)|goodwill|sec filing",
        q,
    ):
        years = set(re.findall(r"fy\s*(20\d\d)", q) or re.findall(r"20\d\d", q))
        for (issuer, y), url in REPORTS.items():
            if issuer in words and str(y) in years:
                yield f"{issuer.title()} {y} annual report Balance Sheets", url, None
        for name, aliases, records in FILINGS:
            if not any(re.search(r"\b" + re.escape(a) + r"\b", q) for a in aliases):
                continue
            for dt, filed, path in records:
                if years and dt[:4] not in years:
                    continue
                yield (
                    f"{name} FY{dt[:4]} Form 10-K annual report — Consolidated financial statements and balance sheets",
                    "https://www.sec.gov/Archives/edgar/data/" + path,
                    filed,
                )
                if not years:
                    break
