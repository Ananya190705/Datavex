
import traceback
from ..services.summary_service import rebuild_module_and_project_summaries
from ..services.help_guide_service import generate_help_guide
from ..database import SessionLocal
from ..models import Project
from ..ingestion.sync import (
    run_full_ingestion,
    run_incremental_sync,
)
from ..services.ai_providers import (
    get_embedding_provider,
    get_llm_provider,
)


def log(message: str):
    print(f"[INGESTION] {message}", flush=True)


def process_project_ingestion(
    project_id: int,
    incremental: bool = False,
) -> None:

    db = SessionLocal()

    try:
        log(f"Starting ingestion for project {project_id}")

        project = (
            db.query(Project)
            .filter(Project.id == project_id)
            .first()
        )

        if not project:
            log(f"Project {project_id} not found")
            return

        project.ingestion_status = "processing"
        project.last_error = None
        db.commit()

        log("Initializing LLM provider...")
        llm = get_llm_provider()
        log("LLM provider initialized.")

        log("Initializing embedding provider...")
        embedder = get_embedding_provider()
        log("Embedding provider initialized.")

        if incremental:
            log("Starting INCREMENTAL repository sync...")

            result = run_incremental_sync(
                db=db,
                llm=llm,
                embedder=embedder,
                project=project,
            )

        else:
            log("Starting FULL repository ingestion...")

            result = run_full_ingestion(
                db=db,
                llm=llm,
                embedder=embedder,
                project=project,
            )

        log(f"Ingestion result: {result}")

        db.commit()

        project = (
            db.query(Project)
            .filter(Project.id == project_id)
            .first()
        )

        if project:
            project.ingestion_status = "completed"
            project.last_error = None
            db.commit()

        log(f"Project {project_id} ingestion completed successfully!")

    except Exception as exc:

        db.rollback()

        log(f"Ingestion failed: {exc}")
        traceback.print_exc()

        try:
            project = (
                db.query(Project)
                .filter(Project.id == project_id)
                .first()
            )

            if project:
                project.ingestion_status = "failed"
                project.last_error = str(exc)[:1000]
                db.commit()

                log(f"Project {project_id} status updated to failed.")

        except Exception as status_error:
            db.rollback()
            log(f"Could not update failure status: {status_error}")

    finally:
        db.close()
        log(f"Ingestion task ended for project {project_id}")
def process_documentation_regeneration(project_id: int) -> None:
    db = SessionLocal()

    try:
        log(f"Starting documentation regeneration for project {project_id}")

        project = (
            db.query(Project)
            .filter(Project.id == project_id)
            .first()
        )

        if not project:
            log(f"Project {project_id} not found")
            return

        log("Analyzing current repository source for a functional guide...")

        generate_help_guide(
            db=db,
            project_id=project.id,
            project_name=project.name,
            repository_url=project.repo_url,
            commit_sha=project.last_commit_sha,
        )

        log("Rebuilding business summaries from the generated guide...")

        result = rebuild_module_and_project_summaries(
            db=db,
            llm=None,
            project_id=project.id,
            project_name=project.name,
        )

        log(f"Documentation regeneration completed for {project.name}")
        log(f"Generated guide length: {len(result)} characters")

    except Exception as exc:
        db.rollback()
        log(f"Documentation regeneration failed: {exc}")
        traceback.print_exc()

    finally:
        db.close()
        log(f"Documentation task ended for project {project_id}")
