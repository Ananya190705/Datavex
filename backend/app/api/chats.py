from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import ChatMessage, Conversation, User
from ..schemas import ConversationResponse
from ..services.access_service import get_current_user, verify_project_access

router = APIRouter(prefix="/projects/{project_id}/chats", tags=["chats"])


@router.get("", response_model=list[ConversationResponse])
def list_or_search_chats(
    project_id: int,
    q: str | None = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    verify_project_access(project_id=project_id, current_user=current_user, db=db)

    query = (
        db.query(Conversation)
        .filter(
            Conversation.project_id == project_id,
            Conversation.user_id == current_user.id,
        )
    )

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = (
            query.outerjoin(ChatMessage, ChatMessage.conversation_id == Conversation.id)
            .filter(
                (Conversation.title.ilike(pattern)) | (ChatMessage.content.ilike(pattern))
            )
            .distinct()
        )

    conversations = query.order_by(Conversation.created_at.desc()).all()
    for conv in conversations:
        conv.messages.sort(key=lambda m: m.created_at)
    return conversations


@router.get("/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    project_id: int,
    conversation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    verify_project_access(project_id=project_id, current_user=current_user, db=db)

    conv = (
        db.query(Conversation)
        .filter(
            Conversation.id == conversation_id,
            Conversation.project_id == project_id,
            Conversation.user_id == current_user.id,
        )
        .first()
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    conv.messages.sort(key=lambda m: m.created_at)
    return conv