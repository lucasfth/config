"""Per-process MCP access to dedicated Gimle Chrome, without the legacy listener."""

import asyncio
import json

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from server import LINKS_TOOL, TOOLS, call_tool, chrome_json, owned

# No click, form submission, screenshots, arbitrary JS or existing tab adoption.
TOOLS_BY_NAME = {
    tool["name"]: tool for tool in [*TOOLS, LINKS_TOOL]
    if tool["name"] in {"browser_navigate", "browser_get_text", "browser_links"}
}


def dispatch(name, args):
    if name not in TOOLS_BY_NAME:
        raise ValueError("Unknown browser tool")
    return call_tool(name, args)


async def list_tools(_ctx, _params):
    return types.ListToolsResult(tools=[types.Tool(**tool) for tool in TOOLS_BY_NAME.values()])


async def invoke(_ctx, params):
    try:
        result = await asyncio.to_thread(dispatch, params.name, params.arguments or {})
        return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(result))])
    except ValueError as exc:
        return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=str(exc))])
    except Exception:
        return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text="Browser operation failed")])


async def main():
    server = Server("gimle-chrome", version="1.0.0", on_list_tools=list_tools, on_call_tool=invoke)
    try:
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())
    finally:
        for tab in owned.owned.values():
            try:
                chrome_json("/json/close/" + tab["id"])
            except ValueError:
                pass


if __name__ == "__main__":
    asyncio.run(main())
