from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


# --------------------------------------------------
# AUTH SCHEMAS
# --------------------------------------------------

class UserRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6)
    role: Literal["admin", "user"] = "user"


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: int
    email: str
    role: str


class UserResponse(BaseModel):
    id: int
    email: str
    role: str
    created_at: datetime

    class Config:
        from_attributes = True


# --------------------------------------------------
# ADMIN USER MANAGEMENT SCHEMAS
# --------------------------------------------------

class AdminUserResponse(BaseModel):
    id: int
    email: str
    role: str
    created_at: datetime
    assigned_project_ids: list[int] = Field(default_factory=list)

    class Config:
        from_attributes = True


class UserProjectAssignmentResponse(BaseModel):
    user_id: int
    project_id: int
    granted_at: datetime

    class Config:
        from_attributes = True


# --------------------------------------------------
# PROJECT SCHEMAS
# --------------------------------------------------

class ProjectCreateRequest(BaseModel):
    name: str
    repo_url: str
    access_token: str | None = None
    branch: str = "main"


class ProjectAssignRequest(BaseModel):
    user_id: int


class ProjectResponse(BaseModel):
    id: int
    name: str
    repo_url: str
    branch: str
    ingestion_status: str
    last_error: str | None = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# --------------------------------------------------
# FUNCTIONAL SUMMARY SCHEMAS
# --------------------------------------------------

class SummaryItemResponse(BaseModel):
    id: int
    scope: str
    target_name: str
    summary_text: str

    class Config:
        from_attributes = True


# --------------------------------------------------
# AI ASSISTANT SCHEMAS
# --------------------------------------------------

class AskQuestionRequest(BaseModel):
    question: str
    conversation_id: int | None = None
    top_k: int = Field(default=6, ge=1, le=50)


class EvidenceItem(BaseModel):
    file_path: str
    symbol_name: str | None = None
    line_start: int | None = None
    line_end: int | None = None
    snippet: str | None = None


class AskQuestionResponse(BaseModel):
    answer: str
    conversation_id: int
    flow_steps: list[str] = Field(default_factory=list)
    needs_developer_validation: bool = True
    validation_reason: str = ""
    evidence: list[dict] = Field(default_factory=list)


# --------------------------------------------------
# IMPACT ANALYSIS SCHEMAS
# --------------------------------------------------

class ImpactAnalysisRequest(BaseModel):
    proposed_change: str
    top_k: int = Field(default=6, ge=1, le=50)


class ImpactAnalysisResponse(BaseModel):
    impact_summary: str
    affected_areas: list[str] = Field(default_factory=list)
    flow_steps: list[str] = Field(default_factory=list)
    needs_developer_validation: bool = True
    validation_reason: str = ""
    evidence: list[dict] = Field(default_factory=list)


# --------------------------------------------------
# CHAT SCHEMAS
# --------------------------------------------------

class ChatMessageResponse(BaseModel):
    id: int
    role: str
    content: str
    created_at: datetime

    class Config:
        from_attributes = True


class ConversationResponse(BaseModel):
    id: int
    project_id: int
    title: str
    created_at: datetime
    messages: list[ChatMessageResponse] = Field(default_factory=list)

    class Config:
        from_attributes = True