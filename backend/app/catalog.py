"""Static catalog: clouds, environments, LLM providers, tools and use-case templates.

Everything the wizard needs to render its dropdowns lives here so the UI stays
data-driven. In the SaaS version this can move to a per-tenant database table.
"""
from __future__ import annotations

CLOUDS = {
    "azure": {
        "label": "AZURE",
        "default_region": "eastus2",
        "regions": ["eastus", "eastus2", "westus3", "westeurope", "northeurope", "centralindia", "southeastasia"],
        "recommended_provider": "azure_openai",
        "native_providers": ["azure_openai", "azure_ai_foundry"],
        "runtime": "Azure Container Apps",
        "registry": "Azure Container Registry (ACR)",
        "gateway": "Azure API Management (AI Gateway)",
    },
    "aws": {
        "label": "AWS",
        "default_region": "us-east-1",
        "regions": ["us-east-1", "us-east-2", "us-west-2", "eu-west-1", "eu-central-1", "ap-south-1", "ap-southeast-1"],
        "recommended_provider": "aws_bedrock",
        "native_providers": ["aws_bedrock"],
        "runtime": "AWS App Runner / ECS Fargate",
        "registry": "Amazon ECR",
        "gateway": "Amazon API Gateway",
    },
    "gcp": {
        "label": "GCP",
        "default_region": "us-central1",
        "regions": ["us-central1", "us-east1", "us-west1", "europe-west1", "asia-south1", "asia-southeast1"],
        "recommended_provider": "google_genai",
        "native_providers": ["google_genai"],
        "runtime": "Google Cloud Run",
        "registry": "Artifact Registry",
        "gateway": "Google API Gateway",
    },
}

ENVIRONMENTS = {
    "dev": {"label": "DEV", "log_level": "DEBUG", "description": "Fast iteration, verbose logs"},
    "qa": {"label": "QA", "log_level": "INFO", "description": "Pre-production validation"},
    "prod": {"label": "PROD", "log_level": "WARNING", "description": "Hardened production settings"},
}

# Reasoning models reject a custom temperature, so the UI disables the slider for these prefixes.
NO_TEMPERATURE_PREFIXES = ("o1", "o3", "o4", "gpt-5")

