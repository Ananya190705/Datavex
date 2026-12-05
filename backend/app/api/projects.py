
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import FunctionalSummary, Project, User, UserProjectAccess
from ..schemas import (
    ProjectAssignRequest,
    ProjectCreateRequest,
    ProjectResponse,
    SummaryItemResponse,
)
from ..services.access_service import (
    get_current_user,
    require_admin,
    verify_project_access,
)
from ..services.summary_service import rebuild_module_and_project_summaries
from ..services.security import encrypt_secret
from ..tasks.ingestion import (
    process_project_ingestion,
    process_documentation_regeneration,
)


router = APIRouter(prefix="/projects", tags=["projects"])


# --------------------------------------------------
# CREATE PROJECT (ADMIN ONLY)
# --------------------------------------------------

@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_project(
    payload: ProjectCreateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    encrypted_token = (
        encrypt_secret(payload.access_token)
        if payload.access_token
        else None
    )

    project = Project(
        name=payload.name.strip(),
        repo_url=payload.repo_url.strip(),
        branch=payload.branch.strip() or "main",
        encrypted_token=encrypted_token,
        ingestion_status="pending",
    )

    try:
        db.add(project)
        db.commit()
        db.refresh(project)

        # Automatically assign the new project to its creator.
        db.add(
            UserProjectAccess(
                user_id=admin_user.id,
                project_id=project.id,
            )
        )

        db.commit()
        db.refresh(project)

    except Exception:
        db.rollback()
        raise

    background_tasks.add_task(
        process_project_ingestion,
        project.id,
        False,
    )

    return project


# --------------------------------------------------
# LIST PROJECTS
# Admin sees all projects.
# Normal users see only assigned projects.
# --------------------------------------------------

@router.get("", response_model=list[ProjectResponse])
def list_projects(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role == "admin":
        return (
            db.query(Project)
            .order_by(Project.id.desc())
            .all()
        )

    return (
        db.query(Project)
        .join(
            UserProjectAccess,
            UserProjectAccess.project_id == Project.id,
        )
        .filter(UserProjectAccess.user_id == current_user.id)
        .order_by(Project.id.desc())
        .all()
    )


# --------------------------------------------------
# ASSIGN USER TO PROJECT (ADMIN ONLY)
# --------------------------------------------------

@router.post(
    "/{project_id}/assign",
    dependencies=[Depends(require_admin)],
)
def assign_user_to_project(
    project_id: int,
    payload: ProjectAssignRequest,
    db: Session = Depends(get_db),
):
    project = (
        db.query(Project)
        .filter(Project.id == project_id)
        .first()
    )

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    target_user = (
        db.query(User)
        .filter(User.id == payload.user_id)
        .first()
    )

    if not target_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Target user not found",
        )

    existing = (
        db.query(UserProjectAccess)
        .filter(
            UserProjectAccess.user_id == payload.user_id,
            UserProjectAccess.project_id == project_id,
        )
        .first()
    )

    if not existing:
        try:
            db.add(
                UserProjectAccess(
                    user_id=payload.user_id,
                    project_id=project_id,
                )
            )
            db.commit()

        except Exception:
            db.rollback()
            raise

    return {
        "detail": (
            f"User {target_user.email} assigned "
            f"to project '{project.name}'"
        )
    }


# --------------------------------------------------
# REMOVE USER FROM PROJECT (ADMIN ONLY)
# --------------------------------------------------

@router.delete(
    "/{project_id}/assign/{user_id}",
    dependencies=[Depends(require_admin)],
)
def remove_user_from_project(
    project_id: int,
    user_id: int,
    db: Session = Depends(get_db),
):
    project = (
        db.query(Project)
        .filter(Project.id == project_id)
        .first()
    )

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    target_user = (
        db.query(User)
        .filter(User.id == user_id)
        .first()
    )

    if not target_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    assignment = (
        db.query(UserProjectAccess)
        .filter(
            UserProjectAccess.user_id == user_id,
            UserProjectAccess.project_id == project_id,
        )
        .first()
    )

    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This user is not assigned to this project",
        )

    try:
        db.delete(assignment)
        db.commit()

    except Exception:
        db.rollback()
        raise

    return {
        "detail": (
            f"User {target_user.email} removed "
            f"from project '{project.name}'"
        )
    }


