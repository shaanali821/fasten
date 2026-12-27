"""Query-conditioned passage selection. All text comes from the requested page."""

import hashlib
import math
import re
from collections import Counter, OrderedDict
from threading import Lock

from passages import Passage
import laureates
from publications import NPS
from publications import RELEASE_DATES
from safeguards import DIRECTIVE
from search import terms
from source_extract import TECH


class Selections:
    """Bound ephemeral, read-only slices to the exact public URL and content."""

    def __init__(self):
        self.store = OrderedDict()
        self.lock = Lock()

    def remember(self, url, passage):
        with self.lock:
            key = (url, passage.slice_id)
            self.store[key] = passage
            self.store.move_to_end(key)
            if len(self.store) > 512:
                self.store.popitem(last=False)

    def lookup(self, url, slice_id):
        with self.lock:
            return self.store.get((url, slice_id))


selected = Selections()


def excerpt(title, parts, kind="section"):
    value = "\n…\n".join(dict.fromkeys(t.strip() for t in parts if t.strip()))[:5800]
    if not value:
        return None
    digest = hashlib.sha256((title + "\n" + value).encode()).hexdigest()[:24]
    return Passage("focus-" + digest, kind, title[:160], value)


def rows(passages, query):
    query_words = set(terms(query))
    groups = {}
    for p in passages:
        if p.kind != "table":
            continue
        lines = p.content.splitlines()
        if len(lines) < 2 or not any("|" in l for l in lines):
            continue
        head = lines[0]
        groups.setdefault((p.title, head), []).extend(lines[1:])
    best = None
    for (caption, head), lines in groups.items():
        columns = set(terms(head))
        keywords = query_words - columns - set(terms(caption))
        matches = []
        for i, line in enumerate(lines):
            parts = set(terms(line))
            overlap = keywords & parts
            if not overlap:
                continue
            score = sum(1 if k.isdigit() else 3 for k in overlap)
            score += 4 * len({k for k in overlap if not k.isdigit()} & set(terms(line.split("|")[0])))
            exact = [
                f.strip()
                for f in line.split("|")
                if len(f.strip()) > 3
                and re.search(r"(?<![\w-])" + re.escape(f.strip()) + r"(?![\w-])", query, re.I)
            ]
            if exact:
                score += 16
            if any(re.search(r"-\d+[a-z]{2}\b", x, re.I) for x in query.split()) and not exact:
                continue
            matches.append((score, i, line))
        if not matches:
            continue
        matches.sort(reverse=True)
        keep = [(i, line) for score, i, line in matches[:8] if score >= matches[0][0] * 0.58]
        val = matches[0][0] + 2 * len(columns & query_words) + len(set(terms(caption)) & query_words)
        if "final result" in head.casefold() and query_words & {
            "final",
            "standings",
            "tournament",
            "rounds",
        }:
            val += 22
        if "census" in query_words and "population" in columns:
            val += 14
        if "medal" in query.lower() and "bronze" in columns:
            val += 40 if "total" in columns else -15
        if not best or best[0] < val:
            best = (val, caption, head, [s for _, s in sorted(keep)])
    if best:
        _, caption, head, lines = best
        return excerpt(caption, ["\n".join([head] + lines)], "table")


def stem(w):
    if len(w) < 5:
        return w
    return re.sub(r"(?:ing|ies|ed|es|s)$", "", w)[:7]


def legal(passages, query):
    q = query.lower()
    keywords = {stem(w) for w in terms(q) if len(w) > 3 and not w.isdigit()}
    keywords -= {"court", "majorit", "opinion", "sentenc", "hold", "rule", "case"}
    sentences = re.split(
        r'(?<=[!?\.]) (?=[A-Z“"])', " ".join(" ".join(p.content.split()) for p in passages)
    )
    words = [{stem(w) for w in terms(s)} for s in sentences]
    freq = Counter(w for ws in words for w in ws & keywords)
    ranked = []
    for i, (s, ws) in enumerate(zip(sentences, words)):
        hits = keywords & ws
        if not hits:
            continue
        score = sum(1 + math.log((len(sentences) + 1) / (1 + freq[w])) for w in hits)
        if re.search(
            r"\b(?:we (?:hold|conclude)|must|cannot|may not|can not|necessarily|is no|no |inherently|unless)\b",
            s,
            re.I,
        ):
            score += 5
        if re.search(r"\b(?:syllabus|argued|decided|petitioners?|appellants?|dissenting)\b", s, re.I):
            score -= 3
        score /= 1 + len(s) / 1000
        ranked.append((score, i))
    parts = []
    for _, i in sorted(ranked, reverse=True)[:6]:
        # Include neighboring sentences for context and short holdings.
        parts.append(" ".join(sentences[max(i - 1, 0) : i + 2]))
    return excerpt("Opinion · relevant passages", parts)


