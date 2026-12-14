"""MCP client used by the agent. Every call is timed and logged to tool_calls."""
import json
import time
from typing import Any

from mcp import Client

from .db import DB, now
from .mcp_server import build_server

# Tools the model may call itself in the agent loop. Memory and gap logging stay with code.
MODEL_TOOLS = {"resolve_location", "nearest_stations", "search_places", "compute_distances",
               "get_place_details", "check_open"}


class ToolError(Exception):
    pass


class Tools:
    def __init__(self, db: DB):
        self.db = db
        self.server = build_server(db)

    async def call(self, session_id: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        start = time.perf_counter()
        async with Client(self.server) as client:
            result = await client.call_tool(tool, args)
        text = " ".join(getattr(c, "text", "") for c in result.content)
        data = None if result.is_error else (result.structured_content or json.loads(text))
        rows = next((len(v) for v in (data or {}).values() if isinstance(v, list)), None)
        self.db.execute(
            "INSERT INTO tool_calls(session_id, tool, args, row_count, error, latency_ms, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (session_id, tool, json.dumps(args, ensure_ascii=False), rows,
             text[:300] if result.is_error else None, int((time.perf_counter() - start) * 1000), now()))
        if result.is_error:
            raise ToolError(text[:300])
        return data

    async def schemas(self) -> list[dict]:
        """MCP tool list converted to the OpenAI-style format most providers accept."""
        async with Client(self.server) as client:
            listed = await client.list_tools()
        return [{"type": "function", "function": {
            "name": t.name, "description": t.description, "parameters": t.input_schema}}
            for t in listed.tools if t.name in MODEL_TOOLS]