PROVIDERS = {
    "azure_openai": {
        "label": "Azure OpenAI / Foundry",
        "models": [
            {"id": "gpt-4o", "label": "GPT-4o (Best for complex reasoning)"},
            {"id": "gpt-4o-mini", "label": "GPT-4o mini (Fast, low cost)"},
            {"id": "gpt-4.1", "label": "GPT-4.1"},
            {"id": "gpt-4.1-mini", "label": "GPT-4.1 mini"},
            {"id": "gpt-5", "label": "GPT-5 (reasoning)"},
            {"id": "gpt-5-mini", "label": "GPT-5 mini (reasoning)"},
            {"id": "o4-mini", "label": "o4-mini (reasoning)"},
        ],
        "model_hint": "Use your Azure OpenAI / AI Foundry deployment name.",
        "key_label": "Azure OpenAI API Key (optional — Managed Identity used if blank)",
        "key_env": "AZURE_OPENAI_API_KEY",
        "key_optional": True,
        "requirements": ["langchain-openai>=0.3.0", "azure-identity>=1.17.0"],
        "sdk_hint": (
            "Use langchain_openai.AzureChatOpenAI(azure_endpoint=AZURE_OPENAI_ENDPOINT, azure_deployment=<deployment>, "
            "api_version=AZURE_OPENAI_API_VERSION); use AZURE_OPENAI_API_KEY when set, otherwise azure_ad_token_provider from "
            "DefaultAzureCredential with scope https://cognitiveservices.azure.com/.default. The endpoint may be an Azure OpenAI "
            "(*.openai.azure.com) or AI Foundry / AI Services (*.services.ai.azure.com, *.cognitiveservices.azure.com) resource."
        ),
        "env": [
            ("AZURE_OPENAI_ENDPOINT", "https://<your-resource>.openai.azure.com/", "Azure OpenAI endpoint"),
            ("AZURE_OPENAI_API_VERSION", "2024-10-21", "Azure OpenAI API version"),
        ],
    },
    "azure_ai_foundry": {
        "label": "Azure AI Foundry Models",
        "models": [
            {"id": "DeepSeek-V3-0324", "label": "DeepSeek V3"},
            {"id": "Llama-3.3-70B-Instruct", "label": "Llama 3.3 70B Instruct"},
            {"id": "Llama-4-Maverick-17B-128E-Instruct-FP8", "label": "Llama 4 Maverick"},
            {"id": "Mistral-Large-2411", "label": "Mistral Large"},
            {"id": "Phi-4", "label": "Phi-4 (small, fast)"},
            {"id": "grok-3", "label": "Grok 3"},
        ],
        "model_hint": "Use the model deployment name from your Foundry resource.",
        "key_label": "Azure AI Foundry API Key (optional — Entra ID / Managed Identity used if blank)",
        "key_env": "AZURE_INFERENCE_CREDENTIAL",
        "key_optional": True,
        "requirements": ["langchain-azure-ai>=0.1.0", "azure-identity>=1.17.0"],
        "env": [
            ("AZURE_INFERENCE_ENDPOINT", "https://<your-resource>.services.ai.azure.com/models", "Azure AI Foundry model inference endpoint"),
            ("AZURE_INFERENCE_API_VERSION", "2024-05-01-preview", "Azure AI model inference API version"),
        ],
        "sdk_hint": (
            "Use langchain_azure_ai.chat_models.AzureAIChatCompletionsModel(endpoint=AZURE_INFERENCE_ENDPOINT, "
            "credential=AZURE_INFERENCE_CREDENTIAL or DefaultAzureCredential() when no key is set, model=<deployment name>, "
            "api_version=AZURE_INFERENCE_API_VERSION)."
        ),
    },
    "openai": {
        "label": "OpenAI",
        "models": [
            {"id": "gpt-4o", "label": "GPT-4o"},
            {"id": "gpt-4o-mini", "label": "GPT-4o mini"},
            {"id": "gpt-4.1", "label": "GPT-4.1"},
            {"id": "gpt-5", "label": "GPT-5 (reasoning)"},
            {"id": "gpt-5-mini", "label": "GPT-5 mini (reasoning)"},
        ],
        "model_hint": "Any OpenAI chat model id.",
        "key_label": "OpenAI API Key",
        "key_env": "OPENAI_API_KEY",
        "key_optional": False,
        "requirements": ["langchain-openai>=0.3.0"],
        "env": [],
    },
    "anthropic": {
        "label": "Anthropic Claude",
        "models": [
            {"id": "claude-sonnet-4-5", "label": "Claude Sonnet 4.5"},
            {"id": "claude-opus-4-5", "label": "Claude Opus 4.5"},
            {"id": "claude-haiku-4-5", "label": "Claude Haiku 4.5 (Fast)"},
        ],
        "model_hint": "Any Anthropic model id or alias.",
        "key_label": "Anthropic API Key",
        "key_env": "ANTHROPIC_API_KEY",
        "key_optional": False,
        "requirements": ["langchain-anthropic>=0.3.0"],
        "env": [],
    },
    "aws_bedrock": {
        "label": "Amazon Bedrock",
        "models": [
            {"id": "anthropic.claude-3-5-sonnet-20240620-v1:0", "label": "Claude 3.5 Sonnet (Bedrock)"},
            {"id": "amazon.nova-pro-v1:0", "label": "Amazon Nova Pro"},
            {"id": "amazon.nova-lite-v1:0", "label": "Amazon Nova Lite"},
            {"id": "meta.llama3-1-70b-instruct-v1:0", "label": "Llama 3.1 70B Instruct"},
        ],
        "model_hint": "Bedrock model id or inference-profile id.",
        "key_label": "AWS credentials (leave blank — IAM role is used)",
        "key_env": None,
        "key_optional": True,
        "requirements": ["langchain-aws>=0.2.0", "boto3>=1.34.0"],
        "env": [("AWS_REGION", "us-east-1", "Bedrock region")],
    },
    "google_genai": {
        "label": "Google Gemini",
        "models": [
            {"id": "gemini-2.5-pro", "label": "Gemini 2.5 Pro"},
            {"id": "gemini-2.5-flash", "label": "Gemini 2.5 Flash (Fast)"},
        ],
        "model_hint": "Any Gemini model id.",
        "key_label": "Google AI API Key",
        "key_env": "GOOGLE_API_KEY",
        "key_optional": False,
        "requirements": ["langchain-google-genai>=2.0.0"],
        "env": [],
    },
}

