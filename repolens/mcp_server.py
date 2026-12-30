"""Local MCP stdio server: expose only bounded evidence search and read."""

from __future__ import annotations

import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from .index import SourceIndex, demo_root

index = SourceIndex.build(Path(os.getenv("REPOLENS_ROOT", str(demo_root()))))
mcp = FastMCP("RepoLens")


@mcp.tool()
def search_source(question: str) -> list[dict]:
    """Find up to five exact file and line excerpts in the approved repository snapshot."""
    if not 2 <= len(question) <= 500:
        return []
    return [c.as_dict() for c in index.search(question, 5)]


@mcp.tool()
def read_source(path: str, start_line: int, end_line: int) -> dict:
    """Read a bounded source excerpt from an indexed relative path. No writes or execution."""
    return index.read(path, start_line, end_line).as_dict()


if __name__ == "__main__":
    mcp.run(transport="stdio")
