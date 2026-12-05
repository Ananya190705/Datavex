import chromadb
from ..config import settings
from ..services.code_graph import ExtractedChunk

COLLECTION_NAME = "code_chunks_minilm_v1"

_client = None


def _get_collection():
    global _client
    if _client is None:
        _client = chromadb.PersistentClient(path=str(settings.CHROMA_DIR))
    return _client.get_or_create_collection(name=COLLECTION_NAME)


def upsert_file_chunks(
    project_id: int,
    file_path: str,
    chunks: list[ExtractedChunk],
    embeddings: list[list[float]],
) -> None:
    delete_file_chunks(project_id, file_path)
    if not chunks:
        return

    collection = _get_collection()
    ids = [f"proj_{project_id}::{c.chunk_id}" for c in chunks]
    documents = [c.content for c in chunks]
    metadatas = [
        {
            "project_id": project_id,
            "file_path": c.file_path,
            "symbol_name": c.symbol_name,
            "symbol_type": c.symbol_type,
            "start_line": c.start_line,
            "end_line": c.end_line,
        }
        for c in chunks
    ]

    collection.upsert(ids=ids, documents=documents, embeddings=embeddings, metadatas=metadatas)


def delete_file_chunks(project_id: int, file_path: str) -> None:
    collection = _get_collection()
    collection.delete(
        where={
            "$and": [
                {"project_id": {"$eq": project_id}},
                {"file_path": {"$eq": file_path}},
            ]
        }
    )


def delete_project_chunks(project_id: int) -> None:
    collection = _get_collection()
    collection.delete(where={"project_id": {"$eq": project_id}})

 
def query_project_chunks(
    project_id: int,
    query_embedding: list[float],
    top_k: int = 8,
) -> list[dict]:
    """Retrieve relevant chunks from an authorized project."""

    collection = _get_collection()

    # Fetch more candidates so we can rank them ourselves.
    candidate_count = max(top_k * 3, 20)

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=candidate_count,
        where={"project_id": {"$eq": project_id}},
    )

    items = []

    ids = (results.get("ids") or [[]])[0]
    docs = (results.get("documents") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    distances = (results.get("distances") or [[]])[0]

    excluded_files = {
        ".gitignore",
        "readme_template.md",
        "license",
    }

    for idx, chunk_id in enumerate(ids):

        meta = metas[idx] if idx < len(metas) and metas[idx] else {}

        file_path = meta.get("file_path", "")
        file_name = file_path.split("/")[-1].lower()

        # Exclude irrelevant files.
        if file_name in excluded_files:
            continue

        if file_name.endswith((".lock", ".min.js", ".map")):
            continue

        distance = (
            distances[idx]
            if idx < len(distances) and distances[idx] is not None
            else 1.0
        )

        symbol_type = meta.get("symbol_type", "")

        # Lower score is better for Chroma distance.
        # We add small penalties for less useful content.
        penalty = 0.0

        if file_name.startswith("readme"):
            penalty += 0.15

        if symbol_type == "block":
            penalty += 0.05

        items.append({
            "id": chunk_id,
            "content": docs[idx] if idx < len(docs) else "",
            "file_path": file_path,
            "symbol_name": meta.get("symbol_name", ""),
            "symbol_type": symbol_type,
            "start_line": meta.get("start_line"),
            "end_line": meta.get("end_line"),
            "distance": distance,
            "ranking_score": distance + penalty,
        })

    # Sort by adjusted relevance score.
    items.sort(key=lambda item: item["ranking_score"])

    return items[:top_k]

def query_file_chunks(
    project_id: int,
    file_path: str,
) -> list[dict]:
    """Retrieve every indexed code chunk belonging to one project file."""

    collection = _get_collection()

    results = collection.get(
        where={
            "$and": [
                {"project_id": {"$eq": project_id}},
                {"file_path": {"$eq": file_path}},
            ]
        },
        include=["documents", "metadatas"],
    )

    items = []

    ids = results.get("ids") or []
    docs = results.get("documents") or []
    metas = results.get("metadatas") or []

    for index, chunk_id in enumerate(ids):
        meta = metas[index] if index < len(metas) and metas[index] else {}

        items.append({
            "id": chunk_id,
            "content": docs[index] if index < len(docs) else "",
            "file_path": meta.get("file_path", file_path),
            "symbol_name": meta.get("symbol_name", ""),
            "symbol_type": meta.get("symbol_type", ""),
            "start_line": meta.get("start_line"),
            "end_line": meta.get("end_line"),
        })

    items.sort(key=lambda item: item.get("start_line") or 0)

    return items


def delete_stale_project_chunks(
    project_id: int,
    valid_file_paths: set[str],
) -> None:
    """
    Delete chunks belonging to files that no longer exist
    in the repository.
    """

    collection = _get_collection()

    results = collection.get(
        where={"project_id": {"$eq": project_id}},
        include=["metadatas"],
    )

    existing_paths = {
        metadata.get("file_path")
        for metadata in (results.get("metadatas") or [])
        if metadata and metadata.get("file_path")
    }

    stale_paths = existing_paths - valid_file_paths

    for file_path in stale_paths:
        delete_file_chunks(project_id, file_path)

    print(
        f"[CHROMA] Removed chunks for "
        f"{len(stale_paths)} deleted repository files."
    )
