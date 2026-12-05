
import re
from dataclasses import dataclass
from pathlib import Path

from tree_sitter_language_pack import get_parser
from sqlalchemy.orm import Session

from ..models import CallEdge, CodeSymbol


EXTENSION_TO_LANG: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".java": "java",
    ".go": "go",
    ".rs": "rust",
    ".c": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cs": "c_sharp",
    ".rb": "ruby",
    ".php": "php",
}


DEFINITION_NODE_TYPES = {
    "function_definition",
    "function_declaration",
    "method_definition",
    "method_declaration",
    "class_definition",
    "class_declaration",
    "impl_item",
}


CALL_NODE_TYPES = {
    "call",
    "call_expression",
    "method_invocation",
    "object_creation_expression",
}


NAME_NODE_TYPES = {
    "identifier",
    "property_identifier",
    "field_identifier",
    "type_identifier",
}


@dataclass
class ExtractedChunk:
    chunk_id: str
    file_path: str
    symbol_name: str
    symbol_type: str
    start_line: int
    end_line: int
    content: str


@dataclass
class ExtractedGraphData:
    chunks: list[ExtractedChunk]
    symbols: list[dict]
    edges: list[dict]


def _extract_node_name(node, source_bytes: bytes) -> str:

    for child in node.children:
        if child.type in NAME_NODE_TYPES:
            return source_bytes[
                child.start_byte:child.end_byte
            ].decode("utf-8", errors="replace").strip()

    first_line = source_bytes[
        node.start_byte:min(node.end_byte, node.start_byte + 120)
    ].decode("utf-8", errors="replace")

    return first_line.splitlines()[0].strip()[:80] or "<anonymous>"


def _extract_callee_name(call_node, source_bytes: bytes) -> str | None:

    if not call_node.children:
        return None

    target = call_node.children[0]

    raw = source_bytes[
        target.start_byte:target.end_byte
    ].decode("utf-8", errors="replace").strip()

    if not raw:
        return None

    return raw.splitlines()[0].strip()[:120]


def _fallback_line_chunks(
    rel_path_str: str,
    content: str,
    chunk_lines: int = 80,
    overlap: int = 10,
) -> ExtractedGraphData:

    lines = content.splitlines()

    if not lines:
        return ExtractedGraphData([], [], [])

    chunks = []
    step = max(1, chunk_lines - overlap)

    for idx, start_idx in enumerate(
        range(0, len(lines), step), start=1
    ):

        end_idx = min(len(lines), start_idx + chunk_lines)

        snippet = "\n".join(
            lines[start_idx:end_idx]
        ).strip()

        if not snippet:
            continue

        chunks.append(
            ExtractedChunk(
                chunk_id=f"{rel_path_str}::block_{idx}",
                file_path=rel_path_str,
                symbol_name=f"lines_{start_idx + 1}_{end_idx}",
                symbol_type="block",
                start_line=start_idx + 1,
                end_line=end_idx,
                content=snippet,
            )
        )

        if end_idx >= len(lines):
            break

    return ExtractedGraphData(chunks, [], [])


def _parse_source(
    rel_path_str: str,
    content: str,
    language: str,
    line_offset: int = 0,
) -> ExtractedGraphData:

    try:
        parser = get_parser(language)
        source_bytes = content.encode("utf-8")
        tree = parser.parse(source_bytes)

    except Exception as exc:
        print(f"[CODE GRAPH] Parser error for {rel_path_str}: {exc}")
        return _fallback_line_chunks(rel_path_str, content)

    chunks = []
    symbols = []
    edges = []

    def walk(node, current_symbol: str):

        next_symbol = current_symbol
        node_type = node.type

        if node_type in DEFINITION_NODE_TYPES:

            sym_name = _extract_node_name(node, source_bytes)

            start_line = node.start_point[0] + 1 + line_offset
            end_line = node.end_point[0] + 1 + line_offset

            snippet = source_bytes[
                node.start_byte:node.end_byte
            ].decode("utf-8", errors="replace").strip()

            sym_kind = (
                "class"
                if "class" in node_type or "impl" in node_type
                else "function"
            )

            symbols.append(
                {
                    "file_path": rel_path_str,
                    "symbol_name": sym_name,
                    "symbol_type": sym_kind,
                    "start_line": start_line,
                    "end_line": end_line,
                }
            )

            if snippet:
                chunks.append(
                    ExtractedChunk(
                        # FIX: Include node.start_byte to ensure unique IDs.
                        chunk_id=(
                            f"{rel_path_str}::{sym_name}::"
                            f"{start_line}::{node.start_byte}"
                        ),
                        file_path=rel_path_str,
                        symbol_name=sym_name,
                        symbol_type=sym_kind,
                        start_line=start_line,
                        end_line=end_line,
                        content=snippet,
                    )
                )

            next_symbol = sym_name

        elif node_type in CALL_NODE_TYPES:

            callee = _extract_callee_name(node, source_bytes)

            if callee:
                edges.append(
                    {
                        "caller_file": rel_path_str,
                        "caller_symbol": current_symbol,
                        "callee_name": callee,
                        "edge_type": "calls",
                    }
                )

        for child in node.children:
            walk(child, next_symbol)

    # Extract functions, classes and call relationships.
    walk(tree.root_node, "<module>")

    # Extract top-level statements such as:
    # DOM references, event listeners and initialization code.
    for node in tree.root_node.named_children:

        if node.type in DEFINITION_NODE_TYPES:
            continue

        snippet = source_bytes[
            node.start_byte:node.end_byte
        ].decode("utf-8", errors="replace").strip()

        if not snippet:
            continue

        start_line = node.start_point[0] + 1 + line_offset
        end_line = node.end_point[0] + 1 + line_offset

        chunks.append(
            ExtractedChunk(
                # FIX: Include node.start_byte to ensure unique IDs.
                chunk_id=(
                    f"{rel_path_str}::module::"
                    f"{start_line}::{node.start_byte}"
                ),
                file_path=rel_path_str,
                symbol_name=f"module_statement_{start_line}",
                symbol_type="module",
                start_line=start_line,
                end_line=end_line,
                content=snippet,
            )
        )

    if not chunks:
        return _fallback_line_chunks(rel_path_str, content)

    return ExtractedGraphData(chunks, symbols, edges)


