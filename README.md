# Produck Track 1 search engine

A local Python API for the Hack the Flame **Search for Agents** challenge. The first milestone is discovery and ranking. A consuming agent can also inspect a result and retrieve one passage at a time.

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

This version covers public HTML and plain text. JavaScript-rendered pages, sign-in, PDFs, and automatic cross-source synthesis are outside this milestone. Wikipedia is suitable for smoke testing. For tasks that need exact primary sources, enable Brave Search or use the benchmark-supplied source.

## Run the official smoke check

Stop a manually started engine on port 8787 first. The official runner manages its own server process.

```sh
curl -fsSL https://hack.produck.dev/flame/run-benchmark.sh -o run-benchmark.sh
MODE=check QUERY="Python programming language" \
  ENGINE_CMD=".venv/bin/python server.py --port 8787" bash run-benchmark.sh
```

Expected output includes `Engine smoke check passed.` See the live [benchmark guide](https://hack.produck.dev/flame/benchmark/) for practice and final runs. Use your team's real details for those runs. The practice leaderboard displays the participant, team, and engine names.

## Evidence tools

[GitHub Pages](https://shaanali821.github.io/fasten/) calls the [Render API](https://fasten-search.onrender.com/docs). The same interface runs at /search/ locally. Combined search can use Wikipedia directly if the server is unavailable. Public mode permits Wikipedia articles and a small catalog of product documentation. Local benchmark mode also accepts organizer-provided sources. The date filter excludes known older publication dates and retains undated sources.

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
