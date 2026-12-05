
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, UserProjectAccess
from ..schemas import (
    UserRegisterRequest,
    UserLoginRequest,
    TokenResponse,
    UserResponse,
    AdminUserResponse,
)
from ..services.security import (
    hash_password,
    verify_password,
    create_access_token,
)
from ..services.access_service import (
    get_current_user,
    require_admin,
)


router = APIRouter(prefix="/auth", tags=["auth"])


# --------------------------------------------------
# REGISTER
# Public registration.
# First account becomes admin.
# All subsequent accounts become normal users.
# --------------------------------------------------

@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_user(
    payload: UserRegisterRequest,
    db: Session = Depends(get_db),
):
    email = str(payload.email).lower().strip()

    existing = (
        db.query(User)
        .filter(User.email == email)
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists",
        )

    existing_count = db.query(User).count()

    # Only the first account can become admin.
    # Every public registration after that is a normal user.
    role = "admin" if existing_count == 0 else "user"

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        role=role,
    )

    try:
        db.add(user)
        db.commit()
        db.refresh(user)

    except Exception:
        db.rollback()
        raise

    return user


# --------------------------------------------------
# LOGIN
# --------------------------------------------------

@router.post("/login", response_model=TokenResponse)
def login(
    payload: UserLoginRequest,
    db: Session = Depends(get_db),
):
    email = str(payload.email).lower().strip()

    user = (
        db.query(User)
        .filter(User.email == email)
        .first()
    )

    if not user or not verify_password(
        payload.password,
        user.password_hash,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_access_token(
        user_id=user.id,
        role=user.role,
    )

    return TokenResponse(
        access_token=token,
        user_id=user.id,
        email=user.email,
        role=user.role,
    )


# --------------------------------------------------
# GET USERS
# Admin only.
# Returns each user's assigned project IDs.
# --------------------------------------------------

@router.get(
    "/users",
    response_model=list[AdminUserResponse],
)
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    users = (
        db.query(User)
        .order_by(User.id.asc())
        .all()
    )

    result = []

    for user in users:
        assignments = (
            db.query(UserProjectAccess.project_id)
            .filter(UserProjectAccess.user_id == user.id)
            .all()
        )

        assigned_project_ids = [
            assignment.project_id
            for assignment in assignments
        ]

        result.append(
            AdminUserResponse(
                id=user.id,
                email=user.email,
                role=user.role,
                created_at=user.created_at,
                assigned_project_ids=assigned_project_ids,
            )
        )

    return result
