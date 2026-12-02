import type { Catalog, CloudId, EnvId } from "../types";
import { GoogleG, Icon } from "./Icon";

interface Props {
  catalog: Catalog;
  useCaseName: string;
  cloud: CloudId;
  region: string;
  env: EnvId;
  version: string;
  suffix: string;
  theme: "light" | "dark";
  onCloud: (c: CloudId) => void;
  onEnv: (e: EnvId) => void;
  onTheme: () => void;
  onSignIn: () => void;
}

export default function Header(p: Props) {
  const envs = Object.entries(p.catalog.environments) as [EnvId, { label: string; description: string }][];
  const clouds = Object.entries(p.catalog.clouds) as [CloudId, { label: string }][];
  return (
    <header className="topbar">
      <div className="topbar-inner">
        <div className="brand-row">
          <div className="brand">
            <span className="brand-mark" aria-hidden="true"><Icon name="rocket" size={22} /></span>
            <div className="brand-text">
              <h1 className="brand-title">AI Agent Deployment Accelerator</h1>
              <p className="brand-tagline">Build, containerize &amp; deploy AI agents to Azure, AWS or GCP</p>
            </div>
          </div>
          <div className="controls">
            <div className="segmented" role="radiogroup" aria-label="Environment">
              {envs.map(([id, e]) => (
                <button key={id} role="radio" aria-checked={p.env === id} title={e.description}
                  className={`seg ${p.env === id ? `active env-${id}` : ""}`} onClick={() => p.onEnv(id)}>
                  {e.label}
                </button>
              ))}
            </div>
            <div className="segmented" role="radiogroup" aria-label="Cloud provider">
              {clouds.map(([id, c]) => (
                <button key={id} role="radio" aria-checked={p.cloud === id}
                  className={`seg ${p.cloud === id ? "active cloud" : ""}`} onClick={() => p.onCloud(id)}>
                  {c.label}
                </button>
              ))}
            </div>
            <button className="btn outline" onClick={p.onSignIn}><GoogleG /> Sign in with Google</button>
            <button className="btn icon-btn outline" onClick={p.onTheme} aria-label="Toggle dark mode" title="Toggle theme">
              <Icon name={p.theme === "dark" ? "sun" : "moon"} />
            </button>
          </div>
        </div>
        <div className="context-line">
          <span className="ctx-strong"><Icon name="checkCircle" className="accent" /> Active Use Case: {p.useCaseName}</span>
          <span className="sep">·</span>
          <span>Cloud: <b>{p.catalog.clouds[p.cloud].label}</b> ({p.region})</span>
          <span className="sep">·</span>
          <span>Env: <b className="accent">{p.catalog.environments[p.env].label}</b></span>
          <span className="sep">·</span>
          <span>Resource Suffix: <code className="chip-code">{p.suffix}</code></span>
          <span className="sep">·</span>
          <span>Version: <b>v{p.version}</b></span>
        </div>
      </div>
    </header>
  );
}
