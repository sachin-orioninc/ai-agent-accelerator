import type { AgentSpec, Catalog, GenerateResponse, GenerationConnection, McpAuth, McpDiscovery, McpTransport, SkillDetail, SkillSummary } from "./types";

const BASE = (import.meta as unknown as { env: Record<string, string> }).env.VITE_API_BASE ?? "";

async function handle<T>(res: Response): Promise<T> {
  if (res.ok) return res.json() as Promise<T>;
  let message = `${res.status} ${res.statusText}`;
  try {
    const body = await res.json();
    if (Array.isArray(body.detail)) {
      message = body.detail
        .map((d: { loc?: string[]; msg: string }) => `${(d.loc ?? []).slice(1).join(".")}: ${d.msg.replace(/^Value error, /, "")}`)
        .join("\n");
    } else if (body.detail) {
      message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    }
  } catch { /* non-JSON error */ }
  throw new Error(message);
}

export const api = {
  catalog: () => fetch(`${BASE}/api/catalog`).then((r) => handle<Catalog>(r)),
  skills: () => fetch(`${BASE}/api/skills`).then((r) => handle<SkillSummary[]>(r)),
  skill: (id: string) => fetch(`${BASE}/api/skills/${encodeURIComponent(id)}`).then((r) => handle<SkillDetail>(r)),
  uploadSkill: (file: File) =>
    fetch(`${BASE}/api/skills/upload?filename=${encodeURIComponent(file.name)}`, {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: file,
    }).then((r) => handle<SkillSummary & { replaced: boolean }>(r)),
  discoverMcp: (req: { url: string; transport: McpTransport; auth: McpAuth; header_name: string; token: string }) =>
    fetch(`${BASE}/api/mcp/discover`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
      signal: AbortSignal.timeout(30000),
    }).then((r) => handle<McpDiscovery>(r)),
  deleteSkill: async (id: string) => {
    const r = await fetch(`${BASE}/api/skills/${encodeURIComponent(id)}`, { method: "DELETE" });
    if (!r.ok) await handle(r);
  },
  generate: async (spec: AgentSpec, connection: GenerationConnection) => {
    try {
      const response = await fetch(`${BASE}/api/agents/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...spec, connection }),
        signal: AbortSignal.timeout(360000),
      });
      return await handle<GenerateResponse>(response);
    } catch (error) {
      if (error instanceof DOMException && error.name === "TimeoutError") {
        throw new Error("Code generation timed out. Check the LLM provider connection and retry.");
      }
      throw error;
    }
  },
};
