"""Request-scoped provider calls for project generation. No credentials enter prompts."""
from __future__ import annotations

import asyncio
import re
from contextlib import closing
from urllib.parse import quote, urlsplit

import httpx

from .schemas import AgentSpec, GenerationConnection

GENERATION_TOKENS = 16000
GENERATION_TIMEOUT = 180
# Whole request budget: the main generation plus one possible syntax-repair call.
TOTAL_GENERATION_TIMEOUT = 330


class GenerationError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


AZURE_OPENAI_HOSTS = (".openai.azure.com", ".openai.azure.us", ".openai.azure.cn")
# Azure AI Foundry / AI Services resources (serve both /openai/deployments and /models inference routes).
FOUNDRY_RESOURCE_HOSTS = (
    ".services.ai.azure.com",
    ".cognitiveservices.azure.com", ".cognitiveservices.azure.us", ".cognitiveservices.azure.cn",
)
# Legacy Foundry serverless (MaaS) endpoints: https://<endpoint>.<region>.models.ai.azure.com
FOUNDRY_SERVERLESS_HOSTS = (".models.ai.azure.com",)
# Paths users commonly paste from the Foundry portal; they are reduced to the resource root.
_FOUNDRY_PATH = re.compile(r"^(/api/projects/[A-Za-z0-9_.-]+|/models|/openai(/v1)?)?/?$")
AZURE_PROVIDERS = {"azure_openai", "azure_ai_foundry"}


def _azure_host(spec: AgentSpec, connection: GenerationConnection) -> str:
    """Validate the Azure endpoint for the selected provider and return its hostname."""
    example = (
        "https://resource.openai.azure.com/ or https://resource.services.ai.azure.com/"
        if spec.provider == "azure_openai"
        else "https://resource.services.ai.azure.com/models"
    )
    message = f"Enter a valid Azure HTTPS resource endpoint, e.g. {example}."
    try:
        endpoint = urlsplit(connection.azure_endpoint.strip())
        hostname = endpoint.hostname or ""
    except ValueError:
        raise GenerationError(message, 422) from None
    if (
        endpoint.scheme != "https"
        or not hostname
        or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment
        or endpoint.netloc.lower() != hostname
    ):
        raise GenerationError(message, 422)
    if spec.provider == "azure_openai":
        allowed = AZURE_OPENAI_HOSTS + FOUNDRY_RESOURCE_HOSTS
    else:
        allowed = FOUNDRY_RESOURCE_HOSTS + FOUNDRY_SERVERLESS_HOSTS
    if not hostname.endswith(allowed):
        raise GenerationError(message, 422)
    path_ok = endpoint.path in {"", "/"} or (hostname.endswith(FOUNDRY_RESOURCE_HOSTS) and _FOUNDRY_PATH.match(endpoint.path))
    if not path_ok:
        raise GenerationError(message, 422)
    return hostname


def _is_serverless(hostname: str) -> bool:
    return hostname.endswith(FOUNDRY_SERVERLESS_HOSTS)


def azure_endpoint_for_agent(spec: AgentSpec, connection: GenerationConnection) -> str:
    """Normalised endpoint written into the generated agent's .env.example."""
    if spec.provider not in AZURE_PROVIDERS:
        return ""
    host = _azure_host(spec, connection)
    if spec.provider == "azure_openai" or _is_serverless(host):
        return f"https://{host}/"
    return f"https://{host}/models"


def validate_connection(spec: AgentSpec, connection: GenerationConnection) -> None:
    has_key = bool(connection.api_key.get_secret_value().strip())
    if spec.provider not in AZURE_PROVIDERS | {"aws_bedrock"} and not has_key:
        raise GenerationError("Enter an API key for the selected LLM provider.", 422)
    if spec.provider in AZURE_PROVIDERS:
        host = _azure_host(spec, connection)
        if _is_serverless(host) and not has_key:
            raise GenerationError("Foundry serverless endpoints (*.models.ai.azure.com) require an API key.", 422)


def _azure_token() -> str:
    from azure.core.exceptions import AzureError
    from azure.identity import DefaultAzureCredential

    try:
        with DefaultAzureCredential() as credential:
            return credential.get_token("https://cognitiveservices.azure.com/.default").token
    except AzureError:
        raise GenerationError("Azure authentication failed. Supply an API key or configure the backend's Azure identity.", 401) from None


