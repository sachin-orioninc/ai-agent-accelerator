"""Remote MCP (Model Context Protocol) servers: configuration model, validation and tool discovery.

Only remote servers are supported (Streamable HTTP and legacy SSE over HTTPS). The accelerator can connect
to a server once from Step 1 to list its tools ("Test & list tools"). Because this is a server-side request
to a user-supplied URL, it is guarded against SSRF: HTTPS only, every resolved IP must be public, no
redirects to other origins, a hard timeout, and the auth token is request-only (never stored or logged).

Self-hosted deployments that must reach internal MCP servers can set ACCELERATOR_MCP_ALLOW_PRIVATE=true.
"""
from __future__ import annotations

import asyncio
import ipaddress
import os
import re
import socket
from typing import Any, Dict, List, Literal, Optional
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator

DISCOVERY_TIMEOUT = 15
MAX_MCP_SERVERS = 10
MAX_LISTED_TOOLS = 200
NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")
HEADER_RE = re.compile(r"^[A-Za-z0-9-]{1,64}$")
FORBIDDEN_HEADERS = {"host", "content-length", "content-type", "connection", "transfer-encoding", "cookie",
                     "accept", "mcp-session-id", "mcp-protocol-version"}


def allow_private() -> bool:
    return os.getenv("ACCELERATOR_MCP_ALLOW_PRIVATE", "").lower() in {"1", "true", "yes"}


def _is_public_ip(value: str) -> bool:
    try:
        return ipaddress.ip_address(value).is_global
    except ValueError:
        return True  # not an IP literal; DNS check happens at discovery time


def validate_mcp_url(url: str) -> str:
    url = url.strip()
    if len(url) > 500:
        raise ValueError("MCP server URL is too long")
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        parts.port  # noqa: B018 — raises ValueError for an invalid port
    except ValueError:
        raise ValueError("Enter a valid MCP server URL") from None
    schemes = {"https", "http"} if allow_private() else {"https"}
    if parts.scheme not in schemes or not host or parts.username or parts.password or parts.fragment:
        raise ValueError("MCP server URL must be an https:// URL without credentials, e.g. https://mcp.example.com/mcp")
    if not allow_private() and (host == "localhost" or host.endswith((".localhost", ".local", ".internal")) or not _is_public_ip(host)):
        raise ValueError("MCP server URL must point to a public host (private and internal addresses are blocked)")
    return url


def env_prefix(name: str) -> str:
    return "MCP_" + re.sub(r"[^A-Z0-9]", "_", name.upper())


class McpServerSpec(BaseModel):
    """One remote MCP server attached to an agent. Tokens are NOT part of this model (runtime env var only)."""

    name: str = Field(description="Short id, e.g. 'crm' — used in env var names and tool prefixes")
    url: str
    transport: Literal["streamable_http", "sse"] = "streamable_http"
    auth: Literal["none", "bearer", "header"] = "none"
    header_name: str = ""
    allowed_tools: List[str] = Field(default_factory=list, max_length=MAX_LISTED_TOOLS,
                                     description="Empty = all tools the server exposes")
    description: str = Field(default="", max_length=300)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip().lower()
        if not NAME_RE.match(v):
            raise ValueError("MCP server name must start with a letter and use a-z, 0-9, '-' or '_' (max 32)")
        return v

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        return validate_mcp_url(v)

    @field_validator("allowed_tools")
    @classmethod
    def _allowed(cls, v: List[str]) -> List[str]:
        if any(not TOOL_NAME_RE.match(t) for t in v):
            raise ValueError("Invalid MCP tool name in allowed_tools")
        return list(dict.fromkeys(v))

    @field_validator("description")
    @classmethod
    def _description(cls, v: str) -> str:
        return " ".join(v.split())

    @model_validator(mode="after")
    def _header(self) -> "McpServerSpec":
        if self.auth == "header":
            if not HEADER_RE.match(self.header_name) or self.header_name.lower() in FORBIDDEN_HEADERS:
                raise ValueError("Enter a valid custom auth header name, e.g. X-API-Key")
        else:
            self.header_name = ""
        return self

    @property
    def url_env(self) -> str:
        return f"{env_prefix(self.name)}_URL"

    @property
    def token_env(self) -> Optional[str]:
        return None if self.auth == "none" else f"{env_prefix(self.name)}_TOKEN"


def check_unique(servers: List[McpServerSpec]) -> None:
    names = [s.name for s in servers]
    prefixes = [env_prefix(s.name) for s in servers]
    if len(set(names)) != len(names) or len(set(prefixes)) != len(prefixes):
        raise ValueError("MCP server names must be unique (names differing only by '-' and '_' clash)")


