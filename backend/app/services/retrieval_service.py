
from sqlalchemy.orm import Session

from ..ingestion.secret_redactor import redact_secrets
from ..models import CallEdge
from ..vectorstore.chroma import (
    query_project_chunks,
)

from .ai_providers import EmbeddingProvider, LLMProvider
from .code_graph import get_related_callees


# Keep enough evidence for cross-file answers while leaving room for the
# system prompt and model response within providers' request limits.
MAX_CONTEXT_CHUNKS = 12
MAX_CHUNKS_PER_FILE = 3
MAX_CHUNK_CHARS = 1400
MAX_CALL_EDGES = 30


# ============================================================
# SYSTEM PROMPT
# ============================================================

ASSISTANT_SYSTEM_PROMPT = """
You are an AI Functional Application Assistant helping product managers,
business analysts, and stakeholders understand software behavior.

Use the supplied repository code evidence to answer questions.

GENERAL RULES:

1. Ground every claim in the supplied code and call graph.
2. Never invent features, business rules, or workflows.
3. Explain behavior in clear business language.
4. Trace frontend, backend, APIs and database only when evidence supports it.
5. Mention missing or ambiguous evidence.
6. Set needs_developer_validation to true when evidence is insufficient.
7. Use incoming and outgoing call relationships to explain function connections.
8. Consider module-level statements such as event listeners, DOM references,
   initialization code and configuration.
9. Explain the complete execution flow when the evidence supports it.

FEATURE IMPACT ANALYSIS RULES:

When the user asks about adding, modifying, or removing a feature:

1. Clearly separate:
   - Existing implementation (what the code currently does).
   - Proposed changes (what would need to be implemented).

2. Identify potentially affected files, functions, UI elements,
   APIs, database models, permissions, integrations and dependencies
   where relevant.

3. Explain why each identified component may need modification.

4. Never claim that no other files or components need changes unless
   the available repository evidence supports that conclusion.

5. Do not assume that the retrieved code represents the entire application.
   Consider whether other relevant files or dependencies may exist.

6. Clearly identify assumptions and missing information.

7. Set needs_developer_validation to true when the complete impact
   cannot be established from the retrieved evidence.

8. Do not present proposed changes as already implemented.

9. If suggesting a new implementation, label it as a recommendation
   rather than existing functionality.

10. If the impact is only partially established, explain what additional
    files or developer checks are needed.

RESPONSE FORMAT:

Return valid JSON with these keys:
- answer: string
- flow_steps: list of strings
- needs_developer_validation: boolean
- validation_reason: string
"""


# ============================================================
# CALL GRAPH RETRIEVAL
# ============================================================

def get_related_call_edges(db, project_id, symbol_names):

    if not symbol_names:
        return []

    outgoing = get_related_callees(
        db=db,
        project_id=project_id,
        symbol_names=symbol_names,
    )

    incoming = (
        db.query(CallEdge)
        .filter(
            CallEdge.project_id == project_id,
            CallEdge.callee_name.in_(symbol_names),
        )
        .limit(50)
        .all()
    )

    unique = {}

    for edge in outgoing + incoming:

        key = (
            edge.caller_file,
            edge.caller_symbol,
            edge.callee_name,
            edge.edge_type,
        )

        unique[key] = edge

    return list(unique.values())


# ============================================================
# MAIN FUNCTIONAL QUESTION ANSWERING
# ============================================================

