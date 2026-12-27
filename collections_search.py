"""Identify publication series and year-specific editions."""

import re
from datetime import date
from urllib.parse import quote
from publications import REPORTS, RESIDENT

IBM = "https://www.ibm.com/annualreport/assets/downloads/IBM_Annual_Report_{}.pdf"
ACL = "https://aclanthology.org/{}.acl-long.0.pdf"
PG = "https://www.postgresql.org/docs/{}/datatype-numeric.html"
EXTRA = re.compile(
    r"https://(?:www\.ibm\.com/annualreport/assets/downloads/IBM_Annual_Report_20\d\d\.pdf|aclanthology\.org/20\d\d\.acl-long\.0\.pdf|www\.postgresql\.org/docs/\d{1,2}/datatype-numeric\.html)"
)


def series(query):
    q = query.casefold()
    years = sorted(set(map(int, re.findall(r"(?:19|20)\d{2}", q))), reverse=True)[:3]
    if re.search(r"\bibm\b|international business machines", q) and re.search(
        r"financial|report|taxes|balance sheet|assets|inventory|10-?k", q
    ):
        for y in years[:1] or [date.today().year - 1]:
            if ("ibm", y) in REPORTS:
                yield f"IBM {y} Annual Report Consolidated Balance Sheet", REPORTS["ibm", y], None
                continue
            yield f"IBM {y} annual report • Consolidated balance sheet and notes", IBM.format(y), None
        return
    if "acl" in q.split() and re.search("proceedings|conference|papers|accepted|front matter", q):
        current = date.today().year
        previous = bool(re.search(r"previous|prior|before|preceding|second", q))
        for y in years or [current - int(previous)]:
            yield f"ACL {y} main conference proceedings front matter", ACL.format(y), None
            if y in {2025, 2026}:
                yield (
                    f"ACL {y} short papers · proceedings front matter",
                    ACL.format(y).replace("-long.", "-short."),
                    None,
                )
        return
    if "postgres" in q and re.search("precision|numeric|real|types", q):
        v = re.search(r"postgres(?:ql)?\s*(?:version\s*)?(\d{1,2})\b", q)
        if v:
            yield f"PostgreSQL {v[1]} numeric types and precision", PG.format(v[1]), None
    for y in years:
        page = None
        if "olympic" in q and "medal" in q:
            page = f"{y} {'Winter' if 'winter' in q else 'Summer'} Olympics medal table"
        elif "world cup" in q and re.search(r"fifa|football|soccer|goals|standings", q):
            page = f"{y} FIFA World Cup"
        elif "census" in q:
            if re.search(r"canad|province|territory", q):
                page = f"{y} Canadian census"
            elif re.search(r"\bu\.?s\b|united states|state rankings", q):
                page = f"{y} United States census"
        if page:
            yield page, "https://en.wikipedia.org/wiki/" + quote(page.replace(" ", "_")), None
            if page == "2010 United States census":
                yield "2010 Census · Resident population by state · Table 2", RESIDENT, None