TOOLS = {
    "knowledge_base": {
        "label": "Knowledge Base (PDF / Docs search)",
        "description": "Searches PDFs, Markdown and text files packaged in ./knowledge (BM25, no embeddings needed).",
        "requirements": ["langchain-community>=0.3.0", "langchain-text-splitters>=0.3.0", "pypdf>=4.0.0", "rank-bm25>=0.2.2"],
        "env": [("KNOWLEDGE_DIR", "./knowledge", "Folder with PDFs / .md / .txt files")],
        "keywords": ["pdf", "document", "knowledge", "help center", "policy", "manual", "faq"],
    },
    "sql_database": {
        "label": "SQL Database (read-only)",
        "description": "Lists tables, inspects schemas and runs read-only SELECT queries.",
        "requirements": ["langchain-community>=0.3.0", "sqlalchemy>=2.0.0", "psycopg2-binary>=2.9.9", "pymysql>=1.1.0"],
        "env": [("DATABASE_URL", "postgresql+psycopg2://user:pass@host:5432/db", "SQLAlchemy connection URL")],
        "keywords": ["sql", "database", "table", "query", "report", "postgres", "mysql"],
    },
    "enterprise_api": {
        "label": "Enterprise REST API (HTTP GET)",
        "description": "One generic HTTP GET tool for a single base URL; the model picks the path (e.g. /orders/123). For APIs with many operations, add an MCP server instead.",
        "requirements": ["httpx>=0.27.0"],
        "env": [
            ("ENTERPRISE_API_BASE_URL", "https://api.example.com", "Base URL the agent may call"),
            ("ENTERPRISE_API_TOKEN", "", "Optional bearer token"),
        ],
        "keywords": ["api", "rest", "endpoint", "order", "lookup", "crm", "status"],
    },
    "ticketing": {
        "label": "Ticketing (create support ticket)",
        "description": "Creates a ticket via webhook (ServiceNow/Jira/Zendesk); simulated if no webhook is set.",
        "requirements": ["httpx>=0.27.0"],
        "env": [("TICKETING_WEBHOOK_URL", "", "Webhook that creates a ticket (POST JSON)")],
        "keywords": ["ticket", "escalat", "incident", "jira", "servicenow", "zendesk"],
    },
    "web_search": {
        "label": "Web Search (Tavily)",
        "description": "Live web search for up-to-date public information.",
        "requirements": ["langchain-tavily>=0.1.0"],
        "env": [("TAVILY_API_KEY", "", "Tavily API key")],
        "keywords": ["web", "internet", "search", "news", "latest"],
    },
    "calculator": {
        "label": "Calculator",
        "description": "Safe arithmetic evaluation (no code execution).",
        "requirements": [],
        "env": [],
        "keywords": ["calculat", "math", "percentage", "arithmetic"],
    },
    "datetime": {
        "label": "Current Date & Time",
        "description": "Returns the current date/time in any IANA timezone.",
        "requirements": ["tzdata>=2024.1"],
        "env": [],
        "keywords": ["date", "time", "today", "deadline", "sla"],
    },
}