def _bedrock(spec: AgentSpec, connection: GenerationConnection, prompt: str) -> str:
    import boto3
    from botocore.config import Config
    from botocore.exceptions import BotoCoreError, ClientError

    try:
        with closing(boto3.client(
            "bedrock-runtime",
            region_name=connection.aws_region,
            config=Config(connect_timeout=10, read_timeout=GENERATION_TIMEOUT, retries={"total_max_attempts": 1}),
        )) as client:
            response = client.converse(
                modelId=spec.model,
                messages=[{"role": "user", "content": [{"text": prompt}]}],
                inferenceConfig={"maxTokens": 8192},
            )
        if response.get("stopReason") != "end_turn":
            raise GenerationError("Bedrock did not return a complete project. Check model output limits and retry.")
        return "".join(part["text"] for part in response["output"]["message"]["content"] if "text" in part)
    except (BotoCoreError, ClientError):
        raise GenerationError("Bedrock request failed. Check the backend's AWS credentials, region, model access and quota.") from None
    except (KeyError, TypeError, AttributeError):
        raise GenerationError("Bedrock returned an invalid response.") from None


async def generate_project(spec: AgentSpec, connection: GenerationConnection, prompt: str) -> str:
    validate_connection(spec, connection)
    if spec.provider == "aws_bedrock":
        return await asyncio.to_thread(_bedrock, spec, connection, prompt)

    key = connection.api_key.get_secret_value().strip()
    headers = {}
    if spec.provider in {"openai", "azure_openai"}:
        payload = {
            "messages": [{"role": "user", "content": prompt}],
            "max_completion_tokens": GENERATION_TOKENS,
            "response_format": {"type": "json_object"},
        }
        if spec.provider == "azure_openai":
            url = (
                f"https://{_azure_host(spec, connection)}/openai/deployments/{quote(spec.model, safe='')}"
                f"/chat/completions?api-version={connection.azure_api_version}"
            )
            headers = {"api-key": key} if key else {"Authorization": f"Bearer {await asyncio.to_thread(_azure_token)}"}
        else:
            url = "https://api.openai.com/v1/chat/completions"
            payload["model"] = spec.model
            headers = {"Authorization": f"Bearer {key}"}
    elif spec.provider == "azure_ai_foundry":
        # Azure AI model inference API (OpenAI-compatible chat completions for Foundry catalog models).
        # No response_format: JSON mode is not supported by every Foundry model; the prompt demands JSON.
        host = _azure_host(spec, connection)
        payload = {"messages": [{"role": "user", "content": prompt}], "max_tokens": GENERATION_TOKENS}
        if _is_serverless(host):
            url = f"https://{host}/chat/completions?api-version={connection.azure_api_version}"
            headers = {"Authorization": f"Bearer {key}"}
        else:
            url = f"https://{host}/models/chat/completions?api-version={connection.azure_api_version}"
            payload["model"] = spec.model
            headers = {"api-key": key} if key else {"Authorization": f"Bearer {await asyncio.to_thread(_azure_token)}"}
    elif spec.provider == "anthropic":
        url = "https://api.anthropic.com/v1/messages"
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
        payload = {"model": spec.model, "max_tokens": GENERATION_TOKENS, "messages": [{"role": "user", "content": prompt}]}
    else:
        model = spec.model.removeprefix("models/")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent"
        headers = {"x-goog-api-key": key}
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": GENERATION_TOKENS, "responseMimeType": "application/json"},
        }

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(GENERATION_TIMEOUT, connect=10)) as client:
            response = await client.post(url, headers=headers, json=payload)
        if response.status_code in {401, 403}:
            raise GenerationError("LLM authentication or access denied. Check your API key and model permissions.", 401)
        if response.status_code == 429:
            raise GenerationError("LLM rate limit or quota exceeded. Check your provider account and retry.", 429)
        if response.is_error:
            raise GenerationError(f"LLM provider rejected generation (HTTP {response.status_code}). Check the model, endpoint, API version and output-token limit.")
        body = response.json()
        if spec.provider in {"openai", "azure_openai", "azure_ai_foundry"}:
            choice = body["choices"][0]
            if choice.get("finish_reason") != "stop":
                raise GenerationError("LLM generation was truncated or blocked. Use a model with a larger output limit and retry.")
            text = choice["message"]["content"]
        elif spec.provider == "anthropic":
            if body.get("stop_reason") != "end_turn":
                raise GenerationError("Claude generation was truncated or blocked. Check the model output limit and retry.")
            text = "".join(part["text"] for part in body["content"] if part.get("type") == "text")
        else:
            candidate = body["candidates"][0]
            if candidate.get("finishReason") != "STOP":
                raise GenerationError("Gemini generation was truncated or blocked. Check the model output limit and retry.")
            text = "".join(part["text"] for part in candidate["content"]["parts"] if "text" in part)
        if not isinstance(text, str) or not text.strip():
            raise GenerationError("The LLM returned no project content.")
        return text
    except httpx.TimeoutException:
        raise GenerationError("The LLM request timed out. Please retry.", 504) from None
    except httpx.RequestError:
        raise GenerationError("Cannot reach the LLM provider. Check the backend's network connection.") from None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise GenerationError("The LLM provider returned an invalid response.") from None
