from datetime import datetime
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from .database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), default="user", nullable=False)  # "admin" | "user"
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    project_links = relationship("UserProjectAccess", back_populates="user", cascade="all, delete-orphan")
    conversations = relationship("Conversation", back_populates="user", cascade="all, delete-orphan")


class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    repo_url = Column(String(500), nullable=False)
    encrypted_token = Column(Text, nullable=True)
    branch = Column(String(100), default="main", nullable=False)
    local_path = Column(String(500), nullable=True)
    last_commit_sha = Column(String(64), nullable=True)

    # pending | processing | completed | failed
    ingestion_status = Column(String(30), default="pending", nullable=False)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user_links = relationship("UserProjectAccess", back_populates="project", cascade="all, delete-orphan")
    symbols = relationship("CodeSymbol", back_populates="project", cascade="all, delete-orphan")
    call_edges = relationship("CallEdge", back_populates="project", cascade="all, delete-orphan")
    summaries = relationship("FunctionalSummary", back_populates="project", cascade="all, delete-orphan")
    conversations = relationship("Conversation", back_populates="project", cascade="all, delete-orphan")


class UserProjectAccess(Base):
    __tablename__ = "user_project_access"
    __table_args__ = (UniqueConstraint("user_id", "project_id", name="uq_user_project"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    granted_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="project_links")
    project = relationship("Project", back_populates="user_links")


class CodeSymbol(Base):
    __tablename__ = "code_symbols"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    file_path = Column(String(500), index=True, nullable=False)
    symbol_name = Column(String(255), index=True, nullable=False)
    symbol_type = Column(String(50), nullable=False)  # function | method | class | route
    start_line = Column(Integer, nullable=True)
    end_line = Column(Integer, nullable=True)

    project = relationship("Project", back_populates="symbols")


class CallEdge(Base):
    __tablename__ = "call_edges"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    caller_file = Column(String(500), nullable=False)
    caller_symbol = Column(String(255), nullable=False)
    callee_name = Column(String(255), index=True, nullable=False)
    edge_type = Column(String(50), default="calls", nullable=False)  # calls | imports | queries

    project = relationship("Project", back_populates="call_edges")


class FunctionalSummary(Base):
    __tablename__ = "functional_summaries"
    __table_args__ = (UniqueConstraint("project_id", "scope", "target_name", name="uq_project_summary_target"),)

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    scope = Column(String(30), nullable=False)  # file | module | project
    target_name = Column(String(500), nullable=False)
    summary_text = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    project = relationship("Project", back_populates="summaries")


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    title = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="conversations")
    project = relationship("Project", back_populates="conversations")
    messages = relationship("ChatMessage", back_populates="conversation", cascade="all, delete-orphan")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False)
    role = Column(String(20), nullable=False)  # user | assistant
    content = Column(Text, nullable=False)
    evidence_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    conversation = relationship("Conversation", back_populates="messages")