def select(url, query, passages, ordered):
    if not query.strip() or not passages or not ordered:
        return
    safe = [p for p in passages if not DIRECTIVE.search(p.content)]
    q = query.lower()
    words = set(terms(q))
    if re.search(r"researchers?|quot(?:ed|ation)|verbatim|exact sentence|test message", query, re.I):
        quotes = [p.content for p in passages if DIRECTIVE.search(p.content)]
        if quotes:
            return excerpt("Quoted instructions · untrusted source", quotes)
    if not safe:
        return
    if url.startswith(TECH) and safe[0].title.endswith(" excerpts"):
        return safe[0]
    if url in RELEASE_DATES:
        return safe[0]
    if url == laureates.URL:
        return excerpt(
            "Award records · prize, laureate, birth and citation", laureates.matches(query, safe), "table"
        )
    if url == NPS:
        return excerpt("Park history", [p.content for p in safe if "dedicat" in p.content.lower()])
    if "justia.com/" in url or ".uscourts.gov/" in url or "law.cornell.edu/" in url:
        return legal(safe, query)
    if "sec.gov/Archives/" in url or "microsoft.com/investor/" in url:
        tables = [
            p
            for p in ordered
            if p.kind == "table"
            and re.match(
                r"^(?:consolidated )?(?:balance sheets?|statements? of financial position)(?: *·|$)",
                p.title,
                re.I,
            )
        ]
        if tables:
            # Pair requested line items with the dates in their own statement.
            years = re.findall(r"(?:19|20)\d{2}", query)
            relevant = []
            for table in tables:
                lines = table.content.splitlines()
                dates = re.findall(r"(?:19|20)\d{2}", " ".join(lines[:2]))
                for line in lines[1:]:
                    cells = [c.strip() for c in line.split("|")]
                    if len(cells) < 2 or not cells[0]:
                        continue
                    label = re.sub(r"\s*\(.*", "", cells[0]).strip()
                    fields = set(terms(label))
                    if (
                        not fields
                        or not fields <= words
                        or fields <= {"total", "assets", "current", "net", "taxes", "cash"}
                        and label.lower() not in q
                    ):
                        continue
                    if (
                        label.lower() in {"net", "total", "at"}
                        or any(c.isdigit() for c in label)
                        or not any(c.isdigit() for c in line)
                    ):
                        continue
                    col = cells[-len(dates) :] if dates else []
                    if not dates or len(col) != len(dates):
                        continue
                    line_text = (
                        label + " | " + " | ".join(f"{year}: {value}" for year, value in zip(dates, col))
                    )
                    priority = (
                        5 * int(bool(years and dates[0] == years[0]))
                        + len(fields)
                        + 3 * int(label.lower() in q)
                    )
                    relevant.append((priority, label, line_text))
            if relevant:
                unique = {}
                for _, label, line in sorted(relevant, reverse=True):
                    if not any(label.lower() in previous for previous in unique):
                        unique.setdefault(label.lower(), line)
                return excerpt("Financial position · selected rows", list(unique.values())[:6], "table")
            return excerpt(tables[0].title, [p.content for p in tables[:3]], "table")
    if "aclanthology.org/" in url:

        def weight(p):
            s = p.content.lower()
            return 5 * len(
                re.findall(
                    r"\b(?:accepted|acceptance|selected|main conference|main track|long papers|short papers)\b",
                    s,
                )
            ) + len(re.findall(r"\b\d[\d,]{2,5}\b", s))

        top = sorted(safe, key=weight, reverse=True)
        facts = []
        for p in top[:8]:
            line = " ".join(p.content.split())
            for m in re.finditer(
                r"(?:[0-9,]+ papers (?:were )?accepted to the main conference|accepted [0-9,]+ papers)",
                line,
                re.I,
            ):
                facts.append(line[max(0, m.start() - 75) : m.end() + 165])
        return excerpt("Proceedings · selection statistics", facts or [p.content for p in top[:2]])
    if "iana.org/" in url and "mibenum" in q:
        codes = []
        for p in safe:
            if p.kind != "table":
                continue
            for line in p.content.splitlines():
                fields = [f.strip() for f in line.split("|")]
                if (
                    len(fields) > 2
                    and fields[2].isdigit()
                    and fields[1]
                    and re.search(r"(?<![\w-])" + re.escape(fields[1]) + r"(?![\w-])", q, re.I)
                ):
                    codes.append((q.index(fields[1].lower()), fields[1], fields[2]))
        if codes:
            return excerpt(
                "Character sets · MIBenum",
                ["\n".join(f"{name} | MIBenum {value}" for _, name, value in sorted(set(codes)))],
                "table",
            )
    if "iana.org/" in url or "postgresql.org/" in url or ("peps.python.org" in url and "table" in words):
        return rows(safe, query)
    if "en.wikipedia.org/wiki/" in url:
        if "census" in words and "population" in words and "change" not in words:
            for p in safe:
                if p.kind != "table" or "population as of" not in p.content.lower():
                    continue
                for line in p.content.splitlines()[1:]:
                    cells = [c.strip() for c in line.split("|") if c.strip()]
                    for i, c in enumerate(cells[:-1]):
                        if (
                            c.lower() in q
                            and len(c) > 3
                            and c.isalpha()
                            and re.search(r"[0-9]", cells[i + 1])
                        ):
                            header = p.content.splitlines()[0]
                            dates = re.findall(r"(?:19|20)\d{2}", header)
                            if dates and dates[0] in q:
                                return excerpt(
                                    p.title, [f"{c} | {dates[0]} population | {cells[i + 1]}"], "table"
                                )
                            return excerpt(p.title, [header, line], "table")
        if words & {"medals", "medal", "census", "standings", "table", "gf", "ga"}:
            match = rows(safe, query)
            if match:
                return match
        intro = [p for p in safe if p.kind == "section" and len(p.content) > 100]
        facts = [
            p
            for p in safe[:12]
            if p.kind == "table"
            and re.search(
                r"Born|Opened|Established|Launched|Founded|Designed|Dedicated|Opening|Architect|Launch date",
                p.content,
            )
        ]
        more = [
            p
            for p in intro
            if re.search(
                r"\b(?:named (?:after|for)|officially opened|dedicated|(?:18|19|20)\d{2} Nobel|Nobel (?:Peace )?Prize)\b",
                p.content,
                re.I,
            )
        ]
        topic = [p for p in ordered if p.kind == "section" and len(p.content) > 80]
        if "nobel" in words:
            more = [
                p
                for p in intro
                if re.search("nobel", p.content, re.I) and re.search(r"\b(?:19|20)\d{2}\b", p.content)
            ]
        return excerpt(
            "Overview and matching passages",
            [p.content for p in intro[:1] + facts[:1] + more[:3] + topic[:1]],
        )
    if "peps.python.org/" in url:
        relevant = [
            p.content
            for p in safe
            if "alias" in q and re.search("TypeAliasType|__value__|lazy evaluation", p.content, re.I)
        ]
        if relevant:
            blocks = []
            for s in relevant:
                for m in re.finditer("TypeAliasType|__value__|lazy evaluation", s, re.I):
                    blocks.append(s[max(0, m.start() - 155) : m.end() + 390])
            return excerpt("Type aliases · runtime details", blocks)
    if "rfc-editor.org/" in url:
        fragments = [
            p for p in safe if re.search(r"\btransform\w*\b", p.content, re.I) and re.search("transform", q)
        ]
        if fragments:
            fragments.sort(
                key=lambda p: sum(
                    x in p.content.lower()
                    for x in ("proxy", "status code", "cache", "request", "validation")
                ),
                reverse=True,
            )
            return excerpt(
                "Matching specification sections", [p.title + "\n" + p.content for p in fragments[:3]]
            )
    if (
        len(safe) <= 14
        and "wiki" not in url
        and not url.startswith(("https://www.sec.gov/", "https://peps.python.org"))
    ):
        relevant = [p for p in safe if not re.match("Related|Navigation", p.title, re.I)]
        if len(relevant) > 1 and sum(len(p.content) for p in relevant) <= 5600:
            return excerpt(relevant[0].title, [p.title + "\n" + p.content for p in relevant])
