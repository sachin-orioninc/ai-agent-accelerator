import { useState } from "react";
import type { AgentSpec, GenerateResponse } from "../types";
import { Icon } from "./Icon";
import { copyText } from "../util";

type Lang = "curl" | "python" | "javascript" | "csharp";

function gatewayPreview(spec: AgentSpec) {
  const short = spec.slug.slice(0, 24).replace(/-+$/, "");
  const route = `/v1/agents/${spec.slug}/invoke`;
  if (spec.cloud === "azure") return `https://apim-ai-${short}-${spec.environment}-${spec.region}.azure-api.net${route}`;
  if (spec.cloud === "aws") return `https://api-ai-${short}-${spec.environment}.execute-api.${spec.region}.amazonaws.com${route}`;
  return `https://gw-ai-${short}-${spec.environment}-${spec.region}.gateway.dev${route}`;
}

function snippet(lang: Lang, url: string, keyHeader: string) {
  const body = `{"input": "Where is my order #12345?", "session_id": "customer-42"}`;
  switch (lang) {
    case "curl":
      return `curl -X POST "${url}" \\\n  -H "Content-Type: application/json" \\\n  -H "${keyHeader}: <your-key>" \\\n  -d '${body}'`;
    case "python":
      return `import requests\n\nresp = requests.post(\n    "${url}",\n    headers={"${keyHeader}": "<your-key>"},\n    json={"input": "Where is my order #12345?", "session_id": "customer-42"},\n    timeout=60,\n)\nresp.raise_for_status()\nprint(resp.json()["output"])`;
    case "javascript":
      return `const res = await fetch("${url}", {\n  method: "POST",\n  headers: { "Content-Type": "application/json", "${keyHeader}": "<your-key>" },\n  body: JSON.stringify({ input: "Where is my order #12345?", session_id: "customer-42" }),\n});\nconst { output } = await res.json();`;
    case "csharp":
      return `using var http = new HttpClient();\nhttp.DefaultRequestHeaders.Add("${keyHeader}", "<your-key>");\nvar res = await http.PostAsJsonAsync("${url}",\n    new { input = "Where is my order #12345?", session_id = "customer-42" });\nvar json = await res.Content.ReadFromJsonAsync<JsonElement>();\nConsole.WriteLine(json.GetProperty("output").GetString());`;
  }
}

export default function IntegrationPanel({ spec, result, compact }: { spec: AgentSpec; result: GenerateResponse | null; compact?: boolean }) {
  const [lang, setLang] = useState<Lang>("curl");
  const [target, setTarget] = useState<"gateway" | "local">("gateway");
  const gw = result && !compact ? result.gateway_url : gatewayPreview(spec);
  const keyHeader = spec.cloud === "azure" ? "Ocp-Apim-Subscription-Key" : spec.cloud === "aws" ? "x-api-key" : "X-API-Key";

  if (compact) {
    return (
      <div className="integration compact">
        <div className="int-title">How Your Existing Enterprise App Connects to “{spec.agent_name || "your agent"}”:</div>
        <div className="muted small">Your existing app stays decoupled and sends a standard JSON POST request to:</div>
        <code className="url">POST {gw}</code>
      </div>
    );
  }

  const url = target === "gateway" ? gw : `http://localhost:8080/v1/agents/${spec.slug}/invoke`;
  const header = target === "gateway" ? keyHeader : "X-API-Key";
  const code = snippet(lang, url, header);
  return (
    <div className="card">
      <div className="card-head row">
        <h3><Icon name="zap" /> Integration snippets</h3>
        <div className="segmented small">
          <button className={`seg ${target === "gateway" ? "active cloud" : ""}`} onClick={() => setTarget("gateway")}>Gateway (after deploy)</button>
          <button className={`seg ${target === "local" ? "active cloud" : ""}`} onClick={() => setTarget("local")}>Local Docker</button>
        </div>
      </div>
      <div className="lang-tabs">
        {(["curl", "python", "javascript", "csharp"] as Lang[]).map((l) => (
          <button key={l} className={`tab ${lang === l ? "active" : ""}`} onClick={() => setLang(l)}>
            {{ curl: "cURL", python: "Python", javascript: "JavaScript", csharp: "C# / .NET" }[l]}
          </button>
        ))}
        <button className="btn outline xs push" onClick={() => copyText(code)}><Icon name="copy" size={12} /> Copy</button>
      </div>
      <pre className="snippet">{code}</pre>
      <div className="muted small">
        Response: <code>{`{ output, session_id, request_id, tools_used, usage, latency_ms }`}</code> — reuse <code>session_id</code> for multi-turn chats.
        {target === "gateway" && " The gateway URL is a projection; it becomes live after Step 2."}
      </div>
    </div>
  );
}
