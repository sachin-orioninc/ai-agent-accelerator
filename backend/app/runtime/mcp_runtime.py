"""Remote MCP servers runtime — provided by the AI Agent Deployment Accelerator. Do not edit by hand.

Server definitions live in app/mcp_servers.json. URLs and tokens come from environment variables
(MCP_<NAME>_URL / MCP_<NAME>_TOKEN), so secrets stay in the cloud secret store.

Usage (inside the async FastAPI lifespan, before building the agent):
    from .mcp_runtime import load_mcp_tools
    mcp_tools = await load_mcp_tools()
    agent = build_agent(extra_tools=mcp_tools)

Behaviour:
- Each server's tools are discovered at startup; only tools listed in `allowed_tools` are exposed (empty = all).
- If two servers expose the same tool name, the later one is prefixed with "<server>__".
- A server that cannot be reached is skipped with a warning, unless MCP_REQUIRED=true (then startup fails),
  which is recommended for PROD so a broken dependency is caught by the container health check.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List

from langchain_core.tools import BaseTool

logger = logging.getLogger("mcp_runtime")
CONFIG_FILE = Path(__file__).with_name("mcp_servers.json")


def mcp_server_configs() -> List[Dict[str, Any]]:
    if not CONFIG_FILE.is_file():
        return []
    return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))


def _connection(server: Dict[str, Any]) -> Dict[str, Any]:
    url = os.getenv(server["url_env"]) or server["default_url"]
    headers: Dict[str, str] = {}
    if server["auth"] != "none":
        token = os.getenv(server["token_env"], "")
        if not token:
            raise RuntimeError(f"{server['token_env']} is not set")
        if server["auth"] == "bearer":
            headers["Authorization"] = f"Bearer {token}"
        else:
            headers[server["header_name"]] = token
    return {"transport": server["transport"], "url": url, "headers": headers, "timeout": 30}


async def load_mcp_tools() -> List[BaseTool]:
    """Connect to every configured MCP server and return its (allow-listed) tools as LangChain tools."""
    from langchain_mcp_adapters.client import MultiServerMCPClient

    required = os.getenv("MCP_REQUIRED", "false").lower() in {"1", "true", "yes"}
    tools: List[BaseTool] = []
    seen: set = set()
    for server in mcp_server_configs():
        name = server["name"]
        try:
            client = MultiServerMCPClient({name: _connection(server)})
            server_tools = await client.get_tools(server_name=name)
        except Exception as exc:  # noqa: BLE001
            message = f"MCP server '{name}' unavailable: {type(exc).__name__}: {exc}"
            if required:
                raise RuntimeError(message) from exc
            logger.warning("%s — continuing without its tools", message)
            continue
        allowed = set(server.get("allowed_tools") or [])
        missing = allowed - {t.name for t in server_tools}
        if missing:
            logger.warning("MCP server '%s' no longer exposes: %s", name, ", ".join(sorted(missing)))
        added = 0
        for tool in server_tools:
            if allowed and tool.name not in allowed:
                continue
            if tool.name in seen:
                tool.name = f"{name}__{tool.name}"
            seen.add(tool.name)
            tools.append(tool)
            added += 1
        logger.info("MCP server '%s': %d tool(s) loaded", name, added)
    return tools
