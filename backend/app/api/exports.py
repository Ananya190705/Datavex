
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Project, User
from ..services.access_service import (
    get_current_user,
    verify_project_access,
)
from ..services.help_guide_service import generate_help_guide
from ..services.export_service import (
    build_docx_guide,
    build_pdf_guide,
)

router = APIRouter(
    prefix="/projects/{project_id}/export",
    tags=["Functional Guide Export"],
)


def _get_guide(
    db: Session,
    project_id: int,
    current_user: User,
    module: str | None,
):
    verify_project_access(
        project_id=project_id,
        current_user=current_user,
        db=db,
    )

    project = (
        db.query(Project)
        .filter(Project.id == project_id)
        .first()
    )

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    try:
        return generate_help_guide(
            db=db,
            project_id=project_id,
            project_name=project.name,
            repository_url=getattr(project, "repo_url", None),
            commit_sha=getattr(project, "last_commit_sha", None),
            module=module,
        )

    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Could not generate functional guide: {str(exc)}",
        )


def _get_filename(file_path) -> str:
    return Path(file_path).name


@router.get("/docx")
def export_docx(
    project_id: int,
    module: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    guide = _get_guide(db, project_id, current_user, module)

    try:
        file_path = build_docx_guide(guide)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"DOCX generation failed: {str(exc)}",
        )

    return FileResponse(
        path=str(file_path),
        filename=_get_filename(file_path),
        media_type=(
            "application/vnd.openxmlformats-officedocument."
            "wordprocessingml.document"
        ),
    )


@router.get("/pdf")
def export_pdf(
    project_id: int,
    module: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    guide = _get_guide(db, project_id, current_user, module)

    try:
        file_path = build_pdf_guide(guide)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"PDF generation failed: {str(exc)}",
        )

    return FileResponse(
        path=str(file_path),
        filename=_get_filename(file_path),
        media_type="application/pdf",
    )
