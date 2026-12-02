import { useState } from "react";
import { api } from "../api";
import type { McpAuth, McpDiscovery, McpServerSpec, McpTransport } from "../types";
import { Icon } from "./Icon";

const MAX_SERVERS = 10;
const NAME_RE = /^[a-z][a-z0-9_-]{0,31}$/;
const HEADER_RE = /^[A-Za-z0-9-]{1,64}$/;
const FORBIDDEN_HEADERS = ["host", "content-length", "content-type", "connection", "transfer-encoding", "cookie", "accept",
  "mcp-session-id", "mcp-protocol-version"];

export const envPrefix = (name: string) => "MCP_" + name.toUpperCase().replace(/[^A-Z0-9]/g, "_");

/** Client-side mirror of backend validation; returns one message per invalid server (by index). */
export function mcpErrors(servers: McpServerSpec[]): Record<number, string> {
  const errors: Record<number, string> = {};
  const prefixes = servers.map((s) => envPrefix(s.name));
  servers.forEach((s, i) => {
    if (!NAME_RE.test(s.name)) errors[i] = "Name: start with a letter; use a-z, 0-9, '-' or '_' (max 32).";
    else if (prefixes.indexOf(prefixes[i]) !== i) errors[i] = "Name clashes with another MCP server.";
    else if (!/^https?:\/\/[^\s/@]+(\/\S*)?$/.test(s.url.trim())) errors[i] = "Enter the server's full URL, e.g. https://mcp.example.com/mcp.";
    else if (s.auth === "header" && (!HEADER_RE.test(s.header_name) || FORBIDDEN_HEADERS.includes(s.header_name.toLowerCase())))
      errors[i] = "Enter a valid custom header name, e.g. X-API-Key.";
  });
  return errors;
}

interface UiState { key: number; token: string; busy: boolean; error: string | null; discovery: McpDiscovery | null }

interface Props {
  servers: McpServerSpec[];
  onChange: (servers: McpServerSpec[]) => void;
  notify: (m: string) => void;
}

let nextKey = 1;
const newUi = (): UiState => ({ key: nextKey++, token: "", busy: false, error: null, discovery: null });

