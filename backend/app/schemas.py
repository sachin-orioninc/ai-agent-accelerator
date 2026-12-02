from __future__ import annotations

import re
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, SecretStr, field_validator

from .catalog import CLOUDS, PROVIDERS, TOOLS
from .mcp import MAX_MCP_SERVERS, McpServerSpec, check_unique

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


class AgentSpec(BaseModel):
    """Persistable agent configuration. Request-only credentials live in GenerateRequest."""

    project_id: Optional[str] = None
    use_case_id: str = "custom"
    agent_name: str = Field(min_length=3, max_length=80)
    slug: str = Field(min_length=3, max_length=40)
    framework: Literal["langchain", "langgraph"] = "langgraph"
    provider: str
    model: str = Field(min_length=1, max_length=120)
    temperature: Optional[float] = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=1024, ge=64, le=32000)
    tools: List[str] = Field(default_factory=list)
    skills: List[str] = Field(default_factory=list, max_length=20, description="Selected skill ids (builtin:… / uploaded:…)")
    mcp_servers: List[McpServerSpec] = Field(default_factory=list, max_length=MAX_MCP_SERVERS)
    system_prompt: str = Field(min_length=10, max_length=20000)
    cloud: Literal["azure", "aws", "gcp"] = "azure"
    environment: Literal["dev", "qa", "prod"] = "dev"
    region: Optional[str] = None
    version: str = "1.0.0"

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str) -> str:
        v = v.strip().lower()
        if not SLUG_RE.match(v):
            raise ValueError("Slug may contain lowercase letters, digits and single hyphens only")
        return v

    @field_validator("agent_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if any(c in v for c in '\\"`\n\r'):
            raise ValueError("Agent name cannot contain quotes, backslashes or newlines")
        return v

    @field_validator("provider")
    @classmethod
    def _provider(cls, v: str) -> str:
        if v not in PROVIDERS:
            raise ValueError(f"Unknown provider '{v}'")
        return v

    @field_validator("model")
    @classmethod
    def _model(cls, v: str) -> str:
        v = v.strip()
        if not re.match(r"^[A-Za-z0-9._:/@-]+$", v):
            raise ValueError("Model id contains invalid characters")
        return v

    @field_validator("tools")
    @classmethod
    def _tools(cls, v: List[str]) -> List[str]:
        unknown = [t for t in v if t not in TOOLS]
        if unknown:
            raise ValueError(f"Unknown tools: {unknown}")
        return list(dict.fromkeys(v))  # de-dupe, keep order

    @field_validator("skills")
    @classmethod
    def _skills(cls, v: List[str]) -> List[str]:
        if any(not re.match(r"^(builtin|uploaded):[a-z0-9-]{1,64}$", s) for s in v):
            raise ValueError("Invalid skill id")
        return list(dict.fromkeys(v))

    @field_validator("mcp_servers")
    @classmethod
    def _mcp(cls, v: List[McpServerSpec]) -> List[McpServerSpec]:
        check_unique(v)
        return v

    @field_validator("version")
    @classmethod
    def _version(cls, v: str) -> str:
        if not VERSION_RE.match(v):
            raise ValueError("Version must be semantic, e.g. 1.2.0")
        return v

    def resolved_region(self) -> str:
        region = self.region or CLOUDS[self.cloud]["default_region"]
        if region not in CLOUDS[self.cloud]["regions"]:
            raise ValueError(f"Region '{region}' is not valid for {self.cloud}")
        return region


class GeneratedFile(BaseModel):
    path: str
    language: str
    content: str


class GenerationConnection(BaseModel):
    api_key: SecretStr = Field(default_factory=lambda: SecretStr(""), max_length=4096)
    azure_endpoint: str = Field(default="", max_length=500)
    azure_api_version: str = Field(default="2024-10-21", pattern=r"^\d{4}-\d{2}-\d{2}(-preview)?$")
    aws_region: str = Field(default="us-east-1", pattern=r"^[a-z]{2}(-[a-z]+)+-\d+$")

    @field_validator("api_key")
    @classmethod
    def _api_key(cls, value: SecretStr) -> SecretStr:
        key = value.get_secret_value().strip()
        if any(ord(char) < 33 or ord(char) > 126 for char in key):
            raise ValueError("API key must contain printable ASCII characters without spaces")
        return SecretStr(key)


class GenerateRequest(AgentSpec):
    """Connection credentials are request-only and must never enter the project store."""

    connection: GenerationConnection = Field(default_factory=GenerationConnection)


class GenerateResponse(BaseModel):
    project_id: str
    build_number: int
    agent_name: str
    slug: str
    route: str
    gateway_url: str
    resource_suffix: str
    cloud: str
    environment: str
    region: str
    version: str
    files: List[GeneratedFile]
    env_vars: List[dict]
    warnings: List[str]
    validation: dict
