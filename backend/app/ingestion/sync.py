
from pathlib import Path

from sqlalchemy.orm import Session

from ..models import Project
from ..services.ai_providers import EmbeddingProvider, LLMProvider
from ..services.code_graph import (
    delete_file_graph_records,
    parse_file_structure,
    replace_file_graph_records,
)
from ..services.repo_service import (
    clone_or_open_repo,
    compute_git_diff,
)
from ..services.summary_service import (
    delete_file_summary,
    rebuild_module_and_project_summaries,
    upsert_file_summary,
)
from ..vectorstore.chroma import (
    delete_file_chunks,
    delete_stale_project_chunks,
    upsert_file_chunks,
)
from .file_filter import (
    collect_indexable_files,
    safe_read_text,
)
from .secret_redactor import redact_secrets


def _index_single_file(
    db: Session,
    llm: LLMProvider,
    embedder: EmbeddingProvider,
    project_id: int,
    repo_root: Path,
    rel_path: Path,
) -> None:

    rel_str = rel_path.as_posix()
    abs_path = repo_root / rel_path

    content = safe_read_text(abs_path)

    if content is None:
        return

    sanitized_content = redact_secrets(content)

    # Parse the source file.
    graph_data = parse_file_structure(
        rel_path,
        sanitized_content,
    )

    # Diagnostic logs for index.html.
    if rel_str == "index.html":
        print("\n========== INDEX.HTML DIAGNOSTICS ==========")
        print(f"[INGESTION] Parsed chunks: {len(graph_data.chunks)}")

        for chunk in graph_data.chunks:
            print(
                f"[INGESTION] Chunk: {chunk.symbol_name} | "
                f"{chunk.symbol_type} | "
                f"Lines: {chunk.start_line}-{chunk.end_line}"
            )
            print(f"[INGESTION] Chunk ID: {chunk.chunk_id}")

        print("============================================\n")

    # Save symbols and call relationships in SQLite.
    replace_file_graph_records(
        db,
        project_id=project_id,
        file_path=rel_str,
        graph_data=graph_data,
    )

    # Generate embeddings and store code chunks in ChromaDB.
    if graph_data.chunks:

        texts = [
            chunk.content
            for chunk in graph_data.chunks
        ]

        embeddings = embedder.embed_documents(texts)

        if rel_str == "index.html":
            print(
                f"[INGESTION] Embeddings generated: {len(embeddings)}"
            )

        upsert_file_chunks(
            project_id=project_id,
            file_path=rel_str,
            chunks=graph_data.chunks,
            embeddings=embeddings,
        )

        if rel_str == "index.html":
            print(
                f"[INGESTION] Stored {len(graph_data.chunks)} "
                f"chunks for {rel_str}"
            )

    else:
        delete_file_chunks(
            project_id=project_id,
            file_path=rel_str,
        )

        if rel_str == "index.html":
            print("[INGESTION] No chunks found for index.html")

    # Generate file-level functional summary.
    upsert_file_summary(
        db=db,
        llm=llm,
        project_id=project_id,
        file_path=rel_str,
        file_content=sanitized_content,
    )


def _remove_single_file(
    db: Session,
    project_id: int,
    rel_str: str,
) -> None:

    delete_file_graph_records(
        db,
        project_id=project_id,
        file_path=rel_str,
    )

    delete_file_chunks(
        project_id=project_id,
        file_path=rel_str,
    )

    delete_file_summary(
        db,
        project_id=project_id,
        file_path=rel_str,
    )


def run_full_ingestion(
    db: Session,
    llm: LLMProvider,
    embedder: EmbeddingProvider,
    project: Project,
) -> str:

    repo_root, repo = clone_or_open_repo(
        project_id=project.id,
        repo_url=project.repo_url,
        branch=project.branch,
        encrypted_token=project.encrypted_token,
    )

    project.local_path = str(repo_root)

    # Collect all indexable repository files.
    files = collect_indexable_files(repo_root)

    # Keep track of files that currently exist and are eligible for indexing.
    valid_file_paths = {
        path.as_posix()
        for path in files
    }

    print(
        f"[INGESTION] Starting full ingestion for project {project.id}"
    )
    print(f"[INGESTION] Files selected: {len(files)}")

    # Index each eligible file.
    for rel_path in files:
        _index_single_file(
            db=db,
            llm=llm,
            embedder=embedder,
            project_id=project.id,
            repo_root=repo_root,
            rel_path=rel_path,
        )

    # Rebuild module-level and project-level summaries.
    rebuild_module_and_project_summaries(
        db=db,
        llm=llm,
        project_id=project.id,
        project_name=project.name,
    )

    # Remove chunks belonging to files that no longer exist
    # or are no longer eligible for indexing.
    # This runs only after indexing and summary rebuilding succeed.
    delete_stale_project_chunks(
        project_id=project.id,
        valid_file_paths=valid_file_paths,
    )

    head_sha = repo.head.commit.hexsha

    project.last_commit_sha = head_sha

    print(
        f"[INGESTION] Full ingestion completed for project {project.id}"
    )

    return head_sha


def run_incremental_sync(
    db: Session,
    llm: LLMProvider,
    embedder: EmbeddingProvider,
    project: Project,
) -> dict:

    previous_sha = project.last_commit_sha

    repo_root, repo = clone_or_open_repo(
        project_id=project.id,
        repo_url=project.repo_url,
        branch=project.branch,
        encrypted_token=project.encrypted_token,
    )

    project.local_path = str(repo_root)

    # If no previous commit exists, perform full ingestion.
    if not previous_sha:
        sha = run_full_ingestion(
            db=db,
            llm=llm,
            embedder=embedder,
            project=project,
        )

        return {
            "status": "full_ingested",
            "commit_sha": sha,
            "added": 0,
            "modified": 0,
            "deleted": 0,
        }

    diff = compute_git_diff(
        repo,
        previous_sha,
    )

    # No repository changes.
    if (
        diff.head_sha == previous_sha
        and not diff.added
        and not diff.modified
        and not diff.deleted
    ):
        return {
            "status": "up_to_date",
            "commit_sha": diff.head_sha,
            "added": 0,
            "modified": 0,
            "deleted": 0,
        }

    # Remove deleted files from SQLite and ChromaDB.
    for rel_str in diff.deleted:
        _remove_single_file(
            db=db,
            project_id=project.id,
            rel_str=rel_str,
        )

    # Collect eligible files once.
    eligible_files = {
        path.as_posix()
        for path in collect_indexable_files(repo_root)
    }

    # Process added and modified files.
    for rel_str in diff.added + diff.modified:
        rel_path = Path(rel_str)

        if rel_str in eligible_files:
            _index_single_file(
                db=db,
                llm=llm,
                embedder=embedder,
                project_id=project.id,
                repo_root=repo_root,
                rel_path=rel_path,
            )
        else:
            _remove_single_file(
                db=db,
                project_id=project.id,
                rel_str=rel_str,
            )

    # Rebuild summaries when repository changes exist.
    if diff.added or diff.modified or diff.deleted:
        rebuild_module_and_project_summaries(
            db=db,
            llm=llm,
            project_id=project.id,
            project_name=project.name,
        )

    project.last_commit_sha = diff.head_sha

    return {
        "status": "synced",
        "commit_sha": diff.head_sha,
        "added": len(diff.added),
        "modified": len(diff.modified),
        "deleted": len(diff.deleted),
    }
