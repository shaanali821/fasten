# Fasten Lab · Search for Agents

A local Python API for the Hack the Flame **Search for Agents** challenge. The integration branch combines all ten blocker categories. A consuming agent can also inspect a result and retrieve one passage at a time.

## Set up

Python 3.10 or newer is required. Bash and Node.js 22 or newer are required for the official runner.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py --port 8787
```

Open the API documentation at `http://127.0.0.1:8787/docs` while the server is running. To try discovery from the terminal:

```sh
curl -fsS http://127.0.0.1:8787/find \
  -H 'Content-Type: application/json' \
  --data '{"contract":"agent-search/1","query":"Python programming language","role":null,"freshness":null}'
```

Use a returned URL in `POST /inspect` along with the query. Then pass that URL and a returned `slice_id` to `POST /open`. Include `"contract":"agent-search/1"` in each request.

## How it works

- **Find** takes candidates from the supplied benchmark site's search endpoint when available. This engine accepts search URLs with a `{query}` or `{q}` template and GET endpoints that accept a query parameter. It reads JSON results and HTML links. For general web coverage, set `BRAVE_SEARCH_API_KEY` in the server environment. Without a key, search falls back to Wikipedia.
- **Rank** combines BM25 with title matches, provider order, role terms, publication date when known, and simple domain signals. The `trust` field is a heuristic.
- **Inspect and open** turn HTML headings, paragraphs and tables into addressable text passages. `/inspect` ranks the outline for the query, and `/open` retrieves one passage. The server binds to loopback.

This version handles HTML, plain text, JSON and text-layer PDFs. It reads declared same-origin data endpoints and embedded JSON. Arbitrary interactive JavaScript, scanned document OCR and password login flows remain unsupported. Wikipedia is suitable for smoke testing. For tasks that need exact primary sources, enable Brave Search or use the benchmark-supplied source.

## Run the official smoke check

Stop a manually started engine on port 8787 first. The official runner manages its own server process.

```sh
curl -fsSL https://hack.produck.dev/flame/run-benchmark.sh -o run-benchmark.sh
MODE=check QUERY="Python programming language" \
  ENGINE_CMD=".venv/bin/python server.py --port 8787" bash run-benchmark.sh
```

