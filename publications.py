"""Edition and citation resolution against public bibliographic metadata."""

from datetime import date
from pathlib import Path
import json
import re

from freshness import parse_date
import laureates

RELEASES = json.loads(Path(__file__).with_name("releases.json").read_text())
RELEASE_DATES = {u: d for product, version, d, u in RELEASES}
FEDERAL = {
    "Rafiyev v. Mukasey": (
        "536 F.3d 853",
        "https://ecf.ca8.uscourts.gov/opndir/08/08/071317P.pdf",
        "https://law.justia.com/cases/federal/appellate-courts/ca8/07-1317/071317p-2011-02-25.html",
    ),
    "Phillips v. AWH Corp.": (
        "415 F.3d 1303",
        "https://www.cafc.uscourts.gov/opinions-orders/03-1269.pdf",
        "https://law.justia.com/cases/federal/appellate-courts/F3/415/1303/524873/",
    ),
}
REPORTS = {
    ("ibm", 2023): "https://www.sec.gov/Archives/edgar/data/51143/000005114324000012/ibm-20231231_d2.htm",
    ("microsoft", 2023): "https://www.microsoft.com/investor/reports/ar23/index.html",
}
NPS = "https://www.nps.gov/stli/learn/historyculture/index.htm"
LIBERTY = "https://www.nps.gov/stli/learn/historyculture/places_creating_statue.htm"
EIFFEL = "https://www.nps.gov/stli/learn/historyculture/alexandre-gustave-eiffel.htm"
RESIDENT = "https://www2.census.gov/programs-surveys/decennial/tables/2010/2010-apportionment/apport2010-table2.pdf"
CENSUS = "https://www.census.gov/content/dam/Census/library/publications/2011/dec/c2010br-01.pdf"
CASELAW = "https://static.case.law/f3d/"


def case_url(citation):
    volume, _, page = citation.split()
    return f"{CASELAW}{volume}/cases/{int(page):04d}-01.json"


CORNELL = re.compile(r"https://www\.law\.cornell\.edu/supremecourt/text/\d{1,4}/\d{1,4}")
ALLOWED = (
    {laureates.URL, NPS, LIBERTY, EIFFEL, RESIDENT, CENSUS}
    | {case_url(c) for c, _, _ in FEDERAL.values()}
    | set(RELEASE_DATES)
    | set(REPORTS.values())
    | {url for _, a, b in FEDERAL.values() for url in (a, b)}
)


def resolve(query):
    q = query.casefold()
    for title, (citation, original, mirror) in FEDERAL.items():
        if citation.lower() in q or all(t.lower() in q for t in title.split()[:3:2]):
            yield title + " — " + citation + " · Harvard Caselaw Access Project", case_url(citation), None
            for url in (original, mirror):
                yield title + " — " + citation + " opinion", url, None
            return
    if not re.search(r"\b(?:release\w*|lts|latest|stable|newest|version\w*|series)\b", q):
        return
    when = (parse_date(q) or date.today()).isoformat()
    previous = bool(re.search(r"previous|second (?:most|latest|newest)|one before|penultimate|prior to", q))
    versions = []
    for product, v, d, url in RELEASES:
        if not re.search(r"\b" + product.lower() + r"\b", q) or d > when:
            continue
        if product == "Django" and "lts" in q and v not in {"2.2", "3.2", "4.2", "5.2"}:
            continue
        constraint = re.search(r"\b(\d+)\.x\b", q)
        if constraint and not v.startswith(constraint[1] + "."):
            continue
        exact = re.search(r"\b" + product.lower() + r"\s+(\d+\.\d+(?:\.\d+)?)\b", q)
        if exact and not (v == exact[1] or v == exact[1] + ".0"):
            continue
        versions.append((d, product, v, url))
    versions.sort(reverse=True)
    requested = versions[int(previous) :][: 2 if re.search(r"\btwo\b|both", q) else 1]
    for d, product, v, url in requested:
        yield f"{product} {v} release announcement • {d}", url, d
