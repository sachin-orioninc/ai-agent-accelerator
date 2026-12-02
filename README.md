# AI Agent Deployment Accelerator

A 5-step wizard that turns an AI agent idea into a deployable, cloud-ready service that enterprise apps call with a single `POST` request.

| Step | What it does | Status |
|---|---|---|
| 1. Select Use Case | Name the agent, pick framework (LangChain / LangGraph), LLM provider & model, tools, write the system prompt → generate FastAPI + agent code, `Dockerfile`, `requirements.txt`, `.env.example`, README | **Functional** |
| 2. Cloud & Gateway | Build image (ACR / ECR / Artifact Registry) + Terraform for runtime and API gateway | Planned (UI placeholder) |
| 3. Cloud Verification | Verify live resources and health | Planned |
| 4. Git & CI/CD | Push repo, IaC + app pipelines, DEV→QA→PROD promotion | Planned |
| 5. Live Monitor | Test endpoint, logs, latency, token usage | Planned |

The header bar switches **environment** (DEV / QA / PROD) and **cloud** (Azure / AWS / GCP); generated code adapts (log level, CORS, region, secret store, gateway URL, managed identity).

## Architecture

```
frontend/  React + TypeScript (Vite)   — wizard UI, loading progress, code viewer, client-side ZIP
backend/   Python FastAPI              — catalog, provider-backed LLM code generation, validation, project store
  app/catalog.py        clouds, environments, providers/models, tools, use-case templates (data-driven)
  app/generator.py      specification → LLM prompt → validated project files (no template rendering or fallback)
  app/llm.py            Azure OpenAI / Azure AI Foundry / OpenAI / Anthropic / Bedrock / Gemini generation calls
  app/store.py          in-memory project store (swap for DB + tenant_id for SaaS)
  tests/                pytest: mocked provider calls, output validation, errors, rebuilds and credential isolation
```

**Web or Windows:** the backend also serves the built UI (`frontend/dist`), so the same app runs as a hosted SaaS web app or can be wrapped as a Windows desktop app (Tauri/Electron, or installed from Claude as a Windows app) without code changes.

## Generated agent service

- `POST /v1/agents/{slug}/invoke` → `{ output, session_id, request_id, agent, model, version, tools_used, usage, latency_ms }`
- `GET /health` for container probes
- LangChain 1.x `create_agent` **or** an explicit LangGraph `StateGraph` (agent ⇄ tools loop)
- Multi-turn memory per `session_id`, optional `X-API-Key` auth, CORS per environment
- Providers: Azure OpenAI (key or Managed Identity), Azure AI Foundry Models (Llama, Mistral, DeepSeek, Phi, Grok…), OpenAI, Anthropic, Amazon Bedrock (IAM role), Google Gemini
- Tools: knowledge base (PDF/MD, BM25), read-only SQL, enterprise REST API, ticketing webhook, Tavily web search, safe calculator, date/time
- Non-root Docker image on port 8080 with HEALTHCHECK

## Run it

**Windows (PowerShell):**

```powershell
.\start-dev.ps1          # backend on :8000, UI on http://localhost:5173
```

**macOS / Linux:** `./start-dev.sh`

**Single process (production-like):**

```bash
cd frontend && npm install && npm run build
cd ../backend && pip install -r requirements.txt
uvicorn app.main:app --port 8000      # open http://localhost:8000
```

Prerequisites: Python 3.10+, Node 18+.

## App Service Builder deployment (preview)

The root [builder.yaml](builder.yaml) targets **App Service Builder**, not standard App Service ZIP deployment/Oryx. Builder Preview is for development and testing only, not production.

- `frontend`: Node.js 24 builds the Vite project from `frontend/` and publishes `dist` at `/`.
- `backend`: Python 3.14 installs dependencies from `backend/requirements.txt` and runs Uvicorn on `0.0.0.0:8080`, mounted at `/api`. Builder preserves the prefix, matching the existing routes; health must return HTTP 200 at `/api/health`.
- Leave `VITE_API_BASE` unset so the browser uses the same public origin for API calls.

