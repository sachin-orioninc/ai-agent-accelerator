"""AI Agent Deployment Accelerator — backend API.

Step 1 (functional):  catalog + agent code generation + zip download.
Steps 2-5 (planned):  build/push image, IaC, CI/CD, live monitoring — see /api/steps.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .catalog import public_catalog
from .generator import build_warnings, describe_syntax_errors, gateway_url, generate_files, resource_suffix, validate_files, zip_files
from .llm import TOTAL_GENERATION_TIMEOUT, GenerationError
from .mcp import McpDiscoverRequest, McpDiscoveryError, discover_tools
from .schemas import AgentSpec, GenerateRequest, GenerateResponse
from .skills import MAX_UPLOAD_BYTES, SkillError, skill_store
from .store import store

APP_VERSION = "0.1.0"

app = FastAPI(title="AI Agent Deployment Accelerator", version=APP_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request, exc: RequestValidationError):
    # Pydantic's default error details can echo raw request credentials via "input".
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": error["loc"], "msg": error["msg"], "type": error["type"]} for error in exc.errors()
    ]})


STEPS = [
    {"id": 1, "key": "agent", "title": "Select Use Case", "subtitle": "Prompt & Python/Docker", "status": "available"},
    {"id": 2, "key": "infra", "title": "Cloud & Gateway", "subtitle": "Registry build & Terraform", "status": "planned"},
    {"id": 3, "key": "verify", "title": "Cloud Verification", "subtitle": "Verify live resources", "status": "planned"},
    {"id": 4, "key": "cicd", "title": "Git & CI/CD Pipelines", "subtitle": "Repo push & IaC/App CI/CD", "status": "planned"},
    {"id": 5, "key": "monitor", "title": "Live Monitor", "subtitle": "Test endpoint & logs", "status": "planned"},
]


@app.get("/api/health")
def health():
    return {"status": "ok", "version": APP_VERSION}


@app.get("/api/catalog")
def catalog():
    return public_catalog()


@app.get("/api/steps")
def steps():
    return STEPS


@app.post("/api/agents/generate", response_model=GenerateResponse)
async def generate(request: GenerateRequest):
    spec = AgentSpec.model_validate(request.model_dump(exclude={"connection"}))
    try:
        region = spec.resolved_region()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    project_id, build_number = store.next_build(spec.project_id)
    try:
        files, ctx = await asyncio.wait_for(generate_files(spec, build_number, request.connection), timeout=TOTAL_GENERATION_TIMEOUT)
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail="LLM code generation timed out. Nothing was saved. Please retry.") from None
    except GenerationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None
    except SkillError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    validation = validate_files(files)
    if not validation["passed"]:
        errors = dict(e.split(":", 1) for e in validation["syntax_errors"])
        raise HTTPException(status_code=502, detail=f"The LLM generated invalid Python ({describe_syntax_errors(errors)}). "
                            "Nothing was saved. Please retry.")
    validation["repaired_files"] = ctx.get("repaired_files", [])
    store.save(project_id, spec, files, build_number)

    return GenerateResponse(
        project_id=project_id,
        build_number=build_number,
        agent_name=spec.agent_name,
        slug=spec.slug,
        route=ctx["route"],
        gateway_url=gateway_url(spec),
        resource_suffix=resource_suffix(spec),
        cloud=spec.cloud,
        environment=spec.environment,
        region=region,
        version=spec.version,
        files=files,
        env_vars=[{k: v[k] for k in ("name", "value", "description", "secret")} for v in ctx["env_vars"]],
        warnings=build_warnings(spec),
        validation=validation,
    )


# ---------------- Agent Skills (built-in library + uploads) ----------------
@app.get("/api/skills")
def list_skills():
    return [s.summary() for s in skill_store.list()]


@app.get("/api/skills/{skill_id}")
def get_skill(skill_id: str):
    skill = skill_store.get(skill_id)
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    return {**skill.summary(), "contents": skill.files}


@app.post("/api/skills/upload", status_code=201)
async def upload_skill(request: Request, filename: str = Query(..., min_length=1, max_length=200)):
    """Upload a SKILL.md or a .zip skill folder as the raw request body (no multipart dependency)."""
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Upload is too large (max 1 MB).")
    try:
        skill, replaced = skill_store.add_upload(filename, bytes(body))
    except SkillError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {**skill.summary(), "replaced": replaced}


@app.delete("/api/skills/{skill_id}", status_code=204)
def delete_skill(skill_id: str):
    try:
        skill_store.delete(skill_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Skill not found") from None
    except SkillError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from None
    return Response(status_code=204)


# ---------------- Remote MCP servers ----------------
@app.post("/api/mcp/discover")
async def mcp_discover(req: McpDiscoverRequest):
    """Connect once to a remote MCP server and list its tools. The token is used for this request only."""
    try:
        return await discover_tools(req)
    except McpDiscoveryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None


@app.get("/api/projects")
def list_projects():
    return [
        {"project_id": p.id, "agent_name": p.spec.agent_name, "slug": p.spec.slug, "build_number": p.build_number,
         "cloud": p.spec.cloud, "environment": p.spec.environment, "updated_at": p.updated_at}
        for p in store.list()
    ]


@app.get("/api/projects/{project_id}/download")
def download(project_id: str):
    """Zip of the generated project WITHOUT secrets (the UI builds its own zip that can include a local .env)."""
    project = store.get(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    data = zip_files(project.files, project.spec.slug)
    filename = f"{project.spec.slug}-v{project.spec.version}-build{project.build_number}.zip"
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


# ---- Serve the built React UI (frontend/dist) when present: one process for web or desktop wrapper ----
_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _DIST.exists():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        candidate = _DIST / full_path
        if full_path and candidate.is_file() and _DIST in candidate.resolve().parents:
            return FileResponse(candidate)
        return FileResponse(_DIST / "index.html")