# --------------------------------------------------
# REGENERATE FUNCTIONAL DOCUMENTATION (ADMIN ONLY)
# Analyzes current source without re-ingesting or rebuilding embeddings.
# --------------------------------------------------

@router.post(
    "/{project_id}/regenerate-documentation",
    dependencies=[Depends(require_admin)],
)
def regenerate_documentation(
    project_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    project = (
        db.query(Project)
        .filter(Project.id == project_id)
        .first()
    )

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    background_tasks.add_task(
        process_documentation_regeneration,
        project_id,
    )

    return {
        "detail": "Documentation regeneration started.",
        "project_id": project_id,
        "project_name": project.name,
    }


# --------------------------------------------------
# GET PROJECT DETAILS
# --------------------------------------------------

@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return verify_project_access(
        project_id=project_id,
        current_user=current_user,
        db=db,
    )


# --------------------------------------------------
# SYNC PROJECT REPOSITORY
# --------------------------------------------------

@router.post(
    "/{project_id}/sync",
    response_model=ProjectResponse,
)
def sync_project(
    project_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = verify_project_access(
        project_id=project_id,
        current_user=current_user,
        db=db,
    )

    if project.ingestion_status == "processing":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This project is already being processed.",
        )

    project.ingestion_status = "pending"
    project.last_error = None

    try:
        db.commit()
        db.refresh(project)

    except Exception:
        db.rollback()
        raise

    background_tasks.add_task(
        process_project_ingestion,
        project.id,
        True,
    )

    return project


# --------------------------------------------------
# GET FUNCTIONAL PROJECT BRIEF
# --------------------------------------------------

@router.get(
    "/{project_id}/brief",
    response_model=list[SummaryItemResponse],
)
def get_functional_brief(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = verify_project_access(
        project_id=project_id,
        current_user=current_user,
        db=db,
    )

    summaries = (
        db.query(FunctionalSummary)
        .filter(FunctionalSummary.project_id == project_id)
        .all()
    )

    legacy_markers = (
        "Functional responsibilities identified from analyzed files",
        "Key responsibilities identified from analyzed files",
        "could not be reconstructed from the available stored summaries",
    )
    has_legacy_generated_summary = any(
        summary.scope in {"project", "module"}
        and (
            len(summary.summary_text or "") > 12000
            or any(
                marker.casefold() in (summary.summary_text or "").casefold()
                for marker in legacy_markers
            )
        )
        for summary in summaries
    )
    has_stale_fallback_overview = any(
        summary.scope == "project"
        and any(
            marker in (summary.summary_text or "").casefold()
            for marker in (
                "no current cached functional guide was available",
                "minimal react + vite starter template",
                "serves as the data layer for any feature",
            )
        )
        for summary in summaries
    )

    # Rebuild summaries that still describe a missing guide or a scaffold
    # README as the product purpose.
    if (
        has_legacy_generated_summary or has_stale_fallback_overview
    ) and project.ingestion_status != "processing":
        rebuild_module_and_project_summaries(
            db=db,
            llm=None,
            project_id=project_id,
            project_name=project.name,
        )
        db.expire_all()

    return (
        db.query(FunctionalSummary)
        .filter(FunctionalSummary.project_id == project_id)
        .order_by(
            FunctionalSummary.scope.asc(),
            FunctionalSummary.target_name.asc(),
        )
        .all()
    )


# --------------------------------------------------
# DELETE PROJECT (ADMIN ONLY)
# --------------------------------------------------

@router.delete("/{project_id}")
def delete_project(
    project_id: int,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    project = (
        db.query(Project)
        .filter(Project.id == project_id)
        .first()
    )

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    try:
        db.delete(project)
        db.commit()

    except Exception:
        db.rollback()
        raise

    return {
        "detail": "Project deleted successfully"
    }