def _parse_html_file(
    rel_path_str: str,
    content: str,
) -> ExtractedGraphData:

    script_pattern = re.compile(
        r"<script\b[^>]*>(.*?)</script\s*>",
        re.IGNORECASE | re.DOTALL,
    )

    matches = list(script_pattern.finditer(content))

    if not matches:
        return _fallback_line_chunks(rel_path_str, content)

    all_chunks = []
    all_symbols = []
    all_edges = []

    for script_index, match in enumerate(matches, start=1):

        script_content = match.group(1)

        if not script_content.strip():
            continue

        line_offset = content[:match.start(1)].count("\n")

        print(
            f"[CODE GRAPH] Extracting inline JavaScript "
            f"from {rel_path_str}, script {script_index}"
        )

        graph_data = _parse_source(
            rel_path_str=rel_path_str,
            content=script_content,
            language="javascript",
            line_offset=line_offset,
        )

        for chunk in graph_data.chunks:
            chunk.chunk_id = (
                f"{rel_path_str}::script_{script_index}::{chunk.chunk_id}"
            )

        all_chunks.extend(graph_data.chunks)
        all_symbols.extend(graph_data.symbols)
        all_edges.extend(graph_data.edges)

    if not all_chunks:
        return _fallback_line_chunks(rel_path_str, content)

    return ExtractedGraphData(
        chunks=all_chunks,
        symbols=all_symbols,
        edges=all_edges,
    )


def parse_file_structure(
    rel_path: Path,
    content: str,
) -> ExtractedGraphData:

    rel_path_str = rel_path.as_posix()
    extension = rel_path.suffix.lower()

    # Special handling for HTML files:
    # Extract JavaScript from inline script tags.
    if extension == ".html":
        return _parse_html_file(rel_path_str, content)

    language = EXTENSION_TO_LANG.get(extension)

    if not language:
        return _fallback_line_chunks(rel_path_str, content)

    return _parse_source(
        rel_path_str=rel_path_str,
        content=content,
        language=language,
    )


def replace_file_graph_records(
    db: Session,
    project_id: int,
    file_path: str,
    graph_data: ExtractedGraphData,
) -> None:

    db.query(CodeSymbol).filter(
        CodeSymbol.project_id == project_id,
        CodeSymbol.file_path == file_path,
    ).delete(synchronize_session=False)

    db.query(CallEdge).filter(
        CallEdge.project_id == project_id,
        CallEdge.caller_file == file_path,
    ).delete(synchronize_session=False)

    for symbol in graph_data.symbols:
        db.add(
            CodeSymbol(
                project_id=project_id,
                **symbol,
            )
        )

    for edge in graph_data.edges:
        db.add(
            CallEdge(
                project_id=project_id,
                **edge,
            )
        )


def delete_file_graph_records(
    db: Session,
    project_id: int,
    file_path: str,
) -> None:

    db.query(CodeSymbol).filter(
        CodeSymbol.project_id == project_id,
        CodeSymbol.file_path == file_path,
    ).delete(synchronize_session=False)

    db.query(CallEdge).filter(
        CallEdge.project_id == project_id,
        CallEdge.caller_file == file_path,
    ).delete(synchronize_session=False)


def get_related_callees(
    db: Session,
    project_id: int,
    symbol_names: list[str],
    limit: int = 25,
) -> list[CallEdge]:

    if not symbol_names:
        return []

    return (
        db.query(CallEdge)
        .filter(
            CallEdge.project_id == project_id,
            CallEdge.caller_symbol.in_(symbol_names),
        )
        .limit(limit)
        .all()
    )
