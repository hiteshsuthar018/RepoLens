"""Optional offline protocol integration test (requires the agent extra)."""

import importlib.util
import sys
import unittest

from repolens.index import demo_root


@unittest.skipUnless(importlib.util.find_spec("mcp"), "Install .[agent] to test MCP")
class MCPIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_protocol_round_trip(self):
        from mcp import ClientSession, StdioServerParameters, stdio_client
        params = StdioServerParameters(command=sys.executable,
                                       args=["-m", "repolens.mcp_server"],
                                       env={"REPOLENS_ROOT": str(demo_root().resolve())})
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = await session.list_tools()
                self.assertEqual({tool.name for tool in tools.tools}, {"search_source", "read_source"})
                result = await session.call_tool("search_source", {"question":"Where are maximum retries configured?"})
                self.assertFalse(result.isError)
                self.assertIn("MAX_RETRIES = 3", str(result.content))
                source = await session.call_tool("read_source", {"path":"parcel/retry.py", "start_line":1, "end_line":4})
                self.assertFalse(source.isError)
                self.assertIn("MAX_RETRIES = 3", str(source.content))
                blocked = await session.call_tool("read_source", {"path":"../outside.txt", "start_line":1, "end_line":2})
                self.assertTrue(blocked.isError)