# ---------------------------------------------------------------- discovery
class McpDiscoverRequest(BaseModel):
    url: str
    transport: Literal["streamable_http", "sse"] = "streamable_http"
    auth: Literal["none", "bearer", "header"] = "none"
    header_name: str = ""
    token: SecretStr = Field(default_factory=lambda: SecretStr(""), max_length=4096)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        return validate_mcp_url(v)

    @field_validator("token")
    @classmethod
    def _token(cls, v: SecretStr) -> SecretStr:
        token = v.get_secret_value().strip()
        if any(ord(c) < 32 or ord(c) > 126 for c in token):
            raise ValueError("Token must contain printable ASCII characters only")
        return SecretStr(token)

    @model_validator(mode="after")
    def _auth(self) -> "McpDiscoverRequest":
        if self.auth == "header" and (not HEADER_RE.match(self.header_name) or self.header_name.lower() in FORBIDDEN_HEADERS):
            raise ValueError("Enter a valid custom auth header name, e.g. X-API-Key")
        if self.auth != "none" and not self.token.get_secret_value():
            raise ValueError("Enter the token to test this server (it is used once and not stored)")
        return self


class McpDiscoveryError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


async def _assert_public_host(host: str, port: int) -> None:
    if allow_private():
        return
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise McpDiscoveryError(f"Cannot resolve host '{host}'.", 422) from None
    addresses = {info[4][0] for info in infos}
    if not addresses or any(not ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses):
        raise McpDiscoveryError("The MCP server resolves to a private or internal address, which is blocked.", 422)


def _leaf_exceptions(exc: BaseException) -> List[BaseException]:
    nested = getattr(exc, "exceptions", None)
    if nested:
        return [leaf for e in nested for leaf in _leaf_exceptions(e)]
    return [exc]


def _friendly(exc: BaseException) -> McpDiscoveryError:
    import httpx

    for leaf in _leaf_exceptions(exc):
        if isinstance(leaf, McpDiscoveryError):
            return leaf
        if isinstance(leaf, httpx.HTTPStatusError):
            code = leaf.response.status_code
            if code in (401, 403):
                return McpDiscoveryError("The MCP server rejected the credentials (HTTP %d)." % code, 401)
            if code == 404:
                return McpDiscoveryError("No MCP endpoint at this URL (HTTP 404). Check the path, e.g. /mcp or /sse.", 422)
            if code == 405:
                return McpDiscoveryError("The URL does not accept this transport (HTTP 405). Try the other transport.", 422)
            return McpDiscoveryError(f"The MCP server returned HTTP {code}.")
        if isinstance(leaf, (httpx.TimeoutException, asyncio.TimeoutError, TimeoutError)):
            return McpDiscoveryError("The MCP server did not respond in time.", 504)
        if isinstance(leaf, httpx.ConnectError):
            return McpDiscoveryError("Could not connect to the MCP server. Check the URL and that it is reachable from the accelerator.")
        if isinstance(leaf, httpx.HTTPError):
            return McpDiscoveryError("HTTP error while talking to the MCP server.")
    return McpDiscoveryError("The server did not complete the MCP handshake. Check the URL and transport.")


def _headers(req: McpDiscoverRequest) -> Dict[str, str]:
    token = req.token.get_secret_value()
    if req.auth == "bearer":
        return {"Authorization": f"Bearer {token}"}
    if req.auth == "header":
        return {req.header_name: token}
    return {}


async def _list_tools(req: McpDiscoverRequest) -> Dict[str, Any]:
    from mcp import ClientSession
    from mcp.client.sse import sse_client
    from mcp.client.streamable_http import streamablehttp_client

    if req.transport == "sse":
        transport = sse_client(req.url, headers=_headers(req), timeout=10, sse_read_timeout=DISCOVERY_TIMEOUT)
    else:
        transport = streamablehttp_client(req.url, headers=_headers(req), timeout=10, sse_read_timeout=DISCOVERY_TIMEOUT)
    async with transport as streams:
        async with ClientSession(streams[0], streams[1]) as session:
            init = await session.initialize()
            tools: List[Dict[str, Any]] = []
            cursor = None
            for _ in range(10):  # follow pagination, bounded
                page = await session.list_tools(cursor=cursor) if cursor else await session.list_tools()
                for tool in page.tools:
                    if len(tools) >= MAX_LISTED_TOOLS:
                        break
                    props = (tool.inputSchema or {}).get("properties", {}) if isinstance(tool.inputSchema, dict) else {}
                    tools.append({
                        "name": tool.name,
                        "description": (tool.description or "")[:500],
                        "parameters": sorted(props)[:30],
                    })
                cursor = getattr(page, "nextCursor", None)
                if not cursor or len(tools) >= MAX_LISTED_TOOLS:
                    break
            info = init.serverInfo
            return {
                "server_name": getattr(info, "name", "") or "",
                "server_version": getattr(info, "version", "") or "",
                "protocol_version": str(init.protocolVersion),
                "tools": tools,
            }


async def discover_tools(req: McpDiscoverRequest) -> Dict[str, Any]:
    parts = urlsplit(req.url)
    await _assert_public_host(parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80))
    try:
        return await asyncio.wait_for(_list_tools(req), timeout=DISCOVERY_TIMEOUT)
    except McpDiscoveryError:
        raise
    except BaseException as exc:  # noqa: BLE001 — anyio raises exception groups; map to a safe message
        if isinstance(exc, (KeyboardInterrupt, SystemExit, asyncio.CancelledError)):
            raise
        raise _friendly(exc) from None