USE_CASES = [
    {
        "id": "customer_support",
        "name": "Customer Support & Ticket Assistant",
        "icon": "headset",
        "summary": "Answers customer questions from help-center docs and escalates to a ticket.",
        "slug": "customer-support-agent",
        "tools": ["knowledge_base", "ticketing", "datetime"],
        "skills": ["builtin:customer-email-reply", "builtin:ticket-triage", "builtin:pii-protection"],
        "system_prompt": (
            "You are a helpful Customer Support AI Agent built with Python and LangChain.\n"
            "1. Answer customer questions clearly using only verified help center knowledge (use the knowledge base tool).\n"
            "2. Never share private account details or internal employee notes.\n"
            "3. If an issue requires human billing approval, create a support ticket and return a clear summary for the support team.\n"
            "4. Keep answers concise, friendly and professional."
        ),
    },
    {
        "id": "it_helpdesk",
        "name": "IT Helpdesk Assistant",
        "icon": "laptop",
        "summary": "Troubleshoots common IT issues and raises incidents.",
        "slug": "it-helpdesk-agent",
        "tools": ["knowledge_base", "ticketing", "datetime"],
        "skills": ["builtin:ticket-triage", "builtin:pii-protection"],
        "system_prompt": (
            "You are an IT Helpdesk AI Agent for employees.\n"
            "1. Walk users through troubleshooting steps from the IT knowledge base.\n"
            "2. Never ask for or reveal passwords, MFA codes or secrets.\n"
            "3. If the issue is not resolved after the documented steps, create an incident ticket with device, symptoms and steps tried."
        ),
    },
    {
        "id": "hr_policy",
        "name": "HR Policy Q&A",
        "icon": "users",
        "summary": "Answers employee questions grounded in HR policy PDFs.",
        "slug": "hr-policy-agent",
        "tools": ["knowledge_base", "datetime", "calculator"],
        "skills": ["builtin:grounded-answers", "builtin:pii-protection"],
        "system_prompt": (
            "You are an HR Policy assistant.\n"
            "1. Answer only from the HR policy documents in the knowledge base and cite the document name.\n"
            "2. If the policy does not cover the question, say so and direct the employee to HR.\n"
            "3. Never give legal advice or discuss other employees."
        ),
    },
    {
        "id": "sales_insights",
        "name": "Sales & CRM Insights",
        "icon": "chart",
        "summary": "Answers pipeline questions from the sales database and CRM API.",
        "slug": "sales-insights-agent",
        "tools": ["sql_database", "enterprise_api", "calculator"],
        "skills": ["builtin:sql-analysis-playbook", "builtin:executive-summary"],
        "system_prompt": (
            "You are a Sales Insights analyst agent.\n"
            "1. Use the SQL tools to answer questions about pipeline, revenue and accounts. Inspect table schemas before querying.\n"
            "2. Only run read-only queries and summarise results in plain business language with key numbers.\n"
            "3. Use the CRM API tool for live account details when the database is not enough."
        ),
    },
    {
        "id": "research",
        "name": "Market Research Assistant",
        "icon": "globe",
        "summary": "Researches public information on the web and summarises findings.",
        "slug": "research-agent",
        "tools": ["web_search", "datetime", "calculator"],
        "skills": ["builtin:grounded-answers", "builtin:executive-summary"],
        "system_prompt": (
            "You are a Market Research assistant.\n"
            "1. Use web search for current information and always include source links.\n"
            "2. Separate facts from your own analysis.\n"
            "3. Produce structured, concise summaries."
        ),
    },
    {
        "id": "custom",
        "name": "Custom Agent (Blank)",
        "icon": "sparkles",
        "summary": "Start from scratch with your own prompt and tools.",
        "slug": "custom-agent",
        "tools": [],
        "skills": [],
        "system_prompt": "You are a helpful AI assistant for <Company>. Describe the agent's role, rules and tone here.",
    },
]


def public_catalog() -> dict:
    """Catalog shape returned to the UI (no internal-only keys)."""
    return {
        "clouds": CLOUDS,
        "environments": ENVIRONMENTS,
        "providers": {
            k: {key: v[key] for key in ("label", "models", "model_hint", "key_label", "key_optional")}
            | {"has_key": v["key_env"] is not None, "key_env": v["key_env"]}
            for k, v in PROVIDERS.items()
        },
        "tools": {k: {key: v[key] for key in ("label", "description", "keywords")} for k, v in TOOLS.items()},
        "use_cases": USE_CASES,
        "frameworks": {
            "langchain": {"label": "LangChain", "description": "LangChain 1.x create_agent (tool-calling agent)"},
            "langgraph": {"label": "LangGraph", "description": "Explicit LangGraph StateGraph (agent ⇄ tools loop)"},
        },
        "no_temperature_prefixes": list(NO_TEMPERATURE_PREFIXES),
    }
