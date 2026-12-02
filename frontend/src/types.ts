export type CloudId = "azure" | "aws" | "gcp";
export type EnvId = "dev" | "qa" | "prod";
export type FrameworkId = "langchain" | "langgraph";

export interface CloudInfo {
  label: string;
  default_region: string;
  regions: string[];
  recommended_provider: string;
  native_providers: string[];
  runtime: string;
  registry: string;
  gateway: string;
}
export interface ProviderInfo {
  label: string;
  models: { id: string; label: string }[];
  model_hint: string;
  key_label: string;
  key_optional: boolean;
  has_key: boolean;
  key_env: string | null;
}
export interface ToolInfo { label: string; description: string; keywords: string[] }
export interface UseCase {
  id: string; name: string; icon: string; summary: string; slug: string; tools: string[]; skills: string[]; system_prompt: string;
}
export interface Catalog {
  clouds: Record<CloudId, CloudInfo>;
  environments: Record<EnvId, { label: string; log_level: string; description: string }>;
  providers: Record<string, ProviderInfo>;
  tools: Record<string, ToolInfo>;
  use_cases: UseCase[];
  frameworks: Record<FrameworkId, { label: string; description: string }>;
  no_temperature_prefixes: string[];
}

export interface AgentSpec {
  project_id?: string | null;
  use_case_id: string;
  agent_name: string;
  slug: string;
  framework: FrameworkId;
  provider: string;
  model: string;
  temperature: number | null;
  max_tokens: number;
  tools: string[];
  skills: string[];
  mcp_servers: McpServerSpec[];
  system_prompt: string;
  cloud: CloudId;
  environment: EnvId;
  region: string;
  version: string;
}

export interface GeneratedFile { path: string; language: string; content: string }
export interface GenerationConnection {
  api_key: string;
  azure_endpoint: string;
  azure_api_version: string;
  aws_region: string;
}
export interface GenerateResponse {
  project_id: string;
  build_number: number;
  agent_name: string;
  slug: string;
  route: string;
  gateway_url: string;
  resource_suffix: string;
  cloud: CloudId;
  environment: EnvId;
  region: string;
  version: string;
  files: GeneratedFile[];
  env_vars: { name: string; value: string; description: string; secret: boolean }[];
  warnings: string[];
  validation: { python_files_checked: number; syntax_errors: string[]; passed: boolean; repaired_files?: string[] };
}

export interface SkillSummary {
  id: string;
  name: string;
  description: string;
  source: "builtin" | "uploaded";
  files: string[];
  size_bytes: number;
  created_at: string;
}
export interface SkillDetail extends SkillSummary { contents: Record<string, string> }

export type McpTransport = "streamable_http" | "sse";
export type McpAuth = "none" | "bearer" | "header";
export interface McpServerSpec {
  name: string;
  url: string;
  transport: McpTransport;
  auth: McpAuth;
  header_name: string;
  allowed_tools: string[];
  description: string;
}
export interface McpToolInfo { name: string; description: string; parameters: string[] }
export interface McpDiscovery { server_name: string; server_version: string; protocol_version: string; tools: McpToolInfo[] }
