import asyncio
import json

import boto3
import httpx
import pytest
from botocore.exceptions import NoCredentialsError
from botocore.stub import Stubber

from app.llm import GenerationError, generate_project
from app.schemas import AgentSpec, GenerationConnection


def spec(provider):
    return AgentSpec(
        agent_name="Provider test", slug="provider-test", provider=provider,
        model="selected-model", system_prompt="Follow the user's instructions.",
    )


def mock_http(monkeypatch, handler):
    client_class = httpx.AsyncClient
    monkeypatch.setattr("app.llm.httpx.AsyncClient", lambda **kwargs: client_class(
        transport=httpx.MockTransport(handler), **kwargs,
    ))


@pytest.mark.parametrize("provider", ["azure_openai", "openai", "anthropic", "google_genai"])
def test_provider_request_uses_selected_model_and_request_key(monkeypatch, provider):
    def handler(request):
        body = json.loads(request.content)
        assert "test-secret" not in request.content.decode()
        assert request.url.scheme == "https"
        if provider in {"openai", "azure_openai"}:
            assert body["messages"] == [{"role": "user", "content": "Generate project JSON"}]
            assert body["max_completion_tokens"] > 1024
            if provider == "openai":
                assert body["model"] == "selected-model"
                assert request.headers["authorization"] == "Bearer test-secret"
            else:
                assert request.url.host == "example.openai.azure.com"
                assert request.url.path == "/openai/deployments/selected-model/chat/completions"
                assert request.url.params["api-version"] == "2024-10-21"
                assert request.headers["api-key"] == "test-secret"
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": '{"files":[]}'}}]})
        if provider == "anthropic":
            assert body["model"] == "selected-model"
            assert request.headers["x-api-key"] == "test-secret"
            return httpx.Response(200, json={"stop_reason": "end_turn", "content": [{"type": "text", "text": '{"files":[]}'}]})
        assert request.url.path == "/v1beta/models/selected-model:generateContent"
        assert request.headers["x-goog-api-key"] == "test-secret"
        return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": '{"files":[]}'}]}}]})

    mock_http(monkeypatch, handler)
    connection = GenerationConnection(api_key="test-secret", azure_endpoint="https://example.openai.azure.com/")
    assert asyncio.run(generate_project(spec(provider), connection, "Generate project JSON")) == '{"files":[]}'


def test_azure_without_key_uses_backend_identity(monkeypatch):
    monkeypatch.setattr("app.llm._azure_token", lambda: "test-identity-token")

    def handler(request):
        assert request.headers["authorization"] == "Bearer test-identity-token"
        assert "api-key" not in request.headers
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": '{"files":[]}'}}]})

    mock_http(monkeypatch, handler)
    result = asyncio.run(generate_project(
        spec("azure_openai"), GenerationConnection(azure_endpoint="https://example.openai.azure.com"), "Generate JSON",
    ))
    assert result == '{"files":[]}'


@pytest.mark.parametrize("status,expected", [(401, 401), (403, 401), (429, 429), (400, 502), (500, 502)])
def test_provider_errors_are_sanitized(monkeypatch, status, expected):
    mock_http(monkeypatch, lambda request: httpx.Response(status, json={"error": "private-provider-details"}))
    with pytest.raises(GenerationError) as error:
        asyncio.run(generate_project(spec("openai"), GenerationConnection(api_key="private-key"), "Generate JSON"))
    assert error.value.status_code == expected
    assert "private" not in str(error.value)


def test_provider_timeout_is_explicit(monkeypatch):
    def handler(request):
        raise httpx.ReadTimeout("private-network-details", request=request)

    mock_http(monkeypatch, handler)
    with pytest.raises(GenerationError, match="timed out") as error:
        asyncio.run(generate_project(spec("openai"), GenerationConnection(api_key="test-secret"), "Generate JSON"))
    assert error.value.status_code == 504


@pytest.mark.parametrize("body", [
    {"choices": [{"finish_reason": "length", "message": {"content": '{"files":['}}]},
    {"choices": [{"finish_reason": "stop", "message": {"content": None}}]},
    {"choices": []},
])
def test_truncated_or_empty_response_is_rejected(monkeypatch, body):
    mock_http(monkeypatch, lambda request: httpx.Response(200, json=body))
    with pytest.raises(GenerationError):
        asyncio.run(generate_project(spec("openai"), GenerationConnection(api_key="test-secret"), "Generate JSON"))


