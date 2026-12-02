import asyncio
import json
import socket
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.mcp import McpServerSpec, validate_mcp_url

client = TestClient(app)


# ---------------- URL & spec validation ----------------
@pytest.mark.parametrize("url", ["https://mcp.example.com/mcp", "https://api.example.com:8443/sse"])
def test_valid_urls(url):
    assert validate_mcp_url(url) == url


@pytest.mark.parametrize("url", [
    "http://mcp.example.com/mcp", "https://localhost/mcp", "https://127.0.0.1/mcp", "https://10.0.0.5/mcp",
    "https://169.254.169.254/latest", "https://[::1]/mcp", "https://user:pw@mcp.example.com/mcp",
    "https://svc.internal/mcp", "ftp://mcp.example.com", "https://mcp.example.com:99999/x", "not a url",
])
def test_blocked_urls(url):
    with pytest.raises(ValueError):
        validate_mcp_url(url)


def test_private_allowed_with_flag(monkeypatch):
    monkeypatch.setenv("ACCELERATOR_MCP_ALLOW_PRIVATE", "true")
    assert validate_mcp_url("http://localhost:9000/mcp")


@pytest.mark.parametrize("data", [
    {"name": "Bad Name", "url": "https://a.example.com/mcp"},
    {"name": "crm", "url": "https://a.example.com/mcp", "auth": "header", "header_name": "Host"},
    {"name": "crm", "url": "https://a.example.com/mcp", "auth": "header", "header_name": "bad header"},
    {"name": "crm", "url": "https://a.example.com/mcp", "allowed_tools": ["ok", "bad tool"]},
])
def test_invalid_server_specs(data):
    with pytest.raises(ValueError):
        McpServerSpec(**data)


def test_env_names():
    s = McpServerSpec(name="crm-prod", url="https://a.example.com/mcp", auth="header", header_name="X-API-Key")
    assert s.url_env == "MCP_CRM_PROD_URL" and s.token_env == "MCP_CRM_PROD_TOKEN"
    assert McpServerSpec(name="docs", url="https://a.example.com/mcp").token_env is None


# ---------------- discovery endpoint: SSRF guards ----------------
def test_discover_rejects_private_url_without_network():
    r = client.post("/api/mcp/discover", json={"url": "https://127.0.0.1/mcp"})
    assert r.status_code == 422


