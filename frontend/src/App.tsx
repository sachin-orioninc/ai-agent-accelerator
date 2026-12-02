import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import type { AgentSpec, Catalog, CloudId, EnvId, GenerateResponse } from "./types";
import Header from "./components/Header";
import Stepper, { type StepDef } from "./components/Stepper";
import Step1Agent from "./steps/Step1Agent";
import PlannedStep from "./steps/PlannedStep";
import { Icon } from "./components/Icon";
import { resourceSuffix } from "./util";

const DEFAULT_SPEC: AgentSpec = {
  project_id: null,
  use_case_id: "customer_support",
  agent_name: "Customer Support & Ticket Assistant",
  slug: "customer-support-agent",
  framework: "langgraph",
  provider: "azure_openai",
  model: "gpt-4o",
  temperature: 0.2,
  max_tokens: 1024,
  tools: [],
  skills: [],
  mcp_servers: [],
  system_prompt: "",
  cloud: "azure",
  environment: "dev",
  region: "eastus2",
  version: "1.0.0",
};

const CLOUD_NAME: Record<CloudId, string> = { azure: "Azure", aws: "AWS", gcp: "GCP" };
const REGISTRY_SHORT: Record<CloudId, string> = { azure: "ACR", aws: "ECR", gcp: "Artifact Registry" };

export default function App() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [spec, setSpec] = useState<AgentSpec>(DEFAULT_SPEC);
  const [apiKey, setApiKey] = useState("");
  const [result, setResult] = useState<GenerateResponse | null>(null);
  const [builtSpec, setBuiltSpec] = useState<string | null>(null);
  const [step, setStep] = useState(1);
  const [toast, setToast] = useState<string | null>(null);
  const [theme, setTheme] = useState<"light" | "dark">(() =>
    window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light",
  );

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  const notify = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((t) => (t === msg ? null : t)), 3500);
  }, []);

  const loadCatalog = useCallback(() => {
    setLoadError(null);
    api
      .catalog()
      .then((c) => {
        setCatalog(c);
        const uc = c.use_cases.find((u) => u.id === DEFAULT_SPEC.use_case_id) ?? c.use_cases[0];
        setSpec((s) => ({ ...s, tools: uc.tools, skills: uc.skills, system_prompt: uc.system_prompt }));
      })
      .catch((e: Error) => setLoadError(e.message));
  }, []);
  useEffect(loadCatalog, [loadCatalog]);

  const setCloud = (cloud: CloudId) => {
    if (!catalog) return;
    setSpec((s) => ({ ...s, cloud, region: catalog.clouds[cloud].default_region }));
  };
  const setEnv = (environment: EnvId) => setSpec((s) => ({ ...s, environment }));

  // Code is "stale" when anything affecting generation changed since the last build.
  const specKey = useMemo(() => JSON.stringify({ ...spec, project_id: null }), [spec]);
  const stale = result !== null && builtSpec !== specKey;

  const onGenerated = (r: GenerateResponse) => {
    setResult(r);
    setBuiltSpec(specKey);
    setSpec((s) => ({ ...s, project_id: r.project_id }));
  };

  const steps: StepDef[] = useMemo(() => {
    return [
      { id: 1, title: "Select Use Case", subtitle: "Prompt & Python/Docker", done: !!result && !stale },
      { id: 2, title: `${CLOUD_NAME[spec.cloud]} & Gateway`, subtitle: `${REGISTRY_SHORT[spec.cloud]} build & Terraform`, planned: true },
      { id: 3, title: "Cloud Verification", subtitle: "Verify live resources", planned: true },
      { id: 4, title: "Git & CI/CD Pipelines", subtitle: "Repo push & IaC/App CI/CD", planned: true },
      { id: 5, title: "Live Monitor", subtitle: "Test endpoint & logs", planned: true },
    ];
  }, [spec.cloud, result, stale]);

  if (loadError) {
    return (
      <div className="center-screen">
        <div className="card error-card">
          <Icon name="alert" />
          <h2>Cannot reach the accelerator API</h2>
          <p>{loadError}</p>
          <p className="muted">Start the backend: <code>uvicorn app.main:app --port 8000</code> (inside <code>backend/</code>).</p>
          <button className="btn primary" onClick={loadCatalog}>Retry</button>
        </div>
      </div>
    );
  }
  if (!catalog) return <div className="center-screen"><div className="spinner" /> Loading catalog…</div>;

  return (
    <div className="app">
      <Header
        catalog={catalog}
        useCaseName={spec.agent_name || "Untitled agent"}
        cloud={spec.cloud}
        region={spec.region}
        env={spec.environment}
        version={spec.version}
        suffix={resourceSuffix(spec.slug, spec.environment, spec.region)}
        theme={theme}
        onCloud={setCloud}
        onEnv={setEnv}
        onTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
        onSignIn={() => notify("Google SSO & multi-tenant workspaces are planned for the SaaS release.")}
      />
      <main className="container">
        <Stepper steps={steps} active={step} onSelect={setStep} />
        {step === 1 ? (
          <Step1Agent
            catalog={catalog}
            spec={spec}
            setSpec={setSpec}
            apiKey={apiKey}
            setApiKey={setApiKey}
            result={result}
            stale={stale}
            onGenerated={onGenerated}
            notify={notify}
            onNext={() => setStep(2)}
          />
        ) : (
          <PlannedStep step={step} catalog={catalog} spec={spec} result={result} onBack={() => setStep(1)} />
        )}
      </main>
      <footer className="footer">AI Agent Deployment Accelerator · v0.1.0 · Step 1 functional · Steps 2–5 in roadmap</footer>
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  );
}
