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

## Fasten browser demo

[Search with Fasten](https://shaanali821.github.io/fasten/). The static site in docs/ uses Wikipedia's API and ranks pages and passages by word overlap, title matches and result order. Use the Python server above for the full benchmark API and BM25 ranking.

## Backend search interface

With the Python service running, visit `/search/` on that server to run discovery, inspection and passage retrieval through FastAPI. The standalone GitHub Pages version uses Wikipedia directly. Run `python -m unittest` in the activated virtual environment to check ranking, extraction and URL validation offline.