In the [Builder portal](https://builder.appservice.azure.com/), connect the source repository and branch with the app source root set to this directory (the one containing `builder.yaml`), then build and deploy. Include the manifest, frontend source/package/lock files, and backend source/requirements. Do **not** use the ZIP produced by `build.ps1`: it is for standard App Service and omits the Builder manifest and frontend build inputs. If using Builder's source ZIP workflow, put `builder.yaml` at the archive root and exclude `.env`, secrets, `.venv`, `node_modules`, and caches.

If Builder CLI is installed, run `builder manifest validate` from this directory before deployment. After activation, verify the main page, its JavaScript/CSS assets, `/api/health`, `/api/catalog`, and generation using real provider credentials.

Configure visitor authentication, managed identity, variables and scaling in Builder, **not** in the YAML. Require sign-in before sharing the app. Start with one replica because projects and uploaded skills are in memory; they are lost when the process restarts or scales to zero. Review Builder's current request-duration limits against the generation/repair timeout before relying on long generations.

See the [manifest reference](https://builder.appservice.azure.com/docs/reference/builder-yaml/) and [supported runtimes](https://builder.appservice.azure.com/docs/reference/runtimes/). Build success alone does not verify hosted startup, routing or provider access.

## LLM code generation

The **Generate** button calls the selected provider and model to create the project; there are no code templates. Use-case presets only prefill configuration.

- Azure OpenAI: enter the resource endpoint (`*.openai.azure.com`, or an AI Foundry / AI Services resource `*.services.ai.azure.com` / `*.cognitiveservices.azure.com`), deployment name and API version (default `2024-10-21`), plus an API key. With no key, authentication uses `DefaultAzureCredential` on the **backend** (for example Azure CLI login locally or Managed Identity when hosted).
- Azure AI Foundry Models (non-OpenAI catalog models such as Llama, Mistral, DeepSeek, Phi, Grok): enter the Foundry resource endpoint (`https://<resource>.services.ai.azure.com`, a pasted `/models` or `/api/projects/<name>` URL is accepted), the model deployment name and API version (default `2024-05-01-preview`). Without a key, the backend's `DefaultAzureCredential` is used. Legacy serverless endpoints (`*.models.ai.azure.com`) require a key. The generated agent uses `langchain-azure-ai` (`AzureAIChatCompletionsModel`). These models don't all support a JSON response mode, so markdown fences or `<think>` blocks around the JSON are stripped before strict validation.
- OpenAI, Anthropic and Google Gemini: enter a provider API key and a model available to that account.
- Bedrock: configure AWS credentials / IAM on the backend, select a permitted model or inference profile, and enter its Bedrock region.
- Generation requests allow up to 16,000 output tokens (8,192 on Bedrock), independently of the generated agent's **Agent max output tokens** setting. Select a model supporting that output budget. Each provider call times out after about 3 minutes; the whole generation (including one possible repair pass) after about 5½ minutes, with a 6-minute browser safety timeout. An indeterminate progress bar is displayed until generation and validation finish; it is not a fabricated completion percentage.
- **Syntax auto-repair:** if any generated Python file doesn't parse (typically an unescaped newline inside a string in the JSON payload), the backend sends only the broken files and their SyntaxErrors back to the same model once and asks for corrected versions. Only those files are replaced; if they still don't parse, the error names the file and line.
- Provider failures, truncation, invalid JSON, missing files, unsafe paths, modified system instructions and Python syntax errors are reported explicitly. No template fallback is used and failed output is not saved. Generated code is syntax-checked, **not executed or certified**; review it and test it before deployment.

**Privacy and cost:** generation sends the agent instructions and non-secret configuration to the selected LLM provider and may incur charges. The API key passes through the accelerator backend only for provider authentication; it is not placed in the LLM prompt, project store, response or server ZIP. Use HTTPS when hosting the accelerator. Do not expose this unauthenticated development API publicly. The optional “Include my API key” checkbox still adds a `.env` only to a ZIP assembled locally in the browser. Do not commit that file. Do not put credentials in the system instructions.

## Agent Skills

Step 1 lets you attach **skills** to an agent — reusable instructions in the [Agent Skills](https://agentskills.io) format (a folder with a `SKILL.md` whose frontmatter has `name` and `description`, plus optional reference files).

- **Built-in library** (`backend/app/skills_library/`): customer-email-reply, ticket-triage, pii-protection, executive-summary, sql-analysis-playbook, grounded-answers. Use-case presets pre-select relevant ones.
- **Upload your own**: drop a `SKILL.md` or a `.zip` of a skill folder. Allowed files: .md, .txt, .json, .csv, .yaml/.yml — scripts and other executables are rejected. Limits: 1 MB upload, 25 files, 256 KB per file; path traversal, symlinks and zip bombs are blocked. Re-uploading a skill with the same name replaces it.
- **Loaded on demand**: the generated project gets `skills/<name>/…` and `app/skills_runtime.py` (written by the platform, not the LLM). Only skill names and descriptions are appended to the system prompt; the agent calls the `load_skill(name, file)` tool to read full instructions or reference files when relevant. Skill contents are not sent to the LLM during code generation.
- API: `GET /api/skills`, `GET /api/skills/{id}`, `POST /api/skills/upload?filename=…` (raw body), `DELETE /api/skills/{id}` (uploaded only). Uploaded skills are kept in memory for now (lost on restart).

## MCP servers (remote)

Step 1 can attach remote [MCP](https://modelcontextprotocol.io) servers to an agent: Streamable HTTP (recommended) or legacy SSE over HTTPS. Local/stdio servers are intentionally not supported, so nothing extra runs inside the agent container.

- **Configure** name, URL, transport and auth (none, bearer token, or a custom header such as `X-API-Key`). Up to 10 servers.
- **Test & list tools** connects once from the accelerator backend (`POST /api/mcp/discover`) and lists the server's tools, so you can untick tools the agent must not use (all ticked = allow every tool, including ones added later). SSRF safeguards apply: HTTPS only, every resolved IP must be public (no private, loopback, link-local or metadata addresses), no cross-origin redirects, 15 s timeout. The token is used for that single request and never stored or logged. Self-hosted deployments that must reach internal MCP servers can set `ACCELERATOR_MCP_ALLOW_PRIVATE=true` (also allows `http://`).
- **Generated agent**: the platform adds `app/mcp_runtime.py` and `app/mcp_servers.json` (not written by the LLM) and `langchain-mcp-adapters` to requirements. At startup `load_mcp_tools()` discovers each server's tools, applies the allow-list and adds them to the agent. URLs and tokens come from `MCP_<NAME>_URL` / `MCP_<NAME>_TOKEN` env vars (tokens belong in the cloud secret store). An unreachable server is skipped with a warning unless `MCP_REQUIRED=true` (recommended for PROD).
- **Enterprise REST API tool vs MCP**: the REST tool is a single generic GET against one base URL where the model guesses the path; an MCP server publishes named tools with typed parameters, so prefer MCP for APIs with more than a couple of operations.

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && pytest -q
```

Tests mock provider responses and do not spend tokens or validate real-account connectivity.

## Roadmap to SaaS

1. Google/Entra SSO, tenants & workspaces; persist projects in Postgres with `tenant_id`.
2. Step 2: Terraform modules per cloud + image build runners.
3. Step 4: GitHub / Azure DevOps / GitLab pipeline templates with OIDC.
4. Step 5: live test console, logs, metrics, cost per request.
5. Usage metering & billing per tenant.
