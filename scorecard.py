"""Self-contained acceptance fixtures. All durations and scores are measured."""
from time import perf_counter
from statistics import mean

from evidence import extract_snippet, verify, tokens

API = [
    ("How many uploads are allowed per minute?", "Uploads are limited to 100 per minute.", "100 per minute"),
    ("When do OAuth access tokens expire?", "OAuth access tokens expire after 15 minutes.", "15 minutes"),
    ("What is the bulk delete cap?", "The bulk delete cap is 250 items.", "250 items"),
    ("How long are Enterprise audit logs retained?", "Enterprise audit logs are retained for 365 days.", "365 days"),
    ("What is the webhook delivery timeout?", "The webhook delivery timeout is 5 seconds.", "5 seconds"),
    ("What is the read request limit?", "The read request limit is 1,200 per minute.", "1,200 per minute"),
]
PLANS = [
    ("How many seats are on the Free plan?", "The Free plan includes 3 seats.", "3 seats"),
    ("How much storage does Enterprise include?", "Enterprise includes 5 TB of storage.", "5 TB"),
]
SECURITY = [
    ("What encryption is used at rest?", "Encryption at rest uses AES-256.", "AES-256"),
    ("How many sandbox keys were exposed?", "The incident exposed 120 sandbox keys.", "120 sandbox keys"),
]


def reference():
    lines = []
    for i in range(1900):
        lines.append(f"Resource {i} accepts a JSON body with an optional client identifier. "
                     "Malformed inputs return a validation error.")
        if i % 300 == 150 and i < 1800:
            lines.append(API[i // 300][1])
    return "\n".join(lines)


def benchmark():
    start = perf_counter()
    lookups, checks = [], []
    manual = reference()
    plans = "\n".join([row[1] for row in PLANS] + ["The Pro plan includes 15 seats.", "Pro includes 2 TB of storage."])
    security = "\n".join([row[1] for row in SECURITY] + ["Guest access is not enabled.", "Recovery requires an administrator."])
    for document, suite in [(manual, API), (plans, PLANS), (security, SECURITY)]:
        for query, _, expected in suite:
            clock = perf_counter()
            result = extract_snippet(document, query)
            lookups.append(dict(query=query, expected=expected, **result,
                                passed=expected in result["quote"] and result["quote"] in document,
                                ms=round(1000 * (perf_counter() - clock), 2)))

    def audit(source, claim, expected, quote="", linked=""):
        clock = perf_counter()
        result = verify(source, claim, quote, linked)
        if result["evidence"]:
            offset = result["evidence_offset"]
            faithful = source.startswith(result["evidence"], offset)
        else:
            faithful = expected == "insufficient" and result["primary_verdict"] == "insufficient"
        if linked:
            faithful = faithful and bool(result["linked_evidence"]) and result["linked_evidence"] in linked
        if quote:
            faithful = faithful and result["quote_exact"] == (quote in source)
        checks.append(dict(claim=claim, expected=expected, **result, faithful=faithful,
                           passed=result["verdict"] == expected and faithful,
                           ms=round(1000 * (perf_counter() - clock), 2)))

    for _, sentence, value in API[:4]:
        audit(manual, sentence, "supported", sentence)
        audit(manual, sentence.replace(value.split()[0], "99"), "contradicted")
    audit("Plan | Seats\nFree | 3 seats\nPro | 15 seats", "The Free plan includes 15 seats.", "contradicted")
    audit("Plan | Storage\nEnterprise | 5 TB of storage\nPro | 2 TB of storage", "Enterprise includes 2 TB of storage.", "contradicted")
    audit(security, "Guest access is enabled.", "contradicted")
    audit(security, SECURITY[0][1], "insufficient", "Encryption at rest uses AES-128.")
    audit(plans, PLANS[0][1], "supported", linked=PLANS[0][1])
    audit(plans, PLANS[0][1], "contradicted", linked="The Free plan includes 4 seats.")
    audit(security, "Recovery requires a password.", "insufficient")

    def rate(rows, field):
        return round(100 * mean(row[field] for row in rows), 2)

    return dict(lookups=lookups, checks=checks, reduction=round(mean(r["saved"] for r in lookups), 2),
                hits=rate(lookups, "passed"), fidelity=rate(checks, "faithful"),
                accuracy=round(100 * mean(r["verdict"] == r["expected"] for r in checks), 2),
                reference_tokens=tokens(manual), ms=round(1000 * (perf_counter() - start), 2))
