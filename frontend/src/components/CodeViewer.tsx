import { useEffect, useMemo, useState } from "react";
import hljs from "highlight.js/lib/core";
import python from "highlight.js/lib/languages/python";
import dockerfile from "highlight.js/lib/languages/dockerfile";
import ini from "highlight.js/lib/languages/ini";
import markdown from "highlight.js/lib/languages/markdown";
import plaintext from "highlight.js/lib/languages/plaintext";
import json from "highlight.js/lib/languages/json";
import yaml from "highlight.js/lib/languages/yaml";
import JSZip from "jszip";
import type { GenerateResponse } from "../types";
import { Icon } from "./Icon";
import { copyText, downloadBlob } from "../util";

hljs.registerLanguage("python", python);
hljs.registerLanguage("dockerfile", dockerfile);
hljs.registerLanguage("ini", ini);
hljs.registerLanguage("markdown", markdown);
hljs.registerLanguage("plaintext", plaintext);
hljs.registerLanguage("json", json);
hljs.registerLanguage("yaml", yaml);

interface Props {
  result: GenerateResponse | null;
  stale: boolean;
  busy: boolean;
  apiKey: string;
  keyEnv: string | null;
  onRegenerate: () => void;
  notify: (m: string) => void;
}

const PRIMARY = ["app/main.py", "Dockerfile"];

export default function CodeViewer({ result, stale, busy, apiKey, keyEnv, onRegenerate, notify }: Props) {
  const [active, setActive] = useState("app/main.py");
  const [includeKey, setIncludeKey] = useState(false);

  useEffect(() => {
    if (result && !result.files.some((f) => f.path === active)) setActive(result.files[0].path);
  }, [result, active]);

  const file = result?.files.find((f) => f.path === active);
  const html = useMemo(
    () => (file ? hljs.highlight(file.content || "# (empty file)\n", { language: hljs.getLanguage(file.language) ? file.language : "plaintext" }).value : ""),
    [file],
  );
  const lineCount = file ? file.content.split("\n").length : 0;

  const downloadZip = async () => {
    if (!result) return;
    const zip = new JSZip();
    const root = zip.folder(result.slug)!;
    result.files.forEach((f) => root.file(f.path, f.content));
    if (includeKey && apiKey && keyEnv) {
      // Include credentials in the archive only when the user explicitly opts in.
      const env = result.files.find((f) => f.path === ".env.example")!.content.replace(
        new RegExp(`^${keyEnv}=.*$`, "m"), () => `${keyEnv}=${apiKey}`,
      );
      root.file(".env", env);
    }
    const blob = await zip.generateAsync({ type: "blob" });
    downloadBlob(blob, `${result.slug}-v${result.version}-${result.environment}-build${result.build_number}.zip`);
    notify("Project ZIP downloaded.");
  };

  if (!result) {
    return (
      <div className="card code-card empty">
        <Icon name="code" size={28} />
        <h3>Your generated project will appear here</h3>
        <p className="muted">FastAPI service · LangChain/LangGraph agent · tools · Dockerfile · requirements.txt · .env.example · README</p>
        <ol className="muted small left">
          <li>Pick a use case and rename the agent</li>
          <li>Choose framework, model and tools</li>
          <li>Click <b>Generate</b></li>
        </ol>
      </div>
    );
  }

  return (
    <div className="card code-card">
      <div className="code-tabs">
        <Icon name="code" />
        {PRIMARY.map((p) => (
          <button key={p} className={`tab ${active === p ? "active" : ""}`} onClick={() => setActive(p)}>
            {p === "Dockerfile" ? "Container (Dockerfile)" : `Python API (${p})`}
          </button>
        ))}
      </div>
      <div className="code-toolbar">
        <button className="btn soft" onClick={onRegenerate} disabled={busy}><Icon name="refresh" /> Regenerate Code</button>
        <button className="btn outline" onClick={async () => notify((await copyText(file!.content)) ? `Copied ${file!.path}` : "Copy failed")}>
          <Icon name="copy" /> Copy {active.split("/").pop()}
        </button>
        <button className="btn outline" onClick={() => downloadBlob(new Blob([file!.content], { type: "text/plain" }), active.split("/").pop()!)}>
          <Icon name="download" /> Download {active.split("/").pop()}
        </button>
        <button className="btn primary" onClick={downloadZip}><Icon name="folder" /> Download Project (.zip)</button>
      </div>
      {apiKey && keyEnv && (
        <label className="inline-check">
          <input type="checkbox" checked={includeKey} onChange={(e) => setIncludeKey(e.target.checked)} />
          Include my API key in a local <code>.env</code> inside the ZIP (for local testing only — never commit it)
        </label>
      )}
      <div className="code-meta">
        <span>Agent: <b>{result.agent_name}</b> · Route: <code>{result.route}</code></span>
        <span>Code Build #{result.build_number} · {result.environment.toUpperCase()} · {result.validation.passed ? "✓ syntax check passed" : "syntax errors"}</span>
      </div>
      {stale && (
        <div className="stale-banner"><Icon name="alert" size={14} /> Settings changed since build #{result.build_number}. Click <b>Regenerate Code</b> to update.</div>
      )}
      <div className="code-body">
        <ul className="file-tree" aria-label="Generated files">
          {result.files.map((f) => (
            <li key={f.path}>
              <button className={f.path === active ? "active" : ""} onClick={() => setActive(f.path)} title={f.path}>
                <Icon name="file" size={13} /> {f.path}
              </button>
            </li>
          ))}
        </ul>
        <div className="code-scroll">
          <div className="gutter" aria-hidden="true">
            {Array.from({ length: lineCount }, (_, i) => <span key={i}>{i + 1}</span>)}
          </div>
          <pre className="hljs"><code dangerouslySetInnerHTML={{ __html: html }} /></pre>
        </div>
      </div>
    </div>
  );
}