export default function McpServers({ servers, onChange, notify }: Props) {
  const [ui, setUi] = useState<UiState[]>(() => servers.map(newUi));
  // Keep UI state aligned if servers were replaced from outside (e.g. reset).
  const rows = servers.map((s, i) => ({ s, u: ui[i] ?? newUi() }));
  const errors = mcpErrors(servers);

  const patchServer = (i: number, patch: Partial<McpServerSpec>) =>
    onChange(servers.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  const patchUi = (i: number, patch: Partial<UiState>) =>
    setUi((prev) => {
      const next = servers.map((_, j) => prev[j] ?? newUi());
      next[i] = { ...next[i], ...patch };
      return next;
    });

  const add = () => {
    const used = new Set(servers.map((s) => s.name));
    let n = servers.length + 1;
    while (used.has(`server${n}`)) n++;
    onChange([...servers, { name: `server${n}`, url: "", transport: "streamable_http", auth: "bearer", header_name: "",
      allowed_tools: [], description: "" }]);
    setUi((prev) => [...servers.map((_, j) => prev[j] ?? newUi()), newUi()]);
  };

  const remove = (i: number) => {
    onChange(servers.filter((_, j) => j !== i));
    setUi((prev) => servers.map((_, j) => prev[j] ?? newUi()).filter((_, j) => j !== i));
  };

  const test = async (i: number) => {
    const s = servers[i];
    patchUi(i, { busy: true, error: null });
    try {
      const d = await api.discoverMcp({ url: s.url.trim(), transport: s.transport, auth: s.auth, header_name: s.header_name, token: ui[i]?.token ?? "" });
      // Keep only previously allowed tools that still exist; empty = all.
      const names = new Set(d.tools.map((t) => t.name));
      patchServer(i, { allowed_tools: s.allowed_tools.filter((t) => names.has(t)) });
      patchUi(i, { busy: false, discovery: d });
      notify(`Connected to ${d.server_name || s.name}: ${d.tools.length} tool(s).`);
    } catch (e) {
      const msg = e instanceof DOMException && e.name === "TimeoutError" ? "The MCP server did not respond in time." : (e as Error).message;
      patchUi(i, { busy: false, error: msg, discovery: null });
    }
  };

  const toggleTool = (i: number, tool: string, all: string[]) => {
    const current = servers[i].allowed_tools.length ? servers[i].allowed_tools : all;
    const next = current.includes(tool) ? current.filter((t) => t !== tool) : [...current, tool];
    // All tools checked → store [] (= allow every tool the server exposes).
    patchServer(i, { allowed_tools: next.length === all.length ? [] : next });
  };

  return (
    <div className="field">
      <div className="field-label">
        <label>MCP Servers (remote)</label>
        <span className="aside">{servers.length} configured</span>
      </div>

      {rows.map(({ s, u }, i) => {
        const allTools = u.discovery?.tools.map((t) => t.name) ?? [];
        const prefix = envPrefix(s.name || "server");
        return (
          <div className="mcp-card" key={u.key}>
            <div className="grid-2">
              <div>
                <div className="mini-label">Name</div>
                <input aria-label="MCP server name" value={s.name} maxLength={32}
                  onChange={(e) => patchServer(i, { name: e.target.value.toLowerCase() })} />
              </div>
              <div>
                <div className="mini-label">Transport</div>
                <select aria-label="MCP transport" value={s.transport} onChange={(e) => patchServer(i, { transport: e.target.value as McpTransport })}>
                  <option value="streamable_http">Streamable HTTP</option>
                  <option value="sse">SSE (legacy)</option>
                </select>
              </div>
            </div>
            <div className="mini-label">Server URL</div>
            <input aria-label="MCP server URL" value={s.url} placeholder="https://mcp.example.com/mcp"
              onChange={(e) => patchServer(i, { url: e.target.value })} />
            <div className="grid-2">
              <div>
                <div className="mini-label">Authentication</div>
                <select aria-label="MCP auth" value={s.auth} onChange={(e) => patchServer(i, { auth: e.target.value as McpAuth })}>
                  <option value="bearer">Bearer token</option>
                  <option value="header">Custom header (API key)</option>
                  <option value="none">None</option>
                </select>
              </div>
              {s.auth === "header" ? (
                <div>
                  <div className="mini-label">Header name</div>
                  <input aria-label="MCP header name" value={s.header_name} placeholder="X-API-Key"
                    onChange={(e) => patchServer(i, { header_name: e.target.value.trim() })} />
                </div>
              ) : <div />}
            </div>
            {s.auth !== "none" && (
              <>
                <div className="mini-label">Token (only for “Test” — never stored)</div>
                <input aria-label="MCP token" type="password" autoComplete="off" value={u.token}
                  onChange={(e) => patchUi(i, { token: e.target.value })} />
              </>
            )}
            <div className="mini-label">What it's for (optional)</div>
            <input aria-label="MCP description" value={s.description} maxLength={300} placeholder="e.g. CRM: customers, orders and cases"
              onChange={(e) => patchServer(i, { description: e.target.value })} />

            {errors[i] && <div className="field-error">{errors[i]}</div>}

            <div className="mcp-actions">
              <button type="button" className="btn soft xs" onClick={() => test(i)} disabled={u.busy || !!errors[i]}>
                {u.busy ? <span className="spinner sm dark" /> : <Icon name="plug" size={12} />} {u.busy ? "Connecting…" : "Test & list tools"}
              </button>
              <button type="button" className="btn outline xs" onClick={() => remove(i)}>Remove</button>
              <span className="muted small push">
                Env: <code>{prefix}_URL</code>{s.auth !== "none" && <>, <code>{prefix}_TOKEN</code></>}
              </span>
            </div>

            {u.error && <div className="alert error"><Icon name="alert" size={14} /> <pre>{u.error}</pre></div>}
            {u.discovery ? (
              <div className="mcp-tools">
                <div className="small">
                  <Icon name="checkCircle" size={13} className="ok" /> Connected to <b>{u.discovery.server_name || s.name}</b>
                  {u.discovery.server_version && ` v${u.discovery.server_version}`} · {u.discovery.tools.length} tool(s) ·{" "}
                  {s.allowed_tools.length ? `${s.allowed_tools.length} allowed` : "all allowed"}
                </div>
                {u.discovery.tools.map((t) => {
                  const on = s.allowed_tools.length === 0 || s.allowed_tools.includes(t.name);
                  return (
                    <label key={t.name} className={`mcp-tool ${on ? "on" : ""}`}>
                      <input type="checkbox" checked={on} onChange={() => toggleTool(i, t.name, allTools)} />
                      <span>
                        <code>{t.name}</code>{t.parameters.length > 0 && <span className="muted small"> ({t.parameters.join(", ")})</span>}
                        <span className="tool-desc">{t.description}</span>
                      </span>
                    </label>
                  );
                })}
                {s.allowed_tools.length === 0 && <div className="field-hint">All tools are allowed, including any the server adds later. Untick tools to restrict the agent.</div>}
              </div>
            ) : (
              !u.error && (
                <div className="field-hint">
                  {s.allowed_tools.length
                    ? `Allowed tools: ${s.allowed_tools.join(", ")}`
                    : "Not tested yet — every tool the server exposes will be available to the agent."}
                </div>
              )
            )}
          </div>
        );
      })}

      <button type="button" className="btn outline block-outline" onClick={add} disabled={servers.length >= MAX_SERVERS}>
        <Icon name="plus" size={14} /> Add MCP server
      </button>
      <div className="field-hint">
        Remote MCP servers (Streamable HTTP or SSE over HTTPS). The agent discovers the server's tools at startup and calls them by name.
        URLs and tokens are read from environment variables, so tokens go in the cloud secret store, never in code.
      </div>
    </div>
  );
}