def answer_functional_question(
    db: Session,
    llm: LLMProvider,
    embedder: EmbeddingProvider,
    project_id: int,
    question: str,
    top_k: int = 6,
):

    # --------------------------------------------------------
    # 1. Generate question embedding
    # --------------------------------------------------------

    print("[ASK] Generating question embedding...", flush=True)

    query_vec = embedder.embed_query(question)

    # --------------------------------------------------------
    # 2. Retrieve semantic candidates from ChromaDB
    # --------------------------------------------------------

    print("[ASK] Searching ChromaDB...", flush=True)

    candidates = query_project_chunks(
        project_id=project_id,
        query_embedding=query_vec,
        top_k=max(top_k * 3, 18),
    )

    print(
        f"[ASK] Retrieved {len(candidates)} semantic candidates.",
        flush=True,
    )

    # --------------------------------------------------------
    # 3. Filter candidates to relevant source-code files
    # --------------------------------------------------------

    ignored_files = {
        ".gitignore",
        "readme_template.md",
        "license",
    }

    code_extensions = {
        ".html", ".htm", ".js", ".jsx",
        ".ts", ".tsx", ".py", ".java",
        ".css", ".php", ".go", ".rb",
        ".cs", ".cpp", ".c",
    }

    source_candidates = []

    for chunk in candidates:

        path = chunk.get("file_path", "")
        filename = path.split("/")[-1].lower()

        if filename in ignored_files:
            continue

        extension = (
            "." + filename.rsplit(".", 1)[-1]
            if "." in filename
            else ""
        )

        if extension not in code_extensions:
            continue

        source_candidates.append(chunk)

    print(
        f"[ASK] Relevant source candidates: {len(source_candidates)}",
        flush=True,
    )

    # --------------------------------------------------------
    # 4. Keep the strongest semantic matches, with limited file coverage.
    # Expanding every chunk from each matching file can create huge prompts
    # and dilute the most relevant evidence.
    # --------------------------------------------------------

    ranked_candidates = sorted(
        source_candidates,
        key=lambda chunk: chunk.get("ranking_score", chunk.get("distance", 1.0)),
    )
    chunks = []
    chunks_by_file = {}
    seen_chunk_ids = set()

    for chunk in ranked_candidates:
        file_path = chunk.get("file_path") or ""
        chunk_id = chunk.get("id")
        if not file_path or not chunk_id or chunk_id in seen_chunk_ids:
            continue
        if chunks_by_file.get(file_path, 0) >= MAX_CHUNKS_PER_FILE:
            continue

        chunks.append(chunk)
        seen_chunk_ids.add(chunk_id)
        chunks_by_file[file_path] = chunks_by_file.get(file_path, 0) + 1

        if len(chunks) >= MAX_CONTEXT_CHUNKS:
            break

    print(
        f"[ASK] Final code chunks selected: {len(chunks)}",
        flush=True,
    )

    # --------------------------------------------------------
    # 6. Retrieve related call graph relationships
    # --------------------------------------------------------

    symbol_names = list({
        chunk.get("symbol_name")
        for chunk in chunks
        if chunk.get("symbol_name")
    })

    edges = get_related_call_edges(
        db=db,
        project_id=project_id,
        symbol_names=symbol_names,
    )

    edges = edges[:MAX_CALL_EDGES]

    print(
        f"[ASK] Retrieved {len(edges)} related call edges.",
        flush=True,
    )

    # --------------------------------------------------------
    # 7. Prepare evidence and context for AI
    # --------------------------------------------------------

    evidence = []
    context_blocks = []

    for index, chunk in enumerate(chunks, start=1):

        safe_snippet = redact_secrets(
            chunk.get("content", "")
        )[:MAX_CHUNK_CHARS]

        file_path = chunk.get("file_path", "Unknown file")
        symbol_name = chunk.get("symbol_name", "Unknown symbol")

        evidence_item = {
            "id": str(
                chunk.get("id") or f"{file_path}:{index}"
            ),
            "file_path": file_path,
            "symbol_name": symbol_name,
            "symbol_type": (
                chunk.get("symbol_type") or "code_chunk"
            ),
            "start_line": chunk.get("start_line") or 0,
            "end_line": chunk.get("end_line") or 0,
            "snippet": safe_snippet,
        }

        evidence.append(evidence_item)

        context_blocks.append(
            f"Evidence {index}\n"
            f"File: {file_path}\n"
            f"Symbol: {symbol_name}\n"
            f"Type: {evidence_item['symbol_type']}\n"
            f"Lines: {evidence_item['start_line']}-"
            f"{evidence_item['end_line']}\n"
            f"Code:\n{safe_snippet}"
        )

    # --------------------------------------------------------
    # 8. Prepare call graph context
    # --------------------------------------------------------

    edge_lines = [
        (
            f"File: {edge.caller_file} | "
            f"{edge.caller_symbol} -> {edge.callee_name} "
            f"({edge.edge_type})"
        )
        for edge in edges
    ]

    edge_section = (
        "\n".join(edge_lines)
        if edge_lines
        else "No related call edges found."
    )

    # --------------------------------------------------------
    # 9. Handle missing evidence
    # --------------------------------------------------------

    if not evidence:

        return {
            "answer": (
                "I could not find relevant source code in this "
                "repository to answer the question reliably."
            ),
            "flow_steps": [],
            "needs_developer_validation": True,
            "validation_reason": (
                "No relevant source-code evidence was retrieved."
            ),
            "evidence": [],
        }

    # --------------------------------------------------------
    # 10. Build the AI prompt
    # --------------------------------------------------------

    user_prompt = (
        f"Question: {redact_secrets(question)}\n\n"

        "Repository Code Evidence:\n"
        + "\n\n".join(context_blocks)

        + "\n\nCall Graph Relationships:\n"
        + edge_section

        + "\n\nANALYSIS INSTRUCTIONS:\n"

        "Explain the functional behavior step by step. "

        "Pay special attention to module-level code, event listeners, "
        "DOM references and function calls. "

        "Explain how user actions connect to functions only when "
        "the supplied evidence establishes that connection. "

        "Do not invent missing connections. "

        "For feature impact questions, clearly separate existing "
        "implementation from proposed changes. "

        "Identify potentially affected files, functions, UI elements, "
        "APIs, database models and dependencies where relevant. "

        "Do not claim that no other files need changes unless the "
        "repository evidence supports that conclusion. "

        "Identify assumptions and missing information. "

        "Set needs_developer_validation to true when the complete "
        "impact cannot be established from the retrieved evidence. "

        "Never describe proposed changes as already implemented. "

        "Return the requested JSON."
    )

    # --------------------------------------------------------
    # 11. Generate the answer
    # --------------------------------------------------------

    try:

        print(
            "[ASK] Sending evidence to AI provider...",
            flush=True,
        )

        result = llm.generate_json(
            ASSISTANT_SYSTEM_PROMPT,
            user_prompt,
        )

        print("[ASK] AI response received.", flush=True)

    except Exception as exc:

        print(
            f"[ASK] AI provider unavailable: {exc}",
            flush=True,
        )

        return {
            "answer": (
                "I retrieved relevant repository code, but the AI "
                "service is temporarily unavailable. Please try again."
            ),
            "flow_steps": [],
            "needs_developer_validation": True,
            "validation_reason": (
                "The AI provider returned an error."
            ),
            "evidence": evidence,
        }

    # --------------------------------------------------------
    # 12. Process AI response
    # --------------------------------------------------------

    answer_text = (
        result.get("answer")
        or result.get("raw_text")
        or "The AI service returned a response without an answer."
    )

    flow_steps = result.get("flow_steps", [])

    if not isinstance(flow_steps, list):
        flow_steps = []

    needs_validation = result.get(
        "needs_developer_validation",
        True,
    )

    if not isinstance(needs_validation, bool):
        needs_validation = True

    validation_reason = result.get(
        "validation_reason",
        "",
    )

    # --------------------------------------------------------
    # 13. Check whether click-related evidence contains wiring
    # --------------------------------------------------------

    question_lower = question.lower()

    is_click_question = any(
        term in question_lower
        for term in (
            "click",
            "button",
            "press",
            "event listener",
        )
    )

    has_event_evidence = any(
        "addEventListener" in item["snippet"]
        or "onclick" in item["snippet"].lower()
        for item in evidence
    )

    if is_click_question and not has_event_evidence:

        needs_validation = True

        validation_reason = (
            (validation_reason + " ")
            if validation_reason
            else ""
        ) + (
            "The retrieved evidence does not include the event "
            "listener that connects the user action to the function."
        )

    # --------------------------------------------------------
    # 14. Return final response
    # --------------------------------------------------------

    print(
        "[ASK] Functional question answered successfully.",
        flush=True,
    )

    return {
        "answer": answer_text,
        "flow_steps": flow_steps,
        "needs_developer_validation": needs_validation,
        "validation_reason": validation_reason,
        "evidence": evidence,
    }
