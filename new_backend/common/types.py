from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PermissionSet:
    capabilities: list[str] = field(default_factory=list)

    def has(self, capability: str) -> bool:
        return capability in self.capabilities


@dataclass(frozen=True)
class CurrentUser:
    id: int
    username: str
    email: str
    status: str
    role: str | None
    is_active: bool
    permissions: PermissionSet = field(default_factory=PermissionSet)


@dataclass(frozen=True)
class ExecutionRequest:
    testcase_name: str
    executor_type: str
    request_data: dict[str, Any] = field(default_factory=dict)
    user_email: str | None = None


@dataclass(frozen=True)
class ExecutionStatus:
    execution_id: str
    status: str
    executor_type: str
    message: str | None = None


@dataclass(frozen=True)
class ArtifactRef:
    kind: str
    name: str
    url: str


@dataclass(frozen=True)
class GovernedObjectRef:
    id: int
    page_name: str
    object_name: str
    xpath: str


@dataclass(frozen=True)
class DatasetBinding:
    dataset_id: int | None
    dataset_name: str | None = None
    row_index: int | None = None
    overrides: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BusinessModuleBinding:
    business_module_id: int
    business_module_name: str
    sequence_no: int
    dataset: DatasetBinding | None = None


@dataclass(frozen=True)
class AIProviderRuntimeConfig:
    provider: str
    model: str
    timeout_seconds: int
