import type { AgentSpec, Catalog, CloudId, GenerateResponse } from "../types";
import { Icon } from "../components/Icon";

const PLAN: Record<number, { title: string; intro: string; items: (c: CloudId) => string[] }> = {
  2: {
    title: "Cloud & AI Gateway provisioning",
    intro: "Build the container image, push it to the registry and provision infrastructure with Terraform.",
    items: (c) => ({
      azure: ["Build image with ACR Tasks (az acr build)", "Terraform: Resource Group, ACR, Log Analytics, Container Apps Environment, Container App",
        "Managed Identity + Cognitive Services OpenAI User role", "Key Vault secrets for API keys", "API Management (AI Gateway) API + subscription keys, token rate-limit policy"],
      aws: ["Build & push image to Amazon ECR", "Terraform: VPC (optional), ECR, App Runner / ECS Fargate service, CloudWatch logs",
        "IAM task role with bedrock:InvokeModel", "Secrets Manager for API keys", "API Gateway (HTTP API) route + usage plan & API keys"],
      gcp: ["Build with Cloud Build, push to Artifact Registry", "Terraform: Artifact Registry, Cloud Run service, service account",
        "Secret Manager for API keys", "Vertex AI / Gemini IAM bindings", "API Gateway config + API keys"],
    })[c],
  },
  3: {
    title: "Cloud verification",
    intro: "Confirm every provisioned resource is healthy before traffic is routed.",
    items: () => ["Resource inventory with status (registry, runtime, gateway, secrets)", "Container revision health & /health probe",
      "Model connectivity check (identity / key)", "Gateway route reachable with subscription key", "Drift report vs Terraform state"],
  },
  4: {
    title: "Git & CI/CD pipelines",
    intro: "Push the generated project to your repository with ready-made pipelines.",
    items: () => ["Create repo / push to GitHub, Azure DevOps or GitLab", "IaC pipeline: terraform fmt/validate/plan/apply with approvals per environment",
      "App pipeline: lint, unit tests, image build, vulnerability scan, deploy", "DEV → QA → PROD promotion with environment gates", "OIDC federated credentials (no long-lived secrets)"],
  },
  5: {
    title: "Live monitor",
    intro: "Test the deployed endpoint and watch it in production.",
    items: () => ["Interactive chat console against the live gateway URL", "Streaming logs & request traces", "Latency, error-rate and token-usage charts",
      "Cost per request estimate", "Prompt/version history and rollback"],
  },
};

export default function PlannedStep({ step, catalog, spec, result, onBack }: {
  step: number; catalog: Catalog; spec: AgentSpec; result: GenerateResponse | null; onBack: () => void;
}) {
  const plan = PLAN[step];
  const cloud = catalog.clouds[spec.cloud];
  return (
    <section className="step-body">
      <div className="card planned">
        <div className="card-head row">
          <h2><Icon name="lock" /> Step {step}: {plan.title}</h2>
          <span className="badge soon lg">Coming soon</span>
        </div>
        <p className="muted">{plan.intro}</p>
        <div className="planned-grid">
          <div>
            <h4>Planned for {cloud.label} ({spec.region}, {spec.environment.toUpperCase()})</h4>
            <ul className="checklist">
              {plan.items(spec.cloud).map((i) => <li key={i}><Icon name="check" size={14} /> {i}</li>)}
            </ul>
          </div>
          <div className="target-box">
            <h4>Deployment target</h4>
            <dl>
              <dt>Runtime</dt><dd>{cloud.runtime}</dd>
              <dt>Registry</dt><dd>{cloud.registry}</dd>
              <dt>Gateway</dt><dd>{cloud.gateway}</dd>
              <dt>Image</dt><dd><code>{spec.slug}:{spec.version}</code></dd>
              <dt>Endpoint</dt><dd><code className="wrap">{result?.gateway_url ?? "Generate code in Step 1 first"}</code></dd>
            </dl>
          </div>
        </div>
        <div className="next-row">
          <button className="btn outline" onClick={onBack}><Icon name="arrowLeft" /> Back to Step 1</button>
          <button className="btn primary" disabled title="Available in a later release">Run Step {step} <Icon name="arrowRight" /></button>
        </div>
      </div>
    </section>
  );
}
