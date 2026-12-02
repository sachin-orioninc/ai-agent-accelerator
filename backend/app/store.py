"""Project store. In-memory for the MVP; swap for a database (Postgres/Cosmos DB) with a
tenant_id column when this runs as a multi-tenant SaaS."""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

from .schemas import AgentSpec, GeneratedFile


@dataclass
class Project:
    id: str
    spec: AgentSpec
    files: List[GeneratedFile]
    build_number: int
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ProjectStore:
    def __init__(self) -> None:
        self._items: Dict[str, Project] = {}
        self._lock = threading.Lock()

    def next_build(self, project_id: Optional[str]) -> tuple[str, int]:
        with self._lock:
            if project_id and project_id in self._items:
                return project_id, self._items[project_id].build_number + 1
            return uuid.uuid4().hex[:12], 1

    def save(self, project_id: str, spec: AgentSpec, files: List[GeneratedFile], build_number: int) -> Project:
        with self._lock:
            existing = self._items.get(project_id)
            project = Project(id=project_id, spec=spec, files=files, build_number=build_number)
            if existing:
                project.created_at = existing.created_at
            self._items[project_id] = project
            return project

    def get(self, project_id: str) -> Optional[Project]:
        return self._items.get(project_id)

    def list(self) -> List[Project]:
        return sorted(self._items.values(), key=lambda p: p.updated_at, reverse=True)


store = ProjectStore()
