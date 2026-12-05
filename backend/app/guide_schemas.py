
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field


Confidence = Literal[
    "verified",
    "documentation-derived",
    "inferred",
    "not-identified"
]


class EvidenceReference(BaseModel):
    file_path: str
    description: str = ""
    confidence: Confidence = "verified"


class GuideModule(BaseModel):
    name: str
    responsibility: str
    files: list[str] = Field(default_factory=list)
    confidence: Confidence = "not-identified"
    evidence: list[EvidenceReference] = Field(default_factory=list)


class RolePermission(BaseModel):
    role: str
    permissions: list[str] = Field(default_factory=list)
    restrictions: list[str] = Field(default_factory=list)
    confidence: Confidence = "not-identified"
    evidence: list[EvidenceReference] = Field(default_factory=list)


class WorkflowStep(BaseModel):
    description: str
    evidence: list[EvidenceReference] = Field(default_factory=list)


class GuideWorkflow(BaseModel):
    name: str
    purpose: str
    steps: list[WorkflowStep] = Field(default_factory=list)
    confidence: Confidence = "not-identified"


class BusinessRule(BaseModel):
    rule: str
    category: str = "General"
    confidence: Confidence = "not-identified"
    evidence: list[EvidenceReference] = Field(default_factory=list)


class Dependency(BaseModel):
    name: str
    relationship: str
    confidence: Confidence = "not-identified"
    evidence: list[EvidenceReference] = Field(default_factory=list)


class TraceabilityItem(BaseModel):
    component: str
    explanation: str
    evidence: list[EvidenceReference] = Field(default_factory=list)


class FunctionalGuide(BaseModel):
    title: str
    project_name: str
    scope: str = "Full project"
    generated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    repository_url: Optional[str] = None
    commit_sha: Optional[str] = None

    overview: str
    intended_users: list[str] = Field(default_factory=list)

    modules: list[GuideModule] = Field(default_factory=list)
    roles_and_permissions: list[RolePermission] = Field(default_factory=list)
    workflows: list[GuideWorkflow] = Field(default_factory=list)
    business_rules: list[BusinessRule] = Field(default_factory=list)
    dependencies_and_integrations: list[Dependency] = Field(
        default_factory=list
    )
    traceability: list[TraceabilityItem] = Field(default_factory=list)

    developer_validation_notes: list[str] = Field(default_factory=list)
