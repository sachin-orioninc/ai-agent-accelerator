import { useMemo, useState, type Dispatch, type SetStateAction } from "react";
import { api } from "../api";
import type { AgentSpec, Catalog, GenerateResponse } from "../types";
import { Icon } from "../components/Icon";
import CodeViewer from "../components/CodeViewer";
import IntegrationPanel from "../components/IntegrationPanel";
import SkillsPicker from "../components/SkillsPicker";
import McpServers, { mcpErrors } from "../components/McpServers";
import { slugify } from "../util";

interface Props {
  catalog: Catalog;
  spec: AgentSpec;
  setSpec: Dispatch<SetStateAction<AgentSpec>>;
  apiKey: string;
  setApiKey: (k: string) => void;
  result: GenerateResponse | null;
  stale: boolean;
  onGenerated: (r: GenerateResponse) => void;
  notify: (m: string) => void;
  onNext: () => void;
}

export default function Step1Agent({ catalog, spec, setSpec, apiKey, setApiKey, result, stale, onGenerated, notify, onNext }: Props) {
  const [slugTouched, setSlugTouched] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [azureEndpoint, setAzureEndpoint] = useState("");
  const [azureApiVersion, setAzureApiVersion] = useState("2024-10-21");
  const [awsRegion, setAwsRegion] = useState("us-east-1");

  const provider = catalog.providers[spec.provider];
  const isAzure = spec.provider === "azure_openai" || spec.provider === "azure_ai_foundry";
  const cloud = catalog.clouds[spec.cloud];
  const noTemp = catalog.no_temperature_prefixes.some((p) => spec.model.toLowerCase().startsWith(p));
  const update = (patch: Partial<AgentSpec>) => setSpec((s) => ({ ...s, ...patch }));

  // Client-side validation mirrors the backend so users get instant feedback.
  const errors = useMemo(() => {
    const e: Record<string, string> = {};
    if (spec.agent_name.trim().length < 3) e.agent_name = "At least 3 characters";
    else if (/["\\`]/.test(spec.agent_name)) e.agent_name = "Quotes and backslashes are not allowed";
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(spec.slug) || spec.slug.length < 3) e.slug = "Lowercase letters, digits and hyphens (min 3)";
    if (!spec.model.trim()) e.model = "Model is required";
    else if (!/^[A-Za-z0-9._:/@-]+$/.test(spec.model)) e.model = "Invalid characters in model id";
    if (spec.system_prompt.trim().length < 10) e.system_prompt = "Describe the agent (min 10 characters)";
    if (!/^\d+\.\d+\.\d+$/.test(spec.version)) e.version = "Use semantic version, e.g. 1.2.0";
    if (provider.has_key && !provider.key_optional && !apiKey.trim()) e.api_key = "API key is required for code generation";
    if (isAzure) {
      if (!azureEndpointPattern(spec.provider).test(azureEndpoint.trim())) {
        e.azure_endpoint = spec.provider === "azure_openai"
          ? "Enter an Azure OpenAI or AI Foundry resource endpoint"
          : "Enter an Azure AI Foundry endpoint";
      }
      if (!/^\d{4}-\d{2}-\d{2}(-preview)?$/.test(azureApiVersion)) e.azure_api_version = "Use an Azure API version, e.g. 2024-10-21";
    }
    if (spec.provider === "aws_bedrock" && !/^[a-z]{2}(-[a-z]+)+-\d+$/.test(awsRegion)) e.aws_region = "Enter a valid AWS region";
    if (Object.keys(mcpErrors(spec.mcp_servers)).length) e.mcp = "Fix the MCP server settings";
    return e;
  }, [spec, provider, isAzure, apiKey, azureEndpoint, azureApiVersion, awsRegion]);
  const valid = Object.keys(errors).length === 0;

  // "Mention SQL, PDF or API" → suggest matching tools that aren't selected yet.
  const suggestions = useMemo(() => {
    const text = spec.system_prompt.toLowerCase();
    return Object.entries(catalog.tools)
      .map(([id, t]) => ({ id, label: t.label, hit: t.keywords.find((k) => new RegExp(`\\b${k}`).test(text)) }))
      .filter((s) => s.hit && !spec.tools.includes(s.id));
  }, [spec.system_prompt, spec.tools, catalog.tools]);

  const pickUseCase = (id: string) => {
    const uc = catalog.use_cases.find((u) => u.id === id)!;
    setSlugTouched(false);
    update({
      use_case_id: uc.id,
      agent_name: uc.name,
      slug: uc.slug,
      tools: uc.tools,
      skills: uc.skills,
      system_prompt: uc.system_prompt,
      project_id: null,
    });
  };

  const setProvider = (id: string) => {
    const p = catalog.providers[id];
    update({ provider: id, model: p.models[0].id });
    setApiKey("");
    // Azure OpenAI and the Foundry model-inference API use different API versions.
    if (id === "azure_openai") setAzureApiVersion("2024-10-21");
    if (id === "azure_ai_foundry") setAzureApiVersion("2024-05-01-preview");
  };

  const toggleTool = (id: string) =>
    update({ tools: spec.tools.includes(id) ? spec.tools.filter((t) => t !== id) : [...spec.tools, id] });

  const generate = async () => {
    if (busy) return;
    if (!valid) {
      setError("Please fix the highlighted fields.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const r = await api.generate({ ...spec, temperature: noTemp ? null : spec.temperature }, {
        api_key: apiKey.trim(),
        azure_endpoint: azureEndpoint.trim(),
        azure_api_version: azureApiVersion,
        aws_region: awsRegion,
      });
      onGenerated(r);
      const fixed = r.validation.repaired_files ?? [];
      notify(`Build #${r.build_number} generated — ${r.files.length} files, ${r.validation.python_files_checked} Python files syntax-checked`
        + (fixed.length ? `; syntax auto-fixed in ${fixed.join(", ")}.` : "."));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Code generation failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="step-body" aria-busy={busy}>
      {/* ---------- 1. Use case ---------- */}
      <div className="card">
        <div className="card-head">
          <h2><Icon name="sparkles" /> 1. Select Use Case</h2>
          <p className="muted">Start from a use-case preset — it pre-fills the name, endpoint, prompt, tools and skills. Everything stays editable.</p>
        </div>
        <div className="usecase-grid">
          {catalog.use_cases.map((uc) => (
            <button key={uc.id} disabled={busy} className={`usecase ${spec.use_case_id === uc.id ? "selected" : ""}`} onClick={() => pickUseCase(uc.id)}
              aria-pressed={spec.use_case_id === uc.id}>
              <span className="uc-icon"><Icon name={uc.icon} size={18} /></span>
              <span className="uc-name">{uc.name}</span>
              <span className="uc-sum">{uc.summary}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="two-col">
        {/* ---------- 2. Configure ---------- */}
        <fieldset className="card form-card" disabled={busy}>
          <div className="card-head">
            <h2><Icon name="pencil" /> 2. Rename Agent & Write Custom Instructions</h2>
            <p className="muted">Customize the agent name, endpoint slug, model, tools and system instructions, then click Generate Code.</p>
          </div>

          <Field label="Custom Agent Name (Rename Agent)" aside="Updates FastAPI, Dockerfile & AI Gateway" error={errors.agent_name}>
            <input value={spec.agent_name} maxLength={80}
              onChange={(e) => update({ agent_name: e.target.value, ...(slugTouched ? {} : { slug: slugify(e.target.value) }) })} />
          </Field>

          <Field label="AI Gateway Route Slug (Auto-derived from Agent Name, or customize)" error={errors.slug}>
            <div className="input-affix">
              <span>/v1/agents/</span>
              <input value={spec.slug} maxLength={40}
                onChange={(e) => { setSlugTouched(true); update({ slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "") }); }} />
              <span>/invoke</span>
            </div>
          </Field>

          <div className="grid-2">
            <Field label="Agent Framework">
              <div className="segmented full">
                {(Object.keys(catalog.frameworks) as (keyof Catalog["frameworks"])[]).map((f) => (
                  <button key={f} className={`seg ${spec.framework === f ? "active cloud" : ""}`} onClick={() => update({ framework: f })}
                    title={catalog.frameworks[f].description}>
                    {catalog.frameworks[f].label}
                  </button>
                ))}
              </div>
            </Field>
            <Field label="Version" error={errors.version}>
              <input value={spec.version} onChange={(e) => update({ version: e.target.value.trim() })} />
            </Field>
          </div>

          <div className="grid-2">
            <Field label="LLM Provider" hint={cloud.native_providers.includes(spec.provider) ? `Native to ${cloud.label}` : `Cross-cloud (native: ${catalog.providers[cloud.recommended_provider].label})`}>
              <select value={spec.provider} onChange={(e) => setProvider(e.target.value)}>
                {Object.entries(catalog.providers).map(([id, p]) => (
                  <option key={id} value={id}>{p.label}</option>
                ))}
              </select>
            </Field>
            <Field label="Model / Deployment" hint={provider.model_hint} error={errors.model}>
              <input list="model-options" value={spec.model} onChange={(e) => update({ model: e.target.value })} />
              <datalist id="model-options">
                {provider.models.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
              </datalist>
            </Field>
          </div>

          {provider.has_key ? (
            <Field label={provider.key_label} error={errors.api_key} hint="Sent to the backend only to authenticate this LLM request; not saved in projects or logs."
              aside={<span className="secure"><Icon name="shield" size={12} /> Request-only credential</span>}>
              <div className="input-affix">
                <span><Icon name="key" size={14} /></span>
                <input type={showKey ? "text" : "password"} value={apiKey} autoComplete="off" spellCheck={false}
                  placeholder={provider.key_optional ? "Leave blank to use the backend's Azure identity" : "Paste API key for code generation"}
                  onChange={(e) => setApiKey(e.target.value)} />
                <button className="affix-btn" onClick={() => setShowKey((v) => !v)} aria-label={showKey ? "Hide key" : "Show key"}>
                  <Icon name={showKey ? "eyeOff" : "eye"} size={14} />
                </button>
              </div>
            </Field>
          ) : (
            <div className="note"><Icon name="info" size={14} /> Generation uses the backend's AWS credential chain / IAM role.</div>
          )}

          {isAzure && (
            <>
              <Field label={spec.provider === "azure_openai" ? "Azure OpenAI / AI Foundry endpoint" : "Azure AI Foundry endpoint"}
                error={errors.azure_endpoint}
                hint="The resource hosting the selected deployment (not the generated agent URL). Foundry project URLs are accepted.">
                <input aria-label="Azure endpoint" value={azureEndpoint}
                  placeholder={spec.provider === "azure_openai" ? "https://your-resource.openai.azure.com/" : "https://your-resource.services.ai.azure.com/models"}
                  onChange={(e) => setAzureEndpoint(e.target.value)} />
              </Field>
              <Field label="Azure API version" error={errors.azure_api_version}>
                <input aria-label="Azure API version" value={azureApiVersion} onChange={(e) => setAzureApiVersion(e.target.value.trim())} />
              </Field>
            </>
          )}
          {spec.provider === "aws_bedrock" && (
            <Field label="Bedrock model region" error={errors.aws_region}>
              <input aria-label="Bedrock model region" value={awsRegion} onChange={(e) => setAwsRegion(e.target.value.trim())} />
            </Field>
          )}

          <div className="grid-2">
            <Field label={`Temperature ${noTemp ? "(n/a for reasoning models)" : `: ${spec.temperature ?? 0}`}`}>
              <input type="range" min={0} max={1} step={0.05} disabled={noTemp}
                value={spec.temperature ?? 0} onChange={(e) => update({ temperature: Number(e.target.value) })} />
            </Field>
            <Field label="Agent max output tokens" hint={`Configures the generated agent. Code generation has a separate ${spec.provider === "aws_bedrock" ? "8,192" : "16,000"}-token output budget.`}>
              <input type="number" min={64} max={32000} step={64} value={spec.max_tokens}
                onChange={(e) => update({ max_tokens: Math.max(64, Math.min(32000, Number(e.target.value) || 64)) })} />
            </Field>
          </div>

          <Field label="Region">
            <select value={spec.region} onChange={(e) => update({ region: e.target.value })}>
              {cloud.regions.map((r) => <option key={r}>{r}</option>)}
            </select>
          </Field>

          <Field label="Agent Tools" hint="Selected tools add their code, packages and environment variables automatically.">
            <div className="tools-grid">
              {Object.entries(catalog.tools).map(([id, t]) => (
                <label key={id} className={`tool ${spec.tools.includes(id) ? "on" : ""}`} title={t.description}>
                  <input type="checkbox" checked={spec.tools.includes(id)} onChange={() => toggleTool(id)} />
                  <span>
                    <span className="tool-name">{t.label}</span>
                    <span className="tool-desc">{t.description}</span>
                  </span>
                </label>
              ))}
            </div>
          </Field>

          <SkillsPicker selected={spec.skills} onChange={(skills) => update({ skills })} notify={notify} disabled={busy} />

          <McpServers servers={spec.mcp_servers} onChange={(mcp_servers) => update({ mcp_servers })} notify={notify} />

          <Field label="Custom Agent Instructions (System Prompt)" aside="Tip: Mention SQL, PDF, or API to auto-suggest tools" error={errors.system_prompt}>
            <textarea rows={8} className="mono" value={spec.system_prompt} onChange={(e) => update({ system_prompt: e.target.value })} />
          </Field>
          {suggestions.length > 0 && (
            <div className="suggestions">
              {suggestions.map((s) => (
                <button key={s.id} className="chip" onClick={() => toggleTool(s.id)}>
                  <Icon name="plus" size={12} /> Detected “{s.hit}” → add {s.label}
                </button>
              ))}
            </div>
          )}

          {error && <div className="alert error" role="alert"><Icon name="alert" size={14} /> <pre>{error}</pre></div>}

          <button className="btn primary block" onClick={generate} disabled={busy}>
            {busy ? <span className="spinner sm" /> : <Icon name="refresh" />}
            {busy ? "Generating…" : `Generate Python ${catalog.frameworks[spec.framework].label} & Dockerfile Code`}
          </button>
          {busy && (
            <div className="generation-progress" role="status">
              <span>Generating code with {provider.label}. Waiting for the LLM response and validation...</span>
              <progress aria-label="LLM code generation in progress" />
            </div>
          )}
          <p className="muted small">Code is generated by the selected LLM, not project templates. Your instructions and configuration are sent to that provider. Generation may take up to 5 minutes (a second pass runs automatically if the generated Python has syntax errors) and incurs provider charges. Review generated code before running it.</p>

          <IntegrationPanel spec={spec} result={result} compact />
        </fieldset>

        {/* ---------- Code output ---------- */}
        <div className="right-col">
          <CodeViewer
            result={result}
            stale={stale}
            busy={busy}
            apiKey={apiKey}
            keyEnv={provider.key_env}
            onRegenerate={generate}
            notify={notify}
          />
          {result && (
            <>
              {result.warnings.length > 0 && (
                <div className="card warn-card">
                  {result.warnings.map((w) => <div key={w} className="warn-line"><Icon name="alert" size={14} /> {w}</div>)}
                </div>
              )}
              <div className="card">
                <div className="card-head row">
                  <h3><Icon name="plug" /> Environment variables & secrets</h3>
                  <span className="muted small">Stored in {secretStore(spec.cloud)} at deploy time</span>
                </div>
                <table className="env-table">
                  <tbody>
                    {result.env_vars.map((v) => (
                      <tr key={v.name}>
                        <td><code>{v.name}</code>{v.secret && <span className="badge secret">secret</span>}</td>
                        <td className="muted small">{v.description}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <IntegrationPanel spec={spec} result={result} />
              <div className="next-row">
                <span className="muted">Step 1 complete{stale ? " — but settings changed, regenerate before continuing" : ""}.</span>
                <button className="btn primary" onClick={onNext} disabled={stale}>
                  Next: {catalog.clouds[spec.cloud].label} & Gateway <Icon name="arrowRight" />
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

// Mirrors backend/app/llm.py host rules. Foundry resource hosts also accept pasted project / models paths.
const FOUNDRY_RESOURCE = String.raw`[a-zA-Z0-9-]+\.(services\.ai\.azure\.com|cognitiveservices\.azure\.(com|us|cn))(/api/projects/[A-Za-z0-9_.-]+|/models|/openai(/v1)?)?`;
function azureEndpointPattern(providerId: string): RegExp {
  const hosts = providerId === "azure_openai"
    ? String.raw`[a-zA-Z0-9-]+\.openai\.azure\.(com|us|cn)|` + FOUNDRY_RESOURCE
    : FOUNDRY_RESOURCE + String.raw`|[a-zA-Z0-9-]+(\.[a-zA-Z0-9-]+)?\.models\.ai\.azure\.com`;
  return new RegExp(`^https://(${hosts})/?$`);
}

function secretStore(cloud: string) {
  return ({ azure: "Azure Key Vault", aws: "AWS Secrets Manager", gcp: "Google Secret Manager" } as Record<string, string>)[cloud];
}

function Field({ label, aside, hint, error, children }: {
  label: string; aside?: React.ReactNode; hint?: string; error?: string; children: React.ReactNode;
}) {
  return (
    <div className={`field ${error ? "has-error" : ""}`}>
      <div className="field-label">
        <label>{label}</label>
        {aside && <span className="aside">{aside}</span>}
      </div>
      {children}
      {error ? <div className="field-error">{error}</div> : hint ? <div className="field-hint">{hint}</div> : null}
    </div>
  );
}
