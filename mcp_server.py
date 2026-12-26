"""Run with the optional MCP Python SDK in a local stdio client."""
from mcp.server.fastmcp import FastMCP
from evidence import extract_snippet, verify
from server import find, inspect, open_passage, FindRequest, InspectRequest, OpenRequest

mcp = FastMCP("Fasten")
mcp.tool()(extract_snippet)
mcp.tool()(verify)
contract = "agent-search/1"


@mcp.tool()
def search_sources(query: str, role: str = "") -> dict:
    return find(FindRequest(contract=contract, query=query, role=role))


@mcp.tool()
def inspect_page(url: str, query: str) -> dict:
    return inspect(InspectRequest(contract=contract, url=url, query=query))


@mcp.tool()
def read_passage(url: str, slice_id: str) -> dict:
    return open_passage(OpenRequest(contract=contract, url=url, slice_id=slice_id))


if __name__ == "__main__":
    mcp.run(transport="stdio")