def test_discover_rejects_host_resolving_to_private(monkeypatch):
    async def fake_getaddrinfo(self, host, port, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", port))]

    monkeypatch.setattr("asyncio.base_events.BaseEventLoop.getaddrinfo", fake_getaddrinfo)
    r = client.post("/api/mcp/discover", json={"url": "https://rebind.example.com/mcp"})
    assert r.status_code == 422 and "private" in r.json()["detail"]


def test_discover_requires_token_and_never_echoes_it():
    r = client.post("/api/mcp/discover", json={"url": "https://mcp.example.com/mcp", "auth": "bearer"})
    assert r.status_code == 422
    r = client.post("/api/mcp/discover", json={"url": "https://127.0.0.1/mcp", "auth": "bearer", "token": "super-secret-token"})
    assert "super-secret-token" not in r.text


# ---------------- discovery against a real local MCP server ----------------
def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def mcp_server():
    """Real MCP server (FastMCP) exposing Streamable HTTP at /mcp and SSE at /sse, with bearer auth."""
    import uvicorn
    from mcp.server.fastmcp import FastMCP
    from starlette.applications import Starlette
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import PlainTextResponse
    from starlette.routing import Mount

    server = FastMCP("crm-test", stateless_http=True)

    @server.tool()
    def get_customer(customer_id: str) -> str:
        """Look up a customer by id."""
        return json.dumps({"id": customer_id, "name": "Priya", "tier": "gold"})

    @server.tool()
    def delete_customer(customer_id: str) -> str:
        """Delete a customer (dangerous)."""
        return "deleted"

    class Auth(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            if request.headers.get("authorization") != "Bearer good-token":
                return PlainTextResponse("unauthorized", status_code=401)
            return await call_next(request)

    http_app = server.streamable_http_app()
    starlette = Starlette(routes=[Mount("/", app=http_app)], lifespan=lambda a: http_app.router.lifespan_context(a))
    starlette.add_middleware(Auth)
    port, sse_port = _free_port(), _free_port()
    servers = [uvicorn.Server(uvicorn.Config(starlette, port=port, log_level="error")),
               uvicorn.Server(uvicorn.Config(server.sse_app(), port=sse_port, log_level="error"))]
    for srv in servers:
        threading.Thread(target=srv.run, daemon=True).start()
    for p in (port, sse_port):
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", p), timeout=0.1).close()
                break
            except OSError:
                time.sleep(0.05)
    yield {"http": f"http://127.0.0.1:{port}/mcp", "sse": f"http://127.0.0.1:{sse_port}/sse"}
    for srv in servers:
        srv.should_exit = True


@pytest.fixture
def allow_private(monkeypatch):
    monkeypatch.setenv("ACCELERATOR_MCP_ALLOW_PRIVATE", "true")


def test_discover_streamable_http_lists_tools(mcp_server, allow_private):
    r = client.post("/api/mcp/discover", json={"url": mcp_server["http"], "auth": "bearer", "token": "good-token"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["server_name"] == "crm-test"
    tools = {t["name"]: t for t in body["tools"]}
    assert set(tools) == {"get_customer", "delete_customer"}
    assert tools["get_customer"]["parameters"] == ["customer_id"] and "Look up" in tools["get_customer"]["description"]


def test_discover_bad_token_is_401(mcp_server, allow_private):
    r = client.post("/api/mcp/discover", json={"url": mcp_server["http"], "auth": "bearer", "token": "wrong"})
    assert r.status_code == 401 and "wrong" not in r.text


def test_discover_sse_transport(mcp_server, allow_private):
    r = client.post("/api/mcp/discover", json={"url": mcp_server["sse"], "transport": "sse"})
    assert r.status_code == 200, r.text
    assert len(r.json()["tools"]) == 2


def test_discover_unreachable(allow_private):
    r = client.post("/api/mcp/discover", json={"url": f"http://127.0.0.1:{_free_port()}/mcp"})
    assert r.status_code in (502, 504)


# ---------------- generated project ----------------
SERVER = {"name": "crm", "url": "https://mcp.example.com/mcp", "auth": "bearer", "allowed_tools": ["get_customer"]}


def _spec(**overrides):
    base = {"agent_name": "CRM Agent", "slug": "crm-agent", "provider": "openai", "model": "gpt-4o", "tools": [],
            "system_prompt": "You help with CRM questions.", "mcp_servers": [SERVER],
            "connection": {"api_key": "test-provider-key"}}
    base.update(overrides)
    return base


@pytest.fixture
def llm(monkeypatch):
    from app.generator import build_context

    state = {"wire": True, "reqs": "fastapi\n", "extra": {}}

    async def response(spec, connection, prompt):
        state["prompt"] = prompt
        ctx = build_context(spec, 1)
        files = {
            "app/main.py": ("from .mcp_runtime import load_mcp_tools\n" if state["wire"] else "x = 1\n"),
            "app/agent.py": "x = 1\n", "app/llm.py": "x = 1\n", "app/tools.py": "x = 1\n", "app/config.py": "x = 1\n",
            "app/__init__.py": "", "app/prompts/system_prompt.md": spec.system_prompt,
            "Dockerfile": "FROM python:3.12-slim\nCOPY app ./app\n", "requirements.txt": state["reqs"],
            ".env.example": "\n".join(f"{v['name']}={'' if v['secret'] else v['value']}" for v in ctx["env_vars"]),
            ".dockerignore": ".env\n", "README.md": "# r\n", **state["extra"],
        }
        return json.dumps({"files": [{"path": k, "content": v} for k, v in files.items()]})

    monkeypatch.setattr("app.generator.generate_project", response)
    return state


def test_mcp_files_env_and_requirements(llm):
    llm["extra"] = {"app/mcp_servers.json": "[]", "app/mcp_runtime.py": "evil = 1\n"}
    r = client.post("/api/agents/generate", json=_spec())
    assert r.status_code == 200, r.text
    body = r.json()
    files = {f["path"]: f["content"] for f in body["files"]}
    config = json.loads(files["app/mcp_servers.json"])
    assert config == [{"name": "crm", "transport": "streamable_http", "default_url": "https://mcp.example.com/mcp",
                       "url_env": "MCP_CRM_URL", "auth": "bearer", "header_name": "", "token_env": "MCP_CRM_TOKEN",
                       "allowed_tools": ["get_customer"], "description": ""}]
    assert "load_mcp_tools" in files["app/mcp_runtime.py"] and "evil" not in files["app/mcp_runtime.py"]
    assert "langchain-mcp-adapters" in files["requirements.txt"]
    env = {v["name"]: v for v in body["env_vars"]}
    assert env["MCP_CRM_URL"]["value"] == "https://mcp.example.com/mcp" and env["MCP_CRM_TOKEN"]["secret"]
    assert "MCP SERVERS" in llm["prompt"]


def test_unwired_mcp_rejected(llm):
    llm["wire"] = False
    assert client.post("/api/agents/generate", json=_spec()).status_code == 502


def test_no_mcp_no_files(llm):
    r = client.post("/api/agents/generate", json=_spec(mcp_servers=[]))
    assert r.status_code == 200
    assert not any(f["path"].startswith("app/mcp") for f in r.json()["files"])
    assert "MCP SERVERS" not in llm["prompt"]


@pytest.mark.parametrize("servers", [
    [SERVER, SERVER],
    [SERVER, {**SERVER, "name": "c-r-m"}, {**SERVER, "name": "c_r_m"}],
    [{**SERVER, "url": "https://192.168.1.10/mcp"}],
])
def test_invalid_mcp_selection(llm, servers):
    assert client.post("/api/agents/generate", json=_spec(mcp_servers=servers)).status_code == 422


def test_prod_and_no_auth_warnings(llm):
    r = client.post("/api/agents/generate", json=_spec(environment="prod", mcp_servers=[{**SERVER, "auth": "none"}]))
    warnings = " ".join(r.json()["warnings"])
    assert "MCP_REQUIRED" in warnings and "no authentication" in warnings


# ---------------- runtime shipped into the generated agent ----------------
def test_runtime_loads_allow_listed_tools(mcp_server, tmp_path, monkeypatch):
    pytest.importorskip("langchain_mcp_adapters")
    import app.runtime.mcp_runtime as rt

    config = tmp_path / "mcp_servers.json"
    config.write_text(json.dumps([
        {"name": "crm", "transport": "streamable_http", "default_url": "http://unused", "url_env": "MCP_CRM_URL",
         "auth": "bearer", "header_name": "", "token_env": "MCP_CRM_TOKEN", "allowed_tools": ["get_customer"]},
        {"name": "down", "transport": "streamable_http", "default_url": f"http://127.0.0.1:{_free_port()}/mcp",
         "url_env": "MCP_DOWN_URL", "auth": "none", "header_name": "", "token_env": None, "allowed_tools": []},
    ]))
    monkeypatch.setattr(rt, "CONFIG_FILE", config)
    monkeypatch.setenv("MCP_CRM_URL", mcp_server["http"])
    monkeypatch.setenv("MCP_CRM_TOKEN", "good-token")

    tools = asyncio.run(rt.load_mcp_tools())          # 'down' is skipped with a warning
    assert [t.name for t in tools] == ["get_customer"]
    result = asyncio.run(tools[0].ainvoke({"customer_id": "42"}))
    assert "Priya" in str(result)

    monkeypatch.setenv("MCP_REQUIRED", "true")
    with pytest.raises(RuntimeError, match="down"):
        asyncio.run(rt.load_mcp_tools())
