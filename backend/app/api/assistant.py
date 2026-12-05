
import json

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..ingestion.secret_redactor import redact_secrets
from ..models import ChatMessage, Conversation, User
from ..schemas import (
    AskQuestionRequest,
    AskQuestionResponse,
    ImpactAnalysisRequest,
    ImpactAnalysisResponse,
)
from ..services.access_service import (
    get_current_user,
    verify_project_access,
)
from ..services.ai_providers import (
    get_embedding_provider,
    get_llm_provider,
)
from ..services.code_graph import get_related_callees
from ..services.retrieval_service import answer_functional_question
from ..vectorstore.chroma import query_project_chunks


router = APIRouter(
    prefix="/projects/{project_id}/assistant",
    tags=["assistant"],
)


IMPACT_SYSTEM_PROMPT = """
You are a functional software analyst evaluating how a proposed
business or feature change could affect an existing application.

Rules:
1. Ground your impact analysis in the provided code chunks and call edges.
2. Identify affected functional areas, cross-layer flow impacts,
   and potential edge cases.
3. Set needs_developer_validation to true when side effects,
   permissions, external integrations, or data migrations require
   engineering confirmation.
4. Do not invent functionality that is not supported by the evidence.
5. Return JSON with these keys:
   - impact_summary: string
   - affected_areas: list of strings
   - flow_steps: list of strings
   - needs_developer_validation: boolean
   - validation_reason: string
"""


@router.post("/ask", response_model=AskQuestionResponse)
def ask_question(
    project_id: int,
    payload: AskQuestionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    print("[ASK] Request received", flush=True)

    # 1. Verify that the logged-in user can access this project.
    verify_project_access(
        project_id=project_id,
        current_user=current_user,
        db=db,
    )

    print("[ASK] Project access verified", flush=True)

    # 2. Initialize AI providers.
    llm = get_llm_provider()
    embedder = get_embedding_provider()

    print("[ASK] AI providers initialized", flush=True)

    # 3. Retrieve relevant code and generate an answer.
    print("[ASK] Starting retrieval and AI answer", flush=True)

    result = answer_functional_question(
        db=db,
        llm=llm,
        embedder=embedder,
        project_id=project_id,
        question=payload.question,
        top_k=payload.top_k,
    )

    print("[ASK] AI answer generated", flush=True)

    # 4. Reuse an existing conversation if it belongs to this user
    # and project. Otherwise, create a new conversation.
    conv = None

    if payload.conversation_id:
        conv = (
            db.query(Conversation)
            .filter(
                Conversation.id == payload.conversation_id,
                Conversation.project_id == project_id,
                Conversation.user_id == current_user.id,
            )
            .first()
        )

    if not conv:
        title = payload.question.strip()[:80] or "Functional Question"

        conv = Conversation(
            user_id=current_user.id,
            project_id=project_id,
            title=title,
        )

        db.add(conv)
        db.commit()
        db.refresh(conv)

    # 5. Save the user's question.
    db.add(
        ChatMessage(
            conversation_id=conv.id,
            role="user",
            content=payload.question,
            evidence_json=None,
        )
    )

    # 6. Save the assistant's response and evidence.
    db.add(
        ChatMessage(
            conversation_id=conv.id,
            role="assistant",
            content=result["answer"],
            evidence_json=json.dumps(
                {
                    "flow_steps": result["flow_steps"],
                    "needs_developer_validation":
                        result["needs_developer_validation"],
                    "validation_reason":
                        result["validation_reason"],
                    "evidence": result["evidence"],
                }
            ),
        )
    )

    db.commit()

    print("[ASK] Conversation saved successfully", flush=True)

    # 7. Return the response.
    return AskQuestionResponse(
        conversation_id=conv.id,
        answer=result["answer"],
        flow_steps=result["flow_steps"],
        needs_developer_validation=result["needs_developer_validation"],
        validation_reason=result["validation_reason"],
        evidence=result["evidence"],
    )


@router.post("/impact", response_model=ImpactAnalysisResponse)
def analyze_impact(
    project_id: int,
    payload: ImpactAnalysisRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    print("[IMPACT] Request received", flush=True)

    # 1. Verify project access.
    verify_project_access(
        project_id=project_id,
        current_user=current_user,
        db=db,
    )

    # 2. Initialize providers.
    llm = get_llm_provider()
    embedder = get_embedding_provider()

    # 3. Convert the proposed change into an embedding.
    query_vec = embedder.embed_query(
        payload.proposed_change
    )

    # 4. Retrieve relevant code chunks.
    chunks = query_project_chunks(
        project_id=project_id,
        query_embedding=query_vec,
        top_k=payload.top_k,
    )

    # 5. Find related function calls.
    symbol_names = [
        chunk["symbol_name"]
        for chunk in chunks
        if chunk.get("symbol_name")
    ]

    edges = get_related_callees(
        db=db,
        project_id=project_id,
        symbol_names=symbol_names,
        limit=25,
    )

    # 6. Prepare evidence and context for the LLM.
    evidence = []
    context_blocks = []

    for idx, chunk in enumerate(chunks, start=1):
        safe_snippet = redact_secrets(
            chunk["content"]
        )[:2000]

        evidence.append(
            {
                "id": f"E{idx}",
                "file_path": chunk["file_path"],
                "symbol_name": chunk["symbol_name"],
                "symbol_type": chunk["symbol_type"],
                "start_line": chunk["start_line"],
                "end_line": chunk["end_line"],
                "snippet": safe_snippet[:600],
            }
        )

        context_blocks.append(
            f"[Evidence E{idx}] "
            f"File: {chunk['file_path']} | "
            f"Symbol: {chunk['symbol_name']}\n"
            f"```\n{safe_snippet}\n```"
        )

    edge_lines = [
        f"- {edge.caller_file} :: "
        f"{edge.caller_symbol} -> "
        f"{edge.callee_name}"
        for edge in edges
    ]

    user_prompt = (
        f"Proposed Change: "
        f"{redact_secrets(payload.proposed_change)}\n\n"
        f"Relevant Code:\n"
        + (
            "\n\n".join(context_blocks)
            if context_blocks
            else "No matching code chunks found."
        )
        + "\n\nCall Graph Edges:\n"
        + (
            "\n".join(edge_lines)
            if edge_lines
            else "No call edges found."
        )
    )

    # 7. Generate impact analysis.
    print("[IMPACT] Generating impact analysis", flush=True)

    parsed = llm.generate_json(
        IMPACT_SYSTEM_PROMPT,
        user_prompt,
    )

    print("[IMPACT] Analysis completed", flush=True)

    # 8. Return structured results.
    return ImpactAnalysisResponse(
        impact_summary=(
            parsed.get("impact_summary")
            or parsed.get("raw_text")
            or "Unable to assess impact."
        ),
        affected_areas=(
            parsed.get("affected_areas")
            if isinstance(parsed.get("affected_areas"), list)
            else []
        ),
        flow_steps=(
            parsed.get("flow_steps")
            if isinstance(parsed.get("flow_steps"), list)
            else []
        ),
        needs_developer_validation=bool(
            parsed.get("needs_developer_validation", True)
        ),
        validation_reason=str(
            parsed.get("validation_reason") or ""
        ).strip(),
        evidence=evidence,
    )