@pytest.mark.parametrize("provider", ["openai", "anthropic", "google_genai"])
def test_missing_api_key_is_rejected_without_network(monkeypatch, provider):
    def unexpected_request(request):
        pytest.fail("Missing credentials must not issue a provider request")

    mock_http(monkeypatch, unexpected_request)
    with pytest.raises(GenerationError) as error:
        asyncio.run(generate_project(spec(provider), GenerationConnection(), "Generate JSON"))
    assert error.value.status_code == 422


def test_bedrock_uses_converse_with_selected_region_and_model(monkeypatch):
    client = boto3.client("bedrock-runtime", region_name="us-east-1", aws_access_key_id="testing", aws_secret_access_key="testing")

    def create_client(service, **kwargs):
        assert service == "bedrock-runtime"
        assert kwargs["region_name"] == "eu-west-1"
        return client

    monkeypatch.setattr(boto3, "client", create_client)
    with Stubber(client) as stub:
        stub.add_response("converse", {
            "output": {"message": {"role": "assistant", "content": [{"text": '{"files":[]}'}]}},
            "stopReason": "end_turn",
            "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
            "metrics": {"latencyMs": 1},
        }, {
            "modelId": "selected-model",
            "messages": [{"role": "user", "content": [{"text": "Generate JSON"}]}],
            "inferenceConfig": {"maxTokens": 8192},
        })
        result = asyncio.run(generate_project(spec("aws_bedrock"), GenerationConnection(aws_region="eu-west-1"), "Generate JSON"))
        assert result == '{"files":[]}'
        stub.assert_no_pending_responses()


def test_bedrock_auth_failure_is_surfaced(monkeypatch):
    def create_client(*args, **kwargs):
        raise NoCredentialsError()

    monkeypatch.setattr(boto3, "client", create_client)
    with pytest.raises(GenerationError, match="AWS credentials"):
        asyncio.run(generate_project(spec("aws_bedrock"), GenerationConnection(), "Generate JSON"))


@pytest.mark.parametrize("endpoint,with_key,expected_url,expect_model", [
    ("https://res.services.ai.azure.com/api/projects/p1", True,
     "https://res.services.ai.azure.com/models/chat/completions?api-version=2024-05-01-preview", True),
    ("https://res.services.ai.azure.com/models", False,
     "https://res.services.ai.azure.com/models/chat/completions?api-version=2024-05-01-preview", True),
    ("https://llama.eastus2.models.ai.azure.com", True,
     "https://llama.eastus2.models.ai.azure.com/chat/completions?api-version=2024-05-01-preview", False),
])
def test_foundry_model_inference_request(monkeypatch, endpoint, with_key, expected_url, expect_model):
    monkeypatch.setattr("app.llm._azure_token", lambda: "test-identity-token")

    def handler(request):
        body = json.loads(request.content)
        assert str(request.url) == expected_url
        assert body["messages"] == [{"role": "user", "content": "Generate JSON"}]
        assert body["max_tokens"] > 1024 and "response_format" not in body
        assert ("model" in body) is expect_model
        if not with_key:
            assert request.headers["authorization"] == "Bearer test-identity-token"
        elif "models.ai.azure.com" in expected_url:
            assert request.headers["authorization"] == "Bearer test-secret"
        else:
            assert request.headers["api-key"] == "test-secret"
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": '{"files":[]}'}}]})

    mock_http(monkeypatch, handler)
    connection = GenerationConnection(
        api_key="test-secret" if with_key else "", azure_endpoint=endpoint, azure_api_version="2024-05-01-preview",
    )
    assert asyncio.run(generate_project(spec("azure_ai_foundry"), connection, "Generate JSON")) == '{"files":[]}'


def test_azure_openai_accepts_foundry_resource_host(monkeypatch):
    def handler(request):
        assert request.url.host == "res.services.ai.azure.com"
        assert request.url.path == "/openai/deployments/selected-model/chat/completions"
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": '{"files":[]}'}}]})

    mock_http(monkeypatch, handler)
    connection = GenerationConnection(api_key="test-secret", azure_endpoint="https://res.services.ai.azure.com/api/projects/p1")
    assert asyncio.run(generate_project(spec("azure_openai"), connection, "Generate JSON")) == '{"files":[]}'