Expected output includes `Engine smoke check passed.` See the live [benchmark guide](https://hack.produck.dev/flame/benchmark/) for practice and final runs. Use your team's real details for those runs. The practice leaderboard displays the participant, team, and engine names.

## Evidence tools

[GitHub Pages](https://shaanali821.github.io/fasten/) calls the [Render API](https://fasten-search.onrender.com/docs). The integration preview uses its own server at [Fasten Lab](https://fasten-all-blockers.onrender.com/search/). Run this branch locally at /search/. Combined search can use Wikipedia directly if the server is unavailable. Public mode permits English Wikipedia, selected official publications, court opinions and the document catalog below. Local benchmark mode also accepts organizer-provided sources. The date filter excludes known older publication dates and retains undated sources.

- POST /extract takes text and query. It returns a literal passage, character offset and cl100k_base counts.
- POST /verify takes text, claim, optional quote and optional linked_text. Paste the cited document into linked_text for a one-hop audit. It checks literal quotations, matching sentence structures, quantities, simple rows and negation. It cannot establish real-world truth or reliably judge arbitrary paraphrases.
- POST /benchmark runs 10 retrieval and 15 citation cases using synthetic fixtures. Average reduction is the unweighted mean across queries. Quote fidelity checks that returned evidence occurs in its respective source and that submitted quotes are correctly accepted or rejected. Timings measure server computation. The organizer's scored benchmark is separate.

Pasted documents go to the API for processing. Run locally for sensitive text.

## Local MCP

Install the optional SDK with `python -m pip install "mcp>=1.12,<2"` after installing requirements. Configure a stdio client to run the virtual environment's Python with the absolute path to mcp_server.py. It exposes search_sources, inspect_page, read_passage, extract_snippet and verify.

Run `python -m unittest` to test extraction, citation checks, ranking and source validation.

## Blocker 2 branch — verbatim evidence and one-hop audits

Run the Python server from this branch and open [Citation verifier](http://127.0.0.1:8787/search/#verify).
The branch interface uses its own server for every API call. Static hosting alone cannot run the verifier.

1. Paste text or open a result in Search, inspect a passage and select **Verify citation**.
2. To audit a link, choose **Load source**. Fasten loads the extracted text and lists links from that page. Select one or supply a pasted reference for a manual comparison.
3. Enter a claim and an optional verbatim quotation. Run the check and download the JSON report for the source URLs, verdicts and character offsets.

The server rechecks the primary text and link before fetching the selected document. Links are page-level references. A verified link establishes that the page links to the document, not that the author intended it as the citation for the particular sentence. The checker uses rule-based comparisons and abstains on uncertain wording or conflicting facts. Offsets are zero-based Unicode character positions in extracted or pasted text. The interface displays one-based character positions. Public mode restricts available URLs to the existing catalog. The local server supports public HTML and plain text within its download limits.


## Integration preview

Run this branch locally with the setup above, or start a separate service with FASTEN_PUBLIC=1 and the branch-specific render.yaml. The original Fasten and Blocker 2 deployments are independent.

| Blocker | Where to test |
| --- | --- |
| 1 | Snippet extractor reports the original and returned token counts. |
| 2 | Citation verifier checks literal evidence and a selected reference. |
| 3 | Inspect a page with quoted instructions. Suspicious passages are separated and marked. Detection uses patterns and can miss indirect instructions. |
| 4 | Local benchmark requests can supply a same-origin HTTPS session cookie. Restricted data skips the shared cache. Embedded JSON and simple lazy-loaded responses are read when available. |
| 5 | Filter by age or search for a date. Unknown dates remain visible. Date ranking cannot resolve every legal amendment. |
| 6 | Result explanations include promotional and measured-evidence signals. Source scores are heuristics. |
| 7 | Inspect semantic HTML tables, labeled figures, SVG text and PDFs with selectable text. Image-only chart values require separate OCR. |
| 8 | Repeat an inspection within five minutes to reuse the public page cache. |
| 9 | Compare Slack results with Finance, Engineering and Security. |
| 10 | Select two to four results across searches and open Compare. Check exact passages, links and shared terms. This is an extractive comparison. Complex multi-hop reasoning is left to the calling agent. |

POST /research with {"query":"rate limits","urls":["https://docs.slack.dev/apis/web-api/rate-limits/","https://slack.com/pricing"]} to retrieve cited evidence from both sources. The hosted version accepts the built-in source catalog and English Wikipedia. Use the local runner for organizer-provided URLs. The website's built-in benchmark measures extraction and citation fixtures, separate from the official practice benchmark.

### Document lookup

RFC numbers, PEP numbers, U.S. Reports citations, and selected case and proposal names resolve directly to source documents. The filing index contains links and dates for 381 Form 10-K reports from 35 issuers. Its source is SEC EDGAR submissions metadata at https://data.sec.gov/submissions/ with the issuer's zero-padded CIK. The engine fetches the report on demand. Financial statements supplied only in separate exhibits may be missing. A nonempty inspection query returns up to six ranked passages, with a partial warning for longer documents. An empty query requests a broader outline.

### Source indexes and passage selection

- Release metadata in `releases.json` comes from the [Go blog](https://go.dev/blog/all), [Ruby releases](https://www.ruby-lang.org/en/downloads/releases/), [SQLite chronology](https://www.sqlite.org/chronology.html) and [Django release notes](https://docs.djangoproject.com/en/stable/releases/). The index covers selected versions. Refresh it as new releases appear.
- `entity_index.json` stores word counts for selected English Wikipedia introductions and infoboxes. Each result links to the original article, available under [CC BY-SA](https://creativecommons.org/licenses/by-sa/4.0/). Rebuild it with `python build_index.py DIRECTORY` from UTF-8 HTML files and corresponding `filename.url` files containing their article URLs.
- Historical Nobel searches use the [TidyTuesday award dataset](https://github.com/rfordatascience/tidytuesday/tree/main/data/2019/2019-05-14) and Wikipedia. The dataset is a historical snapshot. Searches can connect recipients through a shared prize or a repeated laureate ID.
- A focused passage can contain rows or excerpts from several parts of one page. Ellipses separate excerpts. Table summaries pair amounts with column dates. The URL and passage ID allow retrieval with /open while the selection remains in the in-process cache. Reinspect after an eviction or a server restart. Use original passages for literal quotation checks.
- Authenticated pages bypass public caches. Keep the benchmark server on loopback. Hosted account access requires a supplied cookie and an HTTPS login URL on the same organizer test site. Some source providers reject requests from cloud servers.

### Optional local document library

Cache public documents from the reference catalog before a local demo or practice run. Each invocation accepts any number of search topics. For example, from the virtual environment run

```sh
export FASTEN_LIBRARY="$PWD/.fasten-library"
python library_index.py "RFC 9111" "PEP 585" "AWS Lambda" "Django latest LTS release" "2016 Canadian census"
python server.py --port 8787
```

The mirror holds original public documents for up to 24 hours. Uncached pages are fetched on demand. The raw files stay out of Git. Limitations include source availability, changes to upstream page formats, scanned PDFs and ambiguous wording. The organizer's agent chooses the final answer.

### Additional public sources and reproducibility

The preview uses selected Nobel Foundation fact sheets, National Park Service history pages, Census Bureau tables and Harvard Caselaw Access Project opinions. The profile directory in `laureates.py` is a publication index. The content is fetched at read time or from an optional local mirror. A reader using their own hosted Fasten instance can export the public Facts sections via `python sync_profiles.py https://YOUR-SERVICE.onrender.com "$FASTEN_LIBRARY"`. These files contain the published URL and extracted passages returned by that instance. They have the same 24-hour expiry as other mirrored sources. Keep the mirror private and outside the repository. Account reads never use it.

The hosted service reads supported sources directly. Some publishers return different responses to different networks. An official practice score describes the specific local run, including its available documents. It cannot establish equivalent access from every deployment.
