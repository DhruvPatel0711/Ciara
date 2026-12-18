"""Chats kept on this computer, one thread per file (user decision 2026-12-18). Nothing here leaves it, and the user can delete them."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import ConversationState, get_session
from .analyses import dataset_or_404

router = APIRouter(prefix="/api/chats", tags=["chats"])


class Thread(BaseModel):
    messages: list[dict] = Field(max_length=60)  # the chat box sends the newest 60


@router.get("/{dataset_id}")
def get_chat(dataset_id: str, db: Session = Depends(get_session)):
    row = db.get(ConversationState, dataset_id)
    return {"messages": row.state["messages"] if row else []}


@router.put("/{dataset_id}")
def save_chat(dataset_id: str, req: Thread, db: Session = Depends(get_session)):
    dataset_or_404(db, dataset_id)
    db.merge(ConversationState(analysis_id=dataset_id, state={"messages": req.messages}))
    db.commit()
    return {"saved": len(req.messages)}


@router.delete("/{dataset_id}")
def delete_chat(dataset_id: str, db: Session = Depends(get_session)):
    if row := db.get(ConversationState, dataset_id):
        db.delete(row)
        db.commit()
    return {"deleted": dataset_id}